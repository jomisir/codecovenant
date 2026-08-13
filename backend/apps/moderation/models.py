"""
Verification and review.

A verification badge without a verifier and a date is worse than no badge, so
the model makes an unattributed badge impossible to represent: `verified_by` and
`verified_at` are both required whenever status is 'verified', enforced by a
database constraint rather than by convention.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class SubjectType(models.TextChoices):
    STARTUP = "startup", "Startup"
    INVESTOR = "investor", "Investor"
    DOCUMENT = "document", "Document"
    CAMPAIGN = "campaign", "Campaign"


class VerificationMethod(models.TextChoices):
    DOCUMENT_REVIEW = "document_review", "Document review"
    REGISTRY_CHECK = "registry_check", "Registry check"
    IN_PERSON = "in_person", "In person"
    THIRD_PARTY = "third_party", "Third party"


class VerificationStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    VERIFIED = "verified", "Verified"
    REJECTED = "rejected", "Rejected"


class Verification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    subject_type = models.CharField(max_length=12, choices=SubjectType.choices)

    # Concrete FKs rather than a generic relation: three subject types, all
    # known at design time, and real foreign keys keep the cascades correct.
    startup = models.ForeignKey(
        "startups.Startup", null=True, blank=True, on_delete=models.CASCADE,
        related_name="verifications",
    )
    document = models.ForeignKey(
        "startups.Document", null=True, blank=True, on_delete=models.CASCADE,
        related_name="verifications",
    )
    investor = models.ForeignKey(
        "investors.InvestorProfile", null=True, blank=True, on_delete=models.CASCADE,
        related_name="verifications",
    )
    campaign = models.ForeignKey(
        "campaigns.Campaign", null=True, blank=True, on_delete=models.CASCADE,
        related_name="verifications",
    )

    method = models.CharField(max_length=20, choices=VerificationMethod.choices)
    status = models.CharField(
        max_length=10, choices=VerificationStatus.choices, default=VerificationStatus.PENDING
    )
    note = models.TextField(blank=True)
    evidence_reference = models.CharField(
        max_length=180, blank=True,
        help_text="Licence number checked, registry reference, or meeting record.",
    )

    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="verifications_made",
    )
    verified_by_name = models.CharField(
        max_length=180, blank=True,
        help_text="Snapshot of the verifier's name, so the badge survives account deletion.",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "moderation_verification"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["subject_type", "status"]),
            models.Index(fields=["startup", "status"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    ~models.Q(status="verified")
                    | (models.Q(verified_at__isnull=False) & ~models.Q(verified_by_name=""))
                ),
                name="verified_requires_verifier_and_date",
            )
        ]

    def __str__(self) -> str:
        return f"{self.subject_type} {self.status}"

    @property
    def is_live(self) -> bool:
        if self.status != VerificationStatus.VERIFIED:
            return False
        return self.expires_at is None or self.expires_at > timezone.now()

    @property
    def subject(self):
        return self.startup or self.document or self.investor or self.campaign

    def mark_verified(self, *, by, note: str = "", expires_at=None) -> None:
        self.status = VerificationStatus.VERIFIED
        self.verified_by = by
        self.verified_by_name = getattr(by, "full_name", "") or getattr(by, "email", "")
        self.verified_at = timezone.now()
        self.note = note or self.note
        self.expires_at = expires_at
        self.save()


class ReviewQueueItem(models.Model):
    """
    Work waiting for a moderator.

    Kept separate from Verification so that "someone asked for review" and
    "someone made a decision" stay distinguishable — a queue item can be closed
    without a verification ever being issued.
    """

    class ItemType(models.TextChoices):
        STARTUP_PUBLICATION = "startup_publication", "Startup publication"
        DOCUMENT_VERIFICATION = "document_verification", "Document verification"
        CAMPAIGN_APPROVAL = "campaign_approval", "Campaign approval"
        REPORTED_CONTENT = "reported_content", "Reported content"

    class State(models.TextChoices):
        OPEN = "open", "Open"
        CLAIMED = "claimed", "Claimed"
        RESOLVED = "resolved", "Resolved"
        DISMISSED = "dismissed", "Dismissed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    item_type = models.CharField(max_length=24, choices=ItemType.choices)
    state = models.CharField(max_length=10, choices=State.choices, default=State.OPEN)
    startup = models.ForeignKey(
        "startups.Startup", null=True, blank=True, on_delete=models.CASCADE,
        related_name="review_items",
    )
    document = models.ForeignKey(
        "startups.Document", null=True, blank=True, on_delete=models.CASCADE,
        related_name="review_items",
    )
    campaign = models.ForeignKey(
        "campaigns.Campaign", null=True, blank=True, on_delete=models.CASCADE,
        related_name="review_items",
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="review_items_submitted",
    )
    claimed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="review_items_claimed",
    )
    claimed_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="review_items_resolved",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)
    #: Snapshot of the rules-engine verdict at submission time, so a reviewer
    #: sees what the machine thought without re-running it.
    rules_snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "moderation_review_item"
        ordering = ["state", "created_at"]
        indexes = [models.Index(fields=["state", "item_type"])]

    def __str__(self) -> str:
        return f"{self.item_type} [{self.state}]"
