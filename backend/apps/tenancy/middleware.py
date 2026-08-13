"""
Tenant resolution and per-tenant IP enforcement.

Sets on every request:
    request.member_tenant_ids  set[UUID] of tenants the caller belongs to
    request.tenant             the active tenant, or None

The active tenant comes from the `X-Tenant` header when the caller belongs to
more than one organisation, and otherwise from their single membership. A header
naming a tenant the caller does not belong to is refused rather than ignored —
silently falling back would make a typo look like an empty workspace.
"""

from __future__ import annotations

import logging

from django.utils.deprecation import MiddlewareMixin

from apps.security.middleware import json_denial, tenant_ip_allowed

logger = logging.getLogger("jebena.security")

EXEMPT_PREFIXES = (
    "/api/v1/health/",
    "/api/v1/meta/",
    "/api/v1/auth/token",
    "/api/v1/auth/register",
    "/api/v1/payments/chapa/webhook/",
    "/django-admin/",
    "/static/",
    "/media/",
)


class TenantMiddleware(MiddlewareMixin):
    def process_request(self, request):
        request.member_tenant_ids = set()
        request.tenant = None

        if request.path.startswith(EXEMPT_PREFIXES):
            return None

        from apps.security.middleware import auth_context

        user_id, _role = auth_context(request)
        if not user_id:
            return None

        from .models import Tenant, TenantMembership

        memberships = list(
            TenantMembership.objects.filter(user_id=user_id, is_active=True)
            .select_related("tenant")
            .prefetch_related("tenant__ip_rules")
        )
        active = [m for m in memberships if m.tenant.is_active]
        request.member_tenant_ids = {m.tenant_id for m in active}

        requested = request.headers.get("X-Tenant") or request.GET.get("tenant")
        membership = None
        if requested:
            membership = next(
                (
                    m
                    for m in active
                    if str(m.tenant_id) == requested or m.tenant.slug == requested
                ),
                None,
            )
            if membership is None:
                return json_denial(
                    "tenant_not_available",
                    "You are not a member of that organisation, or it is not active.",
                    status=403,
                )
        elif len(active) == 1:
            membership = active[0]

        if membership is not None:
            request.tenant = membership.tenant
            request.tenant_membership = membership

        # Per-tenant IP allowlist. Checked against every tenant the caller
        # belongs to that has enforcement switched on: belonging to a restricted
        # organisation restricts the session, not just requests that happen to
        # name that organisation.
        ip = getattr(request, "client_ip", None)
        for membership in active:
            tenant: Tenant = membership.tenant
            if not tenant.enforces_ip_rules:
                continue
            if tenant_ip_allowed(tenant, ip):
                continue
            self._audit(request, tenant, ip)
            return json_denial(
                "tenant_ip_not_allowed",
                f"{tenant.name} only allows sign-in from approved networks. "
                "Connect from an approved network, or ask an owner of the "
                "organisation to add this address.",
                status=403,
            )
        return None

    def _audit(self, request, tenant, ip) -> None:
        from apps.security.audit import record
        from apps.security.models import AuditAction

        try:
            record(
                AuditAction.ACCESS_DENIED_IP,
                request=request,
                tenant=tenant,
                metadata={"scope": "tenant", "tenant": str(tenant.pk), "attempted_ip": ip},
            )
        except Exception:  # pragma: no cover
            logger.exception("failed to audit tenant IP denial tenant=%s", tenant.pk)
