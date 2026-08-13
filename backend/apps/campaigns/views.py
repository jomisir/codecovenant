"""Campaign discovery, contribution, and the money controls."""

from __future__ import annotations

import django_filters
from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import HasCapability, IsAuthenticatedAndActive
from apps.accounts.roles import Cap
from apps.moderation.models import ReviewQueueItem
from apps.payments.services import (
    PaymentError,
    approve_disbursement,
    execute_disbursement,
    refund_contribution,
    request_disbursement,
    start_contribution,
)
from apps.scoring.services import check_campaign, score_need
from apps.security.audit import record
from apps.security.models import AuditAction

from .models import (
    Campaign,
    CampaignReward,
    CampaignStatus,
    Contribution,
    ContributionStatus,
    Disbursement,
    DisbursementStatus,
)
from .serializers import (
    CampaignCardSerializer,
    CampaignDetailSerializer,
    CampaignRewardSerializer,
    CampaignWriteSerializer,
    ContributionCreateSerializer,
    ContributionSerializer,
    DisbursementSerializer,
    LedgerEntrySerializer,
    PublicContributionSerializer,
)


class CampaignFilter(django_filters.FilterSet):
    sector = django_filters.CharFilter(field_name="startup__sector__slug")
    region = django_filters.CharFilter(method="filter_region")
    status = django_filters.CharFilter(field_name="status")
    ending_within_days = django_filters.NumberFilter(method="filter_ending")
    q = django_filters.CharFilter(method="filter_search")

    class Meta:
        model = Campaign
        fields = ["sector", "region", "status"]

    def filter_region(self, queryset, name, value):
        return queryset.filter(
            Q(startup__region__slug=value) | Q(startup__region__parent__slug=value)
        )

    def filter_ending(self, queryset, name, value):
        from datetime import timedelta

        from django.utils import timezone

        cutoff = timezone.now() + timedelta(days=int(value))
        return queryset.filter(ends_at__lte=cutoff, ends_at__gte=timezone.now())

    def filter_search(self, queryset, name, value):
        return queryset.filter(
            Q(title_en__icontains=value)
            | Q(title_am__icontains=value)
            | Q(startup__name_en__icontains=value)
            | Q(startup__name_am__icontains=value)
        )


CAMPAIGN_SORTS = {
    # Default: need first. This is what "for local Ethiopians' advantage" means
    # in practice — the companies least served by the existing informal network
    # are the ones the feed puts in front of you. It changes what is seen, never
    # where anyone's money goes.
    "need": ("-need_index", "-created_at"),
    "ending": ("ends_at",),
    "progress": ("-raised_birr",),
    "recent": ("-created_at",),
}


class CampaignViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticatedAndActive]
    filterset_class = CampaignFilter
    lookup_field = "slug"

    def get_queryset(self):
        user = self.request.user
        base = Campaign.objects.select_related(
            "startup__sector", "startup__region", "tenant"
        ).prefetch_related("rewards", "verifications")
        if user.has_cap(Cap.CAMPAIGN_VIEW_ANY):
            return base
        return base.filter(
            Q(status__in=["live", "target_met", "closed"])
            | Q(tenant_id__in=getattr(self.request, "member_tenant_ids", set()))
        )

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return CampaignWriteSerializer
        if self.action == "list":
            return CampaignCardSerializer
        return CampaignDetailSerializer

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        sort = self.request.query_params.get("sort", "need")
        return queryset.order_by(*CAMPAIGN_SORTS.get(sort, CAMPAIGN_SORTS["need"]))

    def _require_member(self, campaign: Campaign) -> None:
        if campaign.tenant_id in getattr(self.request, "member_tenant_ids", set()):
            return
        raise PermissionDenied("This campaign belongs to another organisation.")

    def perform_create(self, serializer):
        user = self.request.user
        if not user.has_cap(Cap.CAMPAIGN_CREATE_OWN):
            raise PermissionDenied("Only a startup account can open a campaign.")
        startup = serializer.validated_data["startup"]
        if startup.tenant_id not in getattr(self.request, "member_tenant_ids", set()):
            raise PermissionDenied("You can only run a campaign for your own company.")
        campaign = serializer.save(tenant=startup.tenant, created_by=user)
        score_need(campaign)

    def perform_update(self, serializer):
        campaign = serializer.instance
        self._require_member(campaign)
        if campaign.status in (CampaignStatus.LIVE, CampaignStatus.TARGET_MET):
            # Editing the terms under contributors who have already paid is not
            # allowed. Only the narrative fields stay open once money is in.
            locked = {
                "target_birr", "minimum_viable_birr", "payout_account_number",
                "payout_bank_code", "payout_account_name", "ends_at",
            }
            attempted = locked & set(serializer.validated_data)
            if attempted:
                raise ValidationError(
                    {
                        field: "This cannot be changed once the campaign is live and "
                        "people have contributed. Contact support to make a correction."
                        for field in attempted
                    }
                )
        campaign = serializer.save()
        score_need(campaign)

    # -- rewards ------------------------------------------------------------
    @action(detail=True, methods=["get", "post"], url_path="rewards")
    def rewards(self, request, slug=None):
        campaign = self.get_object()
        if request.method == "GET":
            return Response(CampaignRewardSerializer(campaign.rewards.all(), many=True).data)
        self._require_member(campaign)
        serializer = CampaignRewardSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reward = serializer.save(campaign=campaign)
        return Response(CampaignRewardSerializer(reward).data, status=status.HTTP_201_CREATED)

    # -- submission ---------------------------------------------------------
    @action(detail=True, methods=["get"], url_path="eligibility")
    def eligibility(self, request, slug=None):
        campaign = self.get_object()
        report = check_campaign(campaign)
        return Response(report.as_dict())

    @action(detail=True, methods=["post"], url_path="submit")
    def submit(self, request, slug=None):
        campaign = self.get_object()
        self._require_member(campaign)
        if not request.user.has_cap(Cap.CAMPAIGN_SUBMIT_REVIEW):
            raise PermissionDenied("Your role cannot submit a campaign for review.")

        report = check_campaign(campaign)
        if not report.allowed:
            return Response(
                {
                    "error": {
                        "code": "not_eligible",
                        "detail": "This campaign cannot open yet. Clear the blocking items and submit again.",
                    },
                    "blockers": [outcome.as_dict() for outcome in report.blockers],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        campaign.status = CampaignStatus.IN_REVIEW
        campaign.save(update_fields=["status", "updated_at"])
        ReviewQueueItem.objects.create(
            item_type=ReviewQueueItem.ItemType.CAMPAIGN_APPROVAL,
            campaign=campaign,
            startup=campaign.startup,
            submitted_by=request.user,
            rules_snapshot=report.as_dict(),
        )
        record(
            AuditAction.CAMPAIGN_SUBMITTED,
            request=request,
            subject=campaign,
            tenant=campaign.tenant,
            metadata={"slug": campaign.slug, "target_birr": str(campaign.target_birr)},
        )
        return Response(
            {
                "status": campaign.status,
                "warnings": [outcome.as_dict() for outcome in report.warnings],
                "detail": "Submitted for review. An administrator checks it before it can accept money.",
            }
        )

    # -- contributions ------------------------------------------------------
    @action(
        detail=True,
        methods=["post"],
        url_path="contribute",
        throttle_classes=[ScopedRateThrottle],
    )
    def contribute(self, request, slug=None):
        """Start a contribution and return the Chapa checkout URL."""
        campaign = self.get_object()
        if not request.user.has_cap(Cap.CONTRIBUTION_CREATE):
            raise PermissionDenied("Your role cannot contribute to a campaign.")

        serializer = ContributionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        reward = None
        if data.get("reward"):
            reward = CampaignReward.objects.filter(pk=data["reward"], campaign=campaign).first()
            if reward is None:
                raise ValidationError({"reward": "That reward is not on this campaign."})

        try:
            contribution = start_contribution(
                campaign=campaign,
                amount=data["amount_birr"],
                contributor=request.user,
                contributor_name=data.get("contributor_name", ""),
                contributor_email=data.get("contributor_email", "") or request.user.email,
                contributor_phone=data.get("contributor_phone", ""),
                message=data.get("message", ""),
                display_anonymously=data.get("display_anonymously", False),
                reward=reward,
                terms_ack=data["terms_ack"],
                request=request,
            )
        except PaymentError as exc:
            return Response(
                {"error": {"code": "payment_error", "detail": str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "contribution": ContributionSerializer(contribution).data,
                "checkout_url": contribution.checkout_url,
                "next": "Complete the payment with Chapa, then you will be returned here.",
            },
            status=status.HTTP_201_CREATED,
        )

    contribute.throttle_scope = "contribution"

    @action(detail=True, methods=["get"], url_path="supporters")
    def supporters(self, request, slug=None):
        campaign = self.get_object()
        settled = campaign.contributions.filter(status=ContributionStatus.SETTLED)
        return Response(
            {
                "count": settled.count(),
                "results": PublicContributionSerializer(settled[:100], many=True).data,
            }
        )

    # -- money ---------------------------------------------------------------
    @action(detail=True, methods=["get"], url_path="ledger")
    def ledger(self, request, slug=None):
        """
        The campaign's money history.

        Visible to the owning organisation and to the console. Everything the
        platform did with money raised for this campaign is here, in order,
        with nothing editable after the fact.
        """
        campaign = self.get_object()
        allowed = campaign.tenant_id in getattr(
            request, "member_tenant_ids", set()
        ) or request.user.has_cap(Cap.CONTRIBUTION_VIEW_ANY)
        if not allowed:
            raise PermissionDenied("Only the company and the platform team can see the ledger.")

        entries = campaign.ledger_entries.all()
        return Response(
            {
                "campaign": campaign.slug,
                "held_balance_birr": str(campaign.held_balance_birr),
                "raised_birr": str(campaign.raised_birr),
                "settled_total_birr": str(campaign.settled_total_birr),
                "entries": LedgerEntrySerializer(entries, many=True).data,
                "disbursements": DisbursementSerializer(
                    campaign.disbursements.all(), many=True
                ).data,
            }
        )

    @action(detail=True, methods=["post"], url_path="disbursements")
    def create_disbursement(self, request, slug=None):
        """A company asks for the money raised for its own campaign."""
        campaign = self.get_object()
        self._require_member(campaign)
        if not request.user.has_cap(Cap.DISBURSEMENT_REQUEST):
            raise PermissionDenied("Your role cannot request a payout.")

        amount = request.data.get("amount_birr")
        try:
            disbursement = request_disbursement(
                campaign=campaign,
                actor=request.user,
                amount=amount if amount is not None else None,
                note=str(request.data.get("note", ""))[:2000],
                request=request,
            )
        except PaymentError as exc:
            return Response(
                {"error": {"code": "payout_error", "detail": str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(
            DisbursementSerializer(disbursement).data, status=status.HTTP_201_CREATED
        )


class PublicCampaignViewSet(viewsets.ReadOnlyModelViewSet):
    """Live campaigns, readable without an account."""

    permission_classes = [AllowAny]
    filterset_class = CampaignFilter
    lookup_field = "slug"

    def get_queryset(self):
        return (
            Campaign.objects.filter(status__in=["live", "target_met", "closed"])
            .select_related("startup__sector", "startup__region")
            .prefetch_related("rewards", "verifications")
            .order_by(
                *CAMPAIGN_SORTS.get(
                    self.request.query_params.get("sort", "need"), CAMPAIGN_SORTS["need"]
                )
            )
        )

    def get_serializer_class(self):
        return CampaignCardSerializer if self.action == "list" else CampaignDetailSerializer


class MyContributionsView(APIView):
    permission_classes = [HasCapability]
    required_capabilities = [Cap.CONTRIBUTION_VIEW_OWN]

    def get(self, request):
        contributions = Contribution.objects.filter(
            contributor=request.user
        ).select_related("campaign")
        return Response(ContributionSerializer(contributions, many=True).data)


class DisbursementConsoleViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Payout approval and execution. Administrators only.

    A moderator holds no disbursement capability at all, so this whole viewset
    is out of their reach — see docs/RBAC.md for why that separation exists.
    """

    queryset = Disbursement.objects.select_related(
        "campaign__startup", "requested_by", "approved_by"
    ).all()
    serializer_class = DisbursementSerializer
    permission_classes = [HasCapability]
    required_capabilities = [Cap.DISBURSEMENT_APPROVE]
    filterset_fields = ["status", "campaign"]

    @action(detail=True, methods=["post"], url_path="approve")
    def approve(self, request, pk=None):
        disbursement = self.get_object()
        try:
            disbursement = approve_disbursement(
                disbursement=disbursement,
                actor=request.user,
                note=str(request.data.get("note", ""))[:2000],
                request=request,
            )
        except PaymentError as exc:
            return Response(
                {"error": {"code": "approval_error", "detail": str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(DisbursementSerializer(disbursement).data)

    @action(detail=True, methods=["post"], url_path="reject")
    def reject(self, request, pk=None):
        disbursement = self.get_object()
        if disbursement.status != DisbursementStatus.REQUESTED:
            return Response(
                {"error": {"code": "not_pending", "detail": "Only a requested payout can be rejected."}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        disbursement.status = DisbursementStatus.REJECTED
        disbursement.decision_note = str(request.data.get("note", ""))[:2000]
        disbursement.save(update_fields=["status", "decision_note"])
        return Response(DisbursementSerializer(disbursement).data)

    @action(detail=True, methods=["post"], url_path="execute")
    def execute(self, request, pk=None):
        if not request.user.has_cap(Cap.DISBURSEMENT_EXECUTE):
            raise PermissionDenied("Your role cannot execute a payout.")
        disbursement = self.get_object()
        try:
            disbursement = execute_disbursement(
                disbursement=disbursement, actor=request.user, request=request
            )
        except PaymentError as exc:
            return Response(
                {"error": {"code": "execution_error", "detail": str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(DisbursementSerializer(disbursement).data)


class ContributionConsoleViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Contribution.objects.select_related("campaign", "contributor").all()
    serializer_class = ContributionSerializer
    permission_classes = [HasCapability]
    required_capabilities = [Cap.CONTRIBUTION_VIEW_ANY]
    filterset_fields = ["status", "campaign"]
    search_fields = ["tx_ref", "chapa_reference", "contributor_email"]

    @action(detail=True, methods=["post"], url_path="refund")
    def refund(self, request, pk=None):
        if not request.user.has_cap(Cap.CONTRIBUTION_REFUND):
            raise PermissionDenied("Your role cannot refund a contribution.")
        reason = str(request.data.get("reason", "")).strip()
        if not reason:
            raise ValidationError({"reason": "Say why this contribution is being refunded."})
        try:
            contribution = refund_contribution(
                contribution=self.get_object(),
                actor=request.user,
                reason=reason,
                request=request,
            )
        except PaymentError as exc:
            return Response(
                {"error": {"code": "refund_error", "detail": str(exc)}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return Response(ContributionSerializer(contribution).data)
