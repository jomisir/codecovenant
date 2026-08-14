"""
Authorisation — dynamic roles built from a fixed catalogue.

THE DIVISION
------------
    Code decides what *can* exist.        catalog.py — a permission cannot be
                                          invented at runtime, only chosen.

    Administrators decide who *gets* it.  This module — roles, teams and
                                          assignments are rows, created through
                                          the UI, with no deployment involved.

That line is the whole design. A system where permissions are rows lets an
attacker with database access mint a capability the code never anticipated; a
system where roles are hard-coded means every new team structure is a release.
Catalogue-in-code plus roles-in-data gets both properties: the set of possible
powers is fixed and reviewable, and the org chart is editable at 2am.

WHAT A GRANT IS
---------------
A grant is never "this account has this permission". It is always:

    account × role × scope × window × context-kind

Losing any of those loses a real guarantee. Without scope, a moderator who
should see one queue sees all of them. Without a window, a contractor's access
outlives the contract. Without context-kind, permissions granted for admin work
leak into the same person's founder session — which is exactly the failure the
one-account-many-contexts model exists to prevent.

RESOLUTION
----------
`context.py` turns a request into an `ActorContext` and answers `.can(code)`.
Nothing outside that module should assemble permissions by hand, and nothing at
all should read a role *name* to make a decision — names are labels chosen by
customers, and `if role.name == "Admin"` is how a customer renaming a role
becomes a privilege escalation.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from . import catalog


class RoleKind(models.TextChoices):
    """Where a role may be assigned."""

    # Defined by an organisation, assignable only inside that organisation.
    ORGANISATION = "organisation", "Organisation role"
    # Defined by the platform administration, assignable only in an
    # administration context.
    ADMIN = "admin", "Administration role"
    # Shipped by the platform as a starting point. Copied into an organisation
    # on creation; the copy is editable, the template is not.
    TEMPLATE = "template", "System template"
    # Attached to the personal context. Not organisation-scoped.
    PERSONAL = "personal", "Personal role"


class Role(models.Model):
    """
    A named bundle of catalogue permissions.

    Created through the UI by whoever holds `organisation.role.create` (inside a
    tenant) or `admin.role.create` (in administration). The permissions it may
    contain are validated against the catalogue on every save, so a role can
    never drift to include a code that no longer exists — a stale grant that
    resolves to nothing is a silent failure, and this makes it a loud one.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=16, choices=RoleKind.choices)
    organisation = models.ForeignKey(
        "organisations.Organisation", null=True, blank=True, on_delete=models.CASCADE,
        related_name="roles",
    )
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)

    # The grant itself: a list of catalogue codes.
    permission_codes = models.JSONField(default=list)

    # A system role cannot be edited or deleted by customers. Used for the
    # bootstrap administration roles and for the founder role every new
    # organisation receives, so an organisation cannot lock itself out by
    # deleting the only role that can manage roles.
    is_system = models.BooleanField(default=False)
    # A role that must never be left with zero holders inside its organisation.
    is_last_resort = models.BooleanField(default=False)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="roles_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "authz_role"
        ordering = ["kind", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organisation", "name"],
                condition=models.Q(archived_at__isnull=True),
                name="uniq_role_name_per_org",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(kind="organisation", organisation__isnull=False)
                    | models.Q(kind__in=["admin", "template", "personal"], organisation__isnull=True)
                ),
                name="authz_role_org_matches_kind",
            ),
        ]
        indexes = [models.Index(fields=["kind", "archived_at"])]

    def __str__(self) -> str:
        return f"{self.name} ({self.kind})"

    def clean(self):
        unknown = [c for c in self.permission_codes if not catalog.exists(c)]
        if unknown:
            raise ValidationError(
                {"permission_codes": f"Not in the permission catalogue: {', '.join(sorted(unknown))}"}
            )
        if self.kind == RoleKind.ORGANISATION:
            # An organisation role may only hold organisation- or personal-scope
            # permissions. Without this an organisation admin could build a role
            # containing `admin.user.suspend` and hand it to themselves.
            forbidden = [c for c in self.permission_codes if c.startswith("admin.")]
            if forbidden:
                raise ValidationError(
                    {"permission_codes":
                        "An organisation role cannot contain administration permissions: "
                        + ", ".join(sorted(forbidden))}
                )

    def save(self, *args, **kwargs):
        self.permission_codes = sorted(set(self.permission_codes or []))
        self.clean()
        super().save(*args, **kwargs)

    @property
    def is_live(self) -> bool:
        return self.archived_at is None

    @property
    def highest_risk(self) -> str:
        risks = [catalog.get(c).risk for c in self.permission_codes if catalog.exists(c)]
        return max(risks, key=catalog._risk_order).value if risks else catalog.Risk.LOW.value

    def effective_access(self) -> dict:
        """Human-readable preview of what this role grants. Shown before saving."""
        return catalog.describe(self.permission_codes)


class Team(models.Model):
    """
    A named group that holds roles, so people can be moved without re-granting.

    The administration is organised entirely this way — moderation, customer
    service, compliance, identity, payments, risk and audit are teams, each with
    its own roles and its own queues. An organisation may use teams too, and
    most will not; a five-person startup does not need one, and the model does
    not make them have one.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organisation = models.ForeignKey(
        "organisations.Organisation", null=True, blank=True, on_delete=models.CASCADE,
        related_name="teams",
    )
    key = models.SlugField(max_length=48)
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True)
    roles = models.ManyToManyField(Role, blank=True, related_name="teams")
    # Queues this team is responsible for. Used as the scope value when a
    # permission is granted with ScopeType.QUEUE.
    queue_keys = models.JSONField(default=list, blank=True)
    is_system = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "authz_team"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["organisation", "key"], name="uniq_team_key_per_org"
            ),
        ]

    def __str__(self) -> str:
        return self.name


class TeamMembership(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name="members")
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="authz_team_memberships"
    )
    is_lead = models.BooleanField(default=False)
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    joined_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "authz_team_membership"
        constraints = [
            models.UniqueConstraint(
                fields=["team", "account"],
                condition=models.Q(ended_at__isnull=True),
                name="uniq_live_team_membership",
            ),
        ]
        indexes = [models.Index(fields=["account", "ended_at"])]

    def __str__(self) -> str:
        return f"{self.account_id} in {self.team_id}"


class RoleAssignment(models.Model):
    """
    One account holding one role, in one context, within one scope, for a window.

    Time-bounded by default for anything the catalogue marks high-risk: see
    `services.grant_role`, which refuses an open-ended grant of a protected
    permission. Access that never expires is access nobody remembers to remove.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="role_assignments"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    # Null for administration and personal roles.
    organisation = models.ForeignKey(
        "organisations.Organisation", null=True, blank=True, on_delete=models.CASCADE,
        related_name="role_assignments",
    )
    # Granted via a team rather than directly. Kept as a pointer so that
    # removing someone from a team removes the access in one step.
    via_team = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.CASCADE, related_name="derived_assignments"
    )

    # -- scope --------------------------------------------------------------
    # Narrows the grant. `scope_type` must be one the permission allows; the
    # check is in services.grant_role, against the catalogue.
    scope_type = models.CharField(max_length=16, default=catalog.ScopeType.ORGANISATION.value)
    # Meaning depends on scope_type: a queue key, a region code, a campaign id,
    # a record type. Empty for GLOBAL, ASSIGNED and SELF, which need no value.
    scope_value = models.CharField(max_length=120, blank=True)

    # -- window -------------------------------------------------------------
    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoke_reason = models.CharField(max_length=255, blank=True)

    # -- provenance ---------------------------------------------------------
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="role_grants_made",
    )
    grant_reason = models.CharField(max_length=255, blank=True)
    # Set when the grant needed a second approver — see administration.Approval.
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="role_grants_approved",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "authz_role_assignment"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["account", "revoked_at"]),
            models.Index(fields=["organisation", "revoked_at"]),
            models.Index(fields=["role", "revoked_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["account", "role", "organisation", "scope_type", "scope_value"],
                condition=models.Q(revoked_at__isnull=True),
                name="uniq_live_role_assignment",
            ),
            models.CheckConstraint(
                condition=models.Q(ends_at__isnull=True) | models.Q(ends_at__gt=models.F("starts_at")),
                name="authz_assignment_window_ordered",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.account_id} -> {self.role_id} [{self.scope_type}:{self.scope_value}]"

    def is_live(self, at=None) -> bool:
        at = at or timezone.now()
        if self.revoked_at is not None:
            return False
        if self.starts_at > at:
            return False
        return self.ends_at is None or self.ends_at > at


class ElevationReason(models.TextChoices):
    INCIDENT = "incident", "Live incident"
    REGULATOR = "regulator", "Regulatory or law-enforcement request"
    DATA_FIX = "data_fix", "Data correction"
    RECOVERY = "recovery", "Account or organisation recovery"


class Elevation(models.Model):
    """
    Break-glass: temporary access granted for a stated reason, watched closely.

    Break-glass exists because the alternative is worse. Denying it entirely
    means that during a real incident somebody uses a shared superadmin login,
    or connects to the database directly — both of which produce no usable
    trail. Making it a first-class, noisy, expiring, reason-bearing object means
    the emergency path is the audited path.

    Four properties, all of them load-bearing:
      * It expires on a clock, not on someone remembering.
      * It cannot be self-approved — `services.activate_elevation` requires a
        second account, and refuses if the requester and approver match.
      * It is announced: activation writes a critical audit entry and notifies
        the audit team, who are deliberately not able to grant it themselves.
      * Everything done under it is tagged with the elevation id, so the review
        afterwards is a query rather than an archaeology exercise.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="elevations"
    )
    permission_codes = models.JSONField(default=list)
    reason_kind = models.CharField(max_length=16, choices=ElevationReason.choices)
    justification = models.TextField(max_length=2000)
    # Free-text pointer to the incident or request that prompted this.
    reference = models.CharField(max_length=120, blank=True)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="elevations_requested"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="elevations_approved",
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    activated_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_reason = models.CharField(max_length=255, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="elevations_reviewed",
    )
    review_note = models.TextField(blank=True)

    class Meta:
        db_table = "authz_elevation"
        ordering = ["-requested_at"]
        indexes = [models.Index(fields=["account", "closed_at"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(activated_at__isnull=True) | models.Q(expires_at__isnull=False),
                name="authz_elevation_active_has_expiry",
            ),
        ]

    def __str__(self) -> str:
        return f"elevation {self.id} for {self.account_id}"

    def is_live(self, at=None) -> bool:
        at = at or timezone.now()
        return (
            self.activated_at is not None
            and self.closed_at is None
            and self.expires_at is not None
            and self.expires_at > at
        )


class SeparationRule(models.Model):
    """
    Two permissions one account may not hold at once.

    Encodes separation of duties as data rather than as a comment in a runbook:
    whoever requests a refund may not approve it, whoever reviews an identity
    may not also approve the payout that depends on it, and nobody who can grant
    administration roles may also be the one who reads the audit log about it.

    Checked on grant. It is not checked on every request, deliberately — a
    conflict that already exists must be visible as a standing violation to be
    cleaned up, not silently suppressed at read time so that nobody notices.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    left_code = models.CharField(max_length=64)
    right_code = models.CharField(max_length=64)
    rationale = models.CharField(max_length=300)
    # A rule that can be overridden by a superadmin with a reason, versus one
    # that cannot be overridden at all.
    hard = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "authz_separation_rule"
        constraints = [
            models.UniqueConstraint(fields=["left_code", "right_code"], name="uniq_separation_pair"),
            models.CheckConstraint(
                condition=~models.Q(left_code=models.F("right_code")),
                name="authz_separation_distinct_codes",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.left_code} ⊥ {self.right_code}"

    def clean(self):
        for code in (self.left_code, self.right_code):
            if not catalog.exists(code):
                raise ValidationError(f"{code} is not in the permission catalogue.")
