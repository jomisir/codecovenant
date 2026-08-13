from __future__ import annotations

import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from apps.security.serializers import TenantIPRuleSerializer  # noqa: F401 (re-exported)

from .models import Tenant, TenantInvitation, TenantMembership, TenantRole

User = get_user_model()


class TenantSerializer(serializers.ModelSerializer):
    member_count = serializers.SerializerMethodField()
    enforces_ip_rules = serializers.BooleanField(read_only=True)
    my_tenant_role = serializers.SerializerMethodField()

    class Meta:
        model = Tenant
        fields = (
            "id", "name", "slug", "tenant_type", "status", "contact_email",
            "contact_phone", "member_count", "enforces_ip_rules", "my_tenant_role",
            "created_at",
        )
        read_only_fields = ("id", "slug", "status", "created_at")

    def get_member_count(self, obj) -> int:
        return obj.memberships.filter(is_active=True).count()

    def get_my_tenant_role(self, obj) -> str | None:
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        membership = next(
            (m for m in obj.memberships.all() if m.user_id == request.user.pk and m.is_active),
            None,
        )
        return membership.tenant_role if membership else None


class TenantMembershipSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    platform_role = serializers.CharField(source="user.role", read_only=True)

    class Meta:
        model = TenantMembership
        fields = (
            "id", "tenant", "user", "email", "full_name", "platform_role",
            "tenant_role", "title", "is_active", "joined_at",
        )
        read_only_fields = ("id", "tenant", "user", "joined_at")


class TenantInvitationSerializer(serializers.ModelSerializer):
    is_open = serializers.BooleanField(read_only=True)
    accept_url = serializers.SerializerMethodField()

    class Meta:
        model = TenantInvitation
        fields = (
            "id", "tenant", "email", "tenant_role", "expires_at", "accepted_at",
            "revoked_at", "is_open", "accept_url", "created_at",
        )
        read_only_fields = (
            "id", "tenant", "expires_at", "accepted_at", "revoked_at", "is_open",
            "accept_url", "created_at",
        )

    def get_accept_url(self, obj) -> str:
        from django.conf import settings

        return f"{settings.FRONTEND_BASE_URL}/invitations/{obj.token}"

    def create(self, validated):
        request = self.context["request"]
        tenant = self.context["tenant"]
        email = validated["email"].lower().strip()

        if TenantMembership.objects.filter(
            tenant=tenant, user__email=email, is_active=True
        ).exists():
            raise serializers.ValidationError(
                {"email": "That person is already a member of this organisation."}
            )

        open_invite = TenantInvitation.objects.filter(
            tenant=tenant, email=email, accepted_at__isnull=True, revoked_at__isnull=True
        ).first()
        if open_invite and open_invite.is_open:
            raise serializers.ValidationError(
                {"email": "An invitation is already open for that address."}
            )

        return TenantInvitation.objects.create(
            tenant=tenant,
            email=email,
            tenant_role=validated.get("tenant_role", TenantRole.MEMBER),
            token=secrets.token_urlsafe(32),
            invited_by=request.user,
            expires_at=timezone.now() + timedelta(days=14),
        )


class InvitationAcceptSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=64)

    def validate_token(self, value: str) -> str:
        invitation = TenantInvitation.objects.filter(token=value).first()
        if invitation is None or not invitation.is_open:
            raise serializers.ValidationError(
                "This invitation has expired or has already been used. Ask the "
                "organisation to send a new one."
            )
        self.context["invitation"] = invitation
        return value

    def save(self, **kwargs):
        request = self.context["request"]
        invitation: TenantInvitation = self.context["invitation"]
        user = request.user

        if user.email.lower() != invitation.email.lower():
            raise serializers.ValidationError(
                {"token": f"This invitation was sent to {invitation.email}. Sign in as that account."}
            )

        membership, _created = TenantMembership.objects.update_or_create(
            tenant=invitation.tenant,
            user=user,
            defaults={
                "tenant_role": invitation.tenant_role,
                "is_active": True,
                "invited_by": invitation.invited_by,
                "revoked_at": None,
            },
        )
        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=["accepted_at"])
        return membership
