"""
Organisation lifecycle services.

Everything that creates, changes or ends an organisation goes through here
rather than through a serializer, because each operation spans both planes —
a registry row in `public` and a schema full of tables next to it — and a
partial result is worse than a failure. A registry row with no schema is an
organisation whose members see errors; a schema with no registry row is a
customer's data that nothing points at.

All of it is idempotent. Provisioning is retried by hand more often than
anyone plans for, and "run it again" has to be safe.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from . import schemas
from .models import (
    Invitation,
    LegalForm,
    Membership,
    MembershipStatus,
    Organisation,
    OrganisationKind,
    OrganisationStatus,
    schema_name_for,
)

logger = logging.getLogger("jebena.security")

INVITATION_TTL_DAYS = 14


class OrganisationError(Exception):
    """A lifecycle operation that the caller can be told about verbatim."""


# ---------------------------------------------------------------------------
# Creation
# ---------------------------------------------------------------------------
@transaction.atomic
def create_organisation(
    *,
    name: str,
    kind: str = OrganisationKind.STARTUP,
    created_by=None,
    legal_form: str = LegalForm.NOT_INCORPORATED,
    legal_name: str = "",
    contact_email: str = "",
    **extra,
) -> Organisation:
    """
    Register an organisation and provision its private schema.

    Atomic across both planes. `CREATE SCHEMA` is transactional in Postgres — a
    rollback removes the schema along with the registry row — which is the whole
    reason this can be one transaction rather than a saga with compensations.

    The creator becomes a founding member immediately. An organisation with no
    members is unreachable: nobody can select it as a context, so nobody can
    invite anyone into it.
    """
    name = (name or "").strip()
    if not name:
        raise OrganisationError("An organisation needs a name.")

    org = Organisation(
        name=name,
        kind=kind,
        created_by=created_by,
        legal_form=legal_form,
        legal_name=legal_name.strip(),
        contact_email=contact_email.strip().lower(),
        status=OrganisationStatus.PROVISIONING,
        **extra,
    )
    org.slug = org._unique_slug()
    org.schema_name = _unique_schema_name(org.slug)
    org.full_clean(exclude=["schema_name", "slug"])
    org.save()

    result = schemas.provision(org.schema_name)
    org.schema_provisioned_at = timezone.now()
    org.status = OrganisationStatus.ACTIVE
    org.save(update_fields=["schema_provisioned_at", "status", "updated_at"])

    if created_by is not None:
        Membership.objects.get_or_create(
            organisation=org,
            account=created_by,
            defaults={
                "status": MembershipStatus.ACTIVE,
                "is_founding_member": True,
                "job_title": "Founder",
            },
        )

    logger.info(
        "created organisation %s (%s) schema=%s tables=%d",
        org.slug, org.id, org.schema_name, len(result["created_tables"]),
    )
    return org


def _unique_schema_name(slug: str) -> str:
    """
    A schema name no other organisation holds and Postgres does not already use.

    The uniqueness constraint on the column would catch a collision, but the
    error it raises arrives after `CREATE SCHEMA` has already been attempted on
    a name that may belong to a live tenant. Checking first is cheap.
    """
    base = schema_name_for(slug)
    candidate, suffix = base, 2
    while (
        Organisation.objects.filter(schema_name=candidate).exists()
        or schemas.schema_exists(candidate)
    ):
        candidate = f"{base[:50]}_{suffix}"
        suffix += 1
    return candidate


def sync_all_workspaces() -> list[dict]:
    """
    Replay workspace DDL across every organisation.

    Run after any deployment that adds or changes a model in `workspace.py`.
    Without it, organisations created before the deploy lack the new table while
    organisations created after it have it, and the resulting bug reports look
    random.
    """
    results = []
    for org in Organisation.objects.live().order_by("created_at"):
        try:
            results.append(schemas.provision(org.schema_name))
        except Exception:
            logger.exception("workspace sync failed for %s", org.schema_name)
            results.append({"schema": org.schema_name, "error": True})
    return results


# ---------------------------------------------------------------------------
# Membership
# ---------------------------------------------------------------------------
@transaction.atomic
def add_member(*, organisation: Organisation, account, job_title: str = "", invited_by=None) -> Membership:
    """Idempotent: re-adding a current member returns the existing membership."""
    membership, created = Membership.objects.select_for_update().get_or_create(
        organisation=organisation,
        account=account,
        defaults={
            "status": MembershipStatus.ACTIVE,
            "job_title": job_title,
            "invited_by": invited_by,
        },
    )
    if not created and not membership.is_current:
        # Re-admitting someone who left: clear the end state rather than
        # creating a second row, so the history stays on one record.
        membership.status = MembershipStatus.ACTIVE
        membership.ended_at = None
        membership.end_reason = ""
        membership.joined_at = timezone.now()
        membership.save(update_fields=["status", "ended_at", "end_reason", "joined_at"])
    return membership


@transaction.atomic
def end_membership(*, organisation: Organisation, account, reason: str, removed: bool = True) -> Membership:
    """
    Remove someone from an organisation, refusing to strand it.

    The last member who can administer an organisation cannot be removed. The
    count is taken under a row lock, because two concurrent removals each
    seeing "there are two admins" would otherwise leave zero.
    """
    from apps.authorisation.services import accounts_with_permission

    membership = (
        Membership.objects.select_for_update()
        .filter(organisation=organisation, account=account)
        .first()
    )
    if membership is None or not membership.is_current:
        raise OrganisationError("That account is not a current member.")

    admins = accounts_with_permission(
        organisation=organisation, permission_code="organisation.member.remove", lock=True
    )
    if account.pk in admins and len(admins) <= 1:
        raise OrganisationError(
            "This is the only member who can manage the organisation. Grant "
            "member management to somebody else before removing them."
        )

    membership.status = MembershipStatus.REMOVED if removed else MembershipStatus.LEFT
    membership.ended_at = timezone.now()
    membership.end_reason = reason[:255]
    membership.save(update_fields=["status", "ended_at", "end_reason"])

    # Role assignments follow the membership out. Leaving them behind would mean
    # a re-admitted member silently regains permissions granted years earlier.
    from apps.authorisation.models import RoleAssignment

    RoleAssignment.objects.filter(
        organisation=organisation, account=account, revoked_at__isnull=True
    ).update(revoked_at=timezone.now(), revoke_reason="membership ended")
    return membership


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------
def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@transaction.atomic
def create_invitation(
    *, organisation: Organisation, email: str, role_ids: list[str], invited_by, message: str = ""
) -> tuple[Invitation, str]:
    """
    Offer membership. Returns the invitation and the raw token, once.

    The raw token is never stored — only its SHA-256 — so this return value is
    the sole opportunity to send it. The roles are validated here, at send time,
    against what the inviter may themselves grant: checking at accept time would
    let a since-demoted inviter's outstanding invitations still escalate.
    """
    from apps.authorisation.services import assert_can_grant_roles

    email = (email or "").strip().lower()
    if not email:
        raise OrganisationError("An invitation needs an email address.")

    assert_can_grant_roles(actor=invited_by, organisation=organisation, role_ids=role_ids)

    if Membership.objects.filter(
        organisation=organisation, account__email=email, status=MembershipStatus.ACTIVE
    ).exists():
        raise OrganisationError("That person is already a member.")

    Invitation.objects.filter(
        organisation=organisation, email=email, accepted_at__isnull=True, revoked_at__isnull=True
    ).update(revoked_at=timezone.now())

    raw = secrets.token_urlsafe(32)
    invitation = Invitation.objects.create(
        organisation=organisation,
        email=email,
        token_hash=_hash_token(raw),
        role_ids=list(role_ids),
        message=message[:1000],
        invited_by=invited_by,
        expires_at=timezone.now() + timedelta(days=INVITATION_TTL_DAYS),
    )
    return invitation, raw


@transaction.atomic
def accept_invitation(*, raw_token: str, account) -> Membership:
    """
    Redeem an invitation for the account that holds it.

    The email on the invitation must match the accepting account. Without that
    check an intercepted link would let anyone join, and the invitation is
    delivered by email — a channel the platform does not control.
    """
    invitation = (
        Invitation.objects.select_for_update()
        .filter(token_hash=_hash_token(raw_token))
        .select_related("organisation")
        .first()
    )
    if invitation is None or not invitation.is_open:
        raise OrganisationError("That invitation is not valid any more.")
    if invitation.email != account.email.lower():
        raise OrganisationError("This invitation was sent to a different email address.")
    if not invitation.organisation.is_live:
        raise OrganisationError("That organisation is not accepting members.")

    membership = add_member(
        organisation=invitation.organisation,
        account=account,
        invited_by=invitation.invited_by,
    )

    from apps.authorisation.services import grant_role

    for role_id in invitation.role_ids:
        grant_role(
            organisation=invitation.organisation,
            account=account,
            role_id=role_id,
            granted_by=invitation.invited_by,
            reason="invitation accepted",
        )

    invitation.accepted_at = timezone.now()
    invitation.accepted_by = account
    invitation.save(update_fields=["accepted_at", "accepted_by"])
    return membership


# ---------------------------------------------------------------------------
# Suspension and closure
# ---------------------------------------------------------------------------
@transaction.atomic
def suspend_organisation(*, organisation: Organisation, reason: str, actor) -> Organisation:
    """
    Stop an organisation's outward-facing activity, keeping its data intact.

    Members retain read access to their own workspace so they can export. That
    is deliberate: suspension is an enforcement action, not a data seizure, and
    a suspended organisation that cannot retrieve its own documents has no way
    to answer whatever prompted the suspension.
    """
    organisation.status = OrganisationStatus.SUSPENDED
    organisation.suspended_at = timezone.now()
    organisation.suspension_reason = (reason or "")[:255]
    organisation.save(update_fields=["status", "suspended_at", "suspension_reason", "updated_at"])
    logger.warning(
        "organisation %s suspended by %s: %s", organisation.slug, getattr(actor, "pk", None), reason
    )
    return organisation


@transaction.atomic
def close_organisation(*, organisation: Organisation, reason: str, actor) -> Organisation:
    """
    Close an organisation at its own request.

    The private schema is *not* dropped here. Retention obligations outlive the
    customer relationship, and a schema dropped at the moment of closure takes
    the evidence of what happened with it. The retention job drops it once the
    clock has run; until then the data is unreachable through the application
    because there is no live membership to select the context.
    """
    organisation.status = OrganisationStatus.CLOSED
    organisation.deleted_at = timezone.now()
    organisation.suspension_reason = (reason or "")[:255]
    organisation.save(update_fields=["status", "deleted_at", "suspension_reason", "updated_at"])

    Membership.objects.filter(organisation=organisation, ended_at__isnull=True).update(
        status=MembershipStatus.REMOVED, ended_at=timezone.now(), end_reason="organisation closed"
    )
    logger.warning("organisation %s closed by %s", organisation.slug, getattr(actor, "pk", None))
    return organisation
