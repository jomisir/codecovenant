"""
Organisations — the shared control plane's registry of tenants.

TWO-PLANE MODEL
---------------
Every organisation exists in two places at once, and the split is deliberate:

  Control plane (this app, `public` schema)
      The organisation's *existence*: its name, its legal status, who belongs to
      it, what has been claimed about it and what has been verified. This plane
      is queried across organisations — the marketplace, the admin console and
      the matching engine all read it — so it holds only what an organisation
      has agreed to expose plus what the platform needs to govern it.

  Private plane (one Postgres schema per organisation)
      The organisation's *workspace*: drafts, internal notes, uploaded working
      documents, deal-room material. Never queried across organisations. A bug
      in a filter cannot leak it, because the rows are not in the same schema —
      see `schemas.py`.

  Restricted plane (`apps.compliance`-owned tables, separate grants)
      Identity documents, payment identifiers, sanctions results. Reachable only
      through a permission the catalogue marks `sensitive` and never joined to
      marketplace queries.

The registry row is the anchor: `Organisation.schema_name` is the only pointer
from the control plane into a private schema, and it is immutable once set.

PRE-INCORPORATION
-----------------
An organisation may be registered before it legally exists. Ethiopian founders
routinely build for months before incorporating, and forcing a trade licence
number at signup would exclude exactly the cohort this platform is for. Such an
organisation gets a real tenant, a real workspace and real members; what it does
not get is any capability the catalogue gates behind an incorporation claim —
publishing to the marketplace, receiving introductions, or running a campaign.
The gate lives in the verification claims (apps.verification), not in a boolean
here, so that "which requirement is missing" is always answerable.
"""

from __future__ import annotations

import re
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class OrganisationKind(models.TextChoices):
    """
    What sort of party this is.

    This is *not* an authorisation input. A startup organisation and an investor
    firm receive their capabilities from roles assigned inside them, not from
    this field. It exists so the marketplace can present the right surfaces and
    so onboarding can ask the right questions.
    """

    STARTUP = "startup", "Startup"
    INVESTOR_FIRM = "investor_firm", "Investor firm"
    SYNDICATE = "syndicate", "Syndicate"
    SERVICE_PROVIDER = "service_provider", "Service provider"
    ADMINISTRATION = "administration", "Platform administration"


class OrganisationStatus(models.TextChoices):
    # Registered, workspace provisioned, nothing verified yet.
    PROVISIONING = "provisioning", "Provisioning"
    ACTIVE = "active", "Active"
    # Suspended by an administrator: members keep read access to their own
    # workspace so they can export, but every outward-facing capability stops.
    SUSPENDED = "suspended", "Suspended"
    # Closed by the organisation itself. Retention clock starts.
    CLOSED = "closed", "Closed"


class LegalForm(models.TextChoices):
    """Ethiopian legal forms, plus the honest 'not yet' option."""

    NOT_INCORPORATED = "not_incorporated", "Not yet incorporated"
    SOLE_PROPRIETOR = "sole_proprietor", "Sole proprietorship"
    PLC = "plc", "Private limited company (PLC)"
    SHARE_COMPANY = "share_company", "Share company (S.C.)"
    PARTNERSHIP = "partnership", "Partnership"
    COOPERATIVE = "cooperative", "Cooperative society"
    NGO = "ngo", "Non-governmental organisation"
    FOREIGN_BRANCH = "foreign_branch", "Branch of a foreign company"


_SCHEMA_NAME_RE = re.compile(r"^org_[a-z0-9_]{4,54}$")

# Postgres schemas that must never be handed to a tenant.
RESERVED_SCHEMA_NAMES = frozenset(
    {"public", "pg_catalog", "information_schema", "pg_toast", "pg_temp"}
)


def validate_schema_name(value: str) -> None:
    """
    Guard the one string that gets interpolated into DDL.

    `schemas.py` cannot parameterise a schema name — Postgres has no bind
    parameter for an identifier — so the safety has to come from the value
    itself never being anything but `org_` plus lowercase alphanumerics. This
    validator runs on the model field, and `schemas.py` asserts it again at the
    point of use rather than trusting that it was called.
    """
    if value in RESERVED_SCHEMA_NAMES:
        raise ValidationError(f"{value!r} is a reserved Postgres schema.")
    if not _SCHEMA_NAME_RE.match(value):
        raise ValidationError(
            "A schema name must be 'org_' followed by 4-54 lowercase letters, "
            f"digits or underscores. Got {value!r}."
        )


class OrganisationQuerySet(models.QuerySet):
    def live(self):
        return self.filter(deleted_at__isnull=True)

    def active(self):
        return self.live().filter(status=OrganisationStatus.ACTIVE)

    def for_account(self, account):
        """Organisations this account currently belongs to."""
        if not account or not getattr(account, "is_authenticated", False):
            return self.none()
        return self.live().filter(
            memberships__account=account,
            memberships__status=MembershipStatus.ACTIVE,
        )


class Organisation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # -- public identity ----------------------------------------------------
    name = models.CharField(max_length=180)
    name_am = models.CharField(max_length=180, blank=True, verbose_name="Name (Amharic)")
    slug = models.SlugField(max_length=200, unique=True)
    kind = models.CharField(
        max_length=20, choices=OrganisationKind.choices, default=OrganisationKind.STARTUP
    )
    status = models.CharField(
        max_length=14, choices=OrganisationStatus.choices,
        default=OrganisationStatus.PROVISIONING,
    )

    # -- the pointer into the private plane ---------------------------------
    # Immutable after creation: see save(). Changing it would orphan a schema
    # full of a customer's data with no way back to it.
    schema_name = models.CharField(
        max_length=58, unique=True, validators=[validate_schema_name], editable=False
    )
    schema_provisioned_at = models.DateTimeField(null=True, blank=True, editable=False)

    # -- legal identity -----------------------------------------------------
    # Deliberately nullable. These are *claims* until a verification claim in
    # apps.verification says otherwise; nothing branches on them being present.
    legal_form = models.CharField(
        max_length=20, choices=LegalForm.choices, default=LegalForm.NOT_INCORPORATED
    )
    legal_name = models.CharField(max_length=220, blank=True)
    tin = models.CharField(max_length=20, blank=True, verbose_name="TIN")
    trade_licence_number = models.CharField(max_length=60, blank=True)
    incorporated_on = models.DateField(null=True, blank=True)
    registered_region = models.CharField(max_length=60, blank=True)
    registered_city = models.CharField(max_length=80, blank=True)

    # -- contact ------------------------------------------------------------
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    website = models.URLField(blank=True)

    # -- lifecycle ----------------------------------------------------------
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="organisations_created",
    )
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = OrganisationQuerySet.as_manager()

    class Meta:
        db_table = "org_organisation"
        ordering = ["name"]
        indexes = [
            models.Index(fields=["status", "kind"]),
            models.Index(fields=["kind", "created_at"]),
        ]
        constraints = [
            # An organisation claiming a legal form other than "not yet" must
            # carry the name it was incorporated under. The number and date are
            # not required here because they are verified separately and a
            # founder may legitimately know one before the other.
            models.CheckConstraint(
                condition=models.Q(legal_form=LegalForm.NOT_INCORPORATED)
                | ~models.Q(legal_name=""),
                name="org_incorporated_has_legal_name",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def clean(self):
        if self.legal_form != LegalForm.NOT_INCORPORATED and not self.legal_name.strip():
            raise ValidationError(
                {"legal_name": "An incorporated organisation must give its registered name."}
            )

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = self._unique_slug()
        if not self.schema_name:
            self.schema_name = schema_name_for(self.slug)
        validate_schema_name(self.schema_name)

        if not self._state.adding:
            # Immutability of the schema pointer, checked against the database
            # rather than against a cached attribute, so it holds even when the
            # instance was constructed by hand.
            stored = (
                Organisation.objects.filter(pk=self.pk)
                .values_list("schema_name", flat=True)
                .first()
            )
            if stored and stored != self.schema_name:
                raise RuntimeError(
                    "Organisation.schema_name is immutable. Changing it would "
                    f"orphan the schema {stored!r} and everything in it."
                )
        super().save(*args, **kwargs)

    def _unique_slug(self) -> str:
        base = slugify(self.name) or "org"
        slug, suffix = base, 2
        while Organisation.objects.filter(slug=slug).exclude(pk=self.pk).exists():
            slug = f"{base}-{suffix}"
            suffix += 1
        return slug

    # -- derived state ------------------------------------------------------
    @property
    def is_live(self) -> bool:
        return self.status == OrganisationStatus.ACTIVE and self.deleted_at is None

    @property
    def is_incorporated_claim(self) -> bool:
        """
        Whether the organisation *says* it is incorporated.

        Read this only for presentation. Anything that gates a capability must
        read a verification claim, because this field is self-asserted.
        """
        return self.legal_form != LegalForm.NOT_INCORPORATED


def schema_name_for(slug: str) -> str:
    """
    Derive a legal Postgres schema identifier from a slug.

    Hyphens become underscores; anything else outside `[a-z0-9_]` is dropped.
    A short slug is padded from a uuid4 so the result always clears the
    four-character minimum, and the whole thing is truncated to fit Postgres's
    63-byte identifier limit with room for the `org_` prefix.
    """
    cleaned = re.sub(r"[^a-z0-9_]", "", slugify(slug).replace("-", "_"))
    if len(cleaned) < 4:
        cleaned = f"{cleaned}{uuid.uuid4().hex}"[:12]
    return f"org_{cleaned[:54]}"


# ---------------------------------------------------------------------------
# Membership
# ---------------------------------------------------------------------------
class MembershipStatus(models.TextChoices):
    INVITED = "invited", "Invited"
    ACTIVE = "active", "Active"
    SUSPENDED = "suspended", "Suspended"
    LEFT = "left", "Left"
    REMOVED = "removed", "Removed"


class Membership(models.Model):
    """
    An account's standing inside one organisation.

    Note what is *not* here: no role, no permission, no `is_admin`. Membership
    answers "may this account select this organisation as its context"; what it
    may then do is answered entirely by `apps.authorisation` role assignments.
    Keeping the two apart is what lets an organisation define its own roles
    without the membership table growing a column per idea.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        Organisation, on_delete=models.CASCADE, related_name="memberships"
    )
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="org_memberships"
    )
    status = models.CharField(
        max_length=10, choices=MembershipStatus.choices, default=MembershipStatus.ACTIVE
    )
    job_title = models.CharField(max_length=120, blank=True)

    # The last member who can administer an organisation cannot be removed —
    # enforced in services.py, where the count can be taken under a lock.
    is_founding_member = models.BooleanField(default=False)

    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    joined_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)
    end_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "org_membership"
        constraints = [
            models.UniqueConstraint(
                fields=["organisation", "account"], name="uniq_org_account_membership"
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["invited", "active", "suspended"], ended_at__isnull=True)
                | models.Q(status__in=["left", "removed"], ended_at__isnull=False),
                name="org_membership_end_state_consistent",
            ),
        ]
        indexes = [
            models.Index(fields=["account", "status"]),
            models.Index(fields=["organisation", "status"]),
        ]

    def __str__(self) -> str:
        return f"{self.account_id} in {self.organisation_id} ({self.status})"

    @property
    def is_current(self) -> bool:
        return self.status == MembershipStatus.ACTIVE and self.ended_at is None


class Invitation(models.Model):
    """
    An offer of membership, addressed to an email that may not have an account.

    The token is stored hashed. An invitation email is a bearer credential; a
    database read should not be enough to accept invitations as someone else.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        Organisation, on_delete=models.CASCADE, related_name="invitations"
    )
    email = models.EmailField()
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    # Roles the invitee will hold on acceptance. Validated against the catalogue
    # and against the inviter's own grants at send time, not at accept time —
    # an inviter must not be able to escalate by inviting.
    role_ids = models.JSONField(default=list, blank=True)
    message = models.TextField(blank=True, max_length=1000)

    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True, blank=True)
    accepted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "org_invitation"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["email", "accepted_at"])]

    def __str__(self) -> str:
        return f"invite {self.email} -> {self.organisation_id}"

    @property
    def is_open(self) -> bool:
        return (
            self.accepted_at is None
            and self.revoked_at is None
            and self.expires_at > timezone.now()
        )


# Workspace (private-plane) models are defined in `workspace.py` and must be
# imported for Django's app registry to see them. The import sits at the end of
# this module, after everything `schemas.py` needs from it exists, so the cycle
# models -> workspace -> schemas -> models resolves.
from . import workspace  # noqa: E402,F401  (import for side effects)
