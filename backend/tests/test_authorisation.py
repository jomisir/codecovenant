"""
Negative authorisation tests.

These are the tests that matter. "An administrator can administer" passing tells
you almost nothing; "a founder cannot read another organisation's workspace",
"nobody can grant themselves a permission they lack", and "the audit log cannot
be edited" are the properties the whole design exists to provide, and each one
is a single careless refactor away from silently disappearing.

Every test here asserts something is REFUSED. If one starts passing for the
wrong reason — because the code path it exercises no longer exists, say — the
positive tests in TestPositivePathsStillWork are the tripwire.
"""

from __future__ import annotations

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from apps.administration import bootstrap as admin_bootstrap
from apps.audit.models import AuditEvent
from apps.audit.services import record
from apps.authorisation import catalog
from apps.authorisation.context import resolve
from apps.authorisation.models import Role, RoleAssignment, RoleKind, SeparationRule
from apps.authorisation.services import (
    AuthorisationError,
    activate_elevation,
    create_role,
    grant_role,
    request_elevation,
    revoke_role,
)
from apps.identity.models import ConsentGrant, ConsentPurpose, ContextKind
from apps.organisations import schemas, services as org_services
from apps.organisations.models import Membership, MembershipStatus, Organisation
from apps.organisations.workspace import WorkspaceNote
from apps.verification import requirements
from apps.verification.models import ClaimStatus, ClaimSubject, ClaimType, VerificationClaim

User = get_user_model()


def make_account(email: str) -> "User":
    return User.objects.create_user(email=email, password="a-long-enough-password", full_name=email)


class TenantIsolationTests(TestCase):
    """The boundary that a filter bug must not be able to cross."""

    @classmethod
    def setUpTestData(cls):
        cls.amina = make_account("amina@abol.et")
        cls.dawit = make_account("dawit@rival.et")
        cls.abol = org_services.create_organisation(name="Abol Coffee", created_by=cls.amina)
        cls.rival = org_services.create_organisation(name="Rival Roasters", created_by=cls.dawit)

    def test_requesting_another_organisation_resolves_to_no_access(self):
        """
        The client asks to act for an organisation it does not belong to.

        This is the single most important test in the file. The request is not
        an error — an attacker learns nothing from a 500 — it simply resolves
        to a personal context with no organisation and no grants.
        """
        ctx = resolve(
            self.amina,
            requested_context={"kind": ContextKind.ORGANISATION, "organisation_id": self.rival.id},
        )
        self.assertIsNone(ctx.organisation)
        self.assertEqual(ctx.kind, ContextKind.PERSONAL)
        self.assertIn("no live membership", ctx.rejected_request)
        self.assertFalse(ctx.can("organisation.edit"))

    def test_ended_membership_stops_working_immediately(self):
        """
        Not "at token expiry" — immediately.

        Access is re-derived from the database on every request, so removing
        somebody takes effect on their very next call rather than whenever their
        JWT happens to run out.
        """
        request = {"kind": ContextKind.ORGANISATION, "organisation_id": self.abol.id}
        self.assertIsNotNone(resolve(self.amina, requested_context=request).organisation)

        Membership.objects.filter(organisation=self.abol, account=self.amina).update(
            status=MembershipStatus.REMOVED, ended_at=timezone.now()
        )
        after = resolve(self.amina, requested_context=request)
        self.assertIsNone(after.organisation)
        self.assertEqual(after.permission_codes, frozenset())

    def test_workspace_rows_do_not_exist_outside_their_schema(self):
        """
        Isolation by schema, not by WHERE clause.

        The note written inside Abol's schema is not merely filtered out of
        Rival's queries — it is not in the tables those queries read at all.
        """
        with schemas.schema_context(self.abol):
            WorkspaceNote.objects.create(title="Our runway is 7 months", body="internal")
            self.assertEqual(WorkspaceNote.objects.count(), 1)

        with schemas.schema_context(self.rival):
            self.assertEqual(WorkspaceNote.objects.count(), 0)
            self.assertFalse(WorkspaceNote.objects.filter(title__icontains="runway").exists())

    def test_workspace_query_without_a_schema_is_refused(self):
        """
        No silent fallback to `public`.

        A workspace query outside a schema context is a bug, and it fails with a
        message that says so rather than returning an empty list that reads as
        "this organisation has no notes".
        """
        with self.assertRaises(RuntimeError) as caught:
            list(WorkspaceNote.objects.all())
        self.assertIn("No organisation schema is active", str(caught.exception))

    def test_schema_is_restored_after_an_exception(self):
        """A leaked search_path on a pooled connection is a cross-tenant leak."""
        self.assertIsNone(schemas.current_schema())
        with self.assertRaises(ZeroDivisionError):
            with schemas.schema_context(self.abol):
                self.assertEqual(schemas.current_schema(), self.abol.schema_name)
                1 / 0
        self.assertIsNone(schemas.current_schema())
        with connection.cursor() as cursor:
            cursor.execute("SHOW search_path")
            self.assertNotIn(self.abol.schema_name, cursor.fetchone()[0])

    def test_nested_schema_contexts_restore_the_outer_one(self):
        with schemas.schema_context(self.abol):
            with schemas.schema_context(self.rival):
                self.assertEqual(schemas.current_schema(), self.rival.schema_name)
            self.assertEqual(schemas.current_schema(), self.abol.schema_name)

    def test_schema_name_cannot_carry_sql(self):
        """
        The one identifier interpolated into DDL is validated at the point of use.

        Not merely at the model field — a management command constructing a name
        by hand goes through the same check.
        """
        for hostile in ('org_x"; DROP SCHEMA public CASCADE; --', "public", "org_À", "orgx"):
            with self.subTest(hostile=hostile):
                with self.assertRaises((ValidationError, ValueError)):
                    schemas._quote(hostile)

    def test_schema_pointer_is_immutable(self):
        self.abol.schema_name = "org_somewhere_else"
        with self.assertRaises(RuntimeError):
            self.abol.save()


class SelfEscalationTests(TestCase):
    """Rule 1: you cannot grant what you do not hold."""

    @classmethod
    def setUpTestData(cls):
        admin_bootstrap.bootstrap()
        cls.founder = make_account("founder@abol.et")
        cls.org = org_services.create_organisation(name="Abol Coffee", created_by=cls.founder)
        cls.staff = make_account("staff@abol.et")
        org_services.add_member(organisation=cls.org, account=cls.staff)

    def test_member_cannot_create_a_role_containing_permissions_they_lack(self):
        with self.assertRaises(AuthorisationError) as caught:
            create_role(
                actor=self.staff, organisation=self.org, name="Everything",
                permission_codes=["organisation.edit", "startup.profile.publish"],
            )
        self.assertIn("cannot grant permissions you do not hold", str(caught.exception))

    def test_organisation_role_cannot_contain_administration_permissions(self):
        """
        A tenant's own roles draw only on the tenant half of the catalogue.

        Without this, "can create roles inside my company" would quietly mean
        "can suspend any user on the platform".
        """
        role = Role(
            kind=RoleKind.ORGANISATION, organisation=self.org, name="Sneaky",
            permission_codes=["organisation.edit", "admin.user.suspend"],
        )
        with self.assertRaises(ValidationError) as caught:
            role.save()
        self.assertIn("administration permissions", str(caught.exception))

    def test_protected_permissions_are_not_delegable(self):
        """`assert_assignable` refuses regardless of who is asking, short of superadmin."""
        protected = sorted(catalog.PROTECTED_CODES)[:1]
        with self.assertRaises((ValueError, PermissionError)):
            catalog.assert_assignable(protected, actor_is_superadmin=False)
        # And the same codes go through for an actual superadmin.
        catalog.assert_assignable(protected, actor_is_superadmin=True)

    def test_unknown_permission_code_is_refused(self):
        role = Role(
            kind=RoleKind.ORGANISATION, organisation=self.org, name="Typo",
            permission_codes=["organisation.edit", "organisation.editt"],
        )
        with self.assertRaises(ValidationError):
            role.save()


class SeparationOfDutiesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        admin_bootstrap.bootstrap()
        cls.analyst = make_account("analyst@jebena.link")

    def test_seeded_rules_cover_refund_request_and_approval(self):
        self.assertTrue(
            SeparationRule.objects.filter(
                left_code="admin.payment.refund.request",
                right_code="admin.payment.refund.approve",
            ).exists()
        )

    def test_conflicting_grant_is_refused(self):
        """
        Requesting a refund and approving one cannot land on the same account.

        Enforced at grant time, so the person creating the conflict is told
        about it while they are still in the room.
        """
        from apps.authorisation.services import assert_no_separation_conflict

        requester = Role.objects.create(
            kind=RoleKind.ADMIN, name="Refund requester",
            permission_codes=["admin.payment.refund.request"],
        )
        grant_role(organisation=None, account=self.analyst, role_id=requester.id, granted_by=None)

        with self.assertRaises(AuthorisationError) as caught:
            assert_no_separation_conflict(
                account=self.analyst, organisation=None,
                incoming_codes=["admin.payment.refund.approve"],
            )
        self.assertIn("Separation of duties", str(caught.exception))

    def test_seeded_payments_roles_are_split(self):
        """The shipped roles must not themselves violate the shipped rules."""
        analyst = Role.objects.get(kind=RoleKind.ADMIN, name="Payments analyst")
        approver = Role.objects.get(kind=RoleKind.ADMIN, name="Payments approver")
        for rule in SeparationRule.objects.all():
            for role in (analyst, approver):
                held = set(role.permission_codes)
                self.assertFalse(
                    rule.left_code in held and rule.right_code in held,
                    f"shipped role {role.name} violates {rule}",
                )

    def test_superadmin_role_cannot_read_the_audit_log(self):
        """
        The account that creates administrators is not the account that audits them.

        This one looks like an oversight every time somebody reads it, which is
        why it has a test with this docstring.
        """
        superadmin = Role.objects.get(kind=RoleKind.ADMIN, name="Superadmin")
        self.assertNotIn("admin.audit.view", superadmin.permission_codes)


class HighRiskGrantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        admin_bootstrap.bootstrap()
        cls.account = make_account("officer@jebena.link")

    def test_high_risk_grant_gets_an_expiry_even_when_none_was_asked_for(self):
        role = Role.objects.get(kind=RoleKind.ADMIN, name="Compliance officer")
        self.assertTrue(
            any(
                catalog.get(c).risk in (catalog.Risk.HIGH, catalog.Risk.CRITICAL)
                for c in role.permission_codes
            ),
            "this test needs a role that actually contains a high-risk permission",
        )
        assignment = grant_role(
            organisation=None, account=self.account, role_id=role.id, granted_by=None
        )
        self.assertIsNotNone(assignment.ends_at, "a high-risk grant must expire")

    def test_expired_assignment_grants_nothing(self):
        role = Role.objects.create(
            kind=RoleKind.ADMIN, name="Temporary reviewer",
            permission_codes=["admin.moderation.review"],
        )
        assignment = grant_role(
            organisation=None, account=self.account, role_id=role.id, granted_by=None
        )
        # Both ends move: the window constraint requires ends_at > starts_at,
        # so backdating only the end would be rejected by the database — which
        # is itself worth knowing, and is why this is written the long way.
        RoleAssignment.objects.filter(pk=assignment.pk).update(
            starts_at=timezone.now() - timedelta(days=2),
            ends_at=timezone.now() - timedelta(minutes=1),
        )
        ctx = resolve(self.account, requested_context={"kind": ContextKind.PERSONAL})
        self.assertFalse(ctx.can("admin.moderation.review"))

    def test_last_resort_role_keeps_its_final_holder(self):
        superadmin = Role.objects.get(kind=RoleKind.ADMIN, name="Superadmin")
        self.assertTrue(superadmin.is_last_resort)
        assignment = grant_role(
            organisation=None, account=self.account, role_id=superadmin.id, granted_by=None
        )
        with self.assertRaises(AuthorisationError) as caught:
            revoke_role(assignment_id=assignment.id, revoked_by=self.account, reason="cleanup")
        self.assertIn("last-resort", str(caught.exception))


class BreakGlassTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        admin_bootstrap.bootstrap()
        cls.engineer = make_account("engineer@jebena.link")
        cls.approver = make_account("approver@jebena.link")

    def _request(self):
        return request_elevation(
            account=self.engineer, requested_by=self.engineer,
            permission_codes=["admin.payment.view"],
            reason_kind="incident",
            justification="Settlement reconciliation is failing in production and the "
                          "payments team cannot see the affected contributions.",
            reference="INC-2026-0031",
        )

    def test_elevation_grants_nothing_until_activated(self):
        self._request()
        ctx = resolve(self.engineer, requested_context={"kind": ContextKind.PERSONAL})
        self.assertFalse(ctx.can("admin.payment.view"))

    def test_requester_cannot_approve_their_own_elevation(self):
        elevation = self._request()
        with self.assertRaises(AuthorisationError) as caught:
            activate_elevation(elevation=elevation, approver=self.engineer)
        self.assertIn("cannot be approved by the person who requested it", str(caught.exception))

    def test_subject_cannot_approve_an_elevation_granted_to_them(self):
        elevation = request_elevation(
            account=self.engineer, requested_by=self.approver,
            permission_codes=["admin.payment.view"], reason_kind="incident",
            justification="Requested on their behalf during the incident bridge call today.",
        )
        with self.assertRaises(AuthorisationError):
            activate_elevation(elevation=elevation, approver=self.engineer)

    def test_thin_justification_is_refused(self):
        with self.assertRaises(AuthorisationError) as caught:
            request_elevation(
                account=self.engineer, requested_by=self.approver,
                permission_codes=["admin.payment.view"], reason_kind="incident",
                justification="need access",
            )
        self.assertIn("real justification", str(caught.exception))

    def test_expired_elevation_grants_nothing(self):
        from apps.authorisation.models import Elevation

        elevation = self._request()
        Elevation.objects.filter(pk=elevation.pk).update(
            activated_at=timezone.now() - timedelta(hours=3),
            approved_by=self.approver,
            expires_at=timezone.now() - timedelta(hours=1),
        )
        ctx = resolve(self.engineer, requested_context={"kind": ContextKind.PERSONAL})
        self.assertFalse(ctx.can("admin.payment.view"))


class AuditIntegrityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.actor = make_account("auditor@jebena.link")

    def test_audit_entry_cannot_be_edited_through_the_model(self):
        entry = record(action="test_event", actor=self.actor, subject_type="Thing", subject_id="1")
        entry.action = "something_else"
        with self.assertRaises(RuntimeError):
            entry.save()

    def test_audit_entry_cannot_be_deleted_through_the_model(self):
        entry = record(action="test_event", actor=self.actor)
        with self.assertRaises(RuntimeError):
            entry.delete()

    def test_the_database_refuses_an_update_even_when_the_orm_is_bypassed(self):
        """
        The second lock.

        `.update()` never calls `Model.save()`, so the model guard above does
        nothing here. The Postgres trigger is what refuses it.
        """
        entry = record(action="test_event", actor=self.actor)
        with self.assertRaises(Exception) as caught:
            with transaction.atomic():
                AuditEvent.objects.filter(pk=entry.pk).update(action="rewritten")
        self.assertIn("append-only", str(caught.exception).lower())

    def test_the_database_refuses_a_delete_even_when_the_orm_is_bypassed(self):
        entry = record(action="test_event", actor=self.actor)
        with self.assertRaises(Exception):
            with transaction.atomic():
                AuditEvent.objects.filter(pk=entry.pk).delete()

    def test_the_hash_chain_verifies_over_a_run_of_entries(self):
        for index in range(6):
            record(action="chained", actor=self.actor, subject_id=str(index))
        result = AuditEvent.verify_chain()
        self.assertTrue(result["ok"], result)
        self.assertGreaterEqual(result["checked"], 6)

    def test_a_broken_chain_is_detected_and_located(self):
        """
        Tampering is not prevented by hashing — it is made loud.

        Anyone with write access to the table can rewrite it. What they cannot
        do is rewrite it and have `verify_chain` stay quiet.
        """
        for index in range(4):
            record(action="chained", actor=self.actor, subject_id=str(index))

        # Forge an entry the way something that bypassed `record()` would: a
        # direct INSERT, which the append-only triggers do not fire on — they
        # guard UPDATE and DELETE, because an audit log must accept inserts.
        # Its `previous_hash` does not match the entry before it, and that is
        # exactly what the chain exists to expose.
        with connection.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO audit_event
                    (id, actor_email, actor_context_kind, action, permission_code,
                     severity, subject_type, subject_id, detail, outcome, reason,
                     case_ref, elevation_id, ip_country, user_agent, request_id,
                     request_path, previous_hash, entry_hash, created_at)
                VALUES (gen_random_uuid(), '', '', 'forged', '', 'info', '', '',
                        '{}'::jsonb, 'allowed', '', '', '', '', '', '', '',
                        'not-the-real-previous-hash', 'made-up', now())
                RETURNING sequence
                """
            )
            forged_sequence = cursor.fetchone()[0]

        result = AuditEvent.verify_chain()
        self.assertFalse(result["ok"])
        self.assertEqual(result["broken_at"], forged_sequence)
        self.assertIn("previous_hash", result["problem"])

    def test_editing_an_entrys_contents_invalidates_its_own_hash(self):
        """
        The other half of the chain check, verified without touching the table.

        `verify_chain` recomputes each entry's hash from its contents. This
        asserts the recomputation is actually sensitive to the fields that
        matter, so a hypothetical edit could not slip through the first check
        and past the second.
        """
        entry = record(action="original", actor=self.actor, subject_id="7")
        self.assertEqual(entry.compute_hash(), entry.entry_hash)

        entry.action = "rewritten"
        self.assertNotEqual(
            entry.compute_hash(), entry.entry_hash,
            "changing the action must change the digest",
        )
        entry.action = "original"
        entry.detail = {"amount": "1"}
        self.assertNotEqual(entry.compute_hash(), entry.entry_hash)

    def test_consent_history_cannot_be_rewritten(self):
        grant = ConsentGrant.objects.create(
            account=self.actor, purpose=ConsentPurpose.MARKETING,
            granted=True, policy_version="2026-08-13.v1",
        )
        grant.granted = False
        with self.assertRaises(RuntimeError):
            grant.save()
        with self.assertRaises(Exception):
            with transaction.atomic():
                ConsentGrant.objects.filter(pk=grant.pk).update(granted=False)

    def test_withdrawing_consent_appends_rather_than_overwrites(self):
        ConsentGrant.objects.create(
            account=self.actor, purpose=ConsentPurpose.MARKETING, granted=True,
            policy_version="v1",
        )
        ConsentGrant.objects.create(
            account=self.actor, purpose=ConsentPurpose.MARKETING, granted=False,
            policy_version="v1",
        )
        self.assertFalse(ConsentGrant.has_consent(self.actor, ConsentPurpose.MARKETING))
        self.assertEqual(
            ConsentGrant.objects.filter(account=self.actor, purpose=ConsentPurpose.MARKETING).count(),
            2,
            "the earlier decision must survive the later one",
        )


class VerificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.founder = make_account("founder@abol.et")
        cls.org = org_services.create_organisation(name="Abol Coffee", created_by=cls.founder)

    def test_there_is_no_single_verified_flag_anywhere(self):
        """
        Guards the central decision of this app.

        If somebody adds `is_verified` to Organisation because it would be
        convenient, this fails and they have to read the module docstring.
        """
        field_names = {f.name for f in Organisation._meta.get_fields()}
        for banned in ("is_verified", "verified", "kyc_complete", "verification_status"):
            self.assertNotIn(banned, field_names)

    def test_partial_claims_do_not_satisfy_a_requirement(self):
        VerificationClaim.objects.create(
            subject_kind=ClaimSubject.ORGANISATION, organisation=self.org,
            claim_type=ClaimType.TRADE_LICENCE, status=ClaimStatus.ACCEPTED,
            valid_until=timezone.now() + timedelta(days=200),
        )
        result = requirements.check("profile.publish", organisation=self.org, account=self.founder)
        self.assertFalse(result["met"])
        self.assertEqual(result["missing_organisation"], [ClaimType.TIN])

    def test_an_expired_claim_stops_counting_the_moment_it_expires(self):
        """
        Expiry is evaluated at read time, not by a nightly job.

        A trade licence that lapsed at midnight must not still be gating a
        capability at 08:00 because the sweeper has not run.
        """
        claim = VerificationClaim.objects.create(
            subject_kind=ClaimSubject.ORGANISATION, organisation=self.org,
            claim_type=ClaimType.TRADE_LICENCE, status=ClaimStatus.ACCEPTED,
            valid_until=timezone.now() + timedelta(days=1),
        )
        self.assertTrue(claim.is_current)
        VerificationClaim.objects.filter(pk=claim.pk).update(
            valid_until=timezone.now() - timedelta(seconds=1)
        )
        claim.refresh_from_db()
        self.assertFalse(claim.is_current)
        self.assertEqual(claim.status, ClaimStatus.ACCEPTED, "status is untouched; validity is not")

    def test_withdrawing_one_claim_leaves_the_others_standing(self):
        for claim_type in (ClaimType.TRADE_LICENCE, ClaimType.TIN):
            VerificationClaim.objects.create(
                subject_kind=ClaimSubject.ORGANISATION, organisation=self.org,
                claim_type=claim_type, status=ClaimStatus.ACCEPTED,
            )
        VerificationClaim.objects.filter(
            organisation=self.org, claim_type=ClaimType.TRADE_LICENCE
        ).update(status=ClaimStatus.WITHDRAWN)

        tin = VerificationClaim.objects.get(organisation=self.org, claim_type=ClaimType.TIN)
        self.assertTrue(tin.is_current, "withdrawing the licence must not invalidate the TIN")

    def test_a_claim_belongs_to_exactly_one_kind_of_subject(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                VerificationClaim.objects.create(
                    subject_kind=ClaimSubject.ORGANISATION, organisation=self.org,
                    account=self.founder, claim_type=ClaimType.TIN,
                )


class RoleNamingTests(TestCase):
    """Names are labels. Nothing may branch on them."""

    @classmethod
    def setUpTestData(cls):
        admin_bootstrap.bootstrap()
        cls.founder = make_account("founder@abol.et")
        cls.org = org_services.create_organisation(name="Abol Coffee", created_by=cls.founder)
        cls.member = make_account("member@abol.et")
        org_services.add_member(organisation=cls.org, account=cls.member)

    def test_renaming_a_role_changes_nothing_about_access(self):
        """
        A customer renaming their "Viewer" role to "Administrator" must not
        gain anything. This is why `if role.name == "Admin"` never appears.
        """
        role = Role.objects.create(
            kind=RoleKind.ORGANISATION, organisation=self.org, name="Viewer",
            permission_codes=["organisation.view"],
        )
        grant_role(
            organisation=self.org, account=self.member, role_id=role.id, granted_by=None
        )
        request = {"kind": ContextKind.ORGANISATION, "organisation_id": self.org.id}
        before = resolve(self.member, requested_context=request).permission_codes

        role.name = "Administrator"
        role.save()
        after = resolve(self.member, requested_context=request).permission_codes
        self.assertEqual(before, after)
        self.assertFalse(resolve(self.member, requested_context=request).can("organisation.edit"))


class TestPositivePathsStillWork(TestCase):
    """
    The tripwire for the negatives above.

    Every test in this file asserts a refusal. If the code under test were
    removed entirely, most of them would keep passing. These few confirm the
    machinery is still there and still grants what it should.
    """

    @classmethod
    def setUpTestData(cls):
        admin_bootstrap.bootstrap()
        cls.founder = make_account("founder@abol.et")
        cls.org = org_services.create_organisation(name="Abol Coffee", created_by=cls.founder)

    def test_a_founder_can_act_for_their_own_organisation(self):
        template = Role.objects.get(kind=RoleKind.TEMPLATE, name="Founder")
        role = Role.objects.create(
            kind=RoleKind.ORGANISATION, organisation=self.org, name="Founder",
            permission_codes=template.permission_codes, is_last_resort=True,
        )
        grant_role(organisation=self.org, account=self.founder, role_id=role.id, granted_by=None)

        ctx = resolve(
            self.founder,
            requested_context={"kind": ContextKind.ORGANISATION, "organisation_id": self.org.id},
        )
        self.assertEqual(ctx.organisation, self.org)
        self.assertTrue(ctx.can("organisation.edit"))
        self.assertTrue(ctx.can("startup.profile.edit"))
        self.assertFalse(ctx.can("admin.user.suspend"))

    def test_provisioning_is_idempotent(self):
        first = schemas.provision(self.org.schema_name)
        second = schemas.provision(self.org.schema_name)
        self.assertFalse(second["created_schema"])
        self.assertEqual(second["created_tables"], [])
        self.assertFalse(first["created_schema"], "already provisioned at creation")

    def test_workspace_writes_and_reads_inside_a_context(self):
        with schemas.schema_context(self.org):
            note = WorkspaceNote.objects.create(title="Board pack", body="draft")
            self.assertEqual(WorkspaceNote.objects.get(pk=note.pk).title, "Board pack")

    def test_bootstrap_is_idempotent(self):
        before = admin_bootstrap.bootstrap()
        after = admin_bootstrap.bootstrap()
        self.assertEqual(before["teams"], after["teams"])
        self.assertEqual(before["roles"], after["roles"])
        self.assertEqual(
            Organisation.objects.filter(kind="administration").count(), 1,
            "bootstrap must not create a second administration organisation",
        )

    def test_the_catalogue_is_internally_consistent(self):
        for permission in catalog.ALL_PERMISSIONS:
            with self.subTest(code=permission.code):
                self.assertTrue(permission.scope_types, "every permission needs a scope type")
                self.assertTrue(permission.label, "every permission needs a label")
                if permission.dual_control:
                    self.assertIn(
                        permission.risk, (catalog.Risk.HIGH, catalog.Risk.CRITICAL),
                        "dual control on a low-risk permission is friction without benefit",
                    )
        self.assertEqual(
            len(catalog.BY_CODE), len(catalog.ALL_PERMISSIONS), "duplicate permission code"
        )
