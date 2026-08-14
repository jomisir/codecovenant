"""
Audit — the record that has to survive the people it is about.

Two properties make an audit log worth having, and most implementations manage
neither:

  APPEND-ONLY, ENFORCED TWICE.
      The model refuses updates and deletes, and a Postgres trigger refuses them
      again. The model guard catches the accidental `.save()` on a fetched row.
      The trigger catches everything else — a management command, a migration, a
      psql session, an ORM path nobody anticipated. One guard is a convention;
      two, on different layers, is a control.

  TAMPER-EVIDENT.
      Each row carries the hash of the row before it. Editing or removing an
      entry breaks the chain from that point on, and `verify_chain()` says
      exactly where. This does not make tampering impossible — anyone who can
      rewrite the table can recompute the chain — but it makes *silent*
      tampering impossible, which is the property an investigation needs.

WHAT GOES IN IT
---------------
Every access to personal data, every authorisation change, every money event,
every moderation decision, every break-glass action. The rule of thumb: if a
regulator, a customer or an incident review would ask "who did this and when",
it belongs here.

WHAT STAYS OUT
--------------
Personal data itself. The log records that an identity document was viewed, by
whom, under which case — not the document. An audit log that accumulates copies
of the things it is protecting becomes the largest personal-data store in the
system and the most attractive thing to steal.
"""

from __future__ import annotations

import hashlib
import json
import uuid

from django.conf import settings
from django.db import models


class Severity(models.TextChoices):
    INFO = "info", "Informational"
    NOTICE = "notice", "Notice"
    WARNING = "warning", "Warning"
    CRITICAL = "critical", "Critical"


class AuditEvent(models.Model):
    """
    One thing that happened, attributed to whoever did it.

    `sequence` is a BigAutoField and the chain is built over it, so ordering is
    the database's monotonic sequence rather than a timestamp — two events in
    the same millisecond still have a defined order, and a clock adjustment
    cannot reorder history.
    """

    sequence = models.BigAutoField(primary_key=True)
    id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)

    # -- who ----------------------------------------------------------------
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    # Denormalised so the entry stays readable after the account is deleted.
    actor_email = models.CharField(max_length=254, blank=True)
    actor_context_kind = models.CharField(max_length=16, blank=True)
    on_behalf_of = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="audit_events_about",
        help_text="Set when an administrator acted for a user, e.g. impersonation.",
    )

    # -- what ---------------------------------------------------------------
    action = models.CharField(max_length=64)
    permission_code = models.CharField(max_length=64, blank=True)
    severity = models.CharField(max_length=8, choices=Severity.choices, default=Severity.INFO)
    subject_type = models.CharField(max_length=64, blank=True)
    subject_id = models.CharField(max_length=64, blank=True)
    organisation = models.ForeignKey(
        "organisations.Organisation", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="audit_events",
    )
    detail = models.JSONField(default=dict, blank=True)
    outcome = models.CharField(max_length=16, default="allowed")

    # -- context ------------------------------------------------------------
    reason = models.CharField(max_length=500, blank=True)
    case_ref = models.CharField(max_length=64, blank=True)
    elevation_id = models.CharField(max_length=64, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    ip_country = models.CharField(max_length=2, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    request_id = models.CharField(max_length=64, blank=True)
    request_path = models.CharField(max_length=255, blank=True)

    # -- chain --------------------------------------------------------------
    previous_hash = models.CharField(max_length=64, blank=True, editable=False)
    entry_hash = models.CharField(max_length=64, blank=True, editable=False, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_event"
        ordering = ["-sequence"]
        indexes = [
            models.Index(fields=["action", "-created_at"]),
            models.Index(fields=["actor", "-created_at"]),
            models.Index(fields=["subject_type", "subject_id"]),
            models.Index(fields=["organisation", "-created_at"]),
            models.Index(fields=["severity", "-created_at"]),
            models.Index(fields=["elevation_id"]),
        ]

    def __str__(self) -> str:
        return f"#{self.sequence} {self.action} by {self.actor_email or 'system'}"

    # -- append-only guard --------------------------------------------------
    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError(
                "AuditEvent rows are append-only. Record a correcting entry "
                "rather than editing history."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("AuditEvent rows cannot be deleted.")

    # -- chain --------------------------------------------------------------
    def compute_hash(self) -> str:
        """
        Hash of the fields that make this entry mean what it means.

        `previous_hash` is included, which is what links the chain: changing an
        early entry changes its hash, which invalidates every later entry that
        committed to it. `sort_keys` on the JSON keeps the digest stable across
        Python versions and dictionary insertion orders.
        """
        payload = json.dumps(
            {
                "sequence": self.sequence,
                "actor": str(self.actor_id) if self.actor_id else None,
                "action": self.action,
                "subject_type": self.subject_type,
                "subject_id": self.subject_id,
                "organisation": str(self.organisation_id) if self.organisation_id else None,
                "outcome": self.outcome,
                "detail": self.detail,
                "reason": self.reason,
                "created_at": self.created_at.isoformat() if self.created_at else None,
                "previous": self.previous_hash,
            },
            sort_keys=True, separators=(",", ":"), default=str,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def verify_chain(cls, *, start: int = 0, limit: int | None = None) -> dict:
        """
        Walk the chain and report the first break.

        Run on a schedule and after any incident. A break does not prove
        tampering — a restore from an inconsistent backup looks the same — but
        it does mean the log can no longer be relied on from that point without
        an explanation, which is exactly the alarm that should be raised.
        """
        qs = cls.objects.filter(sequence__gt=start).order_by("sequence")
        if limit:
            qs = qs[:limit]
        previous = ""
        checked = 0
        for entry in qs.iterator():
            if entry.previous_hash != previous:
                return {
                    "ok": False, "checked": checked, "broken_at": entry.sequence,
                    "problem": "previous_hash does not match the entry before it",
                }
            recomputed = entry.compute_hash()
            if recomputed != entry.entry_hash:
                return {
                    "ok": False, "checked": checked, "broken_at": entry.sequence,
                    "problem": "entry contents do not match its recorded hash",
                }
            previous = entry.entry_hash
            checked += 1
        return {"ok": True, "checked": checked, "broken_at": None, "problem": None}


class RetentionPolicy(models.Model):
    """
    How long a class of record is kept, and why.

    Retention is a policy question with a legal answer, so it is data an
    authorised administrator maintains rather than a constant in code. Nothing
    deletes automatically on the strength of a row here: the retention job
    proposes, and a human with `admin.retention.manage` disposes — because a
    misconfigured retention period that runs unattended destroys evidence
    nobody can get back.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    record_type = models.CharField(max_length=64, unique=True)
    label = models.CharField(max_length=120)
    retain_days = models.PositiveIntegerField()
    legal_basis = models.CharField(max_length=300)
    # Some records must never be deleted while an investigation refers to them.
    hold_on_open_case = models.BooleanField(default=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "audit_retention_policy"
        ordering = ["record_type"]

    def __str__(self) -> str:
        return f"{self.record_type}: {self.retain_days}d"
