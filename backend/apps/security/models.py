"""
Security models: IP access control, durable blocks, and the append-only audit log.

Three distinct IP mechanisms, deliberately not merged into one table:

  ConsoleIPRule  an allowlist. Console roles (superadmin/admin/moderator) can
                 only reach the operator console from these ranges. This is the
                 lock on the front door — only a superadmin may change it.
  TenantIPRule   an allowlist a startup tenant sets for its OWN team. Scoped to
                 that tenant, managed by that tenant, and it cannot affect
                 anybody else's access.
  IPBlock        a denylist, mostly written automatically by the abuse guard
                 after repeated failed logins. Applies to everyone.
"""

from __future__ import annotations

import ipaddress
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


def validate_cidr(value: str) -> None:
    try:
        ipaddress.ip_network(value, strict=False)
    except ValueError as exc:
        raise ValidationError(
            f"{value!r} is not a valid IP address or CIDR range. "
            "Use a form like 196.188.10.4/32 or 196.188.0.0/16."
        ) from exc


class CIDRRuleQuerySet(models.QuerySet):
    def active(self):
        now = timezone.now()
        return self.filter(is_active=True).filter(
            models.Q(expires_at__isnull=True) | models.Q(expires_at__gt=now)
        )

    def matching(self, ip: str | None):
        """Python-side match — these tables are small and heavily cached."""
        if not ip:
            return []
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return []
        return [rule for rule in self.active() if rule.contains(addr)]


class BaseCIDRRule(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    label = models.CharField(max_length=120, help_text="Where is this range? e.g. 'Addis office'")
    cidr = models.CharField(max_length=64, validators=[validate_cidr])
    is_active = models.BooleanField(default=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CIDRRuleQuerySet.as_manager()

    class Meta:
        abstract = True

    def __str__(self) -> str:
        return f"{self.label} ({self.cidr})"

    def clean(self):
        super().clean()
        validate_cidr(self.cidr)

    @property
    def network(self) -> ipaddress.IPv4Network | ipaddress.IPv6Network:
        return ipaddress.ip_network(self.cidr, strict=False)

    def contains(self, addr) -> bool:
        if isinstance(addr, str):
            try:
                addr = ipaddress.ip_address(addr)
            except ValueError:
                return False
        try:
            return addr in self.network
        except (TypeError, ValueError):
            return False

    @property
    def is_live(self) -> bool:
        return self.is_active and (self.expires_at is None or self.expires_at > timezone.now())


class ConsoleIPRule(BaseCIDRRule):
    """
    Allowlist for the operator console. Managed by superadmins only.

    `roles` narrows the rule to specific console roles; an empty list means the
    rule applies to every console role.
    """

    roles = models.JSONField(
        default=list,
        blank=True,
        help_text="Console roles this range covers. Empty means all console roles.",
    )

    class Meta:
        db_table = "security_console_ip_rule"
        ordering = ["label"]
        verbose_name = "console IP allowlist entry"
        verbose_name_plural = "console IP allowlist"

    def covers_role(self, role: str) -> bool:
        return not self.roles or role in self.roles


class TenantIPRule(BaseCIDRRule):
    """Per-tenant allowlist. A startup restricting where its own team may log in."""

    tenant = models.ForeignKey(
        "tenancy.Tenant", on_delete=models.CASCADE, related_name="ip_rules"
    )
    #: Off by default so a tenant can add and confirm a range from its own
    #: address before switching enforcement on and risking locking itself out.
    enforce = models.BooleanField(
        default=False,
        help_text="When on, members of this organisation may only sign in from "
        "the ranges listed here.",
    )

    class Meta:
        db_table = "security_tenant_ip_rule"
        ordering = ["tenant", "label"]
        verbose_name = "tenant IP allowlist entry"
        verbose_name_plural = "tenant IP allowlist"


class BlockReason(models.TextChoices):
    FAILED_LOGINS = "failed_logins", "Repeated failed logins"
    RATE_LIMIT = "rate_limit", "Sustained rate-limit breaches"
    ABUSE = "abuse", "Reported abuse"
    MANUAL = "manual", "Blocked by an administrator"


class IPBlock(models.Model):
    """A denylist entry. Auto-written by the abuse guard or added by an admin."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cidr = models.CharField(max_length=64, validators=[validate_cidr])
    reason = models.CharField(max_length=24, choices=BlockReason.choices)
    detail = models.CharField(max_length=255, blank=True)
    is_automatic = models.BooleanField(default=False)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    lifted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "security_ip_block"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["cidr", "lifted_at"])]

    def __str__(self) -> str:
        return f"{self.cidr} blocked ({self.reason})"

    @property
    def is_live(self) -> bool:
        if self.lifted_at is not None:
            return False
        return self.expires_at is None or self.expires_at > timezone.now()

    def contains(self, ip: str | None) -> bool:
        if not ip:
            return False
        try:
            return ipaddress.ip_address(ip) in ipaddress.ip_network(self.cidr, strict=False)
        except ValueError:
            return False


class AuditAction(models.TextChoices):
    LOGIN_SUCCEEDED = "login.succeeded", "Login succeeded"
    LOGIN_FAILED = "login.failed", "Login failed"
    ACCOUNT_CREATED = "account.created", "Account created"
    ROLE_CHANGED = "account.role_changed", "Role changed"
    ACCOUNT_SUSPENDED = "account.suspended", "Account suspended"
    CONSENT_GRANTED = "consent.granted", "Consent granted"
    CONSENT_WITHDRAWN = "consent.withdrawn", "Consent withdrawn"
    PROFILE_VIEWED = "startup.viewed", "Startup profile viewed"
    DOCUMENT_ACCESSED = "document.accessed", "Document accessed"
    DOCUMENT_UPLOADED = "document.uploaded", "Document uploaded"
    CONTACT_UNLOCKED = "contact.unlocked", "Contact details unlocked"
    VERIFICATION_DECIDED = "verification.decided", "Verification decided"
    PUBLICATION_DECIDED = "publication.decided", "Publication decided"
    INTRO_REQUESTED = "intro.requested", "Introduction requested"
    INTRO_ANSWERED = "intro.answered", "Introduction answered"
    CAMPAIGN_SUBMITTED = "campaign.submitted", "Campaign submitted for review"
    CAMPAIGN_APPROVED = "campaign.approved", "Campaign approved"
    CAMPAIGN_SUSPENDED = "campaign.suspended", "Campaign suspended"
    CONTRIBUTION_INITIATED = "contribution.initiated", "Contribution initiated"
    CONTRIBUTION_SETTLED = "contribution.settled", "Contribution settled"
    CONTRIBUTION_REFUNDED = "contribution.refunded", "Contribution refunded"
    DISBURSEMENT_REQUESTED = "disbursement.requested", "Disbursement requested"
    DISBURSEMENT_APPROVED = "disbursement.approved", "Disbursement approved"
    DISBURSEMENT_EXECUTED = "disbursement.executed", "Disbursement executed"
    IP_RULE_CHANGED = "security.ip_rule_changed", "IP rule changed"
    IP_BLOCKED = "security.ip_blocked", "IP blocked"
    ACCESS_DENIED_IP = "security.access_denied_ip", "Access denied by IP policy"
    RATE_LIMITED = "security.rate_limited", "Request rate limited"


class AuditLog(models.Model):
    """
    Append-only. Update and delete raise at the model layer, so an accidental
    `.save()` on a fetched row cannot rewrite history.

    Logged at minimum: profile views, document access, contact unlocks,
    verification decisions, consent changes, and every money event in Track B.
    """

    id = models.BigAutoField(primary_key=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="audit_entries",
    )
    actor_role = models.CharField(max_length=20, blank=True)
    action = models.CharField(max_length=48, choices=AuditAction.choices)
    subject_type = models.CharField(max_length=48, blank=True)
    subject_id = models.CharField(max_length=64, blank=True)
    tenant = models.ForeignKey(
        "tenancy.Tenant", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="audit_entries",
    )
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    ip_country = models.CharField(max_length=2, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    request_path = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "security_audit_log"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["action", "created_at"]),
            models.Index(fields=["subject_type", "subject_id"]),
            models.Index(fields=["actor", "created_at"]),
            models.Index(fields=["ip_address", "created_at"]),
        ]

    def __str__(self) -> str:
        who = self.actor_id or "anonymous"
        return f"{self.created_at:%Y-%m-%d %H:%M} {who} {self.action} {self.subject_type}"

    def save(self, *args, **kwargs):
        # `_state.adding` rather than a pk check, so this stays correct if the
        # primary key ever changes to a UUID with a default.
        if not self._state.adding:
            raise RuntimeError(
                "AuditLog rows are append-only. Write a new entry instead of editing one."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("AuditLog rows cannot be deleted.")
