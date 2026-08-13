"""Payment-provider event storage. Raw payloads are kept for reconciliation."""

from __future__ import annotations

import uuid

from django.db import models


class WebhookEvent(models.Model):
    """
    Every callback Chapa sends, stored verbatim before anything is done with it.

    Idempotency: `event_key` is unique. A provider that retries a callback — and
    they all do — cannot settle the same contribution twice, because the second
    insert loses the race on the unique index rather than being caught by a
    check-then-act that two workers can both pass.
    """

    class Provider(models.TextChoices):
        CHAPA = "chapa", "Chapa"

    class ProcessingState(models.TextChoices):
        RECEIVED = "received", "Received"
        PROCESSED = "processed", "Processed"
        IGNORED = "ignored", "Ignored"
        FAILED = "failed", "Failed"
        REJECTED = "rejected", "Rejected — bad signature"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    provider = models.CharField(max_length=16, choices=Provider.choices, default=Provider.CHAPA)
    event_key = models.CharField(max_length=160, unique=True)
    event_type = models.CharField(max_length=64, blank=True)
    tx_ref = models.CharField(max_length=64, blank=True)
    signature_valid = models.BooleanField(default=False)
    payload = models.JSONField(default=dict)
    headers = models.JSONField(default=dict, blank=True)
    state = models.CharField(
        max_length=12, choices=ProcessingState.choices, default=ProcessingState.RECEIVED
    )
    processing_note = models.CharField(max_length=255, blank=True)
    source_ip = models.GenericIPAddressField(null=True, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payments_webhook_event"
        ordering = ["-received_at"]
        indexes = [
            models.Index(fields=["tx_ref"]),
            models.Index(fields=["state", "received_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.provider} {self.event_type or 'event'} {self.tx_ref} [{self.state}]"
