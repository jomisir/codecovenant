"""
Bootstrap — bringing the administration tenant into existence.

Run by `manage.py bootstrap_administration`, and again after every deploy. It is
idempotent: it converges the administration organisation, its seven teams, their
roles and the separation-of-duties rules to what this file says, without
disturbing role assignments an administrator has made by hand.

WHAT IT DOES NOT DO
-------------------
It does not create an administrator. A bootstrap that mints a privileged account
with a known role is the shape of every default-credentials incident there has
ever been. The first administrator is created deliberately, by
`manage.py grant_founder_admin --email …`, which requires shell access to the
running system — a thing an attacker who has it does not need this shortcut for.
"""

from __future__ import annotations

import logging

from django.db import transaction

from apps.authorisation import catalog
from apps.authorisation.models import Role, RoleKind, SeparationRule, Team
from apps.organisations.models import Organisation, OrganisationKind, OrganisationStatus

from .models import TeamKey

logger = logging.getLogger("jebena.security")

ADMIN_ORG_NAME = "Jebena Link Administration"
ADMIN_ORG_SLUG = "jebena-administration"


# ---------------------------------------------------------------------------
# Team definitions
# ---------------------------------------------------------------------------
# Each team gets exactly the permissions its work needs. The temptation is to
# give every team `admin.user.view` because it is convenient; the reason not to
# is that "who could have seen this member's record" should have a short answer.
TEAMS: dict[str, dict] = {
    TeamKey.MODERATION: {
        "name": "Moderation",
        "description": "Reviews profiles, campaigns and reported content.",
        "queues": ["startup_profiles", "campaign_content", "reports"],
        "roles": {
            "Moderator": [
                "admin.moderation.review", "admin.moderation.hide",
                "admin.startup.review", "admin.document.review",
                "admin.organisation.view",
            ],
            "Moderation lead": [
                "admin.moderation.review", "admin.moderation.hide", "admin.moderation.restore",
                "admin.startup.review", "admin.startup.publish", "admin.startup.unpublish",
                "admin.document.review", "admin.organisation.view", "admin.user.view",
            ],
        },
    },
    TeamKey.CUSTOMER_SERVICE: {
        "name": "Customer service",
        "description": "Answers member questions. Sees accounts, never evidence.",
        "queues": ["support_general", "support_billing", "support_access"],
        "roles": {
            "Support agent": [
                "admin.support.case.view", "admin.support.case.update",
                "admin.user.view", "admin.organisation.view",
            ],
            "Support lead": [
                "admin.support.case.view", "admin.support.case.update",
                "admin.user.view", "admin.user.restore", "admin.organisation.view",
            ],
        },
    },
    TeamKey.COMPLIANCE: {
        "name": "Compliance",
        "description": "AML/CTF, sanctions and suspicious-activity handling.",
        "queues": ["aml_alerts", "sanctions_hits", "suspicious_activity"],
        "roles": {
            "Compliance analyst": [
                "admin.compliance.case.view", "admin.compliance.case.resolve",
                "admin.user.view", "admin.organisation.view", "admin.payment.view",
            ],
            "Compliance officer": [
                "admin.compliance.case.view", "admin.compliance.case.assign",
                "admin.compliance.case.resolve", "admin.compliance.override",
                "admin.user.view", "admin.user.suspend",
                "admin.organisation.view", "admin.organisation.suspend",
                "admin.payment.view",
            ],
        },
    },
    TeamKey.IDENTITY: {
        "name": "Identity review",
        "description": "The only team that opens identity documents.",
        "queues": ["identity_individual", "identity_organisation"],
        "roles": {
            "Identity reviewer": [
                "admin.identity.review", "admin.identity.evidence.view",
                "admin.organisation.verify", "admin.investor.verify",
                "admin.user.view", "admin.organisation.view",
            ],
        },
    },
    TeamKey.PAYMENTS: {
        "name": "Payments",
        "description": "Reconciliation, refunds and settlement configuration.",
        "queues": ["reconciliation", "refunds", "settlement"],
        "roles": {
            # Note the split: requesting a refund and approving one are
            # different roles, and SeparationRule stops one account holding both.
            "Payments analyst": [
                "admin.payment.view", "admin.payment.reconcile",
                "admin.payment.refund.request", "admin.campaign.review",
            ],
            "Payments approver": [
                "admin.payment.view", "admin.payment.refund.approve",
                "admin.campaign.approve",
            ],
        },
    },
    TeamKey.RISK: {
        "name": "Risk",
        "description": "Fraud patterns and campaign risk assessment.",
        "queues": ["fraud_signals", "campaign_risk"],
        "roles": {
            "Risk analyst": [
                "admin.campaign.review", "admin.campaign.suspend",
                "admin.user.view", "admin.organisation.view", "admin.payment.view",
            ],
        },
    },
    TeamKey.AUDIT: {
        "name": "Audit",
        "description": "Reads everything. Changes nothing. Cannot grant itself anything.",
        "queues": ["audit_review", "access_review"],
        "roles": {
            "Auditor": ["admin.audit.view", "admin.audit.export"],
        },
    },
}


# ---------------------------------------------------------------------------
# Separation of duties
# ---------------------------------------------------------------------------
# Each pair is a combination that would let one person complete a sensitive act
# unobserved. The rationale is stored with the rule because whoever hits it in
# two years needs to know whether it still applies.
SEPARATION_RULES: tuple[tuple[str, str, str], ...] = (
    (
        "admin.payment.refund.request", "admin.payment.refund.approve",
        "Whoever asks for money to move must not be the one who approves it moving.",
    ),
    (
        "admin.identity.review", "admin.payment.refund.approve",
        "Approving a payout on identity evidence you accepted yourself removes "
        "the second pair of eyes from the only two checks that stand between a "
        "forged document and a disbursement.",
    ),
    (
        "admin.audit.view", "admin.role.assign",
        "The audit team reviews who was granted what. Someone who can both grant "
        "roles and read the audit of grants is reviewing their own work.",
    ),
    (
        "admin.audit.view", "admin.superadmin.grant",
        "Same reason, one level up: the account that can create administrators "
        "must not also be the account that audits their creation.",
    ),
    (
        "admin.user.impersonate", "admin.audit.export",
        "Impersonation is the most invasive administrative act. Exporting the "
        "audit trail of it should be somebody else's job.",
    ),
    (
        "admin.compliance.override", "admin.compliance.case.resolve",
        "Overriding a compliance control and closing the case that recorded it "
        "is a single person erasing their own exception.",
    ),
)


@transaction.atomic
def bootstrap(*, verbose: bool = False) -> dict:
    """Converge the administration tenant. Safe to run repeatedly."""
    org = _ensure_admin_organisation()
    teams = _ensure_teams(org)
    rules = _ensure_separation_rules()
    superadmin = _ensure_superadmin_role()
    founder = _ensure_founder_template()

    summary = {
        "organisation": org.slug,
        "teams": len(teams),
        "roles": Role.objects.filter(kind=RoleKind.ADMIN).count(),
        "separation_rules": rules,
        "superadmin_role_id": str(superadmin.id),
        "founder_template_id": str(founder.id),
    }
    if verbose:
        logger.info("administration bootstrap: %s", summary)
    return summary


def _ensure_admin_organisation() -> Organisation:
    """
    The administration tenant, created through the same path as any other.

    It gets a private schema it will barely use. That is fine — the alternative
    is a special case in provisioning, and a special case in provisioning is one
    more thing that behaves differently for the most privileged tenant.
    """
    from apps.organisations import services as org_services

    org = Organisation.objects.filter(kind=OrganisationKind.ADMINISTRATION).order_by(
        "created_at"
    ).first()
    if org is not None:
        return org

    org = org_services.create_organisation(
        name=ADMIN_ORG_NAME,
        kind=OrganisationKind.ADMINISTRATION,
        created_by=None,
        contact_email="admin@jebena.link",
    )
    logger.warning("created the administration organisation %s", org.slug)
    return org


def _ensure_teams(org: Organisation) -> list[Team]:
    """
    Teams are attached to the administration organisation and marked system.

    Roles are converged only if `is_system` — an administrator who edited a
    shipped role has made a deliberate local decision, and a deploy silently
    reverting it would be worse than the drift.
    """
    teams: list[Team] = []
    for key, spec in TEAMS.items():
        team, _ = Team.objects.update_or_create(
            organisation=org,
            key=key,
            defaults={
                "name": spec["name"],
                "description": spec["description"],
                "queue_keys": spec["queues"],
                "is_system": True,
            },
        )
        role_objects = []
        for role_name, codes in spec["roles"].items():
            unknown = [c for c in codes if not catalog.exists(c)]
            if unknown:
                raise RuntimeError(
                    f"Team {key} role {role_name!r} references permissions that are "
                    f"not in the catalogue: {', '.join(unknown)}"
                )
            role = Role.objects.filter(
                kind=RoleKind.ADMIN, name=role_name, archived_at__isnull=True
            ).first()
            if role is None:
                role = Role(kind=RoleKind.ADMIN, name=role_name, is_system=True)
            if role.is_system:
                role.permission_codes = sorted(codes)
                role.description = f"{spec['name']} — {role_name}"
                role.save()
            role_objects.append(role)
        team.roles.set(role_objects)
        teams.append(team)
    return teams


def _ensure_superadmin_role() -> Role:
    """
    The role that can create other administrators.

    Marked `is_last_resort`, so `revoke_role` refuses to remove its final
    holder. A platform with nobody who can grant administration roles cannot be
    recovered through the application at all — only through a database session,
    which is exactly the unaudited path this whole design exists to avoid.

    It deliberately does NOT contain `admin.audit.view`: see the separation
    rules. A superadmin who wants to read the audit log asks the audit team,
    which is the point.
    """
    codes = sorted(
        set(catalog.PROTECTED_CODES)
        | {
            "admin.role.create", "admin.role.update", "admin.role.assign",
            "admin.team.create", "admin.team.update", "admin.settings.manage",
            "admin.user.view", "admin.organisation.view",
        }
    )
    role, created = Role.objects.get_or_create(
        kind=RoleKind.ADMIN,
        name="Superadmin",
        defaults={
            "description": "Creates administrators and manages platform settings.",
            "permission_codes": codes,
            "is_system": True,
            "is_last_resort": True,
        },
    )
    if not created and role.is_system:
        role.permission_codes = codes
        role.is_last_resort = True
        role.save()
    return role


def _ensure_founder_template() -> Role:
    """
    The role every new organisation's creator receives.

    A template rather than a per-organisation row: `create_organisation` copies
    it into the new tenant, and the copy is editable so an organisation can
    reshape its own permissions. `is_last_resort` on the copy is what stops a
    founder removing their own ability to manage the organisation.
    """
    codes = sorted(
        catalog.codes_for_domain(catalog.Domain.ORGANISATION)
        + [
            "startup.profile.view", "startup.profile.edit", "startup.profile.submit",
            "startup.profile.publish", "startup.financial.view", "startup.financial.edit",
            "startup.funding_request.edit", "startup.document.upload", "startup.document.view",
            "startup.document.grant", "startup.document.revoke",
            "campaign.view", "campaign.create", "campaign.submit_for_review",
            "introduction.manage",
        ]
    )
    codes = [c for c in codes if catalog.exists(c)]
    role, created = Role.objects.get_or_create(
        kind=RoleKind.TEMPLATE,
        name="Founder",
        defaults={
            "description": "Full control of one organisation.",
            "permission_codes": sorted(set(codes)),
            "is_system": True,
            "is_last_resort": True,
        },
    )
    if not created and role.is_system:
        role.permission_codes = sorted(set(codes))
        role.save()
    return role


def _ensure_separation_rules() -> int:
    for left, right, rationale in SEPARATION_RULES:
        for code in (left, right):
            if not catalog.exists(code):
                raise RuntimeError(f"Separation rule references unknown permission {code!r}.")
        SeparationRule.objects.update_or_create(
            left_code=left, right_code=right,
            defaults={"rationale": rationale, "hard": True},
        )
    return len(SEPARATION_RULES)
