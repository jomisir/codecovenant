"""
DRF integration — how a view says what it needs.

A view declares the permission it requires and stops thinking about
authorisation:

    class CampaignViewSet(ContextViewSetMixin, ModelViewSet):
        permission_classes = [HasPermission]
        required_permissions = {
            "list":    "campaign.view",
            "create":  "campaign.create",
            "destroy": "campaign.suspend",
        }

There is no default. A view with `HasPermission` and no entry for the action
being called is refused, loudly, with a message aimed at the developer rather
than the user. The alternative — falling back to "authenticated is enough" —
means a forgotten mapping silently opens an endpoint, and forgetting is the
normal failure mode.
"""

from __future__ import annotations

import logging

from rest_framework import permissions

from . import catalog
from .context import ANONYMOUS, ActorContext

logger = logging.getLogger("jebena.security")


def actor(request) -> ActorContext:
    """
    The resolved context for this request.

    Set by `ContextMiddleware`. The fallback is anonymous rather than a fresh
    resolution: if the middleware did not run, something is wrong with the
    request pipeline, and quietly resolving here would hide it while granting
    access.
    """
    return getattr(request, "actor", None) or ANONYMOUS


class HasPermission(permissions.BasePermission):
    """Requires the catalogue permission mapped to the current view action."""

    message = "You do not have permission to perform this action."

    def has_permission(self, request, view) -> bool:
        code = self._code_for(request, view)
        if code is None:
            logger.error(
                "%s declares HasPermission but maps no permission for action %r. "
                "Refusing. Add it to required_permissions.",
                view.__class__.__name__, getattr(view, "action", request.method),
            )
            return False

        ctx = actor(request)
        if ctx.can(code):
            return True
        self.message = _message_for(code)
        _record_denial(request, view, ctx, code)
        return False

    def has_object_permission(self, request, view, obj) -> bool:
        code = self._code_for(request, view)
        if code is None:
            return False
        ctx = actor(request)
        if ctx.can(code, obj=obj):
            return True
        self.message = _message_for(code)
        _record_denial(request, view, ctx, code, obj=obj)
        return False

    @staticmethod
    def _code_for(request, view) -> str | None:
        mapping = getattr(view, "required_permissions", None) or {}
        action = getattr(view, "action", None) or request.method.lower()
        if action in mapping:
            return mapping[action]
        # Safe methods may share one entry rather than repeating it per action.
        if request.method in permissions.SAFE_METHODS and "read" in mapping:
            return mapping["read"]
        if "write" in mapping and request.method not in permissions.SAFE_METHODS:
            return mapping["write"]
        return mapping.get("default")


class RequiresContext(permissions.BasePermission):
    """
    Requires that an organisation context is actually selected.

    Distinct from `HasPermission`: a request may hold a permission personally
    and still be in the wrong context to use it. The two produce different
    messages because they need different fixes — "choose an organisation" versus
    "ask an administrator".
    """

    message = "Choose which organisation you are acting for before doing this."

    def has_permission(self, request, view) -> bool:
        ctx = actor(request)
        if ctx.rejected_request:
            self.message = "You are not a member of that organisation."
            logger.warning(
                "context rejected on %s: %s", request.path, ctx.rejected_request
            )
            return False
        return ctx.organisation is not None


class IsAdministration(permissions.BasePermission):
    """Requires the administration context — not merely an admin permission."""

    message = "This is only available from the administration console."

    def has_permission(self, request, view) -> bool:
        return actor(request).kind == "administration"


class DenyAll(permissions.BasePermission):
    """
    Explicit closure, for endpoints gated behind a licence or a feature flag.

    Better than commenting out a route: the URL keeps existing, the refusal is
    deliberate and greppable, and turning it on is one visible change rather
    than a resurrection.
    """

    message = "This feature is not enabled."

    def has_permission(self, request, view) -> bool:
        return False


def _message_for(code: str) -> str:
    if catalog.exists(code):
        permission = catalog.get(code)
        return (
            f"You do not have permission to {permission.label.lower()}. "
            f"Ask an administrator for a role that includes '{permission.label}'."
        )
    return "You do not have permission to perform this action."


def _record_denial(request, view, ctx, code, obj=None) -> None:
    from apps.audit.services import record_denial

    record_denial(
        action=f"{view.__class__.__name__}.{getattr(view, 'action', request.method)}",
        actor=ctx.account,
        permission_code=code,
        subject_type=obj.__class__.__name__ if obj is not None else "",
        subject_id=str(getattr(obj, "pk", "")) if obj is not None else "",
        organisation=ctx.organisation,
        reason=ctx.rejected_request or "permission not held",
    )


class ContextQuerysetMixin:
    """
    Narrows a queryset to the selected context. Use on every tenant-owned view.

    The mixin does not guess: a view that opts in must name the field that
    carries the organisation. That is one line of boilerplate per view and it
    buys an explicit, reviewable answer to "what is this filtered by", instead
    of a convention that silently does nothing when the field is named
    differently.
    """

    organisation_field = "organisation"

    def get_queryset(self):
        qs = super().get_queryset()
        ctx = actor(self.request)
        if not ctx.is_authenticated:
            return qs.none()
        if ctx.organisation is None:
            return qs.none()
        return qs.filter(**{self.organisation_field: ctx.organisation})
