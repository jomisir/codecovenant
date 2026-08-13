"""
Running the rulebook against real records, and writing the results back.

`readiness_score`, `completeness_pct` and `need_index` are denormalised read
models. This module is the only thing that writes them — no serializer, no view
and no admin form touches those columns, so a score always corresponds to a rule
evaluation that actually happened.
"""

from __future__ import annotations

from django.utils import timezone

from .engine import Report
from .facts import campaign_facts, introduction_facts, startup_facts
from .rules import CAMPAIGN, INTRODUCTION, NEED, PUBLICATION, READINESS, RISK


def score_startup(startup, *, persist: bool = True) -> Report:
    """Evaluate readiness and store the result on the startup row."""
    facts = startup_facts(startup)
    report = READINESS.evaluate(facts)

    if persist:
        total_weight = facts.get("disclosure_total_weight") or 0
        answered_weight = facts.get("disclosure_answered_weight") or 0
        completeness = round(100 * answered_weight / total_weight) if total_weight else 0

        startup.readiness_score = report.score
        startup.completeness_pct = completeness
        startup.scored_at = timezone.now()
        startup.save(
            update_fields=["readiness_score", "completeness_pct", "scored_at", "updated_at"]
        )
    return report


def check_publication(startup, *, refresh: bool = True) -> Report:
    """May this profile go live? Re-scores readiness first unless told not to."""
    if refresh:
        score_startup(startup)
        startup.refresh_from_db(fields=["readiness_score", "completeness_pct"])
    return PUBLICATION.evaluate(startup_facts(startup))


def check_introduction(*, startup, investor_profile, message: str, consent: bool) -> Report:
    return INTRODUCTION.evaluate(
        introduction_facts(
            startup=startup,
            investor_profile=investor_profile,
            message=message,
            consent=consent,
        )
    )


def check_campaign(campaign, *, refresh: bool = True) -> Report:
    if refresh:
        score_startup(campaign.startup)
        campaign.startup.refresh_from_db(fields=["readiness_score", "completeness_pct"])
    return CAMPAIGN.evaluate(campaign_facts(campaign))


def score_need(campaign, *, persist: bool = True) -> Report:
    """Compute and store the campaign's need index. Ranking only."""
    report = NEED.evaluate(campaign_facts(campaign))
    if persist:
        campaign.need_index = report.score
        campaign.save(update_fields=["need_index", "updated_at"])
    return report


def assess_risk(startup) -> Report:
    return RISK.evaluate(startup_facts(startup))


def full_startup_assessment(startup) -> dict:
    """Everything a reviewer or a founder dashboard needs, in one payload."""
    readiness = score_startup(startup)
    startup.refresh_from_db(fields=["readiness_score", "completeness_pct"])
    publication = check_publication(startup, refresh=False)
    risk = assess_risk(startup)
    return {
        "startup": {
            "id": str(startup.pk),
            "slug": startup.slug,
            "name_en": startup.name_en,
            "name_am": startup.name_am,
            "readiness_score": startup.readiness_score,
            "completeness_pct": startup.completeness_pct,
            "status": startup.status,
        },
        "readiness": readiness.as_dict(),
        "publication": publication.as_dict(),
        "risk": risk.as_dict(),
    }


def rescore_all(queryset=None) -> dict[str, int]:
    """Batch rescore. Used by the seed command and the `run_rules` command."""
    from apps.campaigns.models import Campaign
    from apps.startups.models import Startup

    startups = queryset if queryset is not None else Startup.objects.filter(deleted_at__isnull=True)
    startup_count = 0
    for startup in startups.select_related("tenant", "sector", "region").prefetch_related(
        "documents", "disclosure_values__field", "team_members", "verifications"
    ):
        score_startup(startup)
        startup_count += 1

    campaign_count = 0
    for campaign in Campaign.objects.select_related("startup", "tenant").all():
        score_need(campaign)
        campaign_count += 1

    return {"startups": startup_count, "campaigns": campaign_count}
