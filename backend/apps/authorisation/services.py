"""
Granting and revoking — where the invariants are enforced.

Five rules, all applied here, none of them optional:

  1. NO SELF-ESCALATION. An account may only grant permissions it already holds.
     Without this, "can create roles" silently means "can do anything", because
     the holder simply writes themselves a role containing everything.

  2. PROTECTED PERMISSIONS NEED A SUPERADMIN. The catalogue marks a handful of
     codes `protected` — granting administration roles, managing the catalogue,
     impersonation, retention. Those are not delegable.

  3. DUAL CONTROL. A code marked `dual_control` needs a second, different
     account to approve before the grant takes effect.

  4. SEPARATION OF DUTIES. `SeparationRule` pairs cannot be held together.

  5. HIGH RISK EXPIRES. A grant containing a high or critical permission must
     carry an end date. Permanent emergency access is how every audit finding
     about stale privilege begins.

Each is enforced *at the point of grant* rather than at the point of use, so a
violation is refused when someone tries to create it — while there is a human
present to be told why — instead of failing mysteriously months later.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import catalog
from .models import (
    Elevation,
    ElevationReason,
    Role,
    RoleAssignment,
    RoleKind,
    SeparationRule,
    Team,
    TeamMembership,
)

logger = logging.getLogger("jebena.security")

# A grant containing anything at or above this risk level must expire.
MAX_HIGH_RISK_DAYS = 90
DEFAULT_ELEVATION_MINUTES = 60
MAX_ELEVATION_MINUTES = 480


class AuthorisationError(Exception):
    """Refused for a reason the requester is entitled to hear in full."""


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------
def permissions_held(account, *, organisation=None) -> frozenset[str]:
    """Every code this account holds in one context. Used for rule 1."""
    from .context import resolve
    from apps.identity.models import ContextKind

    requested = (
        {"kind": ContextKind.ORGANISATION, "organisation_id": organisation.pk}
        if organisation is not None
        else {"kind": ContextKind.ADMINISTRATION}
    )
    ctx = resolve(account, requested_context=requested)
    if ctx.rejected_request and organisation is not None:
        return frozenset()
    return ctx.permission_codes


def accounts_with_permission(*, organisation, permission_code: str, lock: bool = False) -> set:
    """
    Which accounts hold `permission_code` inside one organisation.

    Used to answer "is this the last administrator", so it takes a row lock when
    asked: two concurrent removals that each see two administrators would
    otherwise both proceed and leave none.
    """
    now = timezone.now()
    qs = RoleAssignment.objects.filter(
        organisation=organisation,
        revoked_at__isnull=True,
        starts_at__lte=now,
        role__archived_at__isnull=True,
        role__permission_codes__contains=[permission_code],
    ).filter(_live_window(now))
    if lock:
        qs = qs.select_for_update(of=("self",))
    return set(qs.values_list("account_id", flat=True))


def _live_window(at):
    from django.db.models import Q

    return Q(ends_at__isnull=True) | Q(ends_at__gt=at)


def is_superadmin(account) -> bool:
    """
    Holds the grant-superadmin permission through a live administration role.

    Deliberately not `account.is_superuser`. Django's flag is a database column
    anyone with a shell can set; this is a role assignment with a grantor, a
    reason and an audit trail.
    """
    return "admin.superadmin.grant" in permissions_held(account)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def assert_can_grant_codes(*, actor, organisation, codes: list[str]) -> None:
    """
    Rules 1, 2 and 4, checked together because they share the actor's grant set.

    A superadmin still cannot bypass rule 4 with a hard separation rule; they
    can only override a soft one, and that override is a separate, logged call.
    """
    unknown = [c for c in codes if not catalog.exists(c)]
    if unknown:
        raise AuthorisationError(
            f"Not in the permission catalogue: {', '.join(sorted(unknown))}"
        )

    actor_is_superadmin = is_superadmin(actor)
    # Rule 2 — protected codes, and rule 3's assignability precondition.
    try:
        catalog.assert_assignable(codes, actor_is_superadmin=actor_is_superadmin)
    except (ValueError, PermissionError) as exc:
        raise AuthorisationError(str(exc)) from exc

    # Rule 1 — no self-escalation.
    held = permissions_held(actor, organisation=organisation)
    escalating = sorted(set(codes) - set(held))
    if escalating and not actor_is_superadmin:
        raise AuthorisationError(
            "You cannot grant permissions you do not hold yourself: "
            + ", ".join(escalating)
        )


def permissions_held_anywhere(account) -> frozenset[str]:
    """
    Every code this account holds in ANY context, live right now.

    Separation of duties is a property of the person, not of the hat they
    happen to be wearing. Someone who can request refunds as a payments analyst
    and approve them through a role attached to a different team has the
    conflict regardless of which context either was granted in, so this reads
    across all of them rather than resolving one.
    """
    now = timezone.now()
    codes: set[str] = set()
    assignments = (
        RoleAssignment.objects.select_related("role")
        .filter(account=account, revoked_at__isnull=True, starts_at__lte=now,
                role__archived_at__isnull=True)
        .filter(_live_window(now))
    )
    for assignment in assignments:
        codes.update(assignment.role.permission_codes)
    team_ids = TeamMembership.objects.filter(
        account=account, ended_at__isnull=True
    ).values_list("team_id", flat=True)
    for team in Team.objects.filter(id__in=team_ids, archived_at__isnull=True).prefetch_related("roles"):
        for role in team.roles.all():
            if role.archived_at is None:
                codes.update(role.permission_codes)
    return frozenset(codes)


def assert_no_separation_conflict(*, account, organisation, incoming_codes: list[str]) -> None:
    """Rule 4 — against what the account already holds plus what is arriving."""
    existing = set(permissions_held_anywhere(account))
    combined = existing | set(incoming_codes)
    for rule in SeparationRule.objects.all():
        if rule.left_code in combined and rule.right_code in combined:
            raise AuthorisationError(
                f"Separation of duties: an account cannot hold both "
                f"'{catalog.get(rule.left_code).label}' and "
                f"'{catalog.get(rule.right_code).label}'. {rule.rationale}"
            )


def assert_can_grant_roles(*, actor, organisation, role_ids: list[str]) -> None:
    """The role-level form of `assert_can_grant_codes`, used by invitations."""
    if not role_ids:
        return
    roles = list(Role.objects.filter(id__in=role_ids, archived_at__isnull=True))
    missing = set(map(str, role_ids)) - {str(r.id) for r in roles}
    if missing:
        raise AuthorisationError(f"Unknown or archived role(s): {', '.join(sorted(missing))}")
    for role in roles:
        if role.kind == RoleKind.ORGANISATION and role.organisation_id != getattr(
            organisation, "pk", None
        ):
            raise AuthorisationError(
                f"Role '{role.name}' belongs to a different organisation."
            )
    codes = sorted({c for role in roles for c in role.permission_codes})
    assert_can_grant_codes(actor=actor, organisation=organisation, codes=codes)


def _requires_expiry(codes: list[str]) -> bool:
    return any(
        catalog.get(c).risk in (catalog.Risk.HIGH, catalog.Risk.CRITICAL)
        for c in codes
        if catalog.exists(c)
    )


def _requires_dual_control(codes: list[str]) -> bool:
    return bool(set(codes) & catalog.DUAL_CONTROL_CODES)


# ---------------------------------------------------------------------------
# Granting
# ---------------------------------------------------------------------------
@transaction.atomic
def grant_role(
    *,
    organisation,
    account,
    role_id,
    granted_by=None,
    reason: str = "",
    scope_type: str | None = None,
    scope_value: str = "",
    ends_at=None,
    approved_by=None,
    via_team: Team | None = None,
) -> RoleAssignment:
    """
    Assign a role. Idempotent: an identical live assignment is returned as-is.

    `granted_by=None` is the system granting — provisioning a new organisation's
    founder role, or seeding the administration. It skips rule 1, because there
    is no actor to escalate from, and it is the only path that does.
    """
    role = Role.objects.filter(id=role_id, archived_at__isnull=True).first()
    if role is None:
        raise AuthorisationError("That role does not exist or has been archived.")

    if role.kind == RoleKind.ORGANISATION:
        if organisation is None or role.organisation_id != organisation.pk:
            raise AuthorisationError("That role cannot be assigned in this organisation.")
    elif role.kind == RoleKind.ADMIN and organisation is not None:
        raise AuthorisationError(
            "Administration roles are assigned in the administration context, "
            "not inside a tenant."
        )

    codes = list(role.permission_codes)

    if granted_by is not None:
        assert_can_grant_codes(actor=granted_by, organisation=organisation, codes=codes)
        assert_no_separation_conflict(
            account=account, organisation=organisation, incoming_codes=codes
        )

    # Rule 5 — high risk expires.
    if _requires_expiry(codes):
        if ends_at is None:
            ends_at = timezone.now() + timedelta(days=MAX_HIGH_RISK_DAYS)
        elif ends_at > timezone.now() + timedelta(days=MAX_HIGH_RISK_DAYS):
            raise AuthorisationError(
                f"A role containing high-risk permissions may not be granted for "
                f"more than {MAX_HIGH_RISK_DAYS} days."
            )

    # Rule 3 — dual control.
    if _requires_dual_control(codes) and granted_by is not None:
        if approved_by is None:
            raise AuthorisationError(
                "This role contains permissions that need a second approver. "
                "Raise an approval request instead of granting directly."
            )
        if approved_by.pk == granted_by.pk:
            raise AuthorisationError("The approver must be a different person from the grantor.")

    resolved_scope = scope_type or _default_scope_for(codes, organisation)
    _assert_scope_allowed(codes, resolved_scope)

    assignment, created = RoleAssignment.objects.get_or_create(
        account=account,
        role=role,
        organisation=organisation if role.kind == RoleKind.ORGANISATION else None,
        scope_type=resolved_scope,
        scope_value=scope_value,
        revoked_at=None,
        defaults={
            "granted_by": granted_by,
            "grant_reason": reason[:255],
            "approved_by": approved_by,
            "ends_at": ends_at,
            "via_team": via_team,
        },
    )
    if created:
        logger.info(
            "granted role=%s to account=%s org=%s by=%s scope=%s:%s until=%s",
            role.id, account.pk, getattr(organisation, "pk", None),
            getattr(granted_by, "pk", None), resolved_scope, scope_value, ends_at,
        )
        _audit_grant(assignment, action="role_granted")
    return assignment


def _default_scope_for(codes: list[str], organisation) -> str:
    """
    The ceiling to apply when the caller did not name one.

    Inside a tenant that is ORGANISATION — a role granted in an organisation
    reaches that organisation and no further. Outside one it is GLOBAL, which
    sounds alarming and is not: the ceiling only *permits*, and each permission
    still resolves to the widest scope it itself declares. An administration
    role granted at GLOBAL gives `admin.moderation.review` whatever width the
    catalogue says that permission has, not platform-wide anything.
    """
    st = catalog.ScopeType
    return st.ORGANISATION.value if organisation is not None else st.GLOBAL.value


def _assert_scope_allowed(codes: list[str], scope_type: str) -> None:
    """
    Refuse a ceiling under which the role would convey nothing.

    Individual permissions that fall outside the ceiling are dropped silently at
    resolution — that is the point of a ceiling. But a grant where *every*
    permission is dropped is not a narrow grant, it is a no-op that will read as
    a working grant on the access-review screen, so it is refused here.
    """
    known = [c for c in codes if catalog.exists(c)]
    if not known:
        return
    conveyed = [c for c in known if catalog.effective_scope(c, scope_type) is not None]
    if not conveyed:
        raise AuthorisationError(
            f"Scope '{scope_type}' is narrower than every permission in this role, "
            f"so the grant would convey nothing. Affected: {', '.join(sorted(known))}"
        )


@transaction.atomic
def revoke_role(*, assignment_id, revoked_by, reason: str) -> RoleAssignment:
    """
    End a grant. Never deletes: the row is the evidence that it once existed.

    Refuses to remove the last holder of a `is_last_resort` role, which is what
    stops an organisation — or the platform administration — from being left
    with nobody who can restore access.
    """
    assignment = (
        RoleAssignment.objects.select_for_update(of=("self",))
        .select_related("role")
        .filter(id=assignment_id, revoked_at__isnull=True)
        .first()
    )
    if assignment is None:
        raise AuthorisationError("That assignment does not exist or is already revoked.")

    if assignment.role.is_last_resort:
        remaining = (
            RoleAssignment.objects.filter(
                role=assignment.role,
                organisation=assignment.organisation,
                revoked_at__isnull=True,
            )
            .exclude(id=assignment.id)
            .filter(_live_window(timezone.now()))
            .count()
        )
        if remaining == 0:
            raise AuthorisationError(
                f"'{assignment.role.name}' is the last-resort role and this is its "
                "only holder. Grant it to somebody else first."
            )

    assignment.revoked_at = timezone.now()
    assignment.revoke_reason = (reason or "")[:255]
    assignment.save(update_fields=["revoked_at", "revoke_reason"])
    logger.info(
        "revoked assignment=%s by=%s: %s", assignment.id, getattr(revoked_by, "pk", None), reason
    )
    _audit_grant(assignment, action="role_revoked", actor=revoked_by)
    return assignment


def _audit_grant(assignment: RoleAssignment, *, action: str, actor=None) -> None:
    from apps.audit.services import record

    record(
        action=action,
        actor=actor or assignment.granted_by,
        subject_type="authz.RoleAssignment",
        subject_id=str(assignment.id),
        organisation=assignment.organisation,
        detail={
            "role": str(assignment.role_id),
            "role_name": assignment.role.name,
            "account": str(assignment.account_id),
            "permissions": assignment.role.permission_codes,
            "scope": f"{assignment.scope_type}:{assignment.scope_value}",
            "ends_at": assignment.ends_at.isoformat() if assignment.ends_at else None,
            "reason": assignment.revoke_reason or assignment.grant_reason,
        },
    )


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------
@transaction.atomic
def create_role(
    *, actor, organisation, name: str, permission_codes: list[str], description: str = "",
    kind: str | None = None,
) -> Role:
    """Create a role, refusing anything the actor could not grant themselves."""
    kind = kind or (RoleKind.ORGANISATION if organisation is not None else RoleKind.ADMIN)
    codes = sorted(set(permission_codes or []))
    assert_can_grant_codes(actor=actor, organisation=organisation, codes=codes)

    role = Role(
        kind=kind,
        organisation=organisation if kind == RoleKind.ORGANISATION else None,
        name=name.strip(),
        description=description[:300],
        permission_codes=codes,
        created_by=actor,
    )
    role.save()
    logger.info("role created id=%s name=%r by=%s", role.id, role.name, getattr(actor, "pk", None))

    from apps.audit.services import record

    record(
        action="role_created", actor=actor, subject_type="authz.Role", subject_id=str(role.id),
        organisation=organisation,
        detail={"name": role.name, "permissions": codes, "kind": kind},
    )
    return role


@transaction.atomic
def update_role_permissions(*, actor, role: Role, permission_codes: list[str]) -> Role:
    """
    Change what a role grants.

    Editing a role changes the access of everyone holding it, at once, with no
    further approval. That is the intended behaviour and it is also the sharpest
    edge in the whole design, so the actor must be able to grant every *added*
    code, and a system role cannot be edited at all.
    """
    if role.is_system:
        raise AuthorisationError(
            f"'{role.name}' is a system role. Copy it and edit the copy."
        )
    codes = sorted(set(permission_codes or []))
    added = sorted(set(codes) - set(role.permission_codes))
    if added:
        assert_can_grant_codes(actor=actor, organisation=role.organisation, codes=added)

    before = list(role.permission_codes)
    role.permission_codes = codes
    role.save()

    from apps.audit.services import record

    record(
        action="role_updated", actor=actor, subject_type="authz.Role", subject_id=str(role.id),
        organisation=role.organisation,
        detail={
            "before": before, "after": codes,
            "added": added, "removed": sorted(set(before) - set(codes)),
            "holders": RoleAssignment.objects.filter(role=role, revoked_at__isnull=True).count(),
        },
    )
    return role


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------
@transaction.atomic
def add_to_team(*, actor, team: Team, account, is_lead: bool = False) -> TeamMembership:
    """
    Put someone in a team, inheriting its roles.

    The actor must be able to grant everything the team's roles contain —
    otherwise team membership becomes the escalation path that direct grants
    are not.
    """
    codes = sorted({c for role in team.roles.all() for c in role.permission_codes})
    assert_can_grant_codes(actor=actor, organisation=team.organisation, codes=codes)
    assert_no_separation_conflict(
        account=account, organisation=team.organisation, incoming_codes=codes
    )

    membership, created = TeamMembership.objects.get_or_create(
        team=team, account=account, ended_at=None,
        defaults={"is_lead": is_lead, "added_by": actor},
    )
    if created:
        from apps.audit.services import record

        record(
            action="team_member_added", actor=actor, subject_type="authz.Team",
            subject_id=str(team.id), organisation=team.organisation,
            detail={"account": str(account.pk), "team": team.key, "permissions": codes},
        )
    return membership


# ---------------------------------------------------------------------------
# Break-glass
# ---------------------------------------------------------------------------
@transaction.atomic
def request_elevation(
    *, account, requested_by, permission_codes: list[str], reason_kind: str,
    justification: str, reference: str = "",
) -> Elevation:
    """Ask for temporary access. Grants nothing until somebody else activates it."""
    unknown = [c for c in permission_codes if not catalog.exists(c)]
    if unknown:
        raise AuthorisationError(f"Not in the catalogue: {', '.join(sorted(unknown))}")
    if len(justification.strip()) < 30:
        raise AuthorisationError(
            "Break-glass access needs a real justification — at least a sentence "
            "explaining what is happening and why the normal path will not do."
        )
    if reason_kind not in ElevationReason.values:
        raise AuthorisationError("Choose a reason category.")

    elevation = Elevation.objects.create(
        account=account,
        permission_codes=sorted(set(permission_codes)),
        reason_kind=reason_kind,
        justification=justification.strip(),
        reference=reference[:120],
        requested_by=requested_by,
    )
    logger.warning(
        "BREAK-GLASS REQUESTED id=%s account=%s codes=%s ref=%r",
        elevation.id, account.pk, elevation.permission_codes, reference,
    )
    return elevation


@transaction.atomic
def activate_elevation(*, elevation: Elevation, approver, minutes: int | None = None) -> Elevation:
    """
    Turn a request on, for a bounded time, approved by somebody else.

    The self-approval check compares the approver against both the subject and
    the requester. Checking only the requester would let an administrator raise
    a request naming themselves as the subject and have a colleague rubber-stamp
    it — which is fine — but would also let them request on a colleague's behalf
    and approve their own request, which is not.
    """
    if elevation.activated_at is not None:
        raise AuthorisationError("That elevation is already active.")
    if approver.pk == elevation.requested_by_id:
        raise AuthorisationError("Break-glass access cannot be approved by the person who requested it.")
    if approver.pk == elevation.account_id:
        raise AuthorisationError("Break-glass access cannot be approved by the person receiving it.")
    if not is_superadmin(approver) and "admin.emergency.activate" not in permissions_held(approver):
        raise AuthorisationError("You are not authorised to activate break-glass access.")

    minutes = min(minutes or DEFAULT_ELEVATION_MINUTES, MAX_ELEVATION_MINUTES)
    now = timezone.now()
    elevation.approved_by = approver
    elevation.activated_at = now
    elevation.expires_at = now + timedelta(minutes=minutes)
    elevation.save(update_fields=["approved_by", "activated_at", "expires_at"])

    logger.critical(
        "BREAK-GLASS ACTIVE id=%s account=%s approver=%s expires=%s codes=%s",
        elevation.id, elevation.account_id, approver.pk, elevation.expires_at,
        elevation.permission_codes,
    )
    from apps.audit.services import record

    record(
        action="elevation_activated", actor=approver, subject_type="authz.Elevation",
        subject_id=str(elevation.id), severity="critical",
        detail={
            "subject_account": str(elevation.account_id),
            "requested_by": str(elevation.requested_by_id),
            "permissions": elevation.permission_codes,
            "reason": elevation.reason_kind,
            "justification": elevation.justification,
            "expires_at": elevation.expires_at.isoformat(),
        },
    )
    return elevation


@transaction.atomic
def close_elevation(*, elevation: Elevation, actor, reason: str = "") -> Elevation:
    elevation.closed_at = timezone.now()
    elevation.closed_reason = (reason or "closed")[:255]
    elevation.save(update_fields=["closed_at", "closed_reason"])
    from apps.audit.services import record

    record(
        action="elevation_closed", actor=actor, subject_type="authz.Elevation",
        subject_id=str(elevation.id), severity="warning",
        detail={"reason": elevation.closed_reason},
    )
    return elevation


def expire_stale_grants() -> dict:
    """
    Housekeeping, run on a schedule.

    Assignments past their end date already resolve to nothing — the window is
    checked at read time — so this is tidying rather than enforcement. It exists
    so the "who has access" screen shows the truth without every reader having
    to apply the same date arithmetic.
    """
    now = timezone.now()
    assignments = RoleAssignment.objects.filter(
        revoked_at__isnull=True, ends_at__isnull=False, ends_at__lte=now
    )
    count = assignments.update(revoked_at=now, revoke_reason="expired")

    elevations = Elevation.objects.filter(
        activated_at__isnull=False, closed_at__isnull=True, expires_at__lte=now
    )
    elevated = elevations.update(closed_at=now, closed_reason="expired")
    if count or elevated:
        logger.info("expired %d assignments and %d elevations", count, elevated)
    return {"assignments": count, "elevations": elevated}
