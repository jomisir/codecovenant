"""
Rules engine.

Runs against plain fact dictionaries, with no database — which is the point of
keeping the rulebook free of Django imports.
"""

from django.test import SimpleTestCase

from apps.scoring.engine import Severity
from apps.scoring.rules import (
    ALL_RULESETS,
    CAMPAIGN,
    INTRODUCTION,
    NEED,
    PUBLICATION,
    READINESS,
    get_ruleset,
)


def complete_company() -> dict:
    return {
        "name_en": "Nisir", "sector": "manufacturing", "stage": "growth",
        "region": "akaky-kaliti", "founded_year": 2019,
        "licence_document_verified": True,
        "tin_document_verified": True,
        "financial_summary_uploaded": True,
        "financial_summary_verified": True,
        "revenue_band": "over_1m", "customer_band": "11_100", "growth_trend": "growing",
        "key_milestone": "Displaced an imported component line for two state utilities in 2025.",
        "team_size": 34, "team_members_listed": 2,
        "capital_sought_birr": "4000000.00",
        "use_of_funds": "A second CNC line at Akaky, raising output from 600 to 1,600 units a month.",
    }


class ReadinessTests(SimpleTestCase):
    def test_a_complete_company_scores_100(self):
        report = READINESS.evaluate(complete_company())
        self.assertEqual(report.score, 100)
        self.assertEqual(report.missing, [])

    def test_an_empty_company_scores_zero(self):
        report = READINESS.evaluate({})
        self.assertEqual(report.score, 0)
        self.assertEqual(len(report.missing), len(READINESS.rules))

    def test_verification_is_worth_more_than_the_claim(self):
        """
        The whole argument: an unverified claim counts for less than a checked
        one. Uploading a financial summary earns points; having it verified
        earns more on top.
        """
        facts = complete_company()
        facts["financial_summary_verified"] = False
        without = READINESS.evaluate(facts).score

        facts["financial_summary_verified"] = True
        with_verification = READINESS.evaluate(facts).score
        self.assertGreater(with_verification, without)

    def test_missing_items_are_ordered_by_what_they_are_worth(self):
        report = READINESS.evaluate({"name_en": "X"})
        points = [outcome.max_points for outcome in report.missing]
        self.assertEqual(points, sorted(points, reverse=True))

    def test_every_missing_item_carries_a_remedy(self):
        """A score with no explanation is the asymmetry we exist to attack."""
        report = READINESS.evaluate({})
        for outcome in report.missing:
            self.assertTrue(outcome.remedy_en, f"{outcome.rule_id} has no English remedy")
            self.assertTrue(outcome.remedy_am, f"{outcome.rule_id} has no Amharic remedy")

    def test_group_breakdown_sums_to_the_total(self):
        report = READINESS.evaluate(complete_company())
        groups = report.group_breakdown()
        self.assertEqual(sum(bucket["points"] for bucket in groups.values()), report.points)
        self.assertEqual(sum(bucket["max_points"] for bucket in groups.values()), 100)

    def test_a_broken_rule_does_not_take_down_the_report(self):
        """Facts of the wrong shape produce a warning, not a 500."""
        report = READINESS.evaluate({"team_size": object()})
        self.assertIsInstance(report.score, int)


class PublicationGateTests(SimpleTestCase):
    def base(self) -> dict:
        facts = complete_company()
        facts.update({
            "consent_profile_publication": True,
            "readiness_score": 90,
            "readiness_publish_threshold": 45,
            "required_disclosure_missing": 0,
            "tenant_active": True,
            "licence_document_uploaded": True,
        })
        return facts

    def test_a_ready_company_may_publish(self):
        report = PUBLICATION.evaluate(self.base())
        self.assertTrue(report.allowed)

    def test_publication_without_consent_is_blocked(self):
        facts = self.base()
        facts["consent_profile_publication"] = False
        report = PUBLICATION.evaluate(facts)
        self.assertFalse(report.allowed)
        self.assertIn("publish.consent_given", [b.rule_id for b in report.blockers])

    def test_below_threshold_is_blocked(self):
        facts = self.base()
        facts["readiness_score"] = 20
        report = PUBLICATION.evaluate(facts)
        self.assertFalse(report.allowed)

    def test_missing_required_disclosure_is_blocked(self):
        facts = self.base()
        facts["required_disclosure_missing"] = 2
        self.assertFalse(PUBLICATION.evaluate(facts).allowed)


class CampaignGateTests(SimpleTestCase):
    def base(self) -> dict:
        facts = complete_company()
        facts.update({
            "crowdfunding_enabled": True,
            "funding_model": "reward_donation",
            "startup_verified": True,
            "readiness_score": 95,
            "readiness_campaign_threshold": 70,
            "has_payout_account": True,
            "target_birr": "2000000.00",
            "campaign_max_target_birr": "5000000.00",
            "campaign_use_of_funds": "x" * 120,
            "delivery_commitment": "y" * 60,
            "consent_crowdfunding": True,
            "duration_days": 30,
        })
        return facts

    def test_a_qualified_company_may_open_a_campaign(self):
        self.assertTrue(CAMPAIGN.evaluate(self.base()).allowed)

    def test_an_equity_model_is_always_blocked(self):
        """
        Offering shares turns this into a securities offering, which needs an
        ECMA licence the platform does not hold. There is no configuration that
        makes this pass.
        """
        facts = self.base()
        facts["funding_model"] = "equity"
        report = CAMPAIGN.evaluate(facts)
        self.assertFalse(report.allowed)
        self.assertIn("campaign.reward_model_only", [b.rule_id for b in report.blockers])

    def test_an_unverified_company_cannot_take_public_money(self):
        for key in ("startup_verified", "licence_document_verified", "tin_document_verified"):
            facts = self.base()
            facts[key] = False
            self.assertFalse(
                CAMPAIGN.evaluate(facts).allowed, f"{key}=False should block a campaign"
            )

    def test_the_campaign_bar_is_higher_than_the_publication_bar(self):
        facts = self.base()
        facts["readiness_score"] = 50
        self.assertFalse(CAMPAIGN.evaluate(facts).allowed)

        publication = dict(facts)
        publication.update({
            "consent_profile_publication": True,
            "readiness_publish_threshold": 45,
            "required_disclosure_missing": 0,
            "tenant_active": True,
        })
        self.assertTrue(PUBLICATION.evaluate(publication).allowed)

    def test_a_target_over_the_cap_is_blocked(self):
        facts = self.base()
        facts["target_birr"] = "50000000.00"
        self.assertFalse(CAMPAIGN.evaluate(facts).allowed)

    def test_no_payout_account_is_blocked(self):
        facts = self.base()
        facts["has_payout_account"] = False
        self.assertFalse(CAMPAIGN.evaluate(facts).allowed)


class IntroductionGateTests(SimpleTestCase):
    def base(self) -> dict:
        return {
            "investor_accredited": True,
            "contact_sharing_consent": True,
            "startup_published": True,
            "has_open_intro_request": False,
            "message": "I run a manufacturing business in Akaky and read your verified licence.",
        }

    def test_an_accredited_investor_may_request(self):
        self.assertTrue(INTRODUCTION.evaluate(self.base()).allowed)

    def test_an_unattested_investor_is_blocked(self):
        facts = self.base()
        facts["investor_accredited"] = False
        self.assertFalse(INTRODUCTION.evaluate(facts).allowed)

    def test_no_consent_means_no_request(self):
        facts = self.base()
        facts["contact_sharing_consent"] = False
        self.assertFalse(INTRODUCTION.evaluate(facts).allowed)

    def test_a_duplicate_open_request_is_blocked(self):
        facts = self.base()
        facts["has_open_intro_request"] = True
        self.assertFalse(INTRODUCTION.evaluate(facts).allowed)

    def test_a_thin_message_warns_but_does_not_block(self):
        facts = self.base()
        facts["message"] = "hi"
        report = INTRODUCTION.evaluate(facts)
        self.assertTrue(report.allowed)
        self.assertTrue(report.warnings)


class NeedIndexTests(SimpleTestCase):
    def test_need_has_no_blocking_rules(self):
        """
        The need index ranks; it never gates. If a BLOCK rule ever appears here
        it would silently start deciding who may raise money.
        """
        for rule in NEED.rules:
            self.assertIsNot(rule.severity, Severity.BLOCK, f"{rule.id} blocks")

    def test_a_rural_early_stage_job_creating_company_ranks_above_an_addis_one(self):
        rural = {
            "is_addis": False, "stage": "prototype", "jobs_created": 12,
            "import_substitution": True, "women_led": True,
            "progress_pct": 20, "days_remaining": 10,
        }
        addis = {
            "is_addis": True, "stage": "growth", "jobs_created": 0,
            "import_substitution": False, "women_led": False, "youth_led": False,
            "progress_pct": 80, "days_remaining": 60,
        }
        self.assertGreater(NEED.evaluate(rural).score, NEED.evaluate(addis).score)

    def test_the_index_is_bounded(self):
        for facts in ({}, {"is_addis": False, "stage": "idea", "jobs_created": 99}):
            score = NEED.evaluate(facts).score
            self.assertGreaterEqual(score, 0)
            self.assertLessEqual(score, 100)


class RulebookIntegrityTests(SimpleTestCase):
    def test_every_rule_id_is_unique_across_the_whole_book(self):
        seen: set[str] = set()
        for ruleset in ALL_RULESETS:
            for rule in ruleset.rules:
                self.assertNotIn(rule.id, seen, f"duplicate rule id {rule.id}")
                seen.add(rule.id)

    def test_every_rule_has_bilingual_messages(self):
        for ruleset in ALL_RULESETS:
            for rule in ruleset.rules:
                self.assertTrue(rule.pass_en, f"{rule.id} missing pass_en")
                self.assertTrue(rule.pass_am, f"{rule.id} missing pass_am")
                self.assertTrue(rule.fail_en, f"{rule.id} missing fail_en")
                self.assertTrue(rule.fail_am, f"{rule.id} missing fail_am")

    def test_scored_rulesets_total_100(self):
        for ruleset in (READINESS, NEED):
            total = sum(rule.points for rule in ruleset.rules)
            self.assertEqual(total, 100, f"{ruleset.name} totals {total}, not 100")

    def test_get_ruleset_rejects_an_unknown_name(self):
        with self.assertRaises(KeyError):
            get_ruleset("does-not-exist")
