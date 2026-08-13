"""
Jebena Link — roles and the capability matrix.

This module is the single source of truth for "who may do what". Views,
serializers, the Django admin, the rules engine and the frontend all read from
here; nothing re-implements a permission check with an inline role comparison.

Five roles, as specified:

    superadmin  owns the platform. The only role that can create other console
                users, change the console IP allowlist, and change system config.
    admin       runs the platform day to day: users, verifications, campaign
                approval, and the money controls in Track B (disbursements).
    moderator   reviews and verifies content. Deliberately holds NO money
                capability at all — a moderator cannot approve or execute a
                disbursement, by construction.
    investor    discovers startups, signals interest, requests introductions,
                and may contribute to a community campaign as a member of the
                public. Never has capital held by the platform (Track A).
    startup     a member of a startup tenant. Manages that tenant's profile,
                disclosure, documents and campaign; responds to introductions.

Two roles are "console" roles plus superadmin — see CONSOLE_ROLES. Console roles
are the ones subject to the IP allowlist in apps.security.middleware.
"""

from __future__ import annotations

from django.db import models


class Role(models.TextChoices):
    SUPERADMIN = "superadmin", "Superadmin"
    ADMIN = "admin", "Admin"
    MODERATOR = "moderator", "Moderator"
    INVESTOR = "investor", "Investor"
    STARTUP = "startup", "Startup"


#: Roles that may reach the operator console and are IP-gated.
CONSOLE_ROLES = frozenset({Role.SUPERADMIN, Role.ADMIN, Role.MODERATOR})

#: Roles a self-service signup may choose. Console roles are provisioned only by
#: a superadmin, never through the public registration endpoint.
SELF_SIGNUP_ROLES = frozenset({Role.INVESTOR, Role.STARTUP})


class Cap:
    """Capability constants. Grouped by surface, named `<surface>.<verb>`."""

    # --- startups & tenancy -------------------------------------------------
    STARTUP_CREATE = "startup.create"
    STARTUP_EDIT_OWN = "startup.edit_own"
    STARTUP_EDIT_ANY = "startup.edit_any"
    STARTUP_VIEW_PUBLISHED = "startup.view_published"
    STARTUP_VIEW_ANY = "startup.view_any"
    STARTUP_SUBMIT_REVIEW = "startup.submit_review"
    STARTUP_DELETE_OWN = "startup.delete_own"
    TENANT_MEMBER_MANAGE = "tenant.member_manage"
    TENANT_IP_MANAGE_OWN = "tenant.ip_manage_own"

    # --- disclosure & documents --------------------------------------------
    DISCLOSURE_WRITE_OWN = "disclosure.write_own"
    DISCLOSURE_READ_PUBLISHED = "disclosure.read_published"
    DISCLOSURE_READ_ANY = "disclosure.read_any"
    DOCUMENT_UPLOAD_OWN = "document.upload_own"
    DOCUMENT_READ_OWN = "document.read_own"
    DOCUMENT_READ_ANY = "document.read_any"
    DOCUMENT_VERIFY = "document.verify"

    # --- investor surface (Track A — never touches money) -------------------
    INVESTOR_PROFILE_MANAGE = "investor.profile_manage"
    INVESTOR_DISCOVER = "investor.discover"
    INVESTOR_WATCHLIST = "investor.watchlist"
    SIGNAL_CAST = "signal.cast"
    INTRO_REQUEST = "intro.request"
    INTRO_RESPOND = "intro.respond"
    INTRO_VIEW_OWN = "intro.view_own"
    INTRO_VIEW_ANY = "intro.view_any"

    # --- moderation ---------------------------------------------------------
    MODERATION_QUEUE_VIEW = "moderation.queue_view"
    MODERATION_VERIFY_SUBJECT = "moderation.verify_subject"
    MODERATION_APPROVE_PUBLICATION = "moderation.approve_publication"
    MODERATION_REJECT_PUBLICATION = "moderation.reject_publication"

    # --- campaigns (Track B — money IS held) --------------------------------
    CAMPAIGN_CREATE_OWN = "campaign.create_own"
    CAMPAIGN_EDIT_OWN = "campaign.edit_own"
    CAMPAIGN_SUBMIT_REVIEW = "campaign.submit_review"
    CAMPAIGN_VIEW_PUBLISHED = "campaign.view_published"
    CAMPAIGN_VIEW_ANY = "campaign.view_any"
    CAMPAIGN_APPROVE = "campaign.approve"
    CAMPAIGN_SUSPEND = "campaign.suspend"
    CONTRIBUTION_CREATE = "contribution.create"
    CONTRIBUTION_VIEW_OWN = "contribution.view_own"
    CONTRIBUTION_VIEW_ANY = "contribution.view_any"
    CONTRIBUTION_REFUND = "contribution.refund"
    DISBURSEMENT_REQUEST = "disbursement.request"
    DISBURSEMENT_APPROVE = "disbursement.approve"
    DISBURSEMENT_EXECUTE = "disbursement.execute"

    # --- platform administration -------------------------------------------
    USER_LIST = "user.list"
    USER_SUSPEND = "user.suspend"
    USER_ROLE_ASSIGN = "user.role_assign"
    CONSOLE_USER_CREATE = "console.user_create"
    SECURITY_IP_ALLOWLIST_MANAGE = "security.ip_allowlist_manage"
    SECURITY_IP_ALLOWLIST_VIEW = "security.ip_allowlist_view"
    SECURITY_IP_BLOCK_MANAGE = "security.ip_block_manage"
    SECURITY_AUDIT_READ = "security.audit_read"
    SYSTEM_CONFIG = "system.config"
    RULES_RUN = "rules.run"


#: Capabilities every authenticated user holds regardless of role.
_BASE: frozenset[str] = frozenset(
    {
        Cap.STARTUP_VIEW_PUBLISHED,
        Cap.DISCLOSURE_READ_PUBLISHED,
        Cap.CAMPAIGN_VIEW_PUBLISHED,
    }
)

_STARTUP: frozenset[str] = _BASE | {
    Cap.STARTUP_CREATE,
    Cap.STARTUP_EDIT_OWN,
    Cap.STARTUP_SUBMIT_REVIEW,
    Cap.STARTUP_DELETE_OWN,
    Cap.TENANT_MEMBER_MANAGE,
    Cap.TENANT_IP_MANAGE_OWN,
    Cap.DISCLOSURE_WRITE_OWN,
    Cap.DOCUMENT_UPLOAD_OWN,
    Cap.DOCUMENT_READ_OWN,
    Cap.INTRO_RESPOND,
    Cap.INTRO_VIEW_OWN,
    Cap.CAMPAIGN_CREATE_OWN,
    Cap.CAMPAIGN_EDIT_OWN,
    Cap.CAMPAIGN_SUBMIT_REVIEW,
    Cap.DISBURSEMENT_REQUEST,
    Cap.RULES_RUN,
}

_INVESTOR: frozenset[str] = _BASE | {
    Cap.INVESTOR_PROFILE_MANAGE,
    Cap.INVESTOR_DISCOVER,
    Cap.INVESTOR_WATCHLIST,
    Cap.SIGNAL_CAST,
    Cap.INTRO_REQUEST,
    Cap.INTRO_VIEW_OWN,
    # An investor contributing to a community campaign does so as a member of
    # the public, not as an investor: it buys no equity and returns no capital.
    Cap.CONTRIBUTION_CREATE,
    Cap.CONTRIBUTION_VIEW_OWN,
}

_MODERATOR: frozenset[str] = _BASE | {
    Cap.STARTUP_VIEW_ANY,
    Cap.DISCLOSURE_READ_ANY,
    Cap.DOCUMENT_READ_ANY,
    Cap.DOCUMENT_VERIFY,
    Cap.MODERATION_QUEUE_VIEW,
    Cap.MODERATION_VERIFY_SUBJECT,
    Cap.MODERATION_APPROVE_PUBLICATION,
    Cap.MODERATION_REJECT_PUBLICATION,
    Cap.CAMPAIGN_VIEW_ANY,
    Cap.CAMPAIGN_SUSPEND,
    Cap.INTRO_VIEW_ANY,
    Cap.RULES_RUN,
    # Deliberately absent: every capability that moves or releases money.
    # A moderator can suspend a campaign but can never approve, execute or
    # refund a payment. See docs/RBAC.md.
}

_ADMIN: frozenset[str] = _MODERATOR | {
    Cap.STARTUP_EDIT_ANY,
    Cap.CAMPAIGN_APPROVE,
    Cap.CONTRIBUTION_VIEW_ANY,
    Cap.CONTRIBUTION_REFUND,
    Cap.DISBURSEMENT_APPROVE,
    Cap.DISBURSEMENT_EXECUTE,
    Cap.USER_LIST,
    Cap.USER_SUSPEND,
    Cap.SECURITY_IP_ALLOWLIST_VIEW,
    Cap.SECURITY_IP_BLOCK_MANAGE,
    Cap.SECURITY_AUDIT_READ,
}

_SUPERADMIN: frozenset[str] = _ADMIN | {
    Cap.USER_ROLE_ASSIGN,
    Cap.CONSOLE_USER_CREATE,
    Cap.SECURITY_IP_ALLOWLIST_MANAGE,
    Cap.SYSTEM_CONFIG,
}

ROLE_CAPABILITIES: dict[str, frozenset[str]] = {
    Role.SUPERADMIN.value: _SUPERADMIN,
    Role.ADMIN.value: _ADMIN,
    Role.MODERATOR.value: _MODERATOR,
    Role.INVESTOR.value: _INVESTOR,
    Role.STARTUP.value: _STARTUP,
}

#: Capabilities that release or move money. Asserted against the moderator role
#: in tests so a future edit cannot quietly hand a moderator the treasury.
MONEY_CAPABILITIES: frozenset[str] = frozenset(
    {
        Cap.DISBURSEMENT_APPROVE,
        Cap.DISBURSEMENT_EXECUTE,
        Cap.CONTRIBUTION_REFUND,
    }
)


def capabilities_for(role: str | None) -> frozenset[str]:
    """Return the capability set for a role, or an empty set for None/unknown."""
    if not role:
        return frozenset()
    return ROLE_CAPABILITIES.get(str(role), frozenset())


def role_has(role: str | None, capability: str) -> bool:
    return capability in capabilities_for(role)
