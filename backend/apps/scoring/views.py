"""Rules API — the frontend reads its checklists and gates from these."""

from __future__ import annotations

from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasCapability, IsAuthenticatedAndActive
from apps.accounts.roles import Cap
from apps.campaigns.models import Campaign
from apps.startups.models import Startup

from .engine import rules_index
from .facts import json_safe, startup_facts
from .rules import ALL_RULESETS, get_ruleset
from .services import (
    assess_risk,
    check_campaign,
    check_publication,
    full_startup_assessment,
    score_need,
    score_startup,
)


class RulebookView(APIView):
    """
    The whole rulebook, as data.

    Public on purpose. A founder should be able to read exactly what the
    platform will check before they start filling anything in — that is the
    opposite of the information asymmetry this product exists to attack.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"rulesets": rules_index(ALL_RULESETS)})


class StartupAssessmentView(APIView):
    """Readiness, publication eligibility and risk flags for one startup."""

    permission_classes = [IsAuthenticatedAndActive]

    def get(self, request, slug: str):
        startup = self._get_startup(request, slug)
        if startup is None:
            return Response(
                {"error": {"code": "not_found", "detail": "That company does not exist, or is not visible to you."}},
                status=404,
            )
        payload = full_startup_assessment(startup)
        if request.query_params.get("facts") == "1" and request.user.has_cap(
            Cap.STARTUP_VIEW_ANY
        ):
            payload["facts"] = json_safe(startup_facts(startup))
        return Response(payload)

    @staticmethod
    def _get_startup(request, slug: str):
        queryset = Startup.objects.filter(slug=slug, deleted_at__isnull=True).select_related(
            "tenant", "sector", "region"
        )
        startup = queryset.first()
        if startup is None:
            return None
        user = request.user
        if user.has_cap(Cap.STARTUP_VIEW_ANY):
            return startup
        if startup.tenant_id in getattr(request, "member_tenant_ids", set()):
            return startup
        return startup if startup.is_published else None


class CampaignAssessmentView(APIView):
    permission_classes = [IsAuthenticatedAndActive]

    def get(self, request, slug: str):
        campaign = Campaign.objects.filter(slug=slug).select_related("startup", "tenant").first()
        if campaign is None:
            return Response(
                {"error": {"code": "not_found", "detail": "That campaign does not exist."}},
                status=404,
            )
        user = request.user
        visible = (
            user.has_cap(Cap.CAMPAIGN_VIEW_ANY)
            or campaign.tenant_id in getattr(request, "member_tenant_ids", set())
        )
        if not visible:
            return Response(
                {"error": {"code": "forbidden", "detail": "Only the company and reviewers can see a campaign assessment."}},
                status=403,
            )
        eligibility = check_campaign(campaign)
        need = score_need(campaign)
        return Response(
            {
                "campaign": {
                    "id": str(campaign.pk),
                    "slug": campaign.slug,
                    "title_en": campaign.title_en,
                    "status": campaign.status,
                    "need_index": campaign.need_index,
                },
                "eligibility": eligibility.as_dict(),
                "need": need.as_dict(),
            }
        )


class EvaluateFactsView(APIView):
    """
    Evaluate a hypothetical.

    Lets a reviewer answer "what would happen if this company uploaded a
    verified licence?" without touching the record. Console-only, because it
    exposes the exact shape of the gates.
    """

    permission_classes = [HasCapability]
    required_capabilities = [Cap.RULES_RUN]

    def post(self, request):
        name = request.data.get("ruleset", "readiness")
        facts = request.data.get("facts") or {}
        if not isinstance(facts, dict):
            return Response(
                {"error": {"code": "bad_facts", "detail": "Send `facts` as an object of key/value pairs."}},
                status=400,
            )
        try:
            ruleset = get_ruleset(name)
        except KeyError as exc:
            return Response({"error": {"code": "unknown_ruleset", "detail": str(exc)}}, status=400)
        return Response(ruleset.evaluate(facts).as_dict())


class RescoreView(APIView):
    """Force a rescore of one startup. Used after a bulk import or a rule change."""

    permission_classes = [HasCapability]
    required_capabilities = [Cap.RULES_RUN]

    def post(self, request, slug: str):
        startup = Startup.objects.filter(slug=slug).first()
        if startup is None:
            return Response(
                {"error": {"code": "not_found", "detail": "That company does not exist."}},
                status=404,
            )
        report = score_startup(startup)
        return Response(
            {
                "slug": startup.slug,
                "readiness_score": startup.readiness_score,
                "completeness_pct": startup.completeness_pct,
                "report": report.as_dict(),
            }
        )
