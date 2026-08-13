"""
Standardised disclosure — the core of the product.

Every startup answers the same questions, so investors compare like with like.
The schema is data, not code: DisclosureField rows define the questionnaire and
DisclosureValue rows hold the answers.

A missing DisclosureValue row is meaningful. It is what the UI renders as a
visible gap in --cherry. Never backfill it with an empty string: an empty answer
and an unanswered question are different facts, and the whole argument of the
product is that absence is information.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models


class FieldType(models.TextChoices):
    TEXT = "text", "Text"
    LONG_TEXT = "long_text", "Long text"
    NUMBER = "number", "Number"
    BOOLEAN = "boolean", "Yes/No"
    ENUM = "enum", "Choice"
    DATE = "date", "Date"
    MONEY = "money", "Amount in birr"


class DisclosureGroup(models.TextChoices):
    IDENTITY = "identity", "Identity and legality"
    FINANCIAL = "financial", "Financial clarity"
    TRACTION = "traction", "Traction evidence"
    TEAM = "team", "Team"
    ASK = "ask", "The ask"
    RISK = "risk", "Risk"


class DisclosureField(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    key = models.SlugField(max_length=64, unique=True)
    group = models.CharField(
        max_length=16, choices=DisclosureGroup.choices, default=DisclosureGroup.IDENTITY
    )
    label_en = models.CharField(max_length=200)
    label_am = models.CharField(max_length=200)
    help_en = models.CharField(max_length=300, blank=True)
    help_am = models.CharField(max_length=300, blank=True)
    field_type = models.CharField(max_length=12, choices=FieldType.choices)
    enum_options = models.JSONField(
        default=list, blank=True,
        help_text='For choice fields: [{"value": "yes", "label_en": "Yes", "label_am": "አዎ"}]',
    )
    #: Contribution to the readiness score. The weights across all active fields
    #: are normalised at scoring time, so adding a field does not silently
    #: deflate every existing score.
    weight = models.PositiveSmallIntegerField(default=5)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_required = models.BooleanField(default=False)
    #: What completing this field unlocks, shown to founders on the checklist.
    unlocks_en = models.CharField(max_length=200, blank=True)
    unlocks_am = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "disclosure_field"
        ordering = ["display_order", "key"]

    def __str__(self) -> str:
        return f"{self.key} ({self.label_en})"


class DisclosureValue(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    startup = models.ForeignKey(
        "startups.Startup", on_delete=models.CASCADE, related_name="disclosure_values"
    )
    field = models.ForeignKey(
        DisclosureField, on_delete=models.CASCADE, related_name="values"
    )
    value_text = models.TextField(blank=True)
    value_number = models.DecimalField(
        max_digits=16, decimal_places=2, null=True, blank=True
    )
    value_boolean = models.BooleanField(null=True, blank=True)
    value_date = models.DateField(null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "disclosure_value"
        constraints = [
            models.UniqueConstraint(
                fields=["startup", "field"], name="uniq_startup_disclosure_field"
            )
        ]
        indexes = [models.Index(fields=["startup"])]

    def __str__(self) -> str:
        return f"{self.startup_id}.{self.field_id}"

    @property
    def is_answered(self) -> bool:
        """
        True when the founder actually gave an answer.

        Note that False is a real answer for a boolean field — `value_boolean is
        not None` rather than a truthiness test — otherwise "no, we hold no
        licences" would be recorded as a gap and penalised as if unanswered.
        """
        field_type = self.field.field_type
        if field_type == FieldType.BOOLEAN:
            return self.value_boolean is not None
        if field_type in (FieldType.NUMBER, FieldType.MONEY):
            return self.value_number is not None
        if field_type == FieldType.DATE:
            return self.value_date is not None
        return bool(self.value_text and self.value_text.strip())

    @property
    def display_value(self):
        field_type = self.field.field_type
        if field_type == FieldType.BOOLEAN:
            return self.value_boolean
        if field_type in (FieldType.NUMBER, FieldType.MONEY):
            return str(self.value_number) if self.value_number is not None else None
        if field_type == FieldType.DATE:
            return self.value_date.isoformat() if self.value_date else None
        return self.value_text or None
