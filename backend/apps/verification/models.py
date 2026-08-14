"""
Verification — independent claims, never a single "verified" flag.

WHY NOT A BOOLEAN
-----------------
`organisation.is_verified = True` is the most common shape and it is wrong in
every direction that matters:

  * It cannot say *what* was checked. An organisation whose trade licence was
    seen is not the same as one whose bank account was confirmed, and an
    investor deciding whether to take a meeting needs to know which.
  * It cannot expire per item. A trade licence renews annually; a founder's
    national ID does not. One flag forces one expiry, so either the licence
    check goes stale or the ID check is redundantly redone.
  * It cannot be partially withdrawn. When one document turns out to be forged,
    a boolean means flipping everything off — including the checks that were
    fine — and the organisation loses standing it legitimately earned.
  * It cannot record who decided, on what evidence, under which policy version.

So there is no such flag anywhere in this codebase. There are claims, each with
its own subject, evidence, decision, decider, and expiry. "Is this organisation
verified?" is not a question the system answers; "does this organisation hold a
current, accepted trade-licence claim?" is, and it is the question that should
have been asked.

CAPABILITY GATING
-----------------
Features are gated on named claim sets, declared in `requirements.py`, so the
answer to "why can't I publish?" is a list of missing claims rather than a
shrug.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class ClaimSubject(models.TextChoices):
    ACCOUNT = "account", "Individual"
    ORGANISATION = "organisation", "Organisation"


class ClaimType(models.TextChoices):
    """
    What can be checked. Each is genuinely separable from the others.

    Ethiopian specifics are deliberate: a `trade_licence` is issued by the
    Ministry of Trade and Regional Integration and renews annually, a `tin` is
    permanent, and `fayda_id` is the national digital ID. Modelling them as one
    "KYC done" state would lose the renewal cadence that actually drives when a
    re-check is needed.
    """

    # Individuals
    EMAIL = "email", "Email address"
    PHONE = "phone", "Phone number"
    NATIONAL_ID = "national_id", "National ID"
    FAYDA_ID = "fayda_id", "Fayda digital ID"
    PASSPORT = "passport", "Passport"
    ADDRESS = "address", "Residential address"
    INVESTOR_SUITABILITY = "investor_suitability", "Investor suitability"
    SOURCE_OF_FUNDS = "source_of_funds", "Source of funds"
    PEP_SCREENING = "pep_screening", "Politically exposed person screening"
    SANCTIONS_SCREENING = "sanctions_screening", "Sanctions screening"

    # Organisations
    TRADE_LICENCE = "trade_licence", "Trade licence"
    TIN = "tin", "Taxpayer identification number"
    ARTICLES = "articles", "Memorandum and articles of association"
    BENEFICIAL_OWNERSHIP = "beneficial_ownership", "Beneficial ownership"
    BANK_ACCOUNT = "bank_account", "Bank account"
    AUTHORISED_SIGNATORY = "authorised_signatory", "Authorised signatory"
    FINANCIAL_STATEMENTS = "financial_statements", "Financial statements"
    SECTOR_LICENCE = "sector_licence", "Sector-specific licence"
    OFFICE_ADDRESS = "office_address", "Registered address"


class ClaimStatus(models.TextChoices):
    # Nothing submitted.
    ABSENT = "absent", "Not submitted"
    # Submitted, waiting for a reviewer.
    SUBMITTED = "submitted", "Awaiting review"
    # A reviewer has asked for something more.
    INFO_REQUESTED = "info_requested", "More information requested"
    # Checked and accepted.
    ACCEPTED = "accepted", "Accepted"
    # Checked and refused.
    REFUSED = "refused", "Refused"
    # Was accepted, then withdrawn — evidence turned out to be wrong.
    WITHDRAWN = "withdrawn", "Withdrawn"
    # Was accepted, then aged out.
    EXPIRED = "expired", "Expired"


# Which statuses count as "this has been positively established, right now".
POSITIVE_STATUSES = frozenset({ClaimStatus.ACCEPTED})


class VerificationClaim(models.Model):
    """
    One assertion about one subject, with its own lifecycle.

    A claim is unique per (subject, type). Re-submitting after a refusal reuses
    the row and appends a `ClaimDecision`, so the history of what was tried and
    what was refused stays on one thread instead of scattering across rows that
    have to be reassembled later.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subject_kind = models.CharField(max_length=14, choices=ClaimSubject.choices)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE,
        related_name="verification_claims",
    )
    organisation = models.ForeignKey(
        "organisations.Organisation", null=True, blank=True, on_delete=models.CASCADE,
        related_name="verification_claims",
    )
    claim_type = models.CharField(max_length=28, choices=ClaimType.choices)
    status = models.CharField(
        max_length=16, choices=ClaimStatus.choices, default=ClaimStatus.ABSENT
    )

    # -- the assertion ------------------------------------------------------
    # A short, non-sensitive summary — "licence MT/AA/12345, expires 2027-03-01".
    # The documents themselves live in the restricted plane and are reachable
    # only through `admin.identity.evidence.view`.
    summary = models.CharField(max_length=200, blank=True)
    evidence_ref = models.CharField(max_length=120, blank=True)

    # -- decision -----------------------------------------------------------
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="claims_decided",
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=500, blank=True)
    # The policy in force when the decision was made. A claim accepted under an
    # older, looser policy is still findable when the policy tightens.
    policy_version = models.CharField(max_length=32, blank=True)

    # -- validity -----------------------------------------------------------
    valid_from = models.DateTimeField(null=True, blank=True)
    valid_until = models.DateTimeField(null=True, blank=True)

    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "verify_claim"
        ordering = ["claim_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "claim_type"],
                condition=models.Q(subject_kind="account"),
                name="uniq_account_claim_type",
            ),
            models.UniqueConstraint(
                fields=["organisation", "claim_type"],
                condition=models.Q(subject_kind="organisation"),
                name="uniq_org_claim_type",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(subject_kind="account", account__isnull=False, organisation__isnull=True)
                    | models.Q(subject_kind="organisation", organisation__isnull=False, account__isnull=True)
                ),
                name="verify_claim_subject_matches_kind",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "claim_type"]),
            models.Index(fields=["organisation", "status"]),
            models.Index(fields=["valid_until"]),
        ]

    def __str__(self) -> str:
        subject = self.organisation_id or self.account_id
        return f"{self.claim_type} for {subject}: {self.status}"

    @property
    def is_current(self) -> bool:
        """
        Accepted, and within its validity window.

        Expiry is evaluated here rather than trusted from `status`, because a
        claim expires by the passage of time and nothing runs at that instant.
        The nightly job that flips the status to EXPIRED is for reporting; this
        property is what gates a capability, so an out-of-date claim stops
        working the moment it is out of date rather than the next morning.
        """
        if self.status not in POSITIVE_STATUSES:
            return False
        now = timezone.now()
        if self.valid_from and self.valid_from > now:
            return False
        return self.valid_until is None or self.valid_until > now

    @property
    def days_until_expiry(self) -> int | None:
        if not self.valid_until:
            return None
        return (self.valid_until - timezone.now()).days


class ClaimDecision(models.Model):
    """
    Append-only history of every decision on one claim.

    The claim row carries the current state; this carries how it got there. Both
    are needed: an investor reads the former, an appeal or an audit reads the
    latter.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim = models.ForeignKey(
        VerificationClaim, on_delete=models.CASCADE, related_name="decisions"
    )
    from_status = models.CharField(max_length=16, choices=ClaimStatus.choices)
    to_status = models.CharField(max_length=16, choices=ClaimStatus.choices)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    note = models.CharField(max_length=500, blank=True)
    # Refusals carry a machine-readable reason so the applicant can be told what
    # to fix without a reviewer writing prose every time.
    reason_code = models.CharField(max_length=48, blank=True)
    policy_version = models.CharField(max_length=32, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "verify_claim_decision"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.claim_id}: {self.from_status} -> {self.to_status}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("ClaimDecision rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("ClaimDecision rows cannot be deleted.")


class ClaimEvidence(models.Model):
    """
    A pointer to evidence held in the restricted plane.

    The row here is metadata only — kind, hash, where it lives, when it was
    collected. The bytes are in restricted object storage behind
    `admin.identity.evidence.view`, and every read of them writes an audit
    entry. Keeping the pointer in the control plane and the content out of it is
    what lets a reviewer's queue be built without the queue itself becoming a
    pile of scanned passports.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim = models.ForeignKey(VerificationClaim, on_delete=models.CASCADE, related_name="evidence")
    kind = models.CharField(max_length=48)
    storage_key = models.CharField(max_length=400)
    sha256 = models.CharField(max_length=64, blank=True)
    content_type = models.CharField(max_length=120, blank=True)
    byte_size = models.BigIntegerField(default=0)
    collected_at = models.DateTimeField(default=timezone.now)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    # Set once the retention clock has run and the object has been destroyed.
    destroyed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "verify_claim_evidence"
        ordering = ["-collected_at"]

    def __str__(self) -> str:
        return f"{self.kind} for claim {self.claim_id}"
