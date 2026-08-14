"""
Writing to the audit log.

One entry point, `record()`, used everywhere. It exists so that the chain
linkage, the request-context capture and the never-break-the-caller rule all
live in one place instead of being re-implemented, slightly differently, at
forty call sites.

THE HARD RULE
-------------
Auditing must not break the thing it is auditing. A failed audit write raises
nowhere: it logs at ERROR and returns None. That is a deliberate and slightly
uncomfortable trade — it means a log entry can be lost — and it is the right way
round, because the alternative is that a full disk or a lock timeout turns every
authenticated request into a 500. Where an action genuinely must not proceed
without its audit entry (a disbursement, an identity export), the caller writes
the entry inside its own transaction with `record(strict=True)` and gets the
exception.
"""

from __future__ import annotations

import logging
import threading

from django.db import transaction

from .models import AuditEvent, Severity

logger = logging.getLogger("jebena.audit")

# Request-scoped context, set by middleware, read here. Threaded so concurrent
# requests in one worker cannot borrow each other's IP address.
_request_state = threading.local()


def set_request_context(
    *, ip_address=None, ip_country="", user_agent="", request_id="", request_path="", context_kind=""
) -> None:
    _request_state.ctx = {
        "ip_address": ip_address,
        "ip_country": ip_country or "",
        "user_agent": (user_agent or "")[:400],
        "request_id": (request_id or "")[:64],
        "request_path": (request_path or "")[:255],
        "actor_context_kind": (context_kind or "")[:16],
    }


def clear_request_context() -> None:
    _request_state.ctx = {}


def _request_context() -> dict:
    return dict(getattr(_request_state, "ctx", {}) or {})


def record(
    *,
    action: str,
    actor=None,
    subject_type: str = "",
    subject_id: str = "",
    organisation=None,
    detail: dict | None = None,
    severity: str = Severity.INFO,
    outcome: str = "allowed",
    permission_code: str = "",
    reason: str = "",
    case_ref: str = "",
    elevation_id: str = "",
    on_behalf_of=None,
    strict: bool = False,
) -> AuditEvent | None:
    """
    Append one entry.

    `strict=True` re-raises on failure, for the few callers whose action must
    not stand without a record of it.
    """
    try:
        return _write(
            action=action, actor=actor, subject_type=subject_type, subject_id=subject_id,
            organisation=organisation, detail=detail or {}, severity=severity, outcome=outcome,
            permission_code=permission_code, reason=reason, case_ref=case_ref,
            elevation_id=elevation_id, on_behalf_of=on_behalf_of,
        )
    except Exception:
        logger.exception("audit write failed for action=%r subject=%s:%s", action, subject_type, subject_id)
        if strict:
            raise
        return None


def _write(**kwargs) -> AuditEvent:
    """
    Append with the chain link taken under a lock.

    The lock is on the whole table's tail rather than on a row, because two
    concurrent writers reading the same "last entry" would both commit to the
    same `previous_hash` and fork the chain. `select_for_update` on the last row
    serialises them; the contention is acceptable because audit writes are small
    and the alternative — a chain that forks under load — makes verification
    meaningless.
    """
    actor = kwargs.pop("actor", None)
    on_behalf_of = kwargs.pop("on_behalf_of", None)
    organisation = kwargs.pop("organisation", None)
    ctx = _request_context()

    with transaction.atomic():
        previous = (
            AuditEvent.objects.select_for_update(of=("self",))
            .order_by("-sequence")
            .values("entry_hash")
            .first()
        )
        entry = AuditEvent(
            actor=actor if getattr(actor, "pk", None) else None,
            actor_email=(getattr(actor, "email", "") or "")[:254],
            on_behalf_of=on_behalf_of if getattr(on_behalf_of, "pk", None) else None,
            organisation=organisation if getattr(organisation, "pk", None) else None,
            previous_hash=(previous or {}).get("entry_hash", "") or "",
            **{k: v for k, v in kwargs.items() if v is not None},
            **ctx,
        )
        entry.save()
        # The hash covers `sequence` and `created_at`, neither of which exists
        # until the insert. Computing it afterwards means one extra UPDATE — the
        # only update this table ever receives, which is why the Postgres
        # trigger permits writing `entry_hash` when it was previously empty and
        # refuses every other update.
        entry.entry_hash = entry.compute_hash()
        AuditEvent.objects.filter(pk=entry.pk).update(entry_hash=entry.entry_hash)

    if entry.severity in (Severity.WARNING, Severity.CRITICAL):
        logger.warning(
            "AUDIT[%s] %s by %s on %s:%s — %s",
            entry.severity, entry.action, entry.actor_email or "system",
            entry.subject_type, entry.subject_id, entry.reason or entry.outcome,
        )
    return entry


def record_denial(*, action: str, actor, permission_code: str, subject_type: str = "",
                  subject_id: str = "", organisation=None, reason: str = "") -> AuditEvent | None:
    """
    A refused attempt.

    Refusals matter more than successes for detection: one 403 is a user in the
    wrong place, and forty in a minute is somebody enumerating. Recording them
    with the permission they were missing makes both cases queryable.
    """
    return record(
        action=action, actor=actor, permission_code=permission_code,
        subject_type=subject_type, subject_id=subject_id, organisation=organisation,
        outcome="denied", severity=Severity.NOTICE, reason=reason,
    )


def record_access(*, actor, subject_type: str, subject_id: str, organisation=None,
                  fields: list[str] | None = None, purpose: str = "") -> AuditEvent | None:
    """
    Personal data was read.

    Proclamation No. 1321/2024 makes access to personal data something a data
    subject may ask about. `fields` names *which* attributes were surfaced, not
    their values — enough to answer "what did they see" without the log becoming
    a second copy of the data.
    """
    return record(
        action="personal_data_accessed", actor=actor, subject_type=subject_type,
        subject_id=subject_id, organisation=organisation, severity=Severity.NOTICE,
        detail={"fields": sorted(fields or []), "purpose": purpose},
    )
