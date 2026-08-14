"""
Track B money invariants.

These are the tests that matter most in the whole suite: they cover the rules
that stop the platform mishandling money that belongs to someone else.
"""

from decimal import Decimal

from django.conf import settings as django_settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.roles import Role
from apps.campaigns.models import (
    Campaign,
    CampaignLedgerEntry,
    CampaignStatus,
    Contribution,
    ContributionStatus,
    Disbursement,
    DisbursementStatus,
    FundingModel,
    LedgerEntryType,
)
from apps.catalog.models import Sector
from apps.payments import services
from apps.payments.chapa import reset_client
from apps.payments.services import (
    PaymentError,
    approve_disbursement,
    execute_disbursement,
    refund_contribution,
    request_disbursement,
    settle_contribution,
    start_contribution,
)
from apps.startups.models import Startup
from apps.tenancy.models import Tenant, TenantMembership, TenantRole

User = get_user_model()


def make_world():
    tenant = Tenant.objects.create(name="Nisir PLC")
    founder = User.objects.create_user(
        email="founder@nisir.et", password="a-very-long-password",
        full_name="Founder", role=Role.STARTUP,
    )
    TenantMembership.objects.create(tenant=tenant, user=founder, tenant_role=TenantRole.OWNER)
    sector = Sector.objects.create(slug="manufacturing", name_en="Manufacturing", name_am="ማኑፋክቸሪንግ")
    startup = Startup.objects.create(
        tenant=tenant, name_en="Nisir", sector=sector, status="published",
        capital_sought_birr=Decimal("4000000.00"),
    )
    campaign = Campaign.objects.create(
        tenant=tenant, startup=startup, title_en="Second line",
        target_birr=Decimal("100000.00"),
        status=CampaignStatus.LIVE,
        starts_at=timezone.now(),
        approved_at=timezone.now(),
        payout_account_name="Nisir PLC",
        payout_bank_code="cbe",
        payout_account_number="1000234567890",
    )
    return tenant, founder, startup, campaign


@override_settings(
    CHAPA={
        "SECRET_KEY": "", "PUBLIC_KEY": "", "WEBHOOK_SECRET": "",
        "BASE_URL": "https://api.chapa.co/v1", "CURRENCY": "ETB",
        "CALLBACK_URL": "", "RETURN_URL": "", "TIMEOUT_SECONDS": 5,
        "SANDBOX": True,
    }
)
class LedgerTests(TestCase):
    def setUp(self):
        reset_client()
        self.tenant, self.founder, self.startup, self.campaign = make_world()
        self.contributor = User.objects.create_user(
            email="giver@example.com", password="a-very-long-password",
            full_name="Giver", role=Role.INVESTOR,
        )

    def contribute(self, amount="1000.00"):
        contribution = start_contribution(
            campaign=self.campaign, amount=Decimal(amount),
            contributor=self.contributor, contributor_email=self.contributor.email,
            terms_ack=True,
        )
        return settle_contribution(contribution=contribution)

    def test_contribution_requires_acknowledgement(self):
        """Without the acknowledgement the contribution is refused outright."""
        with self.assertRaises(PaymentError):
            start_contribution(
                campaign=self.campaign, amount=Decimal("500.00"),
                contributor=self.contributor, contributor_email="giver@example.com",
                terms_ack=False,
            )

    def test_database_refuses_an_unacknowledged_contribution_row(self):
        """
        Even bypassing the service layer, the row cannot be written. A
        contribution that has not been acknowledged as "not an investment" is
        not representable in this schema.
        """
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Contribution.objects.create(
                    campaign=self.campaign, amount_birr=Decimal("100.00"),
                    tx_ref="direct-write-attempt", terms_ack=False,
                )

    def test_settlement_credits_the_ledger_and_takes_the_fee(self):
        contribution = self.contribute("1000.00")
        self.assertEqual(contribution.status, ContributionStatus.SETTLED)

        entries = list(self.campaign.ledger_entries.all())
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].entry_type, LedgerEntryType.CONTRIBUTION)
        self.assertEqual(entries[0].amount_birr, Decimal("1000.00"))
        self.assertEqual(entries[1].entry_type, LedgerEntryType.PLATFORM_FEE)
        self.assertLess(entries[1].amount_birr, 0)

        fee = services.platform_fee_for(Decimal("1000.00"))
        self.assertEqual(self.campaign.held_balance_birr, Decimal("1000.00") - fee)

    def test_settlement_is_idempotent(self):
        """
        Chapa retries webhooks. Settling twice must not credit the campaign
        twice, or a duplicate delivery becomes free money.
        """
        contribution = self.contribute("1000.00")
        before = self.campaign.held_balance_birr
        settle_contribution(contribution=contribution)
        settle_contribution(contribution=contribution)

        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.held_balance_birr, before)
        self.assertEqual(self.campaign.ledger_entries.count(), 2)

    def test_ledger_rows_cannot_be_edited_or_deleted(self):
        self.contribute("1000.00")
        entry = self.campaign.ledger_entries.first()

        entry.amount_birr = Decimal("999999.00")
        with self.assertRaises(RuntimeError):
            entry.save()
        with self.assertRaises(RuntimeError):
            entry.delete()

    def test_held_balance_is_derived_from_the_ledger(self):
        """`raised_birr` is a read model; the ledger is the source of truth."""
        self.contribute("1000.00")
        self.contribute("2500.00")
        self.campaign.refresh_from_db()

        total = sum(entry.amount_birr for entry in self.campaign.ledger_entries.all())
        self.assertEqual(self.campaign.held_balance_birr, total)
        self.assertEqual(self.campaign.raised_birr, Decimal("3500.00"))

    def test_refund_reverses_the_contribution_and_the_fee(self):
        contribution = self.contribute("1000.00")
        refund_contribution(
            contribution=contribution, actor=self.contributor, reason="Campaign cancelled"
        )
        self.campaign.refresh_from_db()

        self.assertEqual(self.campaign.held_balance_birr, Decimal("0.00"))
        self.assertEqual(self.campaign.raised_birr, Decimal("0.00"))
        contribution.refresh_from_db()
        self.assertEqual(contribution.status, ContributionStatus.REFUNDED)

    def test_contribution_below_the_minimum_is_refused(self):
        with self.assertRaises(PaymentError):
            start_contribution(
                campaign=self.campaign, amount=Decimal("1.00"),
                contributor=self.contributor, contributor_email="giver@example.com",
                terms_ack=True,
            )

    def test_a_closed_campaign_takes_no_contributions(self):
        self.campaign.status = CampaignStatus.CLOSED
        self.campaign.save()
        with self.assertRaises(PaymentError):
            start_contribution(
                campaign=self.campaign, amount=Decimal("500.00"),
                contributor=self.contributor, contributor_email="giver@example.com",
                terms_ack=True,
            )


@override_settings(
    CHAPA={
        "SECRET_KEY": "", "PUBLIC_KEY": "", "WEBHOOK_SECRET": "",
        "BASE_URL": "https://api.chapa.co/v1", "CURRENCY": "ETB",
        "CALLBACK_URL": "", "RETURN_URL": "", "TIMEOUT_SECONDS": 5,
        "SANDBOX": True,
    }
)
class DisbursementTests(TestCase):
    def setUp(self):
        reset_client()
        self.tenant, self.founder, self.startup, self.campaign = make_world()
        self.contributor = User.objects.create_user(
            email="giver@example.com", password="a-very-long-password",
            full_name="Giver", role=Role.INVESTOR,
        )
        self.admin_a = User.objects.create_user(
            email="admin-a@jebena.link", password="a-very-long-password",
            full_name="Admin A", role=Role.ADMIN,
        )
        self.admin_b = User.objects.create_user(
            email="admin-b@jebena.link", password="a-very-long-password",
            full_name="Admin B", role=Role.ADMIN,
        )
        contribution = start_contribution(
            campaign=self.campaign, amount=Decimal("10000.00"),
            contributor=self.contributor, contributor_email=self.contributor.email,
            terms_ack=True,
        )
        settle_contribution(contribution=contribution)
        self.campaign.refresh_from_db()

    def test_cannot_request_more_than_is_held(self):
        with self.assertRaises(PaymentError):
            request_disbursement(
                campaign=self.campaign, actor=self.founder, amount=Decimal("999999.00")
            )

    def test_the_same_person_cannot_request_and_approve(self):
        """
        Two-person rule. Enforced in the service for a clear message and again
        by a CHECK constraint, so it holds even if the service is bypassed.
        """
        disbursement = request_disbursement(campaign=self.campaign, actor=self.admin_a)
        with self.assertRaises(PaymentError):
            approve_disbursement(disbursement=disbursement, actor=self.admin_a)

    def test_database_refuses_a_self_approved_payout(self):
        disbursement = request_disbursement(campaign=self.campaign, actor=self.admin_a)
        disbursement.approved_by = self.admin_a
        disbursement.approved_at = timezone.now()
        disbursement.status = DisbursementStatus.APPROVED
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                disbursement.save()

    def test_a_second_person_can_approve_and_execute(self):
        disbursement = request_disbursement(campaign=self.campaign, actor=self.founder)
        approve_disbursement(disbursement=disbursement, actor=self.admin_a)
        executed = execute_disbursement(disbursement=disbursement, actor=self.admin_a)

        self.assertEqual(executed.status, DisbursementStatus.EXECUTED)
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.held_balance_birr, Decimal("0.00"))

        payout = self.campaign.ledger_entries.filter(
            entry_type=LedgerEntryType.DISBURSEMENT
        ).first()
        self.assertIsNotNone(payout)
        self.assertLess(payout.amount_birr, 0)

    def test_execution_requires_prior_approval(self):
        disbursement = request_disbursement(campaign=self.campaign, actor=self.founder)
        with self.assertRaises(PaymentError):
            execute_disbursement(disbursement=disbursement, actor=self.admin_a)

    def test_only_one_payout_in_flight_per_campaign(self):
        request_disbursement(campaign=self.campaign, actor=self.founder, amount=Decimal("100.00"))
        with self.assertRaises(PaymentError):
            request_disbursement(
                campaign=self.campaign, actor=self.founder, amount=Decimal("100.00")
            )

    def test_money_never_moves_between_campaigns(self):
        """
        There is no operation that can express moving held funds from one
        campaign to another. Every ledger row names exactly one campaign, and a
        disbursement is bound to its campaign's own payout account.
        """
        other_tenant = Tenant.objects.create(name="Other PLC")
        other_startup = Startup.objects.create(
            tenant=other_tenant, name_en="Other", status="published"
        )
        other = Campaign.objects.create(
            tenant=other_tenant, startup=other_startup, title_en="Other campaign",
            target_birr=Decimal("50000.00"), status=CampaignStatus.LIVE,
            approved_at=timezone.now(), payout_account_number="2000",
            payout_account_name="Other PLC", payout_bank_code="cbe",
        )
        self.assertEqual(other.held_balance_birr, Decimal("0.00"))

        with self.assertRaises(PaymentError):
            request_disbursement(campaign=other, actor=self.founder, amount=Decimal("100.00"))

        # Every ledger row belongs to the campaign it was raised against.
        for entry in CampaignLedgerEntry.objects.all():
            self.assertEqual(entry.campaign_id, self.campaign.pk)


class CampaignConstraintTests(TestCase):
    def test_a_live_campaign_must_have_been_approved(self):
        tenant, founder, startup, _ = make_world()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Campaign.objects.create(
                    tenant=tenant, startup=startup, title_en="Unapproved",
                    target_birr=Decimal("50000.00"),
                    status=CampaignStatus.LIVE,
                    approved_at=None,
                )

    def test_funding_model_is_reward_based_only(self):
        _, _, _, campaign = make_world()
        self.assertEqual(campaign.funding_model, "reward_donation")


class InvestmentCrowdfundingGateTests(TestCase):
    """
    The investment mode exists, is refused, and stays refused.

    The conceptual architecture names investment crowdfunding as the eventual
    model. Ethiopian law puts it behind a Crowdfunding Intermediary licence
    (Directive No. 1009/2024) that this platform does not hold. These tests are
    what keep the gap from being closed by accident.
    """

    def setUp(self):
        self.tenant, self.founder, self.startup, self.campaign = make_world()

    def _equity_campaign(self, **extra):
        return Campaign(
            tenant=self.tenant, startup=self.startup, title_en="Equity round",
            target_birr=Decimal("500000.00"),
            funding_model=FundingModel.EQUITY_INVESTMENT,
            **extra,
        )

    def test_an_equity_campaign_is_refused_while_the_flag_is_off(self):
        with self.assertRaises(ValidationError) as caught:
            self._equity_campaign(licence_reference="ECMA/CF/2027/001").save()
        self.assertIn("licence", str(caught.exception).lower())

    def test_the_flag_defaults_to_off(self):
        self.assertFalse(
            django_settings.JEBENA.get("INVESTMENT_CROWDFUNDING_ENABLED", False),
            "investment crowdfunding must ship disabled",
        )

    def test_turning_the_flag_on_is_not_enough_without_a_licence_reference(self):
        jebena = dict(django_settings.JEBENA, INVESTMENT_CROWDFUNDING_ENABLED=True)
        with override_settings(JEBENA=jebena):
            with self.assertRaises(ValidationError) as caught:
                self._equity_campaign().save()
            self.assertIn("licence_reference", str(caught.exception))

    def test_the_database_refuses_an_unlicensed_equity_row_even_past_the_orm(self):
        """
        The backstop.

        `.update()` runs no model code, so neither the settings flag nor
        `clean()` is consulted. The CHECK constraint is what stops an equity
        campaign existing without naming its authorisation.
        """
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Campaign.objects.filter(pk=self.campaign.pk).update(
                    funding_model=FundingModel.EQUITY_INVESTMENT, licence_reference=""
                )

    def test_reward_donation_campaigns_are_unaffected(self):
        self.assertEqual(self.campaign.funding_model, FundingModel.REWARD_DONATION)
        self.campaign.summary_en = "Still fine to edit"
        self.campaign.save()
