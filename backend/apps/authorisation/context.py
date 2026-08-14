"""
ActorContext — the single answer to "who is this, acting as what, and may they".

EVERY authorisation decision in the application goes through an ActorContext.
Not "most". If a view checks a role name, reads `user.is_staff`, or compares an
organisation id it took from the request body, that view has its own security
model and it is worse than this one.

WHAT IS TRUSTED
---------------
    Trusted:   the authenticated account id, from a signature the server made.
    Trusted:   rows in the database.
    NOT trusted: the organisation id in the URL, body, query string or header.
    NOT trusted: any role, permission or context name from the client.

The client tells us which context it *wants*. This module decides whether that
is one the account actually holds, and everything downstream reads the decision,
never the request. That inversion is the whole point: a request that asks to act
for an organisation the account left last month resolves to no permissions,
rather than to whatever the client claimed.

DENY BY DEFAULT
---------------
`can()` returns False for anything not positively granted. There is no
`is_superuser` short-circuit here — a superadmin's power comes from holding
catalogue permissions through a role like everybody else, so the audit trail
reads the same for them and there is no code path that skips the check.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Iterable

from django.utils import timezone

from . import catalog
from .models import Elevation, Role, RoleAssignment, RoleKind, Team, TeamMembership

logger = logging.getLogger("jebena.security")


@dataclass(frozen=True)
class Grant:
    """One resolved permission, with the scope that narrows it."""

    code: str
    scope_type: str
    scope_value: str
    via_role_id: str
    via_team_id: str | None = None
    via_elevation_id: str | None = None

    @property
    def is_elevated(self) -> bool:
        return self.via_elevation_id is not None


@dataclass
class ActorContext:
    """
    A resolved actor. Immutable for the life of a request.

    Build it with `resolve()`. Constructing one by hand is legitimate in tests
    and in management commands; doing it in a view means the request's claims
    were trusted, which is the bug this class exists to prevent.
    """

    account: object | None
    kind: str                       # identity.ContextKind value
    organisation: object | None = None
    grants: tuple[Grant, ...] = ()
    team_keys: frozenset[str] = frozenset()
    queue_keys: frozenset[str] = frozenset()
    elevation_ids: tuple[str, ...] = ()
    #: Set when the client asked for a context it does not hold. Kept rather
    #: than raised so the caller can log the attempt before returning 403.
    rejected_request: str = ""
    _by_code: dict[str, list[Grant]] = field(default_factory=dict, repr=False)

    # -- construction -------------------------------------------------------
    def __post_init__(self):
        # Index once at construction. `can()` is called many times per request —
        # once per serializer field on a permission-filtered response — and a
        # linear scan of the grant tuple there turns an authorisation check into
        # a measurable cost.
        index: dict[str, list[Grant]] = {}
        for grant in self.grants:
            index.setdefault(grant.code, []).append(grant)
        self._by_code = index

    # -- the decision -------------------------------------------------------
    def can(self, code: str, *, scope_value: str | None = None, obj=None) -> bool:
        """
        Whether this actor holds `code`, optionally within a specific scope.

        `scope_value` narrows the question: `can("admin.moderation.review",
        scope_value="startup_profiles")` asks about one queue, and a grant
        scoped to a different queue does not answer it. Omitting it asks
        whether the actor holds the permission *anywhere*, which is the right
        question for "should this menu item appear" and the wrong one for
        "may this action proceed".
        """
        if not self.is_authenticated:
            return False
        grants = self._by_code.get(code)
        if not grants:
            return False
        if scope_value is None and obj is None:
            return True
        return any(self._scope_matches(g, scope_value, obj) for g in grants)

    def can_any(self, codes: Iterable[str]) -> bool:
        return any(self.can(c) for c in codes)

    def can_all(self, codes: Iterable[str]) -> bool:
        return all(self.can(c) for c in codes)

    def require(self, code: str, *, scope_value: str | None = None, obj=None) -> None:
        """Raise DRF's PermissionDenied rather than returning a bare False."""
        if not self.can(code, scope_value=scope_value, obj=obj):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied(_denial_message(code))

    def _scope_matches(self, grant: Grant, scope_value: str | None, obj) -> bool:
        st = catalog.ScopeType
        if grant.scope_type == st.GLOBAL.value:
            return True
        if grant.scope_type == st.ORGANISATION.value:
            # Already narrowed by resolution: an organisation grant only enters
            # the context when that organisation is the selected one.
            return True
        if grant.scope_type == st.SELF.value:
            owner = getattr(obj, "account_id", None) or getattr(obj, "user_id", None)
            return owner is not None and owner == getattr(self.account, "pk", None)
        if grant.scope_type == st.ASSIGNED.value:
            assignee = getattr(obj, "assigned_to_id", None)
            return assignee is not None and assignee == getattr(self.account, "pk", None)
        # QUEUE, REGION, CASE, CAMPAIGN, RECORD_TYPE, DOMAIN — compared by value.
        wanted = scope_value if scope_value is not None else _scope_value_of(obj, grant.scope_type)
        return bool(wanted) and grant.scope_value == wanted

    # -- properties ---------------------------------------------------------
    @property
    def is_authenticated(self) -> bool:
        return self.account is not None and getattr(self.account, "is_authenticated", False)

    @property
    def permission_codes(self) -> frozenset[str]:
        return frozenset(self._by_code)

    @property
    def is_elevated(self) -> bool:
        return bool(self.elevation_ids)

    @property
    def organisation_id(self):
        return getattr(self.organisation, "pk", None)

    def describe(self) -> dict:
        """Serialisable summary. What the frontend receives to draw its menus."""
        return {
            "kind": self.kind,
            "organisation_id": str(self.organisation_id) if self.organisation_id else None,
            "organisation_name": getattr(self.organisation, "name", None),
            "permissions": sorted(self._by_code),
            "teams": sorted(self.team_keys),
            "queues": sorted(self.queue_keys),
            "elevated": self.is_elevated,
        }


def _scope_value_of(obj, scope_type: str) -> str | None:
    if obj is None:
        return None
    attr = {
        catalog.ScopeType.QUEUE.value: "queue_key",
        catalog.ScopeType.REGION.value: "region",
        catalog.ScopeType.CASE.value: "case_id",
        catalog.ScopeType.CAMPAIGN.value: "campaign_id",
        catalog.ScopeType.RECORD_TYPE.value: "record_type",
        catalog.ScopeType.DOMAIN.value: "domain",
    }.get(scope_type)
    if not attr:
        return None
    value = getattr(obj, attr, None)
    return str(value) if value is not None else None


def _denial_message(code: str) -> str:
    """
    Say which permission was missing, not which record exists.

    Naming the permission is safe — the catalogue is not secret, and a user who
    cannot act needs to know what to ask their administrator for. Naming the
    record would confirm its existence to someone who may not be entitled to
    know it is there.
    """
    if catalog.exists(code):
        return f"You do not have permission to {catalog.get(code).label.lower()}."
    return "You do not have permission to do that."


ANONYMOUS = ActorContext(account=None, kind="anonymous")


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------
def resolve(account, *, requested_context: dict | None = None, at=None) -> ActorContext:
    """
    Turn an authenticated account plus a *requested* context into a real one.

    `requested_context` is whatever the client asked for — normally
    `{"kind": "organisation", "organisation_id": "..."}` read from the session.
    It is a request, not an instruction. Every part of it is re-checked here.

    An unresolvable request does not raise: it returns a context with no grants
    and `rejected_request` set, so the caller logs one clear line and returns
    403, rather than a 500 that tells an attacker their probe was interesting.
    """
    from apps.identity.models import ContextKind
    from apps.organisations.models import Membership, MembershipStatus, Organisation

    at = at or timezone.now()
    if not account or not getattr(account, "is_authenticated", False):
        return ANONYMOUS
    if not account.is_active or getattr(account, "suspended_at", None) is not None:
        return ActorContext(account=None, kind="anonymous", rejected_request="account not active")

    requested = requested_context or {}
    kind = requested.get("kind") or ContextKind.PERSONAL
    organisation = None

    if kind == ContextKind.ORGANISATION:
        org_id = requested.get("organisation_id")
        if not org_id:
            return ActorContext(account=account, kind=ContextKind.PERSONAL,
                                grants=_personal_grants(account, at))
        # The membership check IS the tenant boundary. Everything below assumes
        # it passed; nothing below re-derives the organisation from the request.
        membership = (
            Membership.objects.select_related("organisation")
            .filter(
                account=account,
                organisation_id=org_id,
                status=MembershipStatus.ACTIVE,
                ended_at__isnull=True,
                organisation__deleted_at__isnull=True,
            )
            .first()
        )
        if membership is None:
            logger.warning(
                "context refused: account=%s requested organisation=%s without live membership",
                account.pk, org_id,
            )
            return ActorContext(
                account=account, kind=ContextKind.PERSONAL,
                grants=_personal_grants(account, at),
                rejected_request=f"no live membership in organisation {org_id}",
            )
        organisation = membership.organisation

    elif kind == ContextKind.ADMINISTRATION:
        # Administration is itself an organisation, found by kind rather than by
        # anything the client sent, so a client cannot nominate which tenant
        # counts as the administration.
        organisation = Organisation.objects.filter(
            kind="administration", deleted_at__isnull=True
        ).order_by("created_at").first()
        if organisation is None or not Membership.objects.filter(
            account=account, organisation=organisation,
            status=MembershipStatus.ACTIVE, ended_at__isnull=True,
        ).exists():
            logger.warning("context refused: account=%s requested administration", account.pk)
            return ActorContext(
                account=account, kind=ContextKind.PERSONAL,
                grants=_personal_grants(account, at),
                rejected_request="not a member of the administration",
            )

    grants, team_keys, queue_keys = _resolve_grants(account, kind, organisation, at)
    elevated, elevation_ids = _resolve_elevations(account, at)

    return ActorContext(
        account=account,
        kind=kind,
        organisation=organisation,
        grants=tuple(grants) + tuple(elevated),
        team_keys=frozenset(team_keys),
        queue_keys=frozenset(queue_keys),
        elevation_ids=tuple(elevation_ids),
    )


def _personal_grants(account, at) -> tuple[Grant, ...]:
    grants, _, _ = _resolve_grants(account, "personal", None, at)
    return tuple(grants)


def _resolve_grants(account, kind, organisation, at):
    """
    Collect every live grant for this account in this context.

    Two sources, unioned: assignments made directly to the account, and
    assignments the account inherits from teams it belongs to. A team's roles
    are read live rather than materialised into assignment rows, so removing
    someone from a team takes effect on their next request instead of whenever
    a sync job runs.
    """
    org_id = getattr(organisation, "pk", None)
    allowed_role_kinds = {
        "personal": [RoleKind.PERSONAL, RoleKind.TEMPLATE],
        "organisation": [RoleKind.ORGANISATION, RoleKind.PERSONAL],
        "administration": [RoleKind.ADMIN],
    }.get(kind, [RoleKind.PERSONAL])

    assignments = (
        RoleAssignment.objects.select_related("role", "via_team")
        .filter(
            account=account,
            revoked_at__isnull=True,
            starts_at__lte=at,
            role__archived_at__isnull=True,
            role__kind__in=allowed_role_kinds,
        )
        .filter(models_q_window(at))
    )
    # Organisation grants are pinned to the selected organisation. Personal
    # roles carry no organisation and travel with the account.
    if kind == "organisation":
        assignments = assignments.filter(
            models_q_org(org_id)
        )
    else:
        assignments = assignments.filter(organisation__isnull=True)

    grants: list[Grant] = []
    for assignment in assignments:
        for code in assignment.role.permission_codes:
            if not catalog.exists(code):
                # A code removed from the catalogue in a later release. Skipped
                # rather than crashing the request, and logged so the stale role
                # gets cleaned up instead of quietly granting nothing forever.
                logger.warning(
                    "role %s references retired permission %s", assignment.role_id, code
                )
                continue
            # The assignment's scope is a ceiling, not an exact match. Each
            # permission lands at the widest scope it declares that stays under
            # the ceiling; one that declares nothing under it is dropped rather
            # than widened to fit. See catalog.effective_scope.
            scope_type = catalog.effective_scope(code, assignment.scope_type)
            if scope_type is None:
                continue
            grants.append(
                Grant(
                    code=code,
                    scope_type=scope_type,
                    scope_value=assignment.scope_value,
                    via_role_id=str(assignment.role_id),
                    via_team_id=str(assignment.via_team_id) if assignment.via_team_id else None,
                )
            )

    team_keys: set[str] = set()
    queue_keys: set[str] = set()
    team_ids = list(
        TeamMembership.objects.filter(account=account, ended_at__isnull=True).values_list(
            "team_id", flat=True
        )
    )
    if team_ids:
        teams = (
            Team.objects.filter(id__in=team_ids, archived_at__isnull=True)
            .filter(models_q_org(org_id) if kind == "organisation" else models_q_no_org())
            .prefetch_related("roles")
        )
        for team in teams:
            team_keys.add(team.key)
            queue_keys.update(team.queue_keys or [])
            for role in team.roles.all():
                if role.archived_at is not None or role.kind not in allowed_role_kinds:
                    continue
                for code in role.permission_codes:
                    if not catalog.exists(code):
                        continue
                    permission = catalog.get(code)
                    # A team's grant is scoped to its queues when the permission
                    # supports queue scoping. A moderation team that owns two
                    # queues gets those two, not every queue in the platform.
                    if (
                        permission.allows_scope(catalog.ScopeType.QUEUE.value)
                        and team.queue_keys
                    ):
                        for queue in team.queue_keys:
                            grants.append(
                                Grant(code, catalog.ScopeType.QUEUE.value, queue,
                                      str(role.id), str(team.id))
                            )
                    else:
                        grants.append(
                            Grant(code, catalog.ScopeType.ORGANISATION.value, "",
                                  str(role.id), str(team.id))
                        )
    return grants, team_keys, queue_keys


def _resolve_elevations(account, at):
    """Live break-glass grants, tagged so every use is attributable to one."""
    grants: list[Grant] = []
    ids: list[str] = []
    for elevation in Elevation.objects.filter(
        account=account, activated_at__isnull=False, closed_at__isnull=True, expires_at__gt=at
    ):
        ids.append(str(elevation.id))
        for code in elevation.permission_codes:
            if catalog.exists(code):
                grants.append(
                    Grant(code, catalog.ScopeType.GLOBAL.value, "", "elevation",
                          None, str(elevation.id))
                )
    return grants, ids


# -- small query helpers, kept here so the filters above read as one thought --
def models_q_window(at):
    from django.db.models import Q

    return Q(ends_at__isnull=True) | Q(ends_at__gt=at)


def models_q_org(org_id):
    from django.db.models import Q

    return Q(organisation_id=org_id)


def models_q_no_org():
    from django.db.models import Q

    return Q(organisation__isnull=True)
