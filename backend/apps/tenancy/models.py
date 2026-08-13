"""
Multitenancy.

A Tenant is an organisation with its own members, its own data, and optionally
its own IP restrictions. In practice almost every tenant is a startup — a
company account whose founders and staff share one workspace — which is why
tenant scoping is applied to startup-owned records (profile, disclosure,
documents, campaigns) and not to investor records, which are personal.

Isolation model: shared database, shared schema, mandatory `tenant` foreign key
on every tenant-owned table, and querysets that refuse to run unscoped. Row
filtering happens in TenantScopedQuerySet.for_user(), which every tenant-owned
viewset calls. Nothing reaches for `.objects.all()` on a tenant-owned model
outside the console.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class TenantType(models.TextChoices):
    STARTUP = "startup", "Startup"
    INVESTOR_FIRM = "investor_firm", "Investor firm"
    PLATFORM = "platform", "Platform"


class TenantStatus(models.TextChoices):
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    CLOSED = "closed", "Closed"


class Tenant(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=180)
    slug = models.SlugField(max_length=200, unique=True)
    tenant_type = models.CharField(
        max_length=20, choices=TenantType.choices, default=TenantType.STARTUP
    )
    status = models.CharField(
        max_length=12, choices=TenantStatus.choices, default=TenantStatus.ACTIVE
    )
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="tenants_created",
    )
    suspended_reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tenancy_tenant"
        ordering = ["name"]
        indexes = [models.Index(fields=["status", "tenant_type"])]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or "tenant"
            slug, suffix = base, 2
            while Tenant.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{suffix}"
                suffix += 1
            self.slug = slug
        super().save(*args, **kwargs)

    @property
    def is_active(self) -> bool:
        return self.status == TenantStatus.ACTIVE and self.deleted_at is None

    @property
    def enforces_ip_rules(self) -> bool:
        return any(rule.is_live and rule.enforce for rule in self.ip_rules.all())


class TenantRole(models.TextChoices):
    """A member's standing inside one tenant. Orthogonal to the platform role."""

    OWNER = "owner", "Owner"
    ADMIN = "admin", "Organisation admin"
    MEMBER = "member", "Member"
    VIEWER = "viewer", "Viewer"


class TenantMembership(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="tenant_memberships"
    )
    tenant_role = models.CharField(
        max_length=12, choices=TenantRole.choices, default=TenantRole.MEMBER
    )
    title = models.CharField(max_length=120, blank=True)
    is_active = models.BooleanField(default=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    joined_at = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "tenancy_membership"
        constraints = [
            models.UniqueConstraint(fields=["tenant", "user"], name="uniq_tenant_user"),
        ]
        indexes = [models.Index(fields=["user", "is_active"])]

    def __str__(self) -> str:
        return f"{self.user_id} in {self.tenant_id} as {self.tenant_role}"

    @property
    def can_manage_members(self) -> bool:
        return self.is_active and self.tenant_role in (TenantRole.OWNER, TenantRole.ADMIN)


class TenantInvitation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="invitations")
    email = models.EmailField()
    tenant_role = models.CharField(
        max_length=12, choices=TenantRole.choices, default=TenantRole.MEMBER
    )
    token = models.CharField(max_length=64, unique=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "tenancy_invitation"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"invite {self.email} -> {self.tenant_id}"

    @property
    def is_open(self) -> bool:
        return (
            self.accepted_at is None
            and self.revoked_at is None
            and self.expires_at > timezone.now()
        )


class TenantScopedQuerySet(models.QuerySet):
    """Queryset for models that carry a `tenant` FK."""

    def for_tenant(self, tenant):
        tenant_id = getattr(tenant, "pk", tenant)
        return self.filter(tenant_id=tenant_id)

    def for_user(self, user):
        """
        Rows this user may see through membership.

        Returns nothing for anonymous or inactive users. Console roles are NOT
        given a free pass here — a console view that legitimately needs every
        row calls `.all()` explicitly, so the widening is visible at the call
        site instead of hidden in a shared helper.
        """
        if not user or not getattr(user, "is_authenticated", False):
            return self.none()
        if not user.is_active or getattr(user, "is_suspended", False):
            return self.none()
        return self.filter(
            tenant_id__in=TenantMembership.objects.filter(
                user=user, is_active=True
            ).values("tenant_id")
        )


class TenantScopedModel(models.Model):
    """Abstract base for anything owned by exactly one tenant."""

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="%(class)ss")

    objects = TenantScopedQuerySet.as_manager()

    class Meta:
        abstract = True
