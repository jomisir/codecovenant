"""
The platform permission catalog.

This file is the security boundary of the dynamic RBAC system. Code defines
which capabilities can exist; authorised administrators decide, through the UI,
which roles and teams receive them. A role created in the UI may only reference
permissions declared here — it can never invent a new one, because a permission
is only meaningful when application code checks for it.

Every permission carries the metadata the policy engine needs to decide *how* it
may be used, not merely whether someone holds it:

    risk            low / medium / high / critical
    scope_types     which scopes this permission may be granted under. A
                    permission that may only be granted with a narrow scope
                    cannot be handed out globally.
    protected       may not be attached to a UI-created role without a
                    superadmin and, where configured, a second approver.
    requires_reason the actor must supply a reason, recorded on the audit event
    dual_control    a second, different person must approve before it takes
                    effect
    sensitive       the action may reveal restricted personal or financial data

A permission with no scope is close to a global grant, which is why
`ScopeType.GLOBAL` is deliberately rare in this file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Risk(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ScopeType(str, Enum):
    """What a permission grant can be narrowed to."""

    GLOBAL = "global"
    DOMAIN = "domain"
    ORGANISATION = "organisation"
    REGION = "region"
    QUEUE = "queue"
    CASE = "case"
    CAMPAIGN = "campaign"
    RECORD_TYPE = "record_type"
    ASSIGNED = "assigned"          # only records assigned to the actor
    SELF = "self"                  # only the actor's own records


class Domain(str, Enum):
    IDENTITY = "identity"
    ORGANISATION = "organisation"
    STARTUP = "startup"
    INVESTOR = "investor"
    MARKETPLACE = "marketplace"
    DOCUMENT = "document"
    SYNDICATION = "syndication"
    CROWDFUNDING = "crowdfunding"
    PAYMENT = "payment"
    COMPLIANCE = "compliance"
    MODERATION = "moderation"
    SUPPORT = "support"
    ADMIN = "admin"
    AUDIT = "audit"


@dataclass(frozen=True)
class Permission:
    code: str
    label: str
    domain: Domain
    risk: Risk = Risk.LOW
    scope_types: tuple[ScopeType, ...] = (ScopeType.ORGANISATION,)
    protected: bool = False
    requires_reason: bool = False
    dual_control: bool = False
    sensitive: bool = False
    description: str = ""
    #: Bumped when the meaning of a permission changes, so an old audit entry
    #: can still be interpreted against the definition in force at the time.
    version: int = 1

    def allows_scope(self, scope_type: str) -> bool:
        return scope_type in {s.value for s in self.scope_types}


def _p(code, label, domain, **kwargs) -> Permission:
    return Permission(code=code, label=label, domain=domain, **kwargs)


# ---------------------------------------------------------------------------
# Organisation-scoped permissions — granted inside a tenant to its own members
# ---------------------------------------------------------------------------
ORGANISATION_PERMISSIONS: tuple[Permission, ...] = (
    # -- startup profile ----------------------------------------------------
    _p("startup.profile.view", "View company profile", Domain.STARTUP),
    _p("startup.profile.edit", "Edit company profile", Domain.STARTUP, risk=Risk.LOW),
    _p("startup.profile.submit", "Submit profile for review", Domain.STARTUP, risk=Risk.MEDIUM),
    _p("startup.profile.publish", "Publish company profile", Domain.STARTUP, risk=Risk.MEDIUM,
       description="Publication still requires a platform review decision."),
    _p("startup.financial.view", "View private financial data", Domain.STARTUP,
       risk=Risk.HIGH, sensitive=True),
    _p("startup.financial.edit", "Edit private financial data", Domain.STARTUP, risk=Risk.HIGH,
       sensitive=True),
    _p("startup.funding_request.edit", "Edit funding request", Domain.STARTUP, risk=Risk.MEDIUM),

    # -- documents ----------------------------------------------------------
    _p("startup.document.upload", "Upload documents", Domain.DOCUMENT),
    _p("startup.document.view", "View organisation documents", Domain.DOCUMENT,
       risk=Risk.MEDIUM, sensitive=True),
    _p("startup.document.grant", "Grant document access to a named party", Domain.DOCUMENT,
       risk=Risk.HIGH, requires_reason=True,
       description="Sharing a private document is a consent event under Proclamation 1321/2024."),
    _p("startup.document.revoke", "Revoke document access", Domain.DOCUMENT, risk=Risk.MEDIUM),

    # -- membership ---------------------------------------------------------
    _p("organisation.view", "View organisation", Domain.ORGANISATION),
    _p("organisation.edit", "Edit organisation settings", Domain.ORGANISATION, risk=Risk.MEDIUM),
    _p("organisation.member.invite", "Invite members", Domain.ORGANISATION, risk=Risk.MEDIUM),
    _p("organisation.member.remove", "Remove members", Domain.ORGANISATION, risk=Risk.HIGH,
       requires_reason=True),
    _p("organisation.role.assign", "Assign organisation roles", Domain.ORGANISATION,
       risk=Risk.HIGH, requires_reason=True,
       description="Cannot grant platform administration permissions - see invariant 1."),
    _p("organisation.role.create", "Create custom organisation roles", Domain.ORGANISATION,
       risk=Risk.HIGH),

    # -- investor -----------------------------------------------------------
    _p("investor.thesis.view", "View investment thesis", Domain.INVESTOR),
    _p("investor.thesis.edit", "Edit investment thesis directly", Domain.INVESTOR, risk=Risk.MEDIUM),
    _p("investor.thesis.propose", "Propose a thesis change", Domain.INVESTOR),
    _p("investor.thesis.approve", "Approve a proposed thesis change", Domain.INVESTOR,
       risk=Risk.MEDIUM, requires_reason=True),
    _p("investor.thesis.lock", "Freeze thesis changes", Domain.INVESTOR, risk=Risk.HIGH,
       requires_reason=True),
    _p("investor.note.view", "View internal notes", Domain.INVESTOR),
    _p("investor.note.edit", "Write internal notes", Domain.INVESTOR),

    # -- marketplace actions taken for an organisation ----------------------
    _p("marketplace.startup.discover", "Browse the marketplace", Domain.MARKETPLACE),
    _p("marketplace.startup.star", "Star a company", Domain.MARKETPLACE),
    _p("marketplace.document.request", "Request document access", Domain.MARKETPLACE),
    _p("expression_of_interest.submit", "Submit an expression of interest", Domain.MARKETPLACE,
       risk=Risk.HIGH, requires_reason=False,
       description="Non-binding. Requires an acknowledgement recorded on the submission."),
    _p("syndicate.create", "Open a syndicate", Domain.SYNDICATION, risk=Risk.MEDIUM),
    _p("syndicate.join", "Join a syndicate", Domain.SYNDICATION, risk=Risk.MEDIUM),
    _p("introduction.manage", "Manage introductions", Domain.MARKETPLACE),

    # -- crowdfunding, from the issuer side ---------------------------------
    _p("campaign.view", "View campaigns", Domain.CROWDFUNDING),
    _p("campaign.create", "Create a campaign", Domain.CROWDFUNDING, risk=Risk.HIGH),
    _p("campaign.submit_for_review", "Submit a campaign for review", Domain.CROWDFUNDING,
       risk=Risk.HIGH),
)

# ---------------------------------------------------------------------------
# Platform administration permissions — only ever granted inside the admin
# tenant, and only through roles the platform allows.
# ---------------------------------------------------------------------------
ADMIN_PERMISSIONS: tuple[Permission, ...] = (
    # -- users --------------------------------------------------------------
    _p("admin.user.view", "View user accounts", Domain.ADMIN, risk=Risk.MEDIUM,
       scope_types=(ScopeType.GLOBAL, ScopeType.REGION, ScopeType.QUEUE, ScopeType.ASSIGNED)),
    _p("admin.user.suspend", "Suspend a user", Domain.ADMIN, risk=Risk.HIGH,
       requires_reason=True,
       scope_types=(ScopeType.GLOBAL, ScopeType.REGION, ScopeType.ASSIGNED)),
    _p("admin.user.restore", "Restore a user", Domain.ADMIN, risk=Risk.HIGH, requires_reason=True,
       scope_types=(ScopeType.GLOBAL, ScopeType.REGION, ScopeType.ASSIGNED)),

    # -- organisations ------------------------------------------------------
    _p("admin.organisation.view", "View organisations", Domain.ADMIN, risk=Risk.MEDIUM,
       scope_types=(ScopeType.GLOBAL, ScopeType.REGION, ScopeType.ORGANISATION, ScopeType.ASSIGNED)),
    _p("admin.organisation.suspend", "Suspend an organisation", Domain.ADMIN, risk=Risk.HIGH,
       requires_reason=True,
       scope_types=(ScopeType.GLOBAL, ScopeType.REGION, ScopeType.ORGANISATION)),
    _p("admin.organisation.restore", "Restore an organisation", Domain.ADMIN, risk=Risk.HIGH,
       requires_reason=True, scope_types=(ScopeType.GLOBAL, ScopeType.ORGANISATION)),
    _p("admin.organisation.verify", "Decide organisation verification", Domain.ADMIN,
       risk=Risk.HIGH, requires_reason=True,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED, ScopeType.REGION)),

    # -- review -------------------------------------------------------------
    _p("admin.startup.review", "Review startup submissions", Domain.ADMIN, risk=Risk.MEDIUM,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED, ScopeType.REGION)),
    _p("admin.startup.publish", "Approve publication", Domain.ADMIN, risk=Risk.HIGH,
       requires_reason=True, scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED)),
    _p("admin.startup.unpublish", "Withdraw a published profile", Domain.ADMIN, risk=Risk.HIGH,
       requires_reason=True, scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED, ScopeType.GLOBAL)),
    _p("admin.investor.review", "Review investor submissions", Domain.ADMIN, risk=Risk.MEDIUM,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED)),
    _p("admin.investor.verify", "Decide investor verification", Domain.ADMIN, risk=Risk.HIGH,
       requires_reason=True, scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED)),
    _p("admin.document.review", "Review documents", Domain.ADMIN, risk=Risk.HIGH, sensitive=True,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED),
       description="Document review does not imply national-ID access - invariant 8."),

    # -- identity, deliberately separate from document review ---------------
    _p("admin.identity.review", "Review identity cases", Domain.IDENTITY, risk=Risk.CRITICAL,
       sensitive=True, requires_reason=True,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED)),
    _p("admin.identity.evidence.view", "View raw identity evidence", Domain.IDENTITY,
       risk=Risk.CRITICAL, sensitive=True, protected=True, requires_reason=True,
       scope_types=(ScopeType.ASSIGNED, ScopeType.CASE),
       description="National-ID evidence. Assigned-case scope only."),
    _p("admin.identity.evidence.export", "Export identity evidence", Domain.IDENTITY,
       risk=Risk.CRITICAL, sensitive=True, protected=True, dual_control=True,
       requires_reason=True, scope_types=(ScopeType.CASE,)),

    # -- compliance ---------------------------------------------------------
    _p("admin.compliance.case.view", "View compliance cases", Domain.COMPLIANCE, risk=Risk.HIGH,
       sensitive=True, scope_types=(ScopeType.DOMAIN, ScopeType.QUEUE, ScopeType.ASSIGNED)),
    _p("admin.compliance.case.assign", "Assign compliance cases", Domain.COMPLIANCE,
       risk=Risk.MEDIUM, scope_types=(ScopeType.DOMAIN, ScopeType.QUEUE)),
    _p("admin.compliance.case.resolve", "Resolve compliance cases", Domain.COMPLIANCE,
       risk=Risk.HIGH, requires_reason=True,
       scope_types=(ScopeType.DOMAIN, ScopeType.ASSIGNED, ScopeType.CASE)),
    _p("admin.compliance.override", "Override an eligibility rejection", Domain.COMPLIANCE,
       risk=Risk.CRITICAL, protected=True, dual_control=True, requires_reason=True,
       scope_types=(ScopeType.CASE,)),

    # -- moderation ---------------------------------------------------------
    _p("admin.moderation.review", "Review reported content", Domain.MODERATION, risk=Risk.MEDIUM,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED)),
    _p("admin.moderation.hide", "Hide content", Domain.MODERATION, risk=Risk.MEDIUM,
       requires_reason=True, scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED)),
    _p("admin.moderation.restore", "Restore hidden content", Domain.MODERATION, risk=Risk.MEDIUM,
       requires_reason=True, scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED)),

    # -- support ------------------------------------------------------------
    _p("admin.support.case.view", "View support cases", Domain.SUPPORT, risk=Risk.LOW,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED),
       description="Support access does not imply identity-document access - invariant 8."),
    _p("admin.support.case.update", "Update support cases", Domain.SUPPORT, risk=Risk.LOW,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED)),

    # -- payments -----------------------------------------------------------
    _p("admin.payment.view", "View payment references and events", Domain.PAYMENT, risk=Risk.HIGH,
       sensitive=True, scope_types=(ScopeType.DOMAIN, ScopeType.CAMPAIGN, ScopeType.ASSIGNED)),
    _p("admin.payment.reconcile", "Reconcile provider events", Domain.PAYMENT, risk=Risk.HIGH,
       requires_reason=True, scope_types=(ScopeType.DOMAIN, ScopeType.CAMPAIGN)),
    _p("admin.payment.refund.request", "Request a refund", Domain.PAYMENT, risk=Risk.HIGH,
       requires_reason=True, scope_types=(ScopeType.CAMPAIGN, ScopeType.CASE)),
    _p("admin.payment.refund.approve", "Approve a refund", Domain.PAYMENT, risk=Risk.CRITICAL,
       protected=True, dual_control=True, requires_reason=True,
       scope_types=(ScopeType.CAMPAIGN, ScopeType.CASE)),
    _p("admin.payment.settlement.configure", "Change settlement configuration", Domain.PAYMENT,
       risk=Risk.CRITICAL, protected=True, dual_control=True, requires_reason=True,
       scope_types=(ScopeType.GLOBAL,)),

    # -- campaigns ----------------------------------------------------------
    _p("admin.campaign.review", "Review campaigns", Domain.CROWDFUNDING, risk=Risk.HIGH,
       scope_types=(ScopeType.QUEUE, ScopeType.ASSIGNED, ScopeType.CAMPAIGN)),
    _p("admin.campaign.approve", "Activate a campaign", Domain.CROWDFUNDING, risk=Risk.CRITICAL,
       protected=True, dual_control=True, requires_reason=True,
       scope_types=(ScopeType.CAMPAIGN,),
       description="Opens a campaign to public money. Always two-person."),
    _p("admin.campaign.suspend", "Suspend a campaign", Domain.CROWDFUNDING, risk=Risk.HIGH,
       requires_reason=True, scope_types=(ScopeType.CAMPAIGN, ScopeType.GLOBAL),
       description="Stopping harm must never queue behind an approval."),

    # -- audit --------------------------------------------------------------
    _p("admin.audit.view", "Read the audit log", Domain.AUDIT, risk=Risk.MEDIUM,
       scope_types=(ScopeType.GLOBAL, ScopeType.DOMAIN)),
    _p("admin.audit.export", "Export audit records", Domain.AUDIT, risk=Risk.HIGH,
       protected=True, requires_reason=True, scope_types=(ScopeType.DOMAIN, ScopeType.CASE)),

    # -- administration of administration -----------------------------------
    _p("admin.team.create", "Create teams", Domain.ADMIN, risk=Risk.HIGH,
       scope_types=(ScopeType.GLOBAL,)),
    _p("admin.team.update", "Update teams", Domain.ADMIN, risk=Risk.HIGH,
       scope_types=(ScopeType.GLOBAL,)),
    _p("admin.role.create", "Create administration roles", Domain.ADMIN, risk=Risk.CRITICAL,
       requires_reason=True, scope_types=(ScopeType.GLOBAL,)),
    _p("admin.role.update", "Update administration roles", Domain.ADMIN, risk=Risk.CRITICAL,
       requires_reason=True, scope_types=(ScopeType.GLOBAL,)),
    _p("admin.role.assign", "Assign administration roles", Domain.ADMIN, risk=Risk.CRITICAL,
       requires_reason=True, scope_types=(ScopeType.GLOBAL,)),
    _p("admin.settings.manage", "Manage platform settings", Domain.ADMIN, risk=Risk.CRITICAL,
       protected=True, requires_reason=True, scope_types=(ScopeType.GLOBAL,)),

    # -- the genuinely dangerous ones ---------------------------------------
    _p("admin.superadmin.grant", "Grant superadmin", Domain.ADMIN, risk=Risk.CRITICAL,
       protected=True, dual_control=True, requires_reason=True,
       scope_types=(ScopeType.GLOBAL,)),
    _p("admin.permission.catalog.manage", "Change the permission catalog", Domain.ADMIN,
       risk=Risk.CRITICAL, protected=True, dual_control=True, requires_reason=True,
       scope_types=(ScopeType.GLOBAL,),
       description="Present so the attempt is auditable. The catalog lives in code; "
                   "this permission governs activation flags only."),
    _p("admin.user.impersonate", "Impersonate a user", Domain.ADMIN, risk=Risk.CRITICAL,
       protected=True, dual_control=True, requires_reason=True, sensitive=True,
       scope_types=(ScopeType.CASE,)),
    _p("admin.retention.manage", "Change data-retention rules", Domain.COMPLIANCE,
       risk=Risk.CRITICAL, protected=True, dual_control=True, requires_reason=True,
       scope_types=(ScopeType.GLOBAL,)),
    _p("admin.emergency.activate", "Activate emergency access", Domain.ADMIN, risk=Risk.CRITICAL,
       protected=True, requires_reason=True, scope_types=(ScopeType.GLOBAL,),
       description="Time-limited by construction. See administration.BreakGlassSession."),
)

# ---------------------------------------------------------------------------
# Personal permissions — held through a personal context, never a tenant
# ---------------------------------------------------------------------------
PERSONAL_PERMISSIONS: tuple[Permission, ...] = (
    _p("personal.marketplace.discover", "Browse the marketplace", Domain.MARKETPLACE,
       scope_types=(ScopeType.SELF,)),
    _p("personal.marketplace.star", "Star a company", Domain.MARKETPLACE,
       scope_types=(ScopeType.SELF,)),
    _p("personal.document.request", "Request document access", Domain.DOCUMENT,
       scope_types=(ScopeType.SELF,)),
    _p("personal.eoi.submit", "Submit a personal expression of interest", Domain.MARKETPLACE,
       risk=Risk.MEDIUM, scope_types=(ScopeType.SELF,)),
    _p("personal.syndicate.join", "Join a syndicate personally", Domain.SYNDICATION,
       risk=Risk.MEDIUM, scope_types=(ScopeType.SELF,)),
    _p("personal.campaign.view", "View campaigns", Domain.CROWDFUNDING,
       scope_types=(ScopeType.SELF,)),
    _p("personal.campaign.participate", "Participate in a campaign", Domain.CROWDFUNDING,
       risk=Risk.CRITICAL, requires_reason=False, scope_types=(ScopeType.SELF,),
       description="Gated on identity, eligibility, screening, conflict, campaign state, "
                   "payment method and the enabled product mode. Never on this permission alone."),
    _p("personal.startup.create", "Create a startup organisation", Domain.ORGANISATION,
       risk=Risk.MEDIUM, scope_types=(ScopeType.SELF,)),
)


ALL_PERMISSIONS: tuple[Permission, ...] = (
    ORGANISATION_PERMISSIONS + ADMIN_PERMISSIONS + PERSONAL_PERMISSIONS
)

BY_CODE: dict[str, Permission] = {p.code: p for p in ALL_PERMISSIONS}

#: Permissions that may never be attached to a UI-created role without a
#: superadmin, and in most cases a second approver. Invariant 3.
PROTECTED_CODES: frozenset[str] = frozenset(p.code for p in ALL_PERMISSIONS if p.protected)

#: Permissions whose use requires a second, different person. Invariant 14.
DUAL_CONTROL_CODES: frozenset[str] = frozenset(
    p.code for p in ALL_PERMISSIONS if p.dual_control
)

#: Anything that reveals restricted personal or financial data.
SENSITIVE_CODES: frozenset[str] = frozenset(p.code for p in ALL_PERMISSIONS if p.sensitive)


def get(code: str) -> Permission:
    try:
        return BY_CODE[code]
    except KeyError:
        raise KeyError(
            f"Unknown permission {code!r}. Permissions are defined in code "
            f"(apps/authorisation/catalog.py) and cannot be created from the UI."
        ) from None


def exists(code: str) -> bool:
    return code in BY_CODE


def codes_for_domain(domain: Domain | str) -> list[str]:
    value = domain.value if isinstance(domain, Domain) else domain
    return sorted(p.code for p in ALL_PERMISSIONS if p.domain.value == value)


def assert_assignable(codes: list[str], *, actor_is_superadmin: bool) -> None:
    """
    Validate a proposed role definition.

    Raises ValueError with a message intended for the person building the role.
    Invariants 2 and 3: a role may only select from the catalog, and protected
    permissions need a superadmin.
    """
    unknown = [code for code in codes if code not in BY_CODE]
    if unknown:
        raise ValueError(
            "These permissions do not exist: " + ", ".join(sorted(unknown))
            + ". A role can only select from the platform catalog."
        )
    if actor_is_superadmin:
        return
    protected = sorted(set(codes) & PROTECTED_CODES)
    if protected:
        raise ValueError(
            "These permissions are protected and need a superadmin to attach: "
            + ", ".join(protected)
        )


def describe(codes: list[str]) -> dict:
    """
    Plain-language summary of what a role can do, for the effective-access
    preview the admin UI must show before a role is activated.
    """
    perms = [BY_CODE[c] for c in codes if c in BY_CODE]
    return {
        "count": len(perms),
        "domains": sorted({p.domain.value for p in perms}),
        "highest_risk": max((p.risk for p in perms), key=_risk_order, default=Risk.LOW).value,
        "protected": sorted(p.code for p in perms if p.protected),
        "dual_control": sorted(p.code for p in perms if p.dual_control),
        "sensitive": sorted(p.code for p in perms if p.sensitive),
        "requires_reason": sorted(p.code for p in perms if p.requires_reason),
        "allowed_scope_types": sorted(
            {s.value for p in perms for s in p.scope_types}
        ),
    }


_RISK_ORDER = {Risk.LOW: 0, Risk.MEDIUM: 1, Risk.HIGH: 2, Risk.CRITICAL: 3}


def _risk_order(risk: Risk) -> int:
    return _RISK_ORDER[risk]


# ---------------------------------------------------------------------------
# Scope width
# ---------------------------------------------------------------------------
# How much each scope type covers, narrowest first. Used to treat the scope on
# a role assignment as a CEILING rather than as an exact match.
#
# The problem this solves: a role is a bundle, and the permissions in it do not
# all support the same scopes. A founder role contains `organisation.edit`
# (organisation-scoped) alongside `personal.startup.create` (self-scoped).
# Requiring one scope to be valid for every permission in the bundle would make
# such a role ungrantable; picking the assignment's scope regardless would grant
# `personal.startup.create` at organisation width, which is wider than the
# permission was ever meant to be used at.
#
# So the assignment's scope caps the grant, and each permission resolves to the
# widest scope IT supports that does not exceed the cap. A permission with no
# supported scope at or below the cap is dropped from the grant entirely —
# never widened to make it fit.
_SCOPE_WIDTH: dict[ScopeType, int] = {
    ScopeType.SELF: 0,
    ScopeType.ASSIGNED: 1,
    ScopeType.CASE: 2,
    ScopeType.CAMPAIGN: 3,
    ScopeType.RECORD_TYPE: 4,
    ScopeType.QUEUE: 5,
    ScopeType.REGION: 6,
    ScopeType.ORGANISATION: 7,
    ScopeType.DOMAIN: 8,
    ScopeType.GLOBAL: 9,
}


def scope_width(scope_type: str | ScopeType) -> int:
    value = scope_type.value if isinstance(scope_type, ScopeType) else scope_type
    for scope, width in _SCOPE_WIDTH.items():
        if scope.value == value:
            return width
    raise ValueError(f"Unknown scope type {scope_type!r}.")


def effective_scope(code: str, ceiling: str) -> str | None:
    """
    The scope `code` should actually be granted at, under a ceiling.

    Returns None when the permission supports nothing at or below the ceiling,
    which means the grant conveys this permission not at all. That is the safe
    answer: a moderator whose assignment is scoped to one queue does not quietly
    receive a platform-wide permission just because it appeared in their role.
    """
    permission = get(code)
    limit = scope_width(ceiling)
    candidates = [s for s in permission.scope_types if _SCOPE_WIDTH[s] <= limit]
    if not candidates:
        return None
    return max(candidates, key=lambda s: _SCOPE_WIDTH[s]).value


def as_dicts() -> list[dict]:
    """Serialisable catalog, for seeding and for the admin UI."""
    return [
        {
            "code": p.code,
            "label": p.label,
            "domain": p.domain.value,
            "risk": p.risk.value,
            "scope_types": [s.value for s in p.scope_types],
            "protected": p.protected,
            "requires_reason": p.requires_reason,
            "dual_control": p.dual_control,
            "sensitive": p.sensitive,
            "description": p.description,
            "version": p.version,
        }
        for p in ALL_PERMISSIONS
    ]
