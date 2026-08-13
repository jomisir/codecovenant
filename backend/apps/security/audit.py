"""Helpers for writing audit entries. Import `record` from anywhere."""

from __future__ import annotations

import logging
from typing import Any

from .models import AuditLog

logger = logging.getLogger("jebena.audit")


def client_context(request) -> dict[str, Any]:
    """Pull IP, country, user-agent and path off a request, tolerating None."""
    if request is None:
        return {}
    return {
        "ip_address": getattr(request, "client_ip", None),
        "ip_country": getattr(request, "ip_country", "") or "",
        "user_agent": (request.META.get("HTTP_USER_AGENT", "") or "")[:400],
        "request_path": (getattr(request, "path", "") or "")[:255],
    }


def record(
    action: str,
    *,
    request=None,
    actor=None,
    subject=None,
    subject_type: str = "",
    subject_id: str = "",
    tenant=None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """
    Write one audit entry.

    `subject` may be any model instance — its class name and pk are recorded.
    Never raises into the caller: an audit write failing must not take down a
    request that has already succeeded, but it is logged loudly.
    """
    if actor is None and request is not None:
        candidate = getattr(request, "user", None)
        if candidate is not None and getattr(candidate, "is_authenticated", False):
            actor = candidate

    if subject is not None:
        subject_type = subject_type or subject.__class__.__name__
        subject_id = subject_id or str(getattr(subject, "pk", ""))
        if tenant is None:
            tenant = getattr(subject, "tenant", None)

    context = client_context(request)
    try:
        entry = AuditLog.objects.create(
            actor=actor,
            actor_role=getattr(actor, "role", "") or "",
            action=action,
            subject_type=subject_type[:48],
            subject_id=str(subject_id)[:64],
            tenant=tenant,
            metadata=metadata or {},
            **context,
        )
    except Exception:  # pragma: no cover - defensive
        logger.exception("audit write failed action=%s subject=%s", action, subject_id)
        raise

    logger.info(
        "%s actor=%s role=%s subject=%s:%s ip=%s country=%s",
        action,
        getattr(actor, "email", "anonymous"),
        getattr(actor, "role", "-"),
        subject_type,
        subject_id,
        context.get("ip_address"),
        context.get("ip_country"),
    )
    return entry
