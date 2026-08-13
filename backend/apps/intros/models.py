"""
Introductions — the conversion object of Track A.

The rule that matters: contact details unlock only when the founder accepts.
`IntroRequest.contact_unlocked` is derived from status, never stored as its own
writable flag, so there is no field an over-eager serializer can flip.

An introduction request cannot exist without consent: `consent_given_at` is
non-null and enforced by a database constraint.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class IntroStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    ACCEPTED = "accepted", "Accepted"
    DECLINED = "declined", "Declined"
    WITHDRAWN = "withdrawn", "Withdrawn"
    EXPIRED = "expired", "Expired"


class IntroRequest(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    startup = models.ForeignKey(
        "startups.Startup", on_delete=models.CASCADE, related_name="intro_requests"
    )
    investor = models.ForeignKey(
        "investors.InvestorProfile", on_delete=models.CASCADE, related_name="intro_requests"
    )
    message = models.TextField(
        help_text="Who you are and what you want to discuss.", blank=True
    )
    status = models.CharField(
        max_length=10, choices=IntroStatus.choices, default=IntroStatus.PENDING
    )
    #: Not null by constraint. A request cannot exist without explicit consent
    #: to exchange contact details on acceptance.
    consent_given_at = models.DateTimeField()
    consent_policy_version = models.CharField(max_length=32, blank=True)
    responded_at = models.DateTimeField(null=True, blank=True)
    response_note = models.TextField(blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "intros_request"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["startup", "status"]),
            models.Index(fields=["investor", "status"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(consent_given_at__isnull=False),
                name="intro_requires_consent",
            )
        ]

    def __str__(self) -> str:
        return f"{self.investor_id} -> {self.startup_id} [{self.status}]"

    @property
    def contact_unlocked(self) -> bool:
        """Derived, never stored. The single most important rule in the app."""
        return self.status == IntroStatus.ACCEPTED

    @property
    def is_open(self) -> bool:
        if self.status != IntroStatus.PENDING:
            return False
        return self.expires_at is None or self.expires_at > timezone.now()

    def respond(self, *, accept: bool, actor, note: str = "") -> None:
        self.status = IntroStatus.ACCEPTED if accept else IntroStatus.DECLINED
        self.responded_at = timezone.now()
        self.response_note = note
        self.save(update_fields=["status", "responded_at", "response_note", "updated_at"])
        IntroRequestEvent.objects.create(
            intro_request=self,
            event_type=(
                IntroRequestEvent.EventType.ACCEPTED
                if accept
                else IntroRequestEvent.EventType.DECLINED
            ),
            actor=actor,
            metadata={"note": note},
        )


class IntroRequestEvent(models.Model):
    """Append-only history of one introduction."""

    class EventType(models.TextChoices):
        CREATED = "created", "Created"
        VIEWED = "viewed", "Viewed by founder"
        ACCEPTED = "accepted", "Accepted"
        DECLINED = "declined", "Declined"
        WITHDRAWN = "withdrawn", "Withdrawn"
        EXPIRED = "expired", "Expired"
        CONTACT_REVEALED = "contact_revealed", "Contact details revealed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    intro_request = models.ForeignKey(
        IntroRequest, on_delete=models.CASCADE, related_name="events"
    )
    event_type = models.CharField(max_length=20, choices=EventType.choices)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "intros_request_event"
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"{self.intro_request_id} {self.event_type}"

    def save(self, *args, **kwargs):
        # `_state.adding`, not `pk is None`: this model has a UUID primary key
        # with a default, so the pk is already populated before the first
        # insert and a pk check would reject every write.
        if not self._state.adding:
            raise RuntimeError("Introduction events are append-only.")
        super().save(*args, **kwargs)
