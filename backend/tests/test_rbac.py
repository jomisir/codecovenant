"""
RBAC tests.

The important ones here are not "does an admin have admin rights" but the
negative cases: the separations that exist so that one compromised or careless
account cannot do everything.
"""

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.accounts.roles import (
    CONSOLE_ROLES,
    MONEY_CAPABILITIES,
    Cap,
    Role,
    capabilities_for,
    role_has,
)

User = get_user_model()


class CapabilityMatrixTests(TestCase):
    def test_moderator_holds_no_money_capability(self):
        """
        A moderator reviews content and can stop a campaign, but can never
        approve, execute or refund a payment.

        This is the separation that stops a content reviewer from being able to
        move money. If a future edit hands a moderator any money capability,
        this test is the thing that should stop it reaching production.
        """
        moderator = capabilities_for(Role.MODERATOR)
        overlap = moderator & MONEY_CAPABILITIES
        self.assertEqual(
            overlap,
            frozenset(),
            f"moderator gained money capabilities: {sorted(overlap)}",
        )

    def test_moderator_can_suspend_but_not_approve_a_campaign(self):
        self.assertTrue(role_has(Role.MODERATOR, Cap.CAMPAIGN_SUSPEND))
        self.assertFalse(role_has(Role.MODERATOR, Cap.CAMPAIGN_APPROVE))

    def test_only_superadmin_manages_the_console_allowlist(self):
        """Admins can look at the allowlist; only a superadmin can change it."""
        for role in (Role.ADMIN, Role.MODERATOR, Role.INVESTOR, Role.STARTUP):
            self.assertFalse(
                role_has(role, Cap.SECURITY_IP_ALLOWLIST_MANAGE), f"{role} may edit the allowlist"
            )
        self.assertTrue(role_has(Role.SUPERADMIN, Cap.SECURITY_IP_ALLOWLIST_MANAGE))
        self.assertTrue(role_has(Role.ADMIN, Cap.SECURITY_IP_ALLOWLIST_VIEW))

    def test_only_superadmin_creates_console_accounts_and_assigns_roles(self):
        for role in (Role.ADMIN, Role.MODERATOR, Role.INVESTOR, Role.STARTUP):
            self.assertFalse(role_has(role, Cap.CONSOLE_USER_CREATE))
            self.assertFalse(role_has(role, Cap.USER_ROLE_ASSIGN))
        self.assertTrue(role_has(Role.SUPERADMIN, Cap.CONSOLE_USER_CREATE))

    def test_investor_cannot_touch_startup_or_moderation_surfaces(self):
        investor = capabilities_for(Role.INVESTOR)
        for capability in (
            Cap.STARTUP_EDIT_OWN,
            Cap.DISCLOSURE_WRITE_OWN,
            Cap.MODERATION_VERIFY_SUBJECT,
            Cap.CAMPAIGN_CREATE_OWN,
            Cap.DISBURSEMENT_REQUEST,
            Cap.STARTUP_VIEW_ANY,
        ):
            self.assertNotIn(capability, investor)

    def test_startup_cannot_request_an_introduction_to_itself_or_others(self):
        """Introductions flow one way: an investor asks, a company answers."""
        self.assertFalse(role_has(Role.STARTUP, Cap.INTRO_REQUEST))
        self.assertTrue(role_has(Role.STARTUP, Cap.INTRO_RESPOND))
        self.assertTrue(role_has(Role.INVESTOR, Cap.INTRO_REQUEST))
        self.assertFalse(role_has(Role.INVESTOR, Cap.INTRO_RESPOND))

    def test_console_roles_are_exactly_the_three_operator_roles(self):
        self.assertEqual(
            {role.value for role in CONSOLE_ROLES},
            {"superadmin", "admin", "moderator"},
        )

    def test_superadmin_capabilities_are_a_superset_of_admin(self):
        self.assertTrue(capabilities_for(Role.ADMIN) <= capabilities_for(Role.SUPERADMIN))
        self.assertTrue(capabilities_for(Role.MODERATOR) <= capabilities_for(Role.ADMIN))


class UserModelTests(TestCase):
    def test_staff_flag_tracks_the_role(self):
        """Django's is_staff is derived, never set by hand."""
        user = User.objects.create_user(
            email="mod@example.com", password="a-long-password", full_name="Mod",
            role=Role.MODERATOR,
        )
        self.assertTrue(user.is_staff)

        user.role = Role.INVESTOR
        user.save()
        self.assertFalse(user.is_staff)

    def test_demoting_a_superadmin_drops_the_superuser_flag(self):
        user = User.objects.create_superuser(
            email="root@example.com", password="a-long-password", full_name="Root"
        )
        self.assertTrue(user.is_superuser)

        user.role = Role.ADMIN
        user.save()
        self.assertFalse(user.is_superuser, "demoted account kept Django superuser rights")

    def test_suspended_account_holds_no_capabilities(self):
        """Suspension is total: the capability set empties out."""
        from django.utils import timezone

        user = User.objects.create_user(
            email="susp@example.com", password="a-long-password", full_name="Susp",
            role=Role.ADMIN,
        )
        self.assertTrue(user.has_cap(Cap.USER_LIST))

        user.suspended_at = timezone.now()
        user.save()
        self.assertEqual(user.capabilities, frozenset())
        self.assertFalse(user.has_cap(Cap.USER_LIST))

    def test_inactive_account_holds_no_capabilities(self):
        user = User.objects.create_user(
            email="off@example.com", password="a-long-password", full_name="Off",
            role=Role.ADMIN, is_active=False,
        )
        self.assertEqual(user.capabilities, frozenset())
