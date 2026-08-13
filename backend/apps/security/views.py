"""Console endpoints for IP policy, blocks and the audit trail."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasCapability
from apps.accounts.roles import Cap

from .audit import record
from .middleware import console_ip_allowed, invalidate_security_caches
from .models import AuditAction, AuditLog, ConsoleIPRule, IPBlock
from .serializers import AuditLogSerializer, ConsoleIPRuleSerializer, IPBlockSerializer


class ConsoleIPRuleViewSet(viewsets.ModelViewSet):
    """
    The console allowlist. Read needs SECURITY_IP_ALLOWLIST_VIEW (admins);
    every write needs SECURITY_IP_ALLOWLIST_MANAGE (superadmins only).
    """

    queryset = ConsoleIPRule.objects.all().select_related("created_by")
    serializer_class = ConsoleIPRuleSerializer
    permission_classes = [HasCapability]
    capability_map = {
        "GET": [Cap.SECURITY_IP_ALLOWLIST_VIEW],
        "HEAD": [Cap.SECURITY_IP_ALLOWLIST_VIEW],
        "OPTIONS": [Cap.SECURITY_IP_ALLOWLIST_VIEW],
        "POST": [Cap.SECURITY_IP_ALLOWLIST_MANAGE],
        "PUT": [Cap.SECURITY_IP_ALLOWLIST_MANAGE],
        "PATCH": [Cap.SECURITY_IP_ALLOWLIST_MANAGE],
        "DELETE": [Cap.SECURITY_IP_ALLOWLIST_MANAGE],
    }

    def perform_create(self, serializer):
        instance = serializer.save()
        record(
            AuditAction.IP_RULE_CHANGED,
            request=self.request,
            subject=instance,
            metadata={"scope": "console", "operation": "create", "cidr": instance.cidr},
        )

    def perform_update(self, serializer):
        instance = serializer.save()
        record(
            AuditAction.IP_RULE_CHANGED,
            request=self.request,
            subject=instance,
            metadata={"scope": "console", "operation": "update", "cidr": instance.cidr},
        )

    def perform_destroy(self, instance):
        """
        Deleting the last rule that covers your own address would lock you out
        on the next request, so it is refused. Deactivating is still possible
        via PATCH — that path is deliberate rather than accidental.
        """
        remaining = [
            rule
            for rule in ConsoleIPRule.objects.active().exclude(pk=instance.pk)
            if rule.covers_role(self.request.user.role)
        ]
        ip = getattr(self.request, "client_ip", None)
        if remaining and not any(rule.contains(ip) for rule in remaining):
            from rest_framework.exceptions import ValidationError

            raise ValidationError(
                {
                    "cidr": (
                        f"Removing this range would lock your current address "
                        f"({ip or 'unknown'}) out of the console. Add a covering "
                        "range first."
                    )
                }
            )
        cidr = instance.cidr
        instance.delete()
        invalidate_security_caches()
        record(
            AuditAction.IP_RULE_CHANGED,
            request=self.request,
            subject_type="ConsoleIPRule",
            subject_id=str(instance.pk),
            metadata={"scope": "console", "operation": "delete", "cidr": cidr},
        )

    @action(detail=False, methods=["get"], url_path="check")
    def check(self, request):
        """Would this address reach the console, and as which role?"""
        ip = request.query_params.get("ip") or getattr(request, "client_ip", None)
        return Response(
            {
                "ip": ip,
                "results": {
                    role: console_ip_allowed(ip, role)
                    for role in ("superadmin", "admin", "moderator")
                },
                "rule_count": ConsoleIPRule.objects.active().count(),
            }
        )


class IPBlockViewSet(viewsets.ModelViewSet):
    queryset = IPBlock.objects.all()
    serializer_class = IPBlockSerializer
    permission_classes = [HasCapability]
    required_capabilities = [Cap.SECURITY_IP_BLOCK_MANAGE]
    filterset_fields = ["reason", "is_automatic"]

    def perform_create(self, serializer):
        instance = serializer.save()
        record(
            AuditAction.IP_BLOCKED,
            request=self.request,
            subject=instance,
            metadata={"cidr": instance.cidr, "reason": instance.reason, "automatic": False},
        )

    @action(detail=True, methods=["post"], url_path="lift")
    def lift(self, request, pk=None):
        block = self.get_object()
        block.lifted_at = timezone.now()
        block.save(update_fields=["lifted_at"])
        invalidate_security_caches()
        record(
            AuditAction.IP_BLOCKED,
            request=request,
            subject=block,
            metadata={"cidr": block.cidr, "operation": "lifted"},
        )
        return Response(self.get_serializer(block).data)


class AuditLogViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Read-only by construction — the model itself refuses writes."""

    queryset = AuditLog.objects.all().select_related("actor")
    serializer_class = AuditLogSerializer
    permission_classes = [HasCapability]
    required_capabilities = [Cap.SECURITY_AUDIT_READ]
    filterset_fields = ["action", "actor", "actor_role", "subject_type", "tenant", "ip_country"]
    search_fields = ["subject_id", "request_path", "ip_address"]
    ordering_fields = ["created_at"]


class SecurityOverviewView(APIView):
    permission_classes = [HasCapability]
    required_capabilities = [Cap.SECURITY_AUDIT_READ]

    def get(self, request):
        from datetime import timedelta

        since = timezone.now() - timedelta(days=7)
        recent = AuditLog.objects.filter(created_at__gte=since)
        return Response(
            {
                "window_days": 7,
                "console_rules_active": ConsoleIPRule.objects.active().count(),
                "ip_blocks_live": sum(1 for block in IPBlock.objects.all() if block.is_live),
                "denied_by_ip": recent.filter(action=AuditAction.ACCESS_DENIED_IP).count(),
                "rate_limited": recent.filter(action=AuditAction.RATE_LIMITED).count(),
                "failed_logins": recent.filter(action=AuditAction.LOGIN_FAILED).count(),
                "contact_unlocks": recent.filter(action=AuditAction.CONTACT_UNLOCKED).count(),
                "document_access": recent.filter(action=AuditAction.DOCUMENT_ACCESSED).count(),
                "money_events": recent.filter(
                    action__in=[
                        AuditAction.CONTRIBUTION_SETTLED,
                        AuditAction.DISBURSEMENT_APPROVED,
                        AuditAction.DISBURSEMENT_EXECUTED,
                        AuditAction.CONTRIBUTION_REFUNDED,
                    ]
                ).count(),
                "status": status.HTTP_200_OK,
            }
        )
