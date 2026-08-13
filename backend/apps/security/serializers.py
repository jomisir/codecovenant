from __future__ import annotations

from rest_framework import serializers

from .middleware import invalidate_security_caches
from .models import AuditLog, ConsoleIPRule, IPBlock, TenantIPRule, validate_cidr


class CIDRField(serializers.CharField):
    def to_internal_value(self, data):
        value = super().to_internal_value(data).strip()
        # A bare address is a /32 (or /128) — accepting it saves the operator
        # from a mistake that would silently widen the rule.
        if "/" not in value:
            value = f"{value}/128" if ":" in value else f"{value}/32"
        validate_cidr(value)
        return value


class ConsoleIPRuleSerializer(serializers.ModelSerializer):
    cidr = CIDRField(max_length=64)
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True)
    is_live = serializers.BooleanField(read_only=True)

    class Meta:
        model = ConsoleIPRule
        fields = (
            "id", "label", "cidr", "roles", "is_active", "expires_at", "note",
            "created_by_email", "is_live", "created_at", "updated_at",
        )
        read_only_fields = ("id", "created_by_email", "is_live", "created_at", "updated_at")

    def validate_roles(self, value):
        allowed = {"superadmin", "admin", "moderator"}
        invalid = set(value or []) - allowed
        if invalid:
            raise serializers.ValidationError(
                f"Unknown console roles: {', '.join(sorted(invalid))}. "
                f"Use any of {', '.join(sorted(allowed))}, or leave empty for all."
            )
        return value or []

    def create(self, validated):
        validated["created_by"] = self.context["request"].user
        instance = super().create(validated)
        invalidate_security_caches()
        return instance

    def update(self, instance, validated):
        instance = super().update(instance, validated)
        invalidate_security_caches()
        return instance


class TenantIPRuleSerializer(serializers.ModelSerializer):
    cidr = CIDRField(max_length=64)
    is_live = serializers.BooleanField(read_only=True)

    class Meta:
        model = TenantIPRule
        fields = (
            "id", "tenant", "label", "cidr", "enforce", "is_active", "expires_at",
            "note", "is_live", "created_at", "updated_at",
        )
        read_only_fields = ("id", "tenant", "is_live", "created_at", "updated_at")

    def validate(self, attrs):
        """
        Refuse to switch enforcement on from an address the new rule set would
        lock out. Getting this wrong locks a company out of its own account, and
        the recovery path is a support ticket.
        """
        request = self.context["request"]
        enforce = attrs.get("enforce", getattr(self.instance, "enforce", False))
        if not enforce:
            return attrs

        ip = getattr(request, "client_ip", None)
        cidr = attrs.get("cidr", getattr(self.instance, "cidr", None))
        tenant = self.context.get("tenant") or getattr(self.instance, "tenant", None)

        candidate = TenantIPRule(cidr=cidr, is_active=True)
        if candidate.contains(ip):
            return attrs

        existing = [
            rule
            for rule in (tenant.ip_rules.all() if tenant else [])
            if rule.is_live and rule.enforce and rule.pk != getattr(self.instance, "pk", None)
        ]
        if any(rule.contains(ip) for rule in existing):
            return attrs

        raise serializers.ValidationError(
            {
                "enforce": (
                    f"Your current address ({ip or 'unknown'}) is not inside this range. "
                    "Add a range that covers it first, or you will lock your team out."
                )
            }
        )


class IPBlockSerializer(serializers.ModelSerializer):
    cidr = CIDRField(max_length=64)
    is_live = serializers.BooleanField(read_only=True)

    class Meta:
        model = IPBlock
        fields = (
            "id", "cidr", "reason", "detail", "is_automatic", "expires_at",
            "lifted_at", "is_live", "created_at",
        )
        read_only_fields = ("id", "is_automatic", "is_live", "created_at")

    def create(self, validated):
        validated["created_by"] = self.context["request"].user
        validated["is_automatic"] = False
        instance = super().create(validated)
        invalidate_security_caches()
        return instance

    def update(self, instance, validated):
        instance = super().update(instance, validated)
        invalidate_security_caches()
        return instance


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True, default=None)
    action_label = serializers.CharField(source="get_action_display", read_only=True)

    class Meta:
        model = AuditLog
        fields = (
            "id", "actor", "actor_email", "actor_role", "action", "action_label",
            "subject_type", "subject_id", "tenant", "metadata", "ip_address",
            "ip_country", "user_agent", "request_path", "created_at",
        )
        read_only_fields = fields
