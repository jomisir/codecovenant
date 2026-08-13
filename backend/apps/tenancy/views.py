"""Organisation, membership, invitation and per-tenant IP endpoints."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.accounts.permissions import HasCapability, IsAuthenticatedAndActive
from apps.accounts.roles import Cap
from apps.security.audit import record
from apps.security.models import AuditAction, TenantIPRule
from apps.security.serializers import TenantIPRuleSerializer

from .models import Tenant, TenantMembership, TenantRole
from .serializers import (
    InvitationAcceptSerializer,
    TenantInvitationSerializer,
    TenantMembershipSerializer,
    TenantSerializer,
)


class TenantViewSet(viewsets.ModelViewSet):
    """
    Organisations the caller belongs to.

    Console roles do not get a widened queryset here — administering all tenants
    happens through the console endpoints, so this viewset stays honestly
    membership-scoped.
    """

    serializer_class = TenantSerializer
    permission_classes = [IsAuthenticatedAndActive]
    lookup_field = "slug"

    def get_queryset(self):
        user = self.request.user
        return (
            Tenant.objects.filter(
                memberships__user=user, memberships__is_active=True, deleted_at__isnull=True
            )
            .prefetch_related("memberships", "ip_rules")
            .distinct()
        )

    def _require_manager(self, tenant: Tenant) -> TenantMembership:
        membership = TenantMembership.objects.filter(
            tenant=tenant, user=self.request.user, is_active=True
        ).first()
        if membership is None or not membership.can_manage_members:
            raise PermissionDenied(
                "Only an owner or organisation admin can change this organisation."
            )
        return membership

    def perform_create(self, serializer):
        if not self.request.user.has_cap(Cap.STARTUP_CREATE):
            raise PermissionDenied("Only a startup account can create an organisation.")
        tenant = serializer.save(created_by=self.request.user)
        TenantMembership.objects.create(
            tenant=tenant, user=self.request.user, tenant_role=TenantRole.OWNER
        )

    def perform_update(self, serializer):
        self._require_manager(serializer.instance)
        serializer.save()

    def perform_destroy(self, instance):
        membership = self._require_manager(instance)
        if membership.tenant_role != TenantRole.OWNER:
            raise PermissionDenied("Only an owner can close an organisation.")
        instance.deleted_at = timezone.now()
        instance.status = "closed"
        instance.save(update_fields=["deleted_at", "status", "updated_at"])

    # -- members ------------------------------------------------------------
    @action(detail=True, methods=["get"], url_path="members")
    def members(self, request, slug=None):
        tenant = self.get_object()
        memberships = tenant.memberships.filter(is_active=True).select_related("user")
        return Response(TenantMembershipSerializer(memberships, many=True).data)

    @action(detail=True, methods=["post"], url_path="members/(?P<membership_id>[^/.]+)/revoke")
    def revoke_member(self, request, slug=None, membership_id=None):
        tenant = self.get_object()
        self._require_manager(tenant)
        membership = tenant.memberships.filter(pk=membership_id).first()
        if membership is None:
            return Response(
                {"error": {"code": "not_found", "detail": "That member is not in this organisation."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        if membership.tenant_role == TenantRole.OWNER:
            owners = tenant.memberships.filter(tenant_role=TenantRole.OWNER, is_active=True).count()
            if owners <= 1:
                return Response(
                    {"error": {"code": "last_owner", "detail": "Promote another owner before removing this one."}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        membership.is_active = False
        membership.revoked_at = timezone.now()
        membership.save(update_fields=["is_active", "revoked_at"])
        return Response(TenantMembershipSerializer(membership).data)

    # -- invitations --------------------------------------------------------
    @action(detail=True, methods=["get", "post"], url_path="invitations")
    def invitations(self, request, slug=None):
        tenant = self.get_object()
        if request.method == "GET":
            return Response(
                TenantInvitationSerializer(
                    tenant.invitations.all(), many=True, context={"request": request}
                ).data
            )
        self._require_manager(tenant)
        serializer = TenantInvitationSerializer(
            data=request.data, context={"request": request, "tenant": tenant}
        )
        serializer.is_valid(raise_exception=True)
        invitation = serializer.save()
        return Response(
            TenantInvitationSerializer(invitation, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    # -- per-tenant IP allowlist -------------------------------------------
    @action(detail=True, methods=["get", "post"], url_path="ip-rules")
    def ip_rules(self, request, slug=None):
        tenant = self.get_object()
        if request.method == "GET":
            return Response(
                TenantIPRuleSerializer(tenant.ip_rules.all(), many=True).data
            )
        if not request.user.has_cap(Cap.TENANT_IP_MANAGE_OWN):
            raise PermissionDenied("Your role cannot manage network restrictions.")
        self._require_manager(tenant)
        serializer = TenantIPRuleSerializer(
            data=request.data, context={"request": request, "tenant": tenant}
        )
        serializer.is_valid(raise_exception=True)
        rule = serializer.save(tenant=tenant, created_by=request.user)
        record(
            AuditAction.IP_RULE_CHANGED,
            request=request,
            subject=rule,
            tenant=tenant,
            metadata={"scope": "tenant", "operation": "create", "cidr": rule.cidr,
                      "enforce": rule.enforce},
        )
        return Response(TenantIPRuleSerializer(rule).data, status=status.HTTP_201_CREATED)

    @action(
        detail=True,
        methods=["patch", "delete"],
        url_path="ip-rules/(?P<rule_id>[^/.]+)",
    )
    def ip_rule_detail(self, request, slug=None, rule_id=None):
        tenant = self.get_object()
        self._require_manager(tenant)
        rule = TenantIPRule.objects.filter(pk=rule_id, tenant=tenant).first()
        if rule is None:
            return Response(
                {"error": {"code": "not_found", "detail": "That network rule does not exist."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        if request.method == "DELETE":
            cidr = rule.cidr
            rule.delete()
            record(
                AuditAction.IP_RULE_CHANGED,
                request=request,
                subject_type="TenantIPRule",
                subject_id=str(rule_id),
                tenant=tenant,
                metadata={"scope": "tenant", "operation": "delete", "cidr": cidr},
            )
            return Response(status=status.HTTP_204_NO_CONTENT)

        serializer = TenantIPRuleSerializer(
            rule, data=request.data, partial=True,
            context={"request": request, "tenant": tenant},
        )
        serializer.is_valid(raise_exception=True)
        rule = serializer.save()
        record(
            AuditAction.IP_RULE_CHANGED,
            request=request,
            subject=rule,
            tenant=tenant,
            metadata={"scope": "tenant", "operation": "update", "cidr": rule.cidr,
                      "enforce": rule.enforce},
        )
        return Response(TenantIPRuleSerializer(rule).data)


class InvitationAcceptView(viewsets.ViewSet):
    permission_classes = [IsAuthenticatedAndActive]

    def create(self, request):
        serializer = InvitationAcceptSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        membership = serializer.save()
        return Response(
            TenantMembershipSerializer(membership).data, status=status.HTTP_201_CREATED
        )


class ConsoleTenantViewSet(viewsets.ReadOnlyModelViewSet):
    """Every organisation, for the operator console."""

    queryset = Tenant.objects.all().prefetch_related("memberships", "ip_rules")
    serializer_class = TenantSerializer
    permission_classes = [HasCapability]
    required_capabilities = [Cap.STARTUP_VIEW_ANY]
    filterset_fields = ["tenant_type", "status"]
    search_fields = ["name", "slug", "contact_email"]
