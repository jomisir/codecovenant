"""
Startups, their teams, and their documents.

A Startup is tenant-owned: the row belongs to an organisation, not to a person,
so a founder leaving does not take the company profile with them.

Money appears here in exactly one form — `capital_sought_birr`, a self-declared
intention. It is a disclosure field, never a balance. There is no wallet, no
ledger, no cap table and no equity allocation anywhere in this app; the only
place the platform holds money is a Track B campaign (apps/campaigns), and that
is reward-based, capped, and disbursed only on explicit admin approval.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from apps.tenancy.models import TenantScopedModel, TenantScopedQuerySet


class Stage(models.TextChoices):
    IDEA = "idea", "Idea"
    PROTOTYPE = "prototype", "Prototype"
    EARLY_REVENUE = "early_revenue", "Early revenue"
    GROWTH = "growth", "Growth"


class PublicationStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    IN_REVIEW = "in_review", "In review"
    PUBLISHED = "published", "Published"
    REJECTED = "rejected", "Changes requested"
    ARCHIVED = "archived", "Archived"


class LegalForm(models.TextChoices):
    SOLE = "sole_proprietorship", "Sole proprietorship"
    PLC = "plc", "Private limited company (PLC)"
    SHARE_COMPANY = "share_company", "Share company"
    COOPERATIVE = "cooperative", "Cooperative"
    NOT_REGISTERED = "not_registered", "Not yet registered"


class StartupQuerySet(TenantScopedQuerySet):
    def live(self):
        return self.filter(deleted_at__isnull=True)

    def published(self):
        return self.live().filter(status=PublicationStatus.PUBLISHED)


class Startup(TenantScopedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Bilingual by column pair, never one column with a language flag.
    name_en = models.CharField(max_length=180)
    name_am = models.CharField(max_length=180, blank=True)
    slug = models.SlugField(max_length=200, unique=True)
    tagline_en = models.CharField(max_length=200, blank=True)
    tagline_am = models.CharField(max_length=200, blank=True)
    description_en = models.TextField(blank=True)
    description_am = models.TextField(blank=True)

    sector = models.ForeignKey(
        "catalog.Sector", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="startups",
    )
    stage = models.CharField(max_length=20, choices=Stage.choices, default=Stage.IDEA)
    region = models.ForeignKey(
        "catalog.Region", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="startups",
    )
    sub_city = models.CharField(max_length=120, blank=True)
    founded_year = models.PositiveIntegerField(
        null=True, blank=True,
        validators=[MinValueValidator(1900), MaxValueValidator(2100)],
    )
    website = models.URLField(blank=True)
    team_size = models.PositiveIntegerField(null=True, blank=True)

    legal_form = models.CharField(max_length=32, choices=LegalForm.choices, blank=True)
    # Trade licence from the Ministry of Trade and Regional Integration. Stored
    # for reviewer cross-checking; never rendered publicly.
    licence_number = models.CharField(max_length=64, blank=True)
    # TIN is collected for verification only and is never serialised to a
    # non-console audience. See StartupSerializer.
    tin = models.CharField(max_length=32, blank=True)

    capital_sought_birr = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Self-declared intention. Not a balance and not held by the platform.",
    )
    use_of_funds_en = models.TextField(blank=True)
    use_of_funds_am = models.TextField(blank=True)

    status = models.CharField(
        max_length=12, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT
    )
    published_at = models.DateTimeField(null=True, blank=True)
    review_note = models.TextField(blank=True)

    # Denormalised read models, recomputed by the rules engine. Never written by
    # a user-facing serializer — apps.scoring owns both.
    readiness_score = models.PositiveSmallIntegerField(default=0)
    completeness_pct = models.PositiveSmallIntegerField(default=0)
    signal_count = models.PositiveIntegerField(default=0)
    scored_at = models.DateTimeField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="startups_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = StartupQuerySet.as_manager()

    class Meta:
        db_table = "startups_startup"
        ordering = ["-readiness_score", "-created_at"]
        indexes = [
            models.Index(fields=["sector", "stage"]),
            models.Index(fields=["status", "deleted_at"]),
            models.Index(fields=["tenant"]),
            models.Index(fields=["-readiness_score"]),
        ]

    def __str__(self) -> str:
        return self.name_en

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name_en) or "startup"
            slug, suffix = base, 2
            while Startup.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{suffix}"
                suffix += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def is_published(self) -> bool:
        return self.status == PublicationStatus.PUBLISHED and self.deleted_at is None

    @property
    def display_name(self) -> str:
        return self.name_en or self.name_am

    def publish(self, *, actor=None) -> None:
        self.status = PublicationStatus.PUBLISHED
        self.published_at = timezone.now()
        self.review_note = ""
        self.save(update_fields=["status", "published_at", "review_note", "updated_at"])

    @property
    def active_verification(self):
        """The current verified record for this startup, or None."""
        return (
            self.verifications.filter(status="verified")
            .filter(models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=timezone.now()))
            .order_by("-verified_at")
            .first()
        )


class TeamMember(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    startup = models.ForeignKey(Startup, on_delete=models.CASCADE, related_name="team_members")
    full_name = models.CharField(max_length=180)
    role_title = models.CharField(max_length=120)
    is_founder = models.BooleanField(default=False)
    bio_en = models.TextField(blank=True)
    bio_am = models.TextField(blank=True)
    linkedin_url = models.URLField(blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="team_memberships",
    )
    display_order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "startups_team_member"
        ordering = ["display_order", "full_name"]

    def __str__(self) -> str:
        return f"{self.full_name} — {self.role_title}"


class DocumentType(models.TextChoices):
    BUSINESS_LICENCE = "business_licence", "Business licence"
    TIN_CERTIFICATE = "tin_certificate", "TIN certificate"
    REGISTRATION_CERTIFICATE = "registration_certificate", "Registration certificate"
    FINANCIAL_SUMMARY = "financial_summary", "Financial summary"
    PITCH_DECK = "pitch_deck", "Pitch deck"
    LICENCE_SECTORAL = "sectoral_licence", "Sectoral licence"
    OTHER = "other", "Other"


def document_upload_path(instance: "Document", filename: str) -> str:
    return f"documents/{instance.startup_id}/{uuid.uuid4()}/{filename}"


class Document(models.Model):
    """
    Private by default.

    Investors see *that* a document exists and whether it has been verified —
    not its contents — until the founder grants access to a named investor
    through DocumentGrant. That grant is an explicit consent record under
    Proclamation No. 1321/2024, not a UI toggle.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    startup = models.ForeignKey(Startup, on_delete=models.CASCADE, related_name="documents")
    doc_type = models.CharField(max_length=32, choices=DocumentType.choices)
    title = models.CharField(max_length=180, blank=True)
    file = models.FileField(upload_to=document_upload_path, null=True, blank=True)
    original_filename = models.CharField(max_length=255, blank=True)
    content_type = models.CharField(max_length=100, blank=True)
    size_bytes = models.PositiveIntegerField(default=0)
    #: Metadata visibility only. The file itself is never public.
    is_public = models.BooleanField(default=False)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="documents_uploaded",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "startups_document"
        ordering = ["doc_type", "-created_at"]
        indexes = [models.Index(fields=["startup", "doc_type"])]

    def __str__(self) -> str:
        return f"{self.get_doc_type_display()} for {self.startup_id}"

    @property
    def verification(self):
        return self.verifications.order_by("-created_at").first()

    @property
    def is_verified(self) -> bool:
        verification = self.verification
        return bool(verification and verification.status == "verified")


class DocumentGrant(models.Model):
    """An explicit, revocable, per-investor grant of access to one document."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="grants")
    investor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="document_grants"
    )
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    granted_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "startups_document_grant"
        constraints = [
            models.UniqueConstraint(
                fields=["document", "investor"], name="uniq_document_investor_grant"
            )
        ]

    def __str__(self) -> str:
        return f"grant {self.document_id} -> {self.investor_id}"

    @property
    def is_live(self) -> bool:
        if self.revoked_at is not None:
            return False
        return self.expires_at is None or self.expires_at > timezone.now()
