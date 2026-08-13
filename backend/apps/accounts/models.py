"""Identity, consent and account-security models."""

from __future__ import annotations

import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone

from .roles import CONSOLE_ROLES, Role, capabilities_for


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra):
        if not email:
            raise ValueError("An email address is required.")
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra):
        extra.setdefault("role", Role.INVESTOR)
        extra.setdefault("is_staff", False)
        extra.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra)

    def create_superuser(self, email: str, password: str | None = None, **extra):
        extra.setdefault("role", Role.SUPERADMIN)
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        extra.setdefault("email_verified_at", timezone.now())
        if extra["role"] != Role.SUPERADMIN:
            raise ValueError("A Django superuser must hold the superadmin role.")
        return self._create_user(email, password, **extra)


class Language(models.TextChoices):
    EN = "en", "English"
    AM = "am", "አማርኛ"


class User(AbstractBaseUser, PermissionsMixin):
    """
    A Jebena Link account.

    `role` is the authorisation primitive; Django's is_staff/is_superuser exist
    only so the built-in admin keeps working and are kept in sync with the role.
    Never branch on is_staff in application code — branch on capabilities.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=180)
    phone = models.CharField(max_length=32, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.INVESTOR)
    preferred_language = models.CharField(
        max_length=2, choices=Language.choices, default=Language.EN
    )

    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.CharField(max_length=255, blank=True)

    email_verified_at = models.DateTimeField(null=True, blank=True)
    onboarded_at = models.DateTimeField(null=True, blank=True)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)
    last_login_country = models.CharField(max_length=2, blank=True)

    # Two-person rule support: a console account created by a superadmin records
    # who created it, so the audit trail survives the creator leaving.
    created_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="created_users"
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        db_table = "accounts_user"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["role"]),
            models.Index(fields=["is_active", "role"]),
        ]

    def __str__(self) -> str:
        return f"{self.full_name} <{self.email}> [{self.role}]"

    def save(self, *args, **kwargs):
        # Keep Django's staff flag aligned with the role so the built-in admin
        # cannot be reached by a non-console role.
        self.is_staff = self.role in CONSOLE_ROLES
        if self.role != Role.SUPERADMIN:
            self.is_superuser = False
        self.email = self.email.lower().strip()
        super().save(*args, **kwargs)

    # -- capability helpers -------------------------------------------------
    @property
    def capabilities(self) -> frozenset[str]:
        if not self.is_active or self.suspended_at is not None:
            return frozenset()
        return capabilities_for(self.role)

    def has_cap(self, capability: str) -> bool:
        return capability in self.capabilities

    @property
    def is_console(self) -> bool:
        return self.role in CONSOLE_ROLES

    @property
    def is_suspended(self) -> bool:
        return self.suspended_at is not None

    @property
    def display_role(self) -> str:
        return Role(self.role).label


class ConsentPurpose(models.TextChoices):
    """
    Consent is per purpose and withdrawable (Proclamation No. 1321/2024 art. 5).
    Publishing a profile and sharing contact details are separate purposes on
    purpose: agreeing to be listed is not agreeing to be phoned.
    """

    ACCOUNT = "account", "Account and terms"
    PROFILE_PUBLICATION = "profile_publication", "Publication of company profile"
    CONTACT_SHARING = "contact_sharing", "Sharing of contact details"
    DOCUMENT_SHARING = "document_sharing", "Sharing of a document with a named party"
    COMMUNICATIONS = "communications", "Product and campaign communications"
    CROWDFUNDING = "crowdfunding", "Participation in community crowdfunding"


class ConsentRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="consents")
    purpose = models.CharField(max_length=32, choices=ConsentPurpose.choices)
    granted = models.BooleanField(default=False)
    granted_at = models.DateTimeField(null=True, blank=True)
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    policy_version = models.CharField(max_length=32)
    source_ip = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_consent_record"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "purpose"])]

    def __str__(self) -> str:
        state = "granted" if self.is_current else "not granted"
        return f"{self.user_id} {self.purpose} {state}"

    @property
    def is_current(self) -> bool:
        return bool(self.granted) and self.withdrawn_at is None

    def withdraw(self) -> None:
        self.withdrawn_at = timezone.now()
        self.save(update_fields=["withdrawn_at"])


class LoginAttempt(models.Model):
    """Every authentication attempt, successful or not, with its source IP."""

    id = models.BigAutoField(primary_key=True)
    email = models.EmailField()
    user = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="login_attempts"
    )
    succeeded = models.BooleanField(default=False)
    failure_reason = models.CharField(max_length=80, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    ip_country = models.CharField(max_length=2, blank=True)
    user_agent = models.CharField(max_length=400, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "accounts_login_attempt"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["ip_address", "created_at"]),
            models.Index(fields=["email", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"{self.email} from {self.ip_address} {'ok' if self.succeeded else 'failed'}"
