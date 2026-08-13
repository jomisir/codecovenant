"""Investor profile, thesis, watchlist and saved searches."""

from __future__ import annotations

from django.utils import timezone
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasCapability, IsAuthenticatedAndActive
from apps.accounts.roles import Cap
from apps.startups.models import Startup
from apps.startups.serializers import StartupCardSerializer

from .models import InvestorProfile, SavedSearch, WatchlistItem


class InvestorProfileSerializer(serializers.ModelSerializer):
    is_accredited = serializers.BooleanField(read_only=True)
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True)

    class Meta:
        model = InvestorProfile
        fields = (
            "id", "display_name", "full_name", "email", "investor_type",
            "organisation", "bio_en", "bio_am", "website", "country",
            "sectors_of_interest", "stages_of_interest", "regions_of_interest",
            "typical_ticket_min_birr", "typical_ticket_max_birr",
            "is_accredited", "accredited_attested_at", "is_verified",
            "verified_at", "created_at",
        )
        read_only_fields = (
            "id", "full_name", "email", "is_accredited", "accredited_attested_at",
            "is_verified", "verified_at", "created_at",
        )

    def validate(self, attrs):
        low = attrs.get("typical_ticket_min_birr")
        high = attrs.get("typical_ticket_max_birr")
        if low is not None and high is not None and low > high:
            raise serializers.ValidationError(
                {"typical_ticket_max_birr": "The maximum ticket must be at least the minimum."}
            )
        return attrs


class PublicInvestorSerializer(serializers.ModelSerializer):
    """What a founder sees about an investor who asked for an introduction."""

    class Meta:
        model = InvestorProfile
        fields = (
            "id", "display_name", "investor_type", "organisation", "bio_en",
            "bio_am", "website", "country", "is_verified", "verified_at",
            "typical_ticket_min_birr", "typical_ticket_max_birr",
        )
        read_only_fields = fields


class MyInvestorProfileView(APIView):
    permission_classes = [HasCapability]
    required_capabilities = [Cap.INVESTOR_PROFILE_MANAGE]

    def get(self, request):
        profile = self._profile(request)
        return Response(InvestorProfileSerializer(profile).data)

    def patch(self, request):
        profile = self._profile(request)
        serializer = InvestorProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @staticmethod
    def _profile(request) -> InvestorProfile:
        profile, _ = InvestorProfile.objects.get_or_create(
            user=request.user, defaults={"display_name": request.user.full_name}
        )
        return profile


class AttestationView(APIView):
    """
    Self-attestation of professional investor standing.

    §7.1 of the PRD: no public retail solicitation. An investor cannot request
    an introduction until this is on file, and the attestation text they agreed
    to is stored with the timestamp.
    """

    permission_classes = [HasCapability]
    required_capabilities = [Cap.INVESTOR_PROFILE_MANAGE]

    STATEMENT = (
        "I invest on my own account or on behalf of an entity I am authorised to "
        "represent, I understand that Jebena Link provides introductions only and "
        "does not hold, transfer or invest my money, and I accept that any "
        "investment I make is negotiated and executed off the platform, entirely "
        "at my own risk."
    )

    def get(self, request):
        profile = MyInvestorProfileView._profile(request)
        return Response(
            {
                "statement": self.STATEMENT,
                "attested": profile.is_accredited,
                "attested_at": profile.accredited_attested_at,
            }
        )

    def post(self, request):
        if request.data.get("agree") is not True:
            return Response(
                {
                    "error": {
                        "code": "not_agreed",
                        "detail": "Confirm the statement to complete your attestation.",
                    }
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        profile = MyInvestorProfileView._profile(request)
        profile.attest(self.STATEMENT)
        return Response(
            {"attested": True, "attested_at": profile.accredited_attested_at}
        )


class WatchlistViewSet(viewsets.ViewSet):
    permission_classes = [HasCapability]
    required_capabilities = [Cap.INVESTOR_WATCHLIST]

    def list(self, request):
        profile = MyInvestorProfileView._profile(request)
        items = (
            WatchlistItem.objects.filter(investor=profile)
            .select_related("startup__sector", "startup__region")
            .prefetch_related("startup__verifications", "startup__campaigns")
        )
        return Response(
            [
                {
                    "id": str(item.pk),
                    "note": item.note,
                    "created_at": item.created_at,
                    "startup": StartupCardSerializer(
                        item.startup, context={"request": request}
                    ).data,
                }
                for item in items
            ]
        )

    def create(self, request):
        profile = MyInvestorProfileView._profile(request)
        slug = request.data.get("startup")
        startup = Startup.objects.filter(slug=slug, deleted_at__isnull=True).first()
        if startup is None:
            return Response(
                {"error": {"code": "not_found", "detail": "No company with that identifier."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        item, created = WatchlistItem.objects.get_or_create(
            investor=profile, startup=startup, defaults={"note": request.data.get("note", "")}
        )
        return Response(
            {"id": str(item.pk), "startup": startup.slug, "created": created},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    def destroy(self, request, pk=None):
        profile = MyInvestorProfileView._profile(request)
        deleted, _ = WatchlistItem.objects.filter(
            investor=profile, startup__slug=pk
        ).delete()
        if not deleted:
            deleted, _ = WatchlistItem.objects.filter(investor=profile, pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class SavedSearchSerializer(serializers.ModelSerializer):
    class Meta:
        model = SavedSearch
        fields = ("id", "name", "filters", "created_at", "updated_at")
        read_only_fields = ("id", "created_at", "updated_at")


class SavedSearchViewSet(viewsets.ModelViewSet):
    serializer_class = SavedSearchSerializer
    permission_classes = [IsAuthenticatedAndActive]
    pagination_class = None

    def get_queryset(self):
        return SavedSearch.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class InvestorDirectoryViewSet(viewsets.ReadOnlyModelViewSet):
    """Investor directory, visible to console roles only."""

    queryset = InvestorProfile.objects.select_related("user").all()
    serializer_class = InvestorProfileSerializer
    permission_classes = [HasCapability]
    required_capabilities = [Cap.STARTUP_VIEW_ANY]
    filterset_fields = ["investor_type", "is_verified", "country"]
    search_fields = ["display_name", "organisation"]

    @action(detail=True, methods=["post"], url_path="verify")
    def verify(self, request, pk=None):
        if not request.user.has_cap(Cap.MODERATION_VERIFY_SUBJECT):
            raise PermissionDenied("Your role cannot verify investors.")
        profile = self.get_object()
        profile.is_verified = True
        profile.verified_at = timezone.now()
        profile.save(update_fields=["is_verified", "verified_at", "updated_at"])
        return Response(InvestorProfileSerializer(profile).data)
