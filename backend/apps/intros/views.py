"""Introduction requests — the Track A conversion flow."""

from __future__ import annotations

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.permissions import HasCapability, IsAuthenticatedAndActive
from apps.accounts.roles import Cap
from apps.investors.models import InvestorProfile
from apps.investors.views import PublicInvestorSerializer
from apps.scoring.services import check_introduction
from apps.security.audit import record
from apps.security.models import AuditAction
from apps.startups.models import Startup

from .models import IntroRequest, IntroRequestEvent, IntroStatus


class IntroEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = IntroRequestEvent
        fields = ("id", "event_type", "metadata", "created_at")
        read_only_fields = fields


class IntroRequestSerializer(serializers.ModelSerializer):
    investor = PublicInvestorSerializer(read_only=True)
    startup_name = serializers.CharField(source="startup.name_en", read_only=True)
    startup_slug = serializers.SlugField(source="startup.slug", read_only=True)
    contact_unlocked = serializers.BooleanField(read_only=True)
    contact = serializers.SerializerMethodField()
    events = IntroEventSerializer(many=True, read_only=True)

    class Meta:
        model = IntroRequest
        fields = (
            "id", "startup_slug", "startup_name", "investor", "message", "status",
            "consent_given_at", "responded_at", "response_note", "expires_at",
            "contact_unlocked", "contact", "events", "created_at",
        )
        read_only_fields = fields

    def get_contact(self, obj) -> dict | None:
        """
        Contact details, released only on acceptance.

        Both sides get the other's details at the same moment — an introduction
        that only flowed one way would be an address-harvesting tool.
        """
        if obj.status != IntroStatus.ACCEPTED:
            return None
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return None

        viewer_is_investor = obj.investor.user_id == request.user.pk
        viewer_is_founder = obj.startup.tenant_id in getattr(
            request, "member_tenant_ids", set()
        )
        if not (viewer_is_investor or viewer_is_founder):
            return None

        if viewer_is_investor:
            owner = (
                obj.startup.tenant.memberships.filter(is_active=True, tenant_role="owner")
                .select_related("user")
                .first()
            )
            user = owner.user if owner else None
            return {
                "party": "startup",
                "name": obj.startup.name_en,
                "contact_name": user.full_name if user else "",
                "email": obj.startup.tenant.contact_email or (user.email if user else ""),
                "phone": obj.startup.tenant.contact_phone or (user.phone if user else ""),
            }
        return {
            "party": "investor",
            "name": obj.investor.display_name,
            "contact_name": obj.investor.user.full_name,
            "email": obj.investor.user.email,
            "phone": obj.investor.user.phone,
        }


class IntroRequestCreateSerializer(serializers.Serializer):
    startup = serializers.SlugField()
    message = serializers.CharField(max_length=2000, allow_blank=True)
    consent = serializers.BooleanField()

    def validate(self, attrs):
        request = self.context["request"]
        startup = Startup.objects.filter(
            slug=attrs["startup"], deleted_at__isnull=True
        ).select_related("tenant").first()
        if startup is None:
            raise serializers.ValidationError(
                {"startup": "No company with that identifier."}
            )

        profile = InvestorProfile.objects.filter(user=request.user).first()
        if profile is None:
            raise serializers.ValidationError(
                {"investor": "Complete your investor profile before requesting an introduction."}
            )

        report = check_introduction(
            startup=startup,
            investor_profile=profile,
            message=attrs["message"],
            consent=attrs["consent"],
        )
        if not report.allowed:
            raise serializers.ValidationError(
                {
                    "detail": "This introduction cannot be requested yet.",
                    "blockers": [outcome.as_dict() for outcome in report.blockers],
                }
            )

        attrs["startup_obj"] = startup
        attrs["investor_profile"] = profile
        attrs["report"] = report
        return attrs

    def create(self, validated):
        request = self.context["request"]
        intro = IntroRequest.objects.create(
            startup=validated["startup_obj"],
            investor=validated["investor_profile"],
            message=validated["message"],
            consent_given_at=timezone.now(),
            consent_policy_version=settings.JEBENA["POLICY_VERSION"],
        )
        IntroRequestEvent.objects.create(
            intro_request=intro,
            event_type=IntroRequestEvent.EventType.CREATED,
            actor=request.user,
            metadata={"message_length": len(validated["message"])},
        )
        record(
            AuditAction.INTRO_REQUESTED,
            request=request,
            subject=intro,
            tenant=intro.startup.tenant,
            metadata={
                "startup": intro.startup.slug,
                "investor": str(intro.investor_id),
                "warnings": [outcome.rule_id for outcome in validated["report"].warnings],
            },
        )
        return intro


class IntroRequestViewSet(viewsets.ModelViewSet):
    """
    Nobody sees an introduction who is not part of it.

    The queryset filters to the requesting investor and the owning organisation.
    Console roles with INTRO_VIEW_ANY see the rows for dispute handling, and
    that widening is audited by the ordinary access log.
    """

    serializer_class = IntroRequestSerializer
    permission_classes = [IsAuthenticatedAndActive]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "intro"
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        user = self.request.user
        base = IntroRequest.objects.select_related(
            "startup__tenant", "investor__user"
        ).prefetch_related("events")
        if user.has_cap(Cap.INTRO_VIEW_ANY):
            return base
        return base.filter(
            Q(investor__user=user)
            | Q(startup__tenant_id__in=getattr(self.request, "member_tenant_ids", set()))
        )

    def get_serializer_class(self):
        if self.action == "create":
            return IntroRequestCreateSerializer
        return IntroRequestSerializer

    def create(self, request, *args, **kwargs):
        if not request.user.has_cap(Cap.INTRO_REQUEST):
            raise PermissionDenied("Only an investor account can request an introduction.")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        intro = serializer.save()
        return Response(
            IntroRequestSerializer(intro, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="respond")
    def respond(self, request, pk=None):
        """Accept or decline. Only the founder side may call this."""
        intro = self.get_object()
        if intro.startup.tenant_id not in getattr(request, "member_tenant_ids", set()):
            raise PermissionDenied("Only the company can answer an introduction request.")
        if not request.user.has_cap(Cap.INTRO_RESPOND):
            raise PermissionDenied("Your role cannot answer introduction requests.")
        if intro.status != IntroStatus.PENDING:
            return Response(
                {
                    "error": {
                        "code": "already_answered",
                        "detail": f"This introduction was already {intro.get_status_display().lower()}.",
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        accept = bool(request.data.get("accept"))
        note = str(request.data.get("note", ""))[:2000]
        intro.respond(accept=accept, actor=request.user, note=note)

        record(
            AuditAction.INTRO_ANSWERED,
            request=request,
            subject=intro,
            tenant=intro.startup.tenant,
            metadata={"accepted": accept, "startup": intro.startup.slug},
        )
        if accept:
            IntroRequestEvent.objects.create(
                intro_request=intro,
                event_type=IntroRequestEvent.EventType.CONTACT_REVEALED,
                actor=request.user,
                metadata={"parties": ["investor", "startup"]},
            )
            record(
                AuditAction.CONTACT_UNLOCKED,
                request=request,
                subject=intro,
                tenant=intro.startup.tenant,
                metadata={
                    "startup": intro.startup.slug,
                    "investor": str(intro.investor_id),
                },
            )
        return Response(IntroRequestSerializer(intro, context={"request": request}).data)

    @action(detail=True, methods=["post"], url_path="withdraw")
    def withdraw(self, request, pk=None):
        intro = self.get_object()
        if intro.investor.user_id != request.user.pk:
            raise PermissionDenied("Only the investor who asked can withdraw a request.")
        if intro.status != IntroStatus.PENDING:
            return Response(
                {"error": {"code": "not_pending", "detail": "Only a pending request can be withdrawn."}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        intro.status = IntroStatus.WITHDRAWN
        intro.responded_at = timezone.now()
        intro.save(update_fields=["status", "responded_at", "updated_at"])
        IntroRequestEvent.objects.create(
            intro_request=intro,
            event_type=IntroRequestEvent.EventType.WITHDRAWN,
            actor=request.user,
        )
        return Response(IntroRequestSerializer(intro, context={"request": request}).data)


class IntroInboxView(viewsets.ViewSet):
    """Split view: what I asked for, and what was asked of my organisation."""

    permission_classes = [HasCapability]
    required_capabilities = [Cap.INTRO_VIEW_OWN]

    def list(self, request):
        sent = IntroRequest.objects.filter(investor__user=request.user).select_related(
            "startup", "investor__user"
        )
        received = IntroRequest.objects.filter(
            startup__tenant_id__in=getattr(request, "member_tenant_ids", set())
        ).select_related("startup", "investor__user")
        context = {"request": request}
        return Response(
            {
                "sent": IntroRequestSerializer(sent, many=True, context=context).data,
                "received": IntroRequestSerializer(received, many=True, context=context).data,
            }
        )
