"""Serializers for identity, login, registration and consent."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.security.audit import record
from apps.security.middleware import console_ip_allowed, tenant_ip_allowed
from apps.security.models import AuditAction

from .models import ConsentPurpose, ConsentRecord, Language, LoginAttempt
from .roles import CONSOLE_ROLES, SELF_SIGNUP_ROLES, Role, capabilities_for

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    capabilities = serializers.SerializerMethodField()
    display_role = serializers.CharField(read_only=True)
    tenants = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = (
            "id",
            "email",
            "full_name",
            "phone",
            "role",
            "display_role",
            "preferred_language",
            "is_active",
            "email_verified_at",
            "onboarded_at",
            "capabilities",
            "tenants",
            "created_at",
        )
        read_only_fields = (
            "id", "email", "role", "is_active", "email_verified_at", "created_at",
        )

    def get_capabilities(self, obj) -> list[str]:
        return sorted(obj.capabilities)

    def get_tenants(self, obj) -> list[dict]:
        memberships = obj.tenant_memberships.filter(is_active=True).select_related("tenant")
        return [
            {
                "id": str(m.tenant_id),
                "name": m.tenant.name,
                "slug": m.tenant.slug,
                "tenant_role": m.tenant_role,
                "tenant_type": m.tenant.tenant_type,
                "status": m.tenant.status,
            }
            for m in memberships
        ]


class PublicUserSerializer(serializers.ModelSerializer):
    """
    What one user may see of another.

    Contact details are absent by construction. Phone and email are only ever
    exposed through the accepted-introduction view in apps.intros, never here.
    """

    class Meta:
        model = User
        fields = ("id", "full_name", "role")
        read_only_fields = fields


class RegistrationSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=10, max_length=128)
    full_name = serializers.CharField(max_length=180)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=[(r.value, r.label) for r in Role])
    preferred_language = serializers.ChoiceField(
        choices=Language.choices, default=Language.EN
    )
    # Consent is captured at the moment of collection, per purpose.
    accept_terms = serializers.BooleanField()
    accept_privacy = serializers.BooleanField()
    accept_communications = serializers.BooleanField(default=False)
    # Startup signups create their organisation in the same step.
    organisation_name = serializers.CharField(
        max_length=180, required=False, allow_blank=True
    )

    def validate_email(self, value: str) -> str:
        value = value.lower().strip()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError(
                "An account already exists for this email. Sign in instead, or reset "
                "the password."
            )
        return value

    def validate_role(self, value: str) -> str:
        if value not in {r.value for r in SELF_SIGNUP_ROLES}:
            raise serializers.ValidationError(
                "Choose either an investor or a startup account. Moderator and "
                "administrator accounts are created by a superadmin."
            )
        return value

    def validate_accept_terms(self, value: bool) -> bool:
        if not value:
            raise serializers.ValidationError("Accept the terms to create an account.")
        return value

    def validate_accept_privacy(self, value: bool) -> bool:
        if not value:
            raise serializers.ValidationError(
                "Accept the privacy notice to create an account. It explains what is "
                "collected and how to withdraw consent."
            )
        return value

    def validate(self, attrs: dict) -> dict:
        if attrs["role"] == Role.STARTUP.value and not attrs.get("organisation_name"):
            raise serializers.ValidationError(
                {"organisation_name": "Name the company this account belongs to."}
            )
        return attrs

    @transaction.atomic
    def create(self, validated: dict):
        from apps.investors.models import InvestorProfile
        from apps.tenancy.models import Tenant, TenantMembership, TenantRole, TenantType

        request = self.context.get("request")
        organisation_name = validated.pop("organisation_name", "")
        accept_terms = validated.pop("accept_terms")
        validated.pop("accept_privacy")
        accept_comms = validated.pop("accept_communications", False)
        password = validated.pop("password")

        user = User.objects.create_user(password=password, **validated)

        policy_version = settings.JEBENA["POLICY_VERSION"]
        source_ip = getattr(request, "client_ip", None)
        now = timezone.now()
        consents = [
            ConsentRecord(
                user=user,
                purpose=ConsentPurpose.ACCOUNT,
                granted=accept_terms,
                granted_at=now,
                policy_version=policy_version,
                source_ip=source_ip,
            ),
            ConsentRecord(
                user=user,
                purpose=ConsentPurpose.COMMUNICATIONS,
                granted=accept_comms,
                granted_at=now if accept_comms else None,
                policy_version=policy_version,
                source_ip=source_ip,
            ),
        ]
        ConsentRecord.objects.bulk_create(consents)

        if user.role == Role.STARTUP.value:
            tenant = Tenant.objects.create(
                name=organisation_name,
                tenant_type=TenantType.STARTUP,
                contact_email=user.email,
                created_by=user,
            )
            TenantMembership.objects.create(
                tenant=tenant, user=user, tenant_role=TenantRole.OWNER, title="Founder"
            )
        elif user.role == Role.INVESTOR.value:
            InvestorProfile.objects.create(user=user, display_name=user.full_name)

        record(
            AuditAction.ACCOUNT_CREATED,
            request=request,
            actor=user,
            subject=user,
            metadata={"role": user.role, "organisation": organisation_name or None},
        )
        return user


class JebenaTokenObtainPairSerializer(TokenObtainPairSerializer):
    """
    Login.

    Beyond checking the password this does three things the default does not:

      1. Puts `role` in the access token, so the IP middleware can identify a
         console session before DRF authentication runs.
      2. Refuses a console login from outside the console allowlist, and a
         tenant-member login from outside that tenant's allowlist. Blocking the
         console at the door is not enough — an attacker with valid credentials
         should not be able to mint a token at all.
      3. Records every attempt, and auto-blocks an address after repeated
         failures.
    """

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["role"] = user.role
        token["full_name"] = user.full_name
        token["lang"] = user.preferred_language
        return token

    def validate(self, attrs: dict) -> dict:
        request = self.context.get("request")
        email = (attrs.get("email") or "").lower().strip()
        ip = getattr(request, "client_ip", None)

        try:
            data = super().validate(attrs)
        except Exception:
            self._record_failure(request, email, "invalid_credentials")
            raise

        user = self.user

        if user.is_suspended:
            self._record_failure(request, email, "suspended", user=user)
            raise serializers.ValidationError(
                "This account is suspended. Contact support@jebena.link to restore it."
            )

        if user.role in {r.value for r in CONSOLE_ROLES} and not console_ip_allowed(
            ip, user.role
        ):
            self._record_failure(request, email, "console_ip_not_allowed", user=user)
            record(
                AuditAction.ACCESS_DENIED_IP,
                request=request,
                actor=user,
                subject=user,
                metadata={"scope": "console_login", "attempted_ip": ip},
            )
            raise serializers.ValidationError(
                "Administrator accounts can only sign in from approved networks. "
                "Connect from an allowlisted network and try again."
            )

        blocked_tenant = self._blocked_tenant(user, ip)
        if blocked_tenant is not None:
            self._record_failure(request, email, "tenant_ip_not_allowed", user=user)
            record(
                AuditAction.ACCESS_DENIED_IP,
                request=request,
                actor=user,
                subject=user,
                tenant=blocked_tenant,
                metadata={"scope": "tenant_login", "attempted_ip": ip},
            )
            raise serializers.ValidationError(
                f"{blocked_tenant.name} only allows sign-in from approved networks. "
                "Ask an owner of the organisation to add this address."
            )

        user.last_login_ip = ip
        user.last_login_country = getattr(request, "ip_country", "") or ""
        user.save(update_fields=["last_login_ip", "last_login_country"])

        LoginAttempt.objects.create(
            email=email,
            user=user,
            succeeded=True,
            ip_address=ip,
            ip_country=getattr(request, "ip_country", "") or "",
            user_agent=(request.META.get("HTTP_USER_AGENT", "") if request else "")[:400],
        )
        record(
            AuditAction.LOGIN_SUCCEEDED,
            request=request,
            actor=user,
            subject=user,
            metadata={"role": user.role},
        )

        data["user"] = UserSerializer(user).data
        return data

    @staticmethod
    def _blocked_tenant(user, ip):
        memberships = user.tenant_memberships.filter(is_active=True).select_related("tenant")
        for membership in memberships:
            tenant = membership.tenant
            if tenant.is_active and tenant.enforces_ip_rules and not tenant_ip_allowed(tenant, ip):
                return tenant
        return None

    @staticmethod
    def _record_failure(request, email: str, reason: str, user=None) -> None:
        from .security import register_login_failure

        register_login_failure(request, email, reason, user=user)


class ConsentRecordSerializer(serializers.ModelSerializer):
    is_current = serializers.BooleanField(read_only=True)

    class Meta:
        model = ConsentRecord
        fields = (
            "id", "purpose", "granted", "granted_at", "withdrawn_at",
            "policy_version", "is_current", "created_at",
        )
        read_only_fields = fields


class ConsentUpdateSerializer(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=ConsentPurpose.choices)
    granted = serializers.BooleanField()

    def save(self, **kwargs):
        request = self.context["request"]
        user = request.user
        purpose = self.validated_data["purpose"]
        granted = self.validated_data["granted"]
        now = timezone.now()

        # Superseding rather than mutating: the previous record stays, so the
        # consent history is reconstructable, which is the point of keeping it.
        ConsentRecord.objects.filter(
            user=user, purpose=purpose, withdrawn_at__isnull=True
        ).update(withdrawn_at=now)

        entry = ConsentRecord.objects.create(
            user=user,
            purpose=purpose,
            granted=granted,
            granted_at=now if granted else None,
            policy_version=settings.JEBENA["POLICY_VERSION"],
            source_ip=getattr(request, "client_ip", None),
        )
        record(
            AuditAction.CONSENT_GRANTED if granted else AuditAction.CONSENT_WITHDRAWN,
            request=request,
            actor=user,
            subject=entry,
            metadata={"purpose": purpose},
        )
        return entry


class ConsoleUserCreateSerializer(serializers.Serializer):
    """Superadmin-only provisioning of console accounts."""

    email = serializers.EmailField()
    full_name = serializers.CharField(max_length=180)
    password = serializers.CharField(write_only=True, min_length=12, max_length=128)
    role = serializers.ChoiceField(
        choices=[(r.value, r.label) for r in CONSOLE_ROLES]
    )

    def validate_email(self, value: str) -> str:
        value = value.lower().strip()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("An account already exists for this email.")
        return value

    def create(self, validated: dict):
        request = self.context["request"]
        password = validated.pop("password")
        user = User.objects.create_user(
            password=password, created_by=request.user, **validated
        )
        record(
            AuditAction.ACCOUNT_CREATED,
            request=request,
            subject=user,
            metadata={"role": user.role, "provisioned_by_console": True},
        )
        return user


class RoleAssignSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=[(r.value, r.label) for r in Role])
    reason = serializers.CharField(max_length=255)

    def update(self, instance, validated):
        request = self.context["request"]
        previous = instance.role
        instance.role = validated["role"]
        instance.save(update_fields=["role", "is_staff", "is_superuser", "updated_at"])
        record(
            AuditAction.ROLE_CHANGED,
            request=request,
            subject=instance,
            metadata={
                "from": previous,
                "to": instance.role,
                "reason": validated["reason"],
                "gained": sorted(
                    capabilities_for(instance.role) - capabilities_for(previous)
                ),
            },
        )
        return instance


class SuspendSerializer(serializers.Serializer):
    suspended = serializers.BooleanField()
    reason = serializers.CharField(max_length=255, allow_blank=True, required=False)

    def update(self, instance, validated):
        request = self.context["request"]
        if validated["suspended"]:
            instance.suspended_at = timezone.now()
            instance.suspension_reason = validated.get("reason", "")
        else:
            instance.suspended_at = None
            instance.suspension_reason = ""
        instance.save(update_fields=["suspended_at", "suspension_reason", "updated_at"])
        record(
            AuditAction.ACCOUNT_SUSPENDED,
            request=request,
            subject=instance,
            metadata={"suspended": validated["suspended"], "reason": validated.get("reason", "")},
        )
        return instance
