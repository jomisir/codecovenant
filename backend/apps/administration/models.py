"""
Administration — the platform's own tenant.

THE IDEA
--------
The people who run Jebena are not a special case bolted onto the side of the
model. They are an organisation, with teams, roles, memberships and contexts,
exactly like every other organisation. The only things that distinguish them:
their organisation has `kind = administration`, and the roles assignable inside
it draw on the `admin.*` half of the permission catalogue.

That uniformity is worth a great deal. Access reviews, joiner/leaver handling,
audit queries, the context switcher and every authorisation test work on
administrators without a second implementation — and a second implementation of
authorisation, used only by the most privileged accounts, is precisely the code
you least want to be the least exercised.

TEAMS
-----
Seven, each owning its queues and nothing else:

    moderation        content and profile review
    customer_service  member support; can see accounts, cannot see evidence
    compliance        AML/CTF, sanctions, suspicious activity
    identity          document review; the only team that reads evidence
    payments          reconciliation, refunds, settlement
    risk              fraud patterns, campaign risk
    audit             reads everything, changes nothing

`audit` is deliberately powerless and universally sighted; `identity` is
deliberately narrow and deeply sighted. Neither can do the other's job, and no
role may combine them — enforced by `SeparationRule`, seeded in
`bootstrap.py`.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class TeamKey(models.TextChoices):
    MODERATION = "moderation", "Moderation"
    CUSTOMER_SERVICE = "customer_service", "Customer service"
    COMPLIANCE = "compliance", "Compliance"
    IDENTITY = "identity", "Identity review"
    PAYMENTS = "payments", "Payments"
    RISK = "risk", "Risk"
    AUDIT = "audit", "Audit"


class CaseKind(models.TextChoices):
    MODERATION = "moderation", "Moderation"
    SUPPORT = "support", "Support"
    IDENTITY = "identity", "Identity review"
    COMPLIANCE = "compliance", "Compliance"
    PAYMENT = "payment", "Payment"
    RISK = "risk", "Risk"
    APPEAL = "appeal", "Appeal"


class CaseStatus(models.TextChoices):
    OPEN = "open", "Open"
    TRIAGED = "triaged", "Triaged"
    IN_PROGRESS = "in_progress", "In progress"
    WAITING = "waiting", "Waiting on someone else"
    ESCALATED = "escalated", "Escalated"
    RESOLVED = "resolved", "Resolved"
    CLOSED = "closed", "Closed"


class CasePriority(models.TextChoices):
    LOW = "low", "Low"
    NORMAL = "normal", "Normal"
    HIGH = "high", "High"
    URGENT = "urgent", "Urgent"


class Case(models.Model):
    """
    A unit of administrative work, in exactly one queue.

    Everything an administrator does to a member's account or organisation
    happens under a case. Not because process is good for its own sake, but
    because "why did an administrator open this person's file" needs an answer
    that is recorded at the time rather than reconstructed afterwards — and
    because scoping a permission to a queue is only meaningful if the work has a
    queue to be scoped to.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=24, unique=True, editable=False)
    kind = models.CharField(max_length=16, choices=CaseKind.choices)
    queue_key = models.CharField(max_length=48)
    status = models.CharField(max_length=14, choices=CaseStatus.choices, default=CaseStatus.OPEN)
    priority = models.CharField(
        max_length=8, choices=CasePriority.choices, default=CasePriority.NORMAL
    )

    subject_type = models.CharField(max_length=64, blank=True)
    subject_id = models.CharField(max_length=64, blank=True)
    organisation = models.ForeignKey(
        "organisations.Organisation", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="admin_cases",
    )
    about_account = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cases_about",
    )

    title = models.CharField(max_length=200)
    summary = models.TextField(blank=True, max_length=4000)

    opened_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cases_opened",
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cases_assigned",
    )
    # Set when the case came from a member report rather than from monitoring.
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cases_reported",
    )

    due_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution = models.CharField(max_length=64, blank=True)
    resolution_note = models.TextField(blank=True, max_length=4000)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "admin_case"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["queue_key", "status"]),
            models.Index(fields=["assigned_to", "status"]),
            models.Index(fields=["kind", "-created_at"]),
            models.Index(fields=["subject_type", "subject_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.reference} {self.title}"

    def save(self, *args, **kwargs):
        if not self.reference:
            self.reference = _next_reference(self.kind)
        super().save(*args, **kwargs)

    @property
    def is_open(self) -> bool:
        return self.status not in (CaseStatus.RESOLVED, CaseStatus.CLOSED)


def _next_reference(kind: str) -> str:
    """
    Human-quotable case reference, e.g. `MOD-2026-004217`.

    A UUID is unusable over the phone, and administrators read these to members
    every day. The counter is per prefix-year and derived from the existing
    maximum under the caller's transaction, which is enough given the unique
    constraint: a collision under concurrency raises IntegrityError, and the
    service layer retries.
    """
    prefix = {
        CaseKind.MODERATION: "MOD", CaseKind.SUPPORT: "SUP", CaseKind.IDENTITY: "IDV",
        CaseKind.COMPLIANCE: "CMP", CaseKind.PAYMENT: "PAY", CaseKind.RISK: "RSK",
        CaseKind.APPEAL: "APL",
    }.get(kind, "CAS")
    year = timezone.now().year
    stem = f"{prefix}-{year}-"
    last = (
        Case.objects.filter(reference__startswith=stem)
        .order_by("-reference")
        .values_list("reference", flat=True)
        .first()
    )
    counter = int(last.rsplit("-", 1)[1]) + 1 if last else 1
    return f"{stem}{counter:06d}"


class CaseEvent(models.Model):
    """Append-only case history — every note, transition and action taken."""

    id = models.BigAutoField(primary_key=True)
    case = models.ForeignKey(Case, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    verb = models.CharField(max_length=48)
    note = models.TextField(blank=True, max_length=4000)
    from_status = models.CharField(max_length=14, blank=True)
    to_status = models.CharField(max_length=14, blank=True)
    detail = models.JSONField(default=dict, blank=True)
    # Notes an administrator writes for colleagues, not for the member. Kept
    # separate rather than in a second table so that "show the member their case"
    # is one filter and cannot accidentally include internal commentary.
    internal_only = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "admin_case_event"
        ordering = ["created_at"]
        indexes = [models.Index(fields=["case", "created_at"])]

    def __str__(self) -> str:
        return f"{self.case_id}: {self.verb}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("CaseEvent rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("CaseEvent rows cannot be deleted.")


# ---------------------------------------------------------------------------
# Two-person approval
# ---------------------------------------------------------------------------
class ApprovalStatus(models.TextChoices):
    PENDING = "pending", "Awaiting approval"
    APPROVED = "approved", "Approved"
    REFUSED = "refused", "Refused"
    EXECUTED = "executed", "Executed"
    EXPIRED = "expired", "Expired"
    CANCELLED = "cancelled", "Cancelled"


class ApprovalRequest(models.Model):
    """
    An action that one administrator proposes and another must approve.

    Which actions need this is not a policy setting — it is `dual_control` on
    the permission in the catalogue, so the requirement travels with the
    capability and cannot be switched off from a settings screen.

    The proposed action is stored as data (`action` plus `payload`) rather than
    executed on approval by a callback registered elsewhere, so that the record
    of what was approved is the same object as the instruction that runs. An
    approval that says "refund 40,000 birr" and an execution that refunds
    50,000 cannot diverge if there is only one copy of the number.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reference = models.CharField(max_length=24, unique=True, editable=False)
    action = models.CharField(max_length=64)
    permission_code = models.CharField(max_length=64)
    payload = models.JSONField(default=dict)
    # A hash of the payload as approved, checked again at execution. Cheap
    # insurance against an edit between approval and execution.
    payload_hash = models.CharField(max_length=64, editable=False)

    status = models.CharField(
        max_length=10, choices=ApprovalStatus.choices, default=ApprovalStatus.PENDING
    )
    case = models.ForeignKey(
        Case, null=True, blank=True, on_delete=models.SET_NULL, related_name="approvals"
    )
    organisation = models.ForeignKey(
        "organisations.Organisation", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="approval_requests",
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="approvals_requested"
    )
    request_reason = models.TextField(max_length=2000)
    requested_at = models.DateTimeField(auto_now_add=True)

    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="approvals_decided",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True, max_length=2000)

    executed_at = models.DateTimeField(null=True, blank=True)
    execution_result = models.JSONField(default=dict, blank=True)
    expires_at = models.DateTimeField()

    class Meta:
        db_table = "admin_approval_request"
        ordering = ["-requested_at"]
        indexes = [
            models.Index(fields=["status", "-requested_at"]),
            models.Index(fields=["action", "status"]),
        ]
        constraints = [
            # The database's half of the two-person rule. The service layer
            # checks it too, with a better error message; this is here because
            # a constraint cannot be forgotten by a new code path.
            models.CheckConstraint(
                condition=models.Q(decided_by__isnull=True)
                | ~models.Q(decided_by=models.F("requested_by")),
                name="admin_approval_needs_two_people",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.reference} {self.action} ({self.status})"

    def save(self, *args, **kwargs):
        if not self.reference:
            year = timezone.now().year
            stem = f"APR-{year}-"
            last = (
                ApprovalRequest.objects.filter(reference__startswith=stem)
                .order_by("-reference").values_list("reference", flat=True).first()
            )
            counter = int(last.rsplit("-", 1)[1]) + 1 if last else 1
            self.reference = f"{stem}{counter:06d}"
        if not self.payload_hash:
            self.payload_hash = self.compute_payload_hash()
        super().save(*args, **kwargs)

    def compute_payload_hash(self) -> str:
        import hashlib
        import json

        return hashlib.sha256(
            json.dumps(self.payload, sort_keys=True, separators=(",", ":"), default=str).encode()
        ).hexdigest()

    @property
    def is_actionable(self) -> bool:
        return self.status == ApprovalStatus.PENDING and self.expires_at > timezone.now()


class ImpersonationSession(models.Model):
    """
    An administrator acting as a member, in a bounded, visible way.

    Support work sometimes genuinely needs to see what the member sees. The
    dangerous version of this feature is a silent, unlimited "log in as" button;
    the safe version has four constraints, all of them here:

      * The member is told. `member_notified_at` is set when the notification
        goes out, and a session that could not notify is closed.
      * It is read-only unless `write_enabled`, which needs a second approver.
      * It expires.
      * Every request made under it is audited with `on_behalf_of` set, so the
        actions are attributable to the administrator, not to the member.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    administrator = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="impersonations_made"
    )
    member = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="impersonations_of"
    )
    case = models.ForeignKey(
        Case, null=True, blank=True, on_delete=models.SET_NULL, related_name="impersonations"
    )
    reason = models.TextField(max_length=1000)
    write_enabled = models.BooleanField(default=False)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    started_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    member_notified_at = models.DateTimeField(null=True, blank=True)
    actions_taken = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "admin_impersonation_session"
        ordering = ["-started_at"]
        indexes = [models.Index(fields=["member", "-started_at"])]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(administrator=models.F("member")),
                name="admin_impersonation_distinct_parties",
            ),
            models.CheckConstraint(
                condition=models.Q(write_enabled=False) | models.Q(approved_by__isnull=False),
                name="admin_impersonation_write_needs_approval",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.administrator_id} as {self.member_id}"

    @property
    def is_live(self) -> bool:
        return self.ended_at is None and self.expires_at > timezone.now()
