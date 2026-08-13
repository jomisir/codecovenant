"""
Request-level security middleware.

Ordering (config/settings/base.py) is load-bearing:

    ClientIPMiddleware        resolve the true client IP, once
    IPBlocklistMiddleware     durable denylist — cheapest rejection first
    RateLimitMiddleware       per-IP throttle
    ConsoleIPAllowlistMiddleware   operator console allowlist
    TenantMiddleware          tenant resolution + per-tenant allowlist

Authentication happens inside DRF, i.e. *after* this middleware runs, so the
console guard resolves identity itself from the JWT rather than waiting for
`request.user`. That is intentional: the allowlist has to be enforced before a
console view is ever entered.
"""

from __future__ import annotations

import ipaddress
import logging
import time

from django.conf import settings
from django.core.cache import cache
from django.http import JsonResponse
from django.utils.deprecation import MiddlewareMixin

from .geo import country_for

logger = logging.getLogger("jebena.security")

CONSOLE_ROLE_VALUES = {"superadmin", "admin", "moderator"}

_BLOCKLIST_CACHE_KEY = "security:ipblocks:v1"
_CONSOLE_RULES_CACHE_KEY = "security:console_rules:v1"
_RULES_CACHE_SECONDS = 30


def json_denial(code: str, detail: str, status: int = 403) -> JsonResponse:
    return JsonResponse({"error": {"code": code, "detail": detail}}, status=status)


def resolve_client_ip(request) -> str | None:
    """
    Take the client IP from X-Forwarded-For, counting TRUSTED_PROXY_HOPS from
    the right-hand side.

    XFF is appended to by each proxy, so the rightmost entries are the ones your
    own infrastructure wrote and the leftmost are attacker-controlled. Counting
    from the right is what makes the allowlist unspoofable; counting from the
    left — the common mistake — lets anyone set their own IP with a header.
    """
    hops = int(getattr(settings, "TRUSTED_PROXY_HOPS", 0) or 0)
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded and hops > 0:
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        if parts:
            index = len(parts) - hops
            index = max(0, min(index, len(parts) - 1))
            candidate = parts[index]
            if _is_ip(candidate):
                return candidate
    remote = request.META.get("REMOTE_ADDR")
    return remote if _is_ip(remote) else None


def _is_ip(value: str | None) -> bool:
    if not value:
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


class ClientIPMiddleware(MiddlewareMixin):
    """Sets `request.client_ip` and `request.ip_country` for everything downstream."""

    def process_request(self, request):
        request.client_ip = resolve_client_ip(request)
        request.ip_country = country_for(request.client_ip)
        return None


class IPBlocklistMiddleware(MiddlewareMixin):
    """Rejects addresses on the durable denylist before any work is done."""

    EXEMPT_PATHS = ("/api/v1/health/",)

    def process_request(self, request):
        if request.path.startswith(self.EXEMPT_PATHS):
            return None
        ip = getattr(request, "client_ip", None)
        if not ip:
            return None

        for cidr in _live_blocklist():
            try:
                if ipaddress.ip_address(ip) in ipaddress.ip_network(cidr, strict=False):
                    logger.warning("blocked ip=%s path=%s cidr=%s", ip, request.path, cidr)
                    return json_denial(
                        "ip_blocked",
                        "This network is blocked. Contact support@jebena.link if you "
                        "believe this is wrong.",
                        status=403,
                    )
            except ValueError:
                continue
        return None


def _live_blocklist() -> list[str]:
    cached = cache.get(_BLOCKLIST_CACHE_KEY)
    if cached is not None:
        return cached
    from .models import IPBlock  # imported late: middleware loads before apps are ready

    values = [block.cidr for block in IPBlock.objects.all() if block.is_live]
    cache.set(_BLOCKLIST_CACHE_KEY, values, _RULES_CACHE_SECONDS)
    return values


def invalidate_security_caches() -> None:
    cache.delete(_BLOCKLIST_CACHE_KEY)
    cache.delete(_CONSOLE_RULES_CACHE_KEY)


class RateLimitMiddleware(MiddlewareMixin):
    """
    Fixed-window per-IP throttle, tiered by how expensive the surface is.

    This is the coarse outer guard. DRF's own scoped throttles do the per-action
    limits (signals, introductions, contributions); this one exists to stop a
    single address hammering the whole API.
    """

    TIERS: tuple[tuple[str, int, int], ...] = (
        # path prefix, max requests, window seconds
        ("/api/v1/auth/token", 20, 60),
        ("/api/v1/auth/register", 10, 600),
        ("/api/v1/payments/", 60, 60),
        ("/api/v1/", 300, 60),
    )
    EXEMPT_PATHS = ("/api/v1/health/", "/api/v1/payments/chapa/webhook/")

    def process_request(self, request):
        path = request.path
        if path.startswith(self.EXEMPT_PATHS):
            return None
        ip = getattr(request, "client_ip", None)
        if not ip:
            return None

        for prefix, limit, window in self.TIERS:
            if not path.startswith(prefix):
                continue
            bucket = int(time.time() // window)
            key = f"rl:{prefix}:{ip}:{bucket}"
            try:
                count = cache.incr(key)
            except ValueError:
                cache.set(key, 1, window + 5)
                count = 1
            if count > limit:
                self._note_breach(request, ip, prefix, limit, window)
                retry_after = window - int(time.time() % window)
                response = json_denial(
                    "rate_limited",
                    f"Too many requests. Wait {retry_after} seconds and try again.",
                    status=429,
                )
                response["Retry-After"] = str(retry_after)
                return response
            return None
        return None

    def _note_breach(self, request, ip: str, prefix: str, limit: int, window: int) -> None:
        # One audit row per IP per surface per 10 minutes, not one per request.
        dedupe_key = f"rl:noted:{prefix}:{ip}"
        if cache.get(dedupe_key):
            return
        cache.set(dedupe_key, 1, 600)
        from .audit import record
        from .models import AuditAction

        try:
            record(
                AuditAction.RATE_LIMITED,
                request=request,
                metadata={"prefix": prefix, "limit": limit, "window_seconds": window},
            )
        except Exception:  # pragma: no cover - never fail the response on audit
            logger.exception("failed to audit rate limit for ip=%s", ip)


def auth_context(request) -> tuple[str | None, str | None]:
    """
    Best-effort (user_id, role) before DRF authentication runs.

    Reads a session-authenticated user if one is present, otherwise validates
    the bearer token and reads the `role` claim minted in
    apps.accounts.serializers.JebenaTokenObtainPairSerializer. An invalid or
    expired token yields (None, None) and is left for DRF to reject properly.
    """
    cached = getattr(request, "_jebena_auth_context", None)
    if cached is not None:
        return cached

    result: tuple[str | None, str | None] = (None, None)
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        result = (str(user.pk), getattr(user, "role", None))
    else:
        header = request.META.get("HTTP_AUTHORIZATION", "")
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
            try:
                from rest_framework_simplejwt.tokens import AccessToken

                decoded = AccessToken(token)
                result = (
                    str(decoded.get("user_id") or "") or None,
                    decoded.get("role") or None,
                )
            except Exception:
                result = (None, None)

    request._jebena_auth_context = result
    return result


class ConsoleIPAllowlistMiddleware(MiddlewareMixin):
    """
    The operator console is only reachable from allowlisted networks.

    Applies to paths in settings.CONSOLE_PATH_PREFIXES. A request carrying a
    console role from an address outside the allowlist is refused here, before
    the view runs, and the refusal is audited with the offending address.

    An empty allowlist is ambiguous — it can mean "not configured yet" on a
    fresh install or "everything was just deleted" on a live one. The behaviour
    is therefore explicit per environment:
    CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY is True in dev, False in production.
    """

    def process_request(self, request):
        prefixes = tuple(getattr(settings, "CONSOLE_PATH_PREFIXES", ()))
        if not prefixes or not request.path.startswith(prefixes):
            return None

        _, role = auth_context(request)
        if role is None:
            # Unauthenticated: let the view's own auth return 401 with a useful
            # message rather than leaking that the console exists on this IP.
            return None
        if role not in CONSOLE_ROLE_VALUES:
            return None

        ip = getattr(request, "client_ip", None)
        if console_ip_allowed(ip, role):
            return None

        self._audit_denial(request, ip, role)
        return json_denial(
            "console_ip_not_allowed",
            "The operator console is restricted to approved networks. Connect from "
            "an allowlisted network, or ask a superadmin to add this address.",
            status=403,
        )

    def _audit_denial(self, request, ip, role) -> None:
        from .audit import record
        from .models import AuditAction

        try:
            record(
                AuditAction.ACCESS_DENIED_IP,
                request=request,
                metadata={"scope": "console", "role": role, "attempted_ip": ip},
            )
        except Exception:  # pragma: no cover
            logger.exception("failed to audit console IP denial for ip=%s", ip)
        logger.warning("console denied ip=%s role=%s path=%s", ip, role, request.path)


def console_ip_allowed(ip: str | None, role: str) -> bool:
    """True when `ip` may use the console as `role`."""
    rules = _console_rules()
    applicable = [rule for rule in rules if not rule["roles"] or role in rule["roles"]]
    if not applicable:
        return bool(getattr(settings, "CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY", False))
    if not ip:
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for rule in applicable:
        try:
            if addr in ipaddress.ip_network(rule["cidr"], strict=False):
                return True
        except ValueError:
            continue
    return False


def _console_rules() -> list[dict]:
    cached = cache.get(_CONSOLE_RULES_CACHE_KEY)
    if cached is not None:
        return cached
    from .models import ConsoleIPRule

    values = [
        {"cidr": rule.cidr, "roles": list(rule.roles or [])}
        for rule in ConsoleIPRule.objects.active()
    ]
    cache.set(_CONSOLE_RULES_CACHE_KEY, values, _RULES_CACHE_SECONDS)
    return values


def tenant_ip_allowed(tenant, ip: str | None) -> bool:
    """
    True when `ip` may act for `tenant`.

    A tenant with no enforced rules accepts every address — per-tenant IP
    restriction is opt-in, since most startups will not want it.
    """
    rules = [rule for rule in tenant.ip_rules.all() if rule.is_live and rule.enforce]
    if not rules:
        return True
    if not ip:
        return False
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(rule.contains(addr) for rule in rules)
