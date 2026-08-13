"""
Adapters from Django models to the plain fact dictionaries the rulebook eats.

Keeping this separate from rules.py is what lets the rules run with no database
at all — the CLI can load facts from JSON and get the same verdict the API
would give, which is how you test a rule change before it touches live data.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.utils import timezone

# Disclosure keys the readiness rules read. Kept here rather than hardcoded in
# rules.py so the questionnaire and the scoring stay in one relationship.
DISCLOSURE_KEY_MAP = {
    "revenue_band": "revenue_band",
    "customer_band": "customer_band",
    "growth_trend": "growth_trend",
    "key_milestone": "key_milestone",
    "legal_form": "legal_form",
    "jobs_created": "jobs_created",
    "import_substitution": "import_substitution",
    "women_led": "women_led",
    "youth_led": "youth_led",
    "declared_risks": "declared_risks",
    "existing_investors": "existing_investors",
    "licences_held": "licences_held",
    "licences_pending": "licences_pending",
}


def _document_flags(startup) -> dict[str, bool]:
    """Which document types exist, and which of those have been verified."""
    flags = {
        "licence_document_uploaded": False,
        "licence_document_verified": False,
        "tin_document_uploaded": False,
        "tin_document_verified": False,
        "financial_summary_uploaded": False,
        "financial_summary_verified": False,
        "pitch_deck_uploaded": False,
    }
    mapping = {
        "business_licence": ("licence_document_uploaded", "licence_document_verified"),
        "registration_certificate": ("licence_document_uploaded", "licence_document_verified"),
        "tin_certificate": ("tin_document_uploaded", "tin_document_verified"),
        "financial_summary": ("financial_summary_uploaded", "financial_summary_verified"),
        "pitch_deck": ("pitch_deck_uploaded", None),
    }
    for document in startup.documents.all():
        if document.deleted_at is not None:
            continue
        keys = mapping.get(document.doc_type)
        if not keys:
            continue
        uploaded_key, verified_key = keys
        flags[uploaded_key] = True
        if verified_key and document.is_verified:
            flags[verified_key] = True
    return flags


def _disclosure_values(startup) -> dict[str, Any]:
    """Answered disclosure values, keyed by field key. Unanswered stays absent."""
    values: dict[str, Any] = {}
    for value in startup.disclosure_values.select_related("field"):
        if value.is_answered:
            values[value.field.key] = value.display_value
    return values


def startup_facts(startup, *, extra: dict | None = None) -> dict[str, Any]:
    """Everything the readiness, publication and risk rulesets need."""
    from apps.accounts.models import ConsentPurpose, ConsentRecord

    documents = _document_flags(startup)
    disclosure = _disclosure_values(startup)

    required_missing_keys: list[str] = []
    answered_weight = 0
    total_weight = 0
    for field in _active_fields():
        total_weight += field.weight
        if field.key in disclosure:
            answered_weight += field.weight
        elif field.is_required:
            required_missing_keys.append(field.key)

    verification = startup.active_verification
    verification_age_days = 0
    if verification and verification.verified_at:
        verification_age_days = (timezone.now() - verification.verified_at).days

    owner_ids = list(
        startup.tenant.memberships.filter(is_active=True).values_list("user_id", flat=True)
    )
    publication_consent = ConsentRecord.objects.filter(
        user_id__in=owner_ids,
        purpose=ConsentPurpose.PROFILE_PUBLICATION,
        granted=True,
        withdrawn_at__isnull=True,
    ).exists()
    crowdfunding_consent = ConsentRecord.objects.filter(
        user_id__in=owner_ids,
        purpose=ConsentPurpose.CROWDFUNDING,
        granted=True,
        withdrawn_at__isnull=True,
    ).exists()

    region_slug = getattr(startup.region, "slug", "") or ""
    parent_slug = getattr(getattr(startup.region, "parent", None), "slug", "") or ""

    facts: dict[str, Any] = {
        # identity
        "startup_id": str(startup.pk),
        "name_en": startup.name_en,
        "name_am": startup.name_am,
        "sector": getattr(startup.sector, "slug", "") or "",
        "stage": startup.stage,
        "region": region_slug,
        "is_addis": "addis" in region_slug or "addis" in parent_slug,
        "founded_year": startup.founded_year,
        "website": startup.website,
        "legal_form": startup.legal_form or disclosure.get("legal_form", ""),
        "licence_number": startup.licence_number,
        "tin": startup.tin,
        "tenant_active": startup.tenant.is_active,
        # documents and verification
        **documents,
        "startup_verified": bool(verification),
        "verified_by": getattr(verification, "verified_by_name", "") if verification else "",
        "verified_at": (
            verification.verified_at.isoformat() if verification and verification.verified_at else None
        ),
        "verification_age_days": verification_age_days,
        # disclosure
        "revenue_band": disclosure.get("revenue_band"),
        "customer_band": disclosure.get("customer_band"),
        "growth_trend": disclosure.get("growth_trend"),
        "key_milestone": disclosure.get("key_milestone"),
        "jobs_created": disclosure.get("jobs_created"),
        "import_substitution": _as_bool(disclosure.get("import_substitution")),
        "women_led": _as_bool(disclosure.get("women_led")),
        "youth_led": _as_bool(disclosure.get("youth_led")),
        "declared_risks": disclosure.get("declared_risks"),
        "disclosure_answered_weight": answered_weight,
        "disclosure_total_weight": total_weight,
        "required_disclosure_missing": len(required_missing_keys),
        "required_disclosure_missing_keys": required_missing_keys,
        # team
        "team_size": startup.team_size,
        "team_members_listed": startup.team_members.count(),
        # ask
        "capital_sought_birr": startup.capital_sought_birr,
        "use_of_funds": startup.use_of_funds_en or startup.use_of_funds_am,
        # scores carried forward from the last readiness run. The publication
        # and campaign gates compare against these, so they have to be in the
        # fact set — without them every threshold rule silently reads zero and
        # blocks everything.
        "readiness_score": startup.readiness_score,
        "completeness_pct": startup.completeness_pct,
        # community
        "signal_count": startup.signal_count,
        # consent
        "consent_profile_publication": publication_consent,
        "consent_crowdfunding": crowdfunding_consent,
        # platform config
        "readiness_publish_threshold": settings.JEBENA["READINESS_PUBLISH_THRESHOLD"],
        "readiness_campaign_threshold": settings.JEBENA["READINESS_CAMPAIGN_THRESHOLD"],
        "crowdfunding_enabled": settings.JEBENA["CROWDFUNDING_ENABLED"],
        "campaign_max_target_birr": settings.JEBENA["CAMPAIGN_MAX_TARGET_BIRR"],
        "startup_published": startup.is_published,
    }
    if extra:
        facts.update(extra)
    return facts


def campaign_facts(campaign, *, extra: dict | None = None) -> dict[str, Any]:
    """Startup facts plus everything specific to one campaign."""
    facts = startup_facts(campaign.startup)

    days_remaining = None
    if campaign.ends_at:
        days_remaining = max(0, (campaign.ends_at - timezone.now()).days)
    duration_days = None
    if campaign.starts_at and campaign.ends_at:
        duration_days = max(0, (campaign.ends_at - campaign.starts_at).days)

    payout_name = (campaign.payout_account_name or "").strip().lower()
    company_name = (campaign.startup.name_en or "").strip().lower()
    name_matches = bool(payout_name) and (
        payout_name in company_name or company_name in payout_name
    )

    facts.update(
        {
            "campaign_id": str(campaign.pk),
            "funding_model": campaign.funding_model,
            "target_birr": campaign.target_birr,
            "raised_birr": campaign.raised_birr,
            "held_birr": campaign.held_balance_birr,
            "progress_pct": campaign.progress_pct,
            "days_remaining": days_remaining if days_remaining is not None else 999,
            "duration_days": duration_days or 0,
            "campaign_use_of_funds": campaign.use_of_funds_en or campaign.use_of_funds_am,
            "delivery_commitment": (
                campaign.delivery_commitment_en or campaign.delivery_commitment_am
            ),
            "has_payout_account": bool(campaign.payout_account_number),
            "payout_name_matches_company": name_matches,
            "rewards_count": campaign.rewards.count(),
            "contributor_count": campaign.contributor_count,
        }
    )
    if extra:
        facts.update(extra)
    return facts


def introduction_facts(
    *, startup, investor_profile, message: str = "", consent: bool = False
) -> dict[str, Any]:
    from apps.intros.models import IntroRequest, IntroStatus

    has_open = IntroRequest.objects.filter(
        startup=startup, investor=investor_profile, status=IntroStatus.PENDING
    ).exists()
    return {
        "startup_id": str(startup.pk),
        "startup_published": startup.is_published,
        "investor_accredited": investor_profile.is_accredited,
        "investor_verified": investor_profile.is_verified,
        "contact_sharing_consent": consent,
        "has_open_intro_request": has_open,
        "message": message,
    }


def _active_fields():
    from apps.disclosure.models import DisclosureField

    return list(DisclosureField.objects.filter(is_active=True))


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"true", "yes", "1", "y", "አዎ"}


def json_safe(facts: dict[str, Any]) -> dict[str, Any]:
    """Make a fact dict serialisable — Decimals and dates become strings."""
    clean: dict[str, Any] = {}
    for key, value in facts.items():
        if isinstance(value, Decimal):
            clean[key] = str(value)
        elif isinstance(value, date):
            clean[key] = value.isoformat()
        else:
            clean[key] = value
    return clean
