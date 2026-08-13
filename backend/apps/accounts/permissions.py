"""DRF permission classes built on the capability matrix in roles.py."""

from __future__ import annotations

from rest_framework import permissions

from .roles import Cap, Role


class IsAuthenticatedAndActive(permissions.BasePermission):
    message = "This account is not active."

    def has_permission(self, request, view) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and not user.is_suspended)


class HasCapability(permissions.BasePermission):
    """
    Grants access when the user's role holds every capability named by the view.

    Usage:

        class SomeView(APIView):
            permission_classes = [HasCapability]
            required_capabilities = [Cap.CAMPAIGN_APPROVE]

    A view may instead map capabilities per HTTP method with
    `capability_map = {"GET": [...], "POST": [...]}`, which is checked first.
    """

    message = "Your role does not permit this action."

    def _required(self, request, view) -> list[str]:
        mapping = getattr(view, "capability_map", None)
        if mapping and request.method in mapping:
            return list(mapping[request.method])
        return list(getattr(view, "required_capabilities", []) or [])

    def has_permission(self, request, view) -> bool:
        user = request.user
        if not (user and user.is_authenticated and user.is_active and not user.is_suspended):
            return False
        required = self._required(request, view)
        if not required:
            return True
        return all(user.has_cap(cap) for cap in required)


class RoleIn(permissions.BasePermission):
    """Coarse role gate. Prefer HasCapability; use this only for whole consoles."""

    message = "Your role does not have access to this area."
    allowed_roles: frozenset[str] = frozenset()

    def has_permission(self, request, view) -> bool:
        user = request.user
        roles = getattr(view, "allowed_roles", None) or self.allowed_roles
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and not user.is_suspended
            and user.role in roles
        )


class IsConsoleRole(RoleIn):
    message = "Operator console access is limited to moderators and administrators."
    allowed_roles = frozenset({Role.SUPERADMIN, Role.ADMIN, Role.MODERATOR})


class IsSuperadmin(RoleIn):
    message = "Only a superadmin may perform this action."
    allowed_roles = frozenset({Role.SUPERADMIN})


class IsInvestor(RoleIn):
    message = "This action is for investor accounts."
    allowed_roles = frozenset({Role.INVESTOR})


class IsStartup(RoleIn):
    message = "This action is for startup accounts."
    allowed_roles = frozenset({Role.STARTUP})


class ReadOnlyOrCapability(HasCapability):
    """Safe methods are open to any active user; writes need the capability."""

    def has_permission(self, request, view) -> bool:
        user = request.user
        active = bool(
            user and user.is_authenticated and user.is_active and not user.is_suspended
        )
        if not active:
            return False
        if request.method in permissions.SAFE_METHODS:
            return True
        return super().has_permission(request, view)


class IsTenantMemberOrConsole(permissions.BasePermission):
    """
    Object-level guard for tenant-scoped records.

    The object must expose `.tenant_id` (or `.tenant`). Members of that tenant
    pass; console roles with STARTUP_VIEW_ANY pass on safe methods and with
    STARTUP_EDIT_ANY on writes.
    """

    message = "This record belongs to another organisation."

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False

        tenant_id = getattr(obj, "tenant_id", None) or getattr(obj, "id", None)
        member_tenant_ids = getattr(request, "member_tenant_ids", None)
        if member_tenant_ids is None:
            member_tenant_ids = set()
        if tenant_id and tenant_id in member_tenant_ids:
            return True

        if request.method in permissions.SAFE_METHODS:
            return user.has_cap(Cap.STARTUP_VIEW_ANY)
        return user.has_cap(Cap.STARTUP_EDIT_ANY)


class IsSelfOrCanListUsers(permissions.BasePermission):
    message = "You may only access your own account."

    def has_object_permission(self, request, view, obj) -> bool:
        user = request.user
        if not (user and user.is_authenticated):
            return False
        if obj.pk == user.pk:
            return True
        return user.has_cap(Cap.USER_LIST)
