"""
IP access control.

Covers the three mechanisms and, most importantly, that the client IP cannot be
spoofed past them with a header.
"""

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.accounts.roles import Role
from apps.security.middleware import (
    console_ip_allowed,
    invalidate_security_caches,
    resolve_client_ip,
    tenant_ip_allowed,
)
from apps.security.models import ConsoleIPRule, IPBlock, TenantIPRule
from apps.tenancy.models import Tenant, TenantMembership, TenantRole

User = get_user_model()


class ClientIPResolutionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    @override_settings(TRUSTED_PROXY_HOPS=1)
    def test_takes_the_hop_your_own_proxy_wrote(self):
        """
        X-Forwarded-For is appended to by each proxy, so the RIGHTMOST entries
        are the ones your infrastructure wrote and the leftmost are whatever the
        client sent. With one trusted proxy the correct address is the last one.
        """
        request = self.factory.get(
            "/", HTTP_X_FORWARDED_FOR="1.2.3.4, 196.188.10.5", REMOTE_ADDR="10.0.0.1"
        )
        self.assertEqual(resolve_client_ip(request), "196.188.10.5")

    @override_settings(TRUSTED_PROXY_HOPS=1)
    def test_client_cannot_spoof_its_address(self):
        """
        A caller setting its own X-Forwarded-For must not be able to claim an
        allowlisted address. With one trusted proxy, the value the client
        injected ends up on the left and is ignored.
        """
        request = self.factory.get(
            "/",
            HTTP_X_FORWARDED_FOR="127.0.0.1, 203.0.113.9",
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertEqual(resolve_client_ip(request), "203.0.113.9")
        self.assertNotEqual(resolve_client_ip(request), "127.0.0.1")

    @override_settings(TRUSTED_PROXY_HOPS=0)
    def test_no_proxy_means_the_header_is_ignored_entirely(self):
        request = self.factory.get(
            "/", HTTP_X_FORWARDED_FOR="127.0.0.1", REMOTE_ADDR="203.0.113.9"
        )
        self.assertEqual(resolve_client_ip(request), "203.0.113.9")

    @override_settings(TRUSTED_PROXY_HOPS=2)
    def test_two_hops_counts_two_from_the_right(self):
        request = self.factory.get(
            "/",
            HTTP_X_FORWARDED_FOR="9.9.9.9, 196.188.10.5, 172.16.0.1",
            REMOTE_ADDR="10.0.0.1",
        )
        self.assertEqual(resolve_client_ip(request), "196.188.10.5")

    def test_garbage_header_falls_back_to_remote_addr(self):
        request = self.factory.get(
            "/", HTTP_X_FORWARDED_FOR="not-an-ip", REMOTE_ADDR="203.0.113.9"
        )
        self.assertEqual(resolve_client_ip(request), "203.0.113.9")


class ConsoleAllowlistTests(TestCase):
    def setUp(self):
        cache.clear()
        invalidate_security_caches()

    def tearDown(self):
        cache.clear()

    @override_settings(CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY=True)
    def test_empty_allowlist_can_fail_open_in_development(self):
        self.assertTrue(console_ip_allowed("203.0.113.9", "admin"))

    @override_settings(CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY=False)
    def test_empty_allowlist_fails_closed_in_production(self):
        """An emptied allowlist must lock the console, not open it."""
        self.assertFalse(console_ip_allowed("203.0.113.9", "admin"))

    @override_settings(CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY=False)
    def test_matching_range_is_allowed_and_others_are_not(self):
        ConsoleIPRule.objects.create(label="Office", cidr="196.188.0.0/16")
        invalidate_security_caches()

        self.assertTrue(console_ip_allowed("196.188.4.7", "admin"))
        self.assertFalse(console_ip_allowed("203.0.113.9", "admin"))
        self.assertFalse(console_ip_allowed(None, "admin"))

    @override_settings(CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY=False)
    def test_a_rule_can_be_scoped_to_particular_console_roles(self):
        ConsoleIPRule.objects.create(
            label="Superadmin only", cidr="10.0.0.0/8", roles=["superadmin"]
        )
        invalidate_security_caches()

        self.assertTrue(console_ip_allowed("10.1.2.3", "superadmin"))
        # No rule covers 'admin' at all, so the allowlist is empty for that role
        # and the production setting refuses it.
        self.assertFalse(console_ip_allowed("10.1.2.3", "admin"))

    @override_settings(CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY=False)
    def test_inactive_and_expired_rules_do_not_grant_access(self):
        from datetime import timedelta

        from django.utils import timezone

        ConsoleIPRule.objects.create(label="Off", cidr="10.0.0.0/8", is_active=False)
        ConsoleIPRule.objects.create(
            label="Expired", cidr="172.16.0.0/12",
            expires_at=timezone.now() - timedelta(hours=1),
        )
        invalidate_security_caches()

        self.assertFalse(console_ip_allowed("10.1.2.3", "admin"))
        self.assertFalse(console_ip_allowed("172.16.0.5", "admin"))


class TenantAllowlistTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Acme PLC")

    def test_a_tenant_with_no_rules_accepts_everyone(self):
        """Per-tenant restriction is opt-in; most companies will not want it."""
        self.assertTrue(tenant_ip_allowed(self.tenant, "203.0.113.9"))

    def test_unenforced_rules_do_not_restrict(self):
        TenantIPRule.objects.create(
            tenant=self.tenant, label="Office", cidr="196.188.0.0/16", enforce=False
        )
        self.assertTrue(tenant_ip_allowed(self.tenant, "203.0.113.9"))

    def test_enforced_rules_restrict_to_the_listed_ranges(self):
        TenantIPRule.objects.create(
            tenant=self.tenant, label="Office", cidr="196.188.0.0/16", enforce=True
        )
        self.assertTrue(tenant_ip_allowed(self.tenant, "196.188.4.7"))
        self.assertFalse(tenant_ip_allowed(self.tenant, "203.0.113.9"))

    def test_one_tenants_rules_never_affect_another(self):
        other = Tenant.objects.create(name="Other PLC")
        TenantIPRule.objects.create(
            tenant=self.tenant, label="Office", cidr="196.188.0.0/16", enforce=True
        )
        self.assertTrue(tenant_ip_allowed(other, "203.0.113.9"))


class LoginIPGateTests(TestCase):
    """A console account cannot even mint a token from outside the allowlist."""

    def setUp(self):
        cache.clear()
        invalidate_security_caches()
        self.admin = User.objects.create_user(
            email="admin@jebena.link", password="a-very-long-password",
            full_name="Admin", role=Role.ADMIN,
        )
        self.investor = User.objects.create_user(
            email="investor@example.com", password="a-very-long-password",
            full_name="Investor", role=Role.INVESTOR,
        )

    def tearDown(self):
        cache.clear()

    @override_settings(CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY=False, TRUSTED_PROXY_HOPS=0)
    def test_console_login_is_refused_from_an_unlisted_address(self):
        ConsoleIPRule.objects.create(label="Office", cidr="196.188.0.0/16")
        invalidate_security_caches()

        response = self.client.post(
            reverse("token_obtain_pair"),
            {"email": "admin@jebena.link", "password": "a-very-long-password"},
            content_type="application/json",
            REMOTE_ADDR="203.0.113.9",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("approved networks", str(response.json()).lower().replace("_", " "))

    @override_settings(CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY=False, TRUSTED_PROXY_HOPS=0)
    def test_console_login_succeeds_from_an_allowlisted_address(self):
        ConsoleIPRule.objects.create(label="Office", cidr="203.0.113.0/24")
        invalidate_security_caches()

        response = self.client.post(
            reverse("token_obtain_pair"),
            {"email": "admin@jebena.link", "password": "a-very-long-password"},
            content_type="application/json",
            REMOTE_ADDR="203.0.113.9",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.json())

    @override_settings(CONSOLE_ALLOWLIST_FAIL_OPEN_WHEN_EMPTY=False, TRUSTED_PROXY_HOPS=0)
    def test_the_allowlist_does_not_apply_to_non_console_roles(self):
        """An investor is not restricted by the operator console's allowlist."""
        ConsoleIPRule.objects.create(label="Office", cidr="196.188.0.0/16")
        invalidate_security_caches()

        response = self.client.post(
            reverse("token_obtain_pair"),
            {"email": "investor@example.com", "password": "a-very-long-password"},
            content_type="application/json",
            REMOTE_ADDR="203.0.113.9",
        )
        self.assertEqual(response.status_code, 200)

    @override_settings(TRUSTED_PROXY_HOPS=0)
    def test_tenant_ip_rules_block_login_for_members(self):
        founder = User.objects.create_user(
            email="founder@acme.et", password="a-very-long-password",
            full_name="Founder", role=Role.STARTUP,
        )
        tenant = Tenant.objects.create(name="Acme PLC")
        TenantMembership.objects.create(
            tenant=tenant, user=founder, tenant_role=TenantRole.OWNER
        )
        TenantIPRule.objects.create(
            tenant=tenant, label="Office", cidr="196.188.0.0/16", enforce=True
        )

        blocked = self.client.post(
            reverse("token_obtain_pair"),
            {"email": "founder@acme.et", "password": "a-very-long-password"},
            content_type="application/json",
            REMOTE_ADDR="203.0.113.9",
        )
        self.assertEqual(blocked.status_code, 400)

        allowed = self.client.post(
            reverse("token_obtain_pair"),
            {"email": "founder@acme.et", "password": "a-very-long-password"},
            content_type="application/json",
            REMOTE_ADDR="196.188.4.7",
        )
        self.assertEqual(allowed.status_code, 200)


class AutoBlockTests(TestCase):
    def setUp(self):
        cache.clear()
        invalidate_security_caches()
        User.objects.create_user(
            email="target@example.com", password="a-very-long-password",
            full_name="Target", role=Role.INVESTOR,
        )

    def tearDown(self):
        cache.clear()

    @override_settings(
        LOGIN_FAILURE_BLOCK_THRESHOLD=3,
        LOGIN_FAILURE_WINDOW_MINUTES=15,
        TRUSTED_PROXY_HOPS=0,
    )
    def test_repeated_failures_block_the_address_not_the_account(self):
        """
        Blocking the account would hand an attacker a denial of service against
        any user they can name, so the block lands on the source address.
        """
        for _ in range(3):
            self.client.post(
                reverse("token_obtain_pair"),
                {"email": "target@example.com", "password": "wrong-password"},
                content_type="application/json",
                REMOTE_ADDR="203.0.113.55",
            )

        blocks = [block for block in IPBlock.objects.all() if block.is_live]
        self.assertTrue(blocks, "no automatic block was created")
        self.assertTrue(any(block.contains("203.0.113.55") for block in blocks))

        # The account itself is untouched.
        user = User.objects.get(email="target@example.com")
        self.assertTrue(user.is_active)
        self.assertIsNone(user.suspended_at)
