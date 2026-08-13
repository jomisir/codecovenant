"""The operator console: review queue, verification decisions, publication."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasCapability
from apps.accounts.roles import Cap
from apps.campaigns.models import Campaign, CampaignStatus
from apps.scoring.services import assess_risk, check_campaign, check_publication, score_startup
from apps.security.audit import record
from apps.security.models import AuditAction
from apps.startups.models import PublicationStatus, Startup

from .models import (
    ReviewQueueItem,
    SubjectType,
    Verification,
    VerificationMethod,
    VerificationStatus,
)


class VerificationSerializer(serializers.ModelSerializer):
    subject_label = serializers.SerializerMethodField()

    class Meta:
        model = Verification
        fields = (
            "id", "subject_type", "subject_label", "startup", "document",
            "investor", "campaign", "method", "status", "note",
            "evidence_reference", "verified_by_name", "verified_at",
            "expires_at", "created_at",
        )
        read_only_fields = ("id", "verified_by_name", "verified_at", "created_at")

    def get_subject_label(self, obj) -> str:
        subject = obj.subject
        return str(subject) if subject else ""


class ReviewQueueSerializer(serializers.ModelSerializer):
    startup_name = serializers.CharField(source="startup.name_en", read_only=True, default="")
    startup_slug = serializers.SlugField(source="startup.slug", read_only=True, default="")
    readiness_score = serializers.IntegerField(
        source="startup.readiness_score", read_only=True, default=0
    )
    document_type = serializers.CharField(source="document.doc_type", read_only=True, default="")
    campaign_slug = serializers.SlugField(source="campaign.slug", read_only=True, default="")
    submitted_by_email = serializers.EmailField(
        source="submitted_by.email", read_only=True, default=""
    )
    claimed_by_email = serializers.EmailField(
        source="claimed_by.email", read_only=True, default=""
    )

    class Meta:
        model = ReviewQueueItem
        fields = (
            "id", "item_type", "state", "startup", "startup_name", "startup_slug",
            "readiness_score", "document", "document_type", "campaign",
            "campaign_slug", "submitted_by_email", "claimed_by_email",
            "claimed_at", "resolved_at", "resolution_note", "rules_snapshot",
            "created_at",
        )
        read_only_fields = fields


class ReviewQueueViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ReviewQueueItem.objects.select_related(
        "startup", "document", "campaign", "submitted_by", "claimed_by"
    ).all()
    serializer_class = ReviewQueueSerializer
    permission_classes = [HasCapability]
    required_capabilities = [Cap.MODERATION_QUEUE_VIEW]
    filterset_fields = ["item_type", "state"]
    ordering_fields = ["created_at", "state"]

    @action(detail=True, methods=["post"], url_path="claim")
    def claim(self, request, pk=None):
        item = self.get_object()
        if item.state != ReviewQueueItem.State.OPEN:
            return Response(
                {
                    "error": {
                        "code": "already_claimed",
                        "detail": f"Claimed by {item.claimed_by.email if item.claimed_by else 'someone else'}.",
                    }
                },
                status=status.HTTP_409_CONFLICT,
            )
        item.state = ReviewQueueItem.State.CLAIMED
        item.claimed_by = request.user
        item.claimed_at = timezone.now()
        item.save(update_fields=["state", "claimed_by", "claimed_at"])
        return Response(self.get_serializer(item).data)

    @action(detail=True, methods=["post"], url_path="dismiss")
    def dismiss(self, request, pk=None):
        item = self.get_object()
        item.state = ReviewQueueItem.State.DISMISSED
        item.resolved_by = request.user
        item.resolved_at = timezone.now()
        item.resolution_note = str(request.data.get("note", ""))[:2000]
        item.save(update_fields=["state", "resolved_by", "resolved_at", "resolution_note"])
        return Response(self.get_serializer(item).data)


class VerificationViewSet(viewsets.ModelViewSet):
    queryset = Verification.objects.select_related(
        "startup", "document", "investor", "campaign", "verified_by"
    ).all()
    serializer_class = VerificationSerializer
    permission_classes = [HasCapability]
    capability_map = {
        "GET": [Cap.MODERATION_QUEUE_VIEW],
        "HEAD": [Cap.MODERATION_QUEUE_VIEW],
        "OPTIONS": [Cap.MODERATION_QUEUE_VIEW],
        "POST": [Cap.MODERATION_VERIFY_SUBJECT],
        "PUT": [Cap.MODERATION_VERIFY_SUBJECT],
        "PATCH": [Cap.MODERATION_VERIFY_SUBJECT],
        "DELETE": [Cap.MODERATION_VERIFY_SUBJECT],
    }
    filterset_fields = ["subject_type", "status", "method"]

    @action(detail=False, methods=["post"], url_path="decide")
    def decide(self, request):
        """
        Record a verification decision.

        A 'verified' outcome always carries the verifier's name and the moment
        it happened — the model refuses to store one without them, so a badge on
        screen can always be attributed.
        """
        subject_type = request.data.get("subject_type")
        subject_id = request.data.get("subject_id")
        decision = request.data.get("decision")
        method = request.data.get("method", VerificationMethod.DOCUMENT_REVIEW)
        note = str(request.data.get("note", ""))[:2000]
        evidence = str(request.data.get("evidence_reference", ""))[:180]

        if decision not in {VerificationStatus.VERIFIED, VerificationStatus.REJECTED}:
            raise ValidationError({"decision": "Send either 'verified' or 'rejected'."})

        verification = Verification(
            subject_type=subject_type,
            method=method,
            note=note,
            evidence_reference=evidence,
        )
        target = self._attach_subject(verification, subject_type, subject_id)

        if decision == VerificationStatus.VERIFIED:
            verification.status = VerificationStatus.VERIFIED
            verification.verified_by = request.user
            verification.verified_by_name = request.user.full_name or request.user.email
            verification.verified_at = timezone.now()
            expires = request.data.get("expires_at")
            if expires:
                verification.expires_at = expires
        else:
            verification.status = VerificationStatus.REJECTED
            verification.verified_by = request.user
            verification.verified_by_name = request.user.full_name or request.user.email

        verification.save()

        startup = verification.startup or getattr(verification.document, "startup", None)
        if startup is not None:
            score_startup(startup)

        record(
            AuditAction.VERIFICATION_DECIDED,
            request=request,
            subject=verification,
            tenant=getattr(startup, "tenant", None),
            metadata={
                "subject_type": subject_type,
                "subject_id": str(subject_id),
                "decision": decision,
                "method": method,
                "evidence_reference": evidence,
            },
        )
        ReviewQueueItem.objects.filter(
            document=verification.document, state__in=["open", "claimed"]
        ).update(
            state=ReviewQueueItem.State.RESOLVED,
            resolved_by=request.user,
            resolved_at=timezone.now(),
            resolution_note=f"Verification {decision}",
        )
        return Response(VerificationSerializer(verification).data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _attach_subject(verification: Verification, subject_type: str, subject_id):
        from apps.investors.models import InvestorProfile
        from apps.startups.models import Document

        if subject_type == SubjectType.STARTUP:
            target = Startup.objects.filter(pk=subject_id).first()
            verification.startup = target
        elif subject_type == SubjectType.DOCUMENT:
            target = Document.objects.filter(pk=subject_id).select_related("startup").first()
            verification.document = target
            verification.startup = getattr(target, "startup", None)
        elif subject_type == SubjectType.INVESTOR:
            target = InvestorProfile.objects.filter(pk=subject_id).first()
            verification.investor = target
        elif subject_type == SubjectType.CAMPAIGN:
            target = Campaign.objects.filter(pk=subject_id).first()
            verification.campaign = target
        else:
            raise ValidationError(
                {"subject_type": "Use one of: startup, document, investor, campaign."}
            )
        if target is None:
            raise ValidationError({"subject_id": "No such record."})
        return target


class PublicationDecisionView(APIView):
    """Approve or reject a startup's request to be published."""

    permission_classes = [HasCapability]
    required_capabilities = [Cap.MODERATION_APPROVE_PUBLICATION]

    def post(self, request, slug: str):
        startup = Startup.objects.filter(slug=slug).select_related("tenant").first()
        if startup is None:
            return Response(
                {"error": {"code": "not_found", "detail": "No company with that identifier."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        approve = bool(request.data.get("approve"))
        note = str(request.data.get("note", ""))[:2000]

        if approve:
            report = check_publication(startup)
            if not report.allowed:
                return Response(
                    {
                        "error": {
                            "code": "not_eligible",
                            "detail": "This profile still fails a publication rule. It cannot be approved.",
                        },
                        "blockers": [outcome.as_dict() for outcome in report.blockers],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            startup.publish(actor=request.user)
        else:
            if not request.user.has_cap(Cap.MODERATION_REJECT_PUBLICATION):
                raise PermissionDenied("Your role cannot reject a publication.")
            startup.status = PublicationStatus.REJECTED
            startup.review_note = note
            startup.save(update_fields=["status", "review_note", "updated_at"])

        record(
            AuditAction.PUBLICATION_DECIDED,
            request=request,
            subject=startup,
            tenant=startup.tenant,
            metadata={"approved": approve, "note": note, "slug": startup.slug},
        )
        ReviewQueueItem.objects.filter(
            startup=startup,
            item_type=ReviewQueueItem.ItemType.STARTUP_PUBLICATION,
            state__in=["open", "claimed"],
        ).update(
            state=ReviewQueueItem.State.RESOLVED,
            resolved_by=request.user,
            resolved_at=timezone.now(),
            resolution_note=note or ("Approved" if approve else "Rejected"),
        )
        return Response({"slug": startup.slug, "status": startup.status})


class CampaignDecisionView(APIView):
    """
    Approve or reject a crowdfunding campaign.

    Approval takes CAMPAIGN_APPROVE, which moderators do not hold — letting the
    public pay money into a campaign is an administrator's decision. Suspension
    is the other way round: a moderator can stop a live campaign immediately
    without waiting for an admin, because stopping harm should never queue.
    """

    permission_classes = [HasCapability]
    required_capabilities = [Cap.CAMPAIGN_VIEW_ANY]

    def post(self, request, slug: str):
        campaign = Campaign.objects.filter(slug=slug).select_related("startup", "tenant").first()
        if campaign is None:
            return Response(
                {"error": {"code": "not_found", "detail": "No campaign with that identifier."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        decision = request.data.get("decision")
        note = str(request.data.get("note", ""))[:2000]

        if decision == "approve":
            if not request.user.has_cap(Cap.CAMPAIGN_APPROVE):
                raise PermissionDenied(
                    "Approving a campaign takes an administrator. A moderator can "
                    "verify documents and suspend a campaign, but not open it for "
                    "contributions."
                )
            report = check_campaign(campaign)
            if not report.allowed:
                return Response(
                    {
                        "error": {
                            "code": "not_eligible",
                            "detail": "This campaign still fails a crowdfunding rule and cannot be opened.",
                        },
                        "blockers": [outcome.as_dict() for outcome in report.blockers],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )
            campaign.status = CampaignStatus.LIVE
            campaign.approved_by = request.user
            campaign.approved_at = timezone.now()
            campaign.review_note = note
            if campaign.starts_at is None:
                campaign.starts_at = timezone.now()
            campaign.save(
                update_fields=[
                    "status", "approved_by", "approved_at", "review_note",
                    "starts_at", "updated_at",
                ]
            )
            audit_action = AuditAction.CAMPAIGN_APPROVED

        elif decision == "suspend":
            if not request.user.has_cap(Cap.CAMPAIGN_SUSPEND):
                raise PermissionDenied("Your role cannot suspend a campaign.")
            campaign.status = CampaignStatus.SUSPENDED
            campaign.suspended_reason = note or "Suspended pending review"
            campaign.save(update_fields=["status", "suspended_reason", "updated_at"])
            audit_action = AuditAction.CAMPAIGN_SUSPENDED

        elif decision == "reject":
            if not request.user.has_cap(Cap.CAMPAIGN_APPROVE):
                raise PermissionDenied("Rejecting a campaign takes an administrator.")
            campaign.status = CampaignStatus.REJECTED
            campaign.review_note = note
            campaign.save(update_fields=["status", "review_note", "updated_at"])
            audit_action = AuditAction.CAMPAIGN_SUSPENDED

        else:
            raise ValidationError({"decision": "Send one of: approve, reject, suspend."})

        record(
            audit_action,
            request=request,
            subject=campaign,
            tenant=campaign.tenant,
            metadata={"decision": decision, "note": note, "slug": campaign.slug},
        )
        ReviewQueueItem.objects.filter(
            campaign=campaign, state__in=["open", "claimed"]
        ).update(
            state=ReviewQueueItem.State.RESOLVED,
            resolved_by=request.user,
            resolved_at=timezone.now(),
            resolution_note=note or decision,
        )
        return Response({"slug": campaign.slug, "status": campaign.status})


class ConsoleOverviewView(APIView):
    """Numbers for the console landing page."""

    permission_classes = [HasCapability]
    required_capabilities = [Cap.MODERATION_QUEUE_VIEW]

    def get(self, request):
        from django.contrib.auth import get_user_model

        from apps.campaigns.models import Contribution, ContributionStatus, Disbursement
        from apps.intros.models import IntroRequest

        User = get_user_model()
        payload = {
            "queue": {
                "open": ReviewQueueItem.objects.filter(state="open").count(),
                "claimed": ReviewQueueItem.objects.filter(state="claimed").count(),
            },
            "startups": {
                "total": Startup.objects.filter(deleted_at__isnull=True).count(),
                "published": Startup.objects.filter(status="published").count(),
                "in_review": Startup.objects.filter(status="in_review").count(),
            },
            "campaigns": {
                "live": Campaign.objects.filter(status="live").count(),
                "in_review": Campaign.objects.filter(status="in_review").count(),
                "target_met": Campaign.objects.filter(status="target_met").count(),
            },
            "introductions": {
                "pending": IntroRequest.objects.filter(status="pending").count(),
                "accepted": IntroRequest.objects.filter(status="accepted").count(),
            },
            "users": {
                role: User.objects.filter(role=role, is_active=True).count()
                for role in ("superadmin", "admin", "moderator", "investor", "startup")
            },
        }
        if request.user.has_cap(Cap.CONTRIBUTION_VIEW_ANY):
            settled = Contribution.objects.filter(status=ContributionStatus.SETTLED)
            payload["money"] = {
                "contributions_settled": settled.count(),
                "contributions_pending": Contribution.objects.filter(status="pending").count(),
                "disbursements_awaiting_approval": Disbursement.objects.filter(
                    status="requested"
                ).count(),
            }
        return Response(payload)


class RiskReviewView(APIView):
    """Risk flags for one company, as the rules engine sees them."""

    permission_classes = [HasCapability]
    required_capabilities = [Cap.MODERATION_QUEUE_VIEW]

    def get(self, request, slug: str):
        startup = Startup.objects.filter(slug=slug).first()
        if startup is None:
            return Response(
                {"error": {"code": "not_found", "detail": "No company with that identifier."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            {"slug": startup.slug, "risk": assess_risk(startup).as_dict()}
        )
