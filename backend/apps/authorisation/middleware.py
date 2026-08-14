"""
Context middleware — resolves the actor once per request.

Runs after authentication and before any view. Its job is small and it must not
grow: read the *requested* context from server-side state, resolve it against
the database, attach the result to `request.actor`, and make sure the private
schema (if any) is entered and left cleanly.

WHERE THE REQUESTED CONTEXT COMES FROM
--------------------------------------
In order of preference:

  1. The session — set by the "switch organisation" endpoint. Server-side,
     signed, and the normal path.
  2. The `context` claim inside the JWT, which the server minted and signed.
  3. `X-Jebena-Context`, accepted ONLY as a context-selection *id* that is then
     looked up and ownership-checked. It is never accepted as an organisation
     id, because "which organisation am I acting for" is not a question the
     client gets to answer directly.

Note what is absent: nothing reads an organisation id out of the URL, the query
string or the body to decide permissions. Views may still take an organisation
in the URL for routing, but the authorisation answer comes from `request.actor`,
which was resolved from the list above and re-checked against live membership.
"""

from __future__ import annotations

import logging
import uuid

from django.utils.deprecation import MiddlewareMixin

from apps.audit import services as audit
from apps.identity.models import ContextKind, ContextSelection

from .context import ANONYMOUS, resolve

logger = logging.getLogger("jebena.security")

SESSION_KEY = "jebena_context"
HEADER = "HTTP_X_JEBENA_CONTEXT"


class ContextMiddleware(MiddlewareMixin):
    def process_request(self, request):
        request.actor = ANONYMOUS
        request.request_id = request.META.get("HTTP_X_REQUEST_ID") or uuid.uuid4().hex

        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False):
            audit.set_request_context(
                ip_address=getattr(request, "client_ip", None),
                ip_country=getattr(request, "client_country", ""),
                user_agent=request.META.get("HTTP_USER_AGENT", ""),
                request_id=request.request_id,
                request_path=request.path,
            )
            return None

        requested = self._requested_context(request, user)
        request.actor = resolve(user, requested_context=requested)

        audit.set_request_context(
            ip_address=getattr(request, "client_ip", None),
            ip_country=getattr(request, "client_country", ""),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            request_id=request.request_id,
            request_path=request.path,
            context_kind=request.actor.kind,
        )

        if request.actor.rejected_request:
            # Resolution already downgraded the request to a personal context.
            # Logged once here so a client repeatedly asking for a context it
            # does not hold is visible without every view logging it again.
            logger.warning(
                "actor=%s path=%s context refused: %s",
                user.pk, request.path, request.actor.rejected_request,
            )
        return None

    def process_response(self, request, response):
        # Leave the connection as we found it. `schema_context` already restores
        # on its own exit; this is the backstop for a code path that entered a
        # schema and raised past the context manager — which should be
        # impossible, and is cheap enough to guarantee anyway.
        from apps.organisations import schemas

        if schemas.current_schema() is not None:
            logger.error(
                "request %s finished with schema %s still active; resetting",
                request.path, schemas.current_schema(),
            )
            try:
                schemas._state.schema = None
                schemas._set_search_path(None)
            except Exception:
                logger.exception("could not reset search_path")

        audit.clear_request_context()
        response["X-Request-Id"] = getattr(request, "request_id", "")
        return response

    # -- requested context --------------------------------------------------
    def _requested_context(self, request, user) -> dict:
        session = getattr(request, "session", None)
        if session is not None:
            stored = session.get(SESSION_KEY)
            if stored:
                return self._from_selection_id(stored, user) or {"kind": ContextKind.PERSONAL}

        claim = getattr(request, "auth", None)
        if claim is not None:
            try:
                selection_id = claim.get("context")
            except (AttributeError, TypeError):
                selection_id = None
            if selection_id:
                return self._from_selection_id(selection_id, user) or {"kind": ContextKind.PERSONAL}

        header = request.META.get(HEADER)
        if header:
            resolved = self._from_selection_id(header, user)
            if resolved is None:
                logger.warning(
                    "account=%s presented an unusable context header", user.pk
                )
                return {"kind": ContextKind.PERSONAL}
            return resolved

        return {"kind": ContextKind.PERSONAL}

    @staticmethod
    def _from_selection_id(selection_id, user) -> dict | None:
        """
        Look up a selection and confirm it belongs to this account.

        The ownership filter is what makes it safe to accept this value from a
        header: an id belonging to somebody else resolves to nothing rather than
        to their context.
        """
        try:
            uuid.UUID(str(selection_id))
        except (ValueError, TypeError, AttributeError):
            return None
        selection = (
            ContextSelection.objects.filter(
                id=selection_id, account=user, ended_at__isnull=True
            )
            .only("kind", "organisation_id")
            .first()
        )
        if selection is None:
            return None
        return {"kind": selection.kind, "organisation_id": selection.organisation_id}
