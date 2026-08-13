"""Discovery, the founder's own profile, disclosure writes and document access."""

from __future__ import annotations

import django_filters
from django.db.models import Q
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasCapability, IsAuthenticatedAndActive
from apps.accounts.roles import Cap
from apps.moderation.models import ReviewQueueItem
from apps.scoring.services import check_publication, score_startup
from apps.security.audit import record
from apps.security.models import AuditAction

from .models import Document, DocumentGrant, PublicationStatus, Startup, TeamMember
from .serializers import (
    DisclosureWriteSerializer,
    DocumentSerializer,
    DocumentUploadSerializer,
    StartupCardSerializer,
    StartupDetailSerializer,
    StartupWriteSerializer,
    TeamMemberSerializer,
)


class StartupFilter(django_filters.FilterSet):
    """Left-rail filters from the design brief, plus the crowdfunding toggle."""

    sector = django_filters.CharFilter(field_name="sector__slug")
    sectors = django_filters.BaseInFilter(field_name="sector__slug", lookup_expr="in")
    stage = django_filters.CharFilter(field_name="stage")
    stages = django_filters.BaseInFilter(field_name="stage", lookup_expr="in")
    region = django_filters.CharFilter(method="filter_region")
    capital_min = django_filters.NumberFilter(field_name="capital_sought_birr", lookup_expr="gte")
    capital_max = django_filters.NumberFilter(field_name="capital_sought_birr", lookup_expr="lte")
    readiness_min = django_filters.NumberFilter(field_name="readiness_score", lookup_expr="gte")
    verified_only = django_filters.BooleanFilter(method="filter_verified")
    crowdfunding = django_filters.BooleanFilter(method="filter_crowdfunding")
    q = django_filters.CharFilter(method="filter_search")

    class Meta:
        model = Startup
        fields = ["sector", "stage", "region"]

    def filter_region(self, queryset, name, value):
        # A region filter should also match everything inside it, so choosing
        # "Addis Ababa" returns companies filed under its sub-cities too.
        return queryset.filter(Q(region__slug=value) | Q(region__parent__slug=value))

    def filter_verified(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            verifications__status="verified",
            verifications__subject_type="startup",
        ).distinct()

    def filter_crowdfunding(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(campaigns__status__in=["live", "target_met"]).distinct()

    def filter_search(self, queryset, name, value):
        # Amharic search needs the trigram index to stay fast; the migration
        # adds GIN indexes on name_en and name_am for exactly this.
        return queryset.filter(
            Q(name_en__icontains=value)
            | Q(name_am__icontains=value)
            | Q(tagline_en__icontains=value)
            | Q(tagline_am__icontains=value)
        )


SORTS = {
    # The default is a product statement: completeness ranks, popularity does
    # not. Signal is available as an explicit choice, never as the default.
    "readiness": ("-readiness_score", "-signal_count"),
    "completeness": ("-completeness_pct", "-readiness_score"),
    "signal": ("-signal_count", "-readiness_score"),
    "recent": ("-published_at", "-created_at"),
    "capital": ("-capital_sought_birr",),
}


class StartupViewSet(viewsets.ModelViewSet):
    """
    Discovery for investors, and the founder's own company record.

    The queryset widens by capability: everyone sees published companies, a
    tenant member additionally sees their own drafts, and console roles with
    STARTUP_VIEW_ANY see everything.
    """

    permission_classes = [IsAuthenticatedAndActive]
    filterset_class = StartupFilter
    lookup_field = "slug"

    def get_queryset(self):
        user = self.request.user
        base = (
            Startup.objects.filter(deleted_at__isnull=True)
            .select_related("sector", "region", "tenant")
            .prefetch_related(
                "team_members", "documents__grants", "verifications",
                "disclosure_values__field", "campaigns",
            )
        )
        if user.has_cap(Cap.STARTUP_VIEW_ANY):
            return base
        member_tenants = getattr(self.request, "member_tenant_ids", set())
        return base.filter(
            Q(status=PublicationStatus.PUBLISHED) | Q(tenant_id__in=member_tenants)
        )

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return StartupWriteSerializer
        if self.action == "list":
            return StartupCardSerializer
        return StartupDetailSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        user = self.request.user
        if user.is_authenticated:
            from apps.investors.models import WatchlistItem
            from apps.signals.models import Signal

            context["signalled_ids"] = set(
                Signal.objects.filter(user=user).values_list("startup_id", flat=True)
            )
            profile = getattr(user, "investor_profile", None)
            context["watched_ids"] = (
                set(
                    WatchlistItem.objects.filter(investor=profile).values_list(
                        "startup_id", flat=True
                    )
                )
                if profile
                else set()
            )
        return context

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        sort = self.request.query_params.get("sort", "readiness")
        return queryset.order_by(*SORTS.get(sort, SORTS["readiness"]))

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        startup = self.get_object()
        # Profile views are audited — Proclamation No. 1321/2024 expects access
        # to personal data to be traceable, and a founder is entitled to know
        # their profile was looked at.
        if startup.tenant_id not in getattr(request, "member_tenant_ids", set()):
            record(
                AuditAction.PROFILE_VIEWED,
                request=request,
                subject=startup,
                tenant=startup.tenant,
                metadata={"slug": startup.slug},
            )
        return response

    # -- writes -------------------------------------------------------------
    def _require_member(self, startup: Startup) -> None:
        if startup.tenant_id in getattr(self.request, "member_tenant_ids", set()):
            return
        if self.request.user.has_cap(Cap.STARTUP_EDIT_ANY):
            return
        raise PermissionDenied("This company belongs to another organisation.")

    def perform_create(self, serializer):
        user = self.request.user
        if not user.has_cap(Cap.STARTUP_CREATE):
            raise PermissionDenied("Only a startup account can add a company.")
        tenant = getattr(self.request, "tenant", None)
        if tenant is None:
            member_ids = getattr(self.request, "member_tenant_ids", set())
            if len(member_ids) != 1:
                raise ValidationError(
                    {
                        "tenant": "Name the organisation this company belongs to with the "
                        "X-Tenant header."
                    }
                )
            from apps.tenancy.models import Tenant

            tenant = Tenant.objects.get(pk=next(iter(member_ids)))
        startup = serializer.save(tenant=tenant, created_by=user)
        score_startup(startup)

    def perform_update(self, serializer):
        self._require_member(serializer.instance)
        startup = serializer.save()
        score_startup(startup)

    def perform_destroy(self, instance):
        self._require_member(instance)
        instance.deleted_at = timezone.now()
        instance.status = PublicationStatus.ARCHIVED
        instance.save(update_fields=["deleted_at", "status", "updated_at"])

    # -- disclosure ---------------------------------------------------------
    @action(detail=True, methods=["post"], url_path="disclosure")
    def write_disclosure(self, request, slug=None):
        startup = self.get_object()
        self._require_member(startup)
        if not request.user.has_cap(Cap.DISCLOSURE_WRITE_OWN):
            raise PermissionDenied("Your role cannot edit disclosure.")

        payload = request.data
        answers = payload if isinstance(payload, list) else [payload]
        written = []
        for answer in answers:
            serializer = DisclosureWriteSerializer(
                data=answer, context={"request": request, "startup": startup}
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            written.append(serializer.validated_data["key"])

        report = score_startup(startup)
        return Response(
            {
                "written": written,
                "readiness_score": startup.readiness_score,
                "completeness_pct": startup.completeness_pct,
                "missing": [outcome.as_dict() for outcome in report.missing],
            }
        )

    # -- team ---------------------------------------------------------------
    @action(detail=True, methods=["get", "post"], url_path="team")
    def team(self, request, slug=None):
        startup = self.get_object()
        if request.method == "GET":
            return Response(
                TeamMemberSerializer(startup.team_members.all(), many=True).data
            )
        self._require_member(startup)
        serializer = TeamMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        member = serializer.save(startup=startup)
        score_startup(startup)
        return Response(TeamMemberSerializer(member).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["delete"], url_path="team/(?P<member_id>[^/.]+)")
    def remove_team_member(self, request, slug=None, member_id=None):
        startup = self.get_object()
        self._require_member(startup)
        deleted, _ = TeamMember.objects.filter(pk=member_id, startup=startup).delete()
        if not deleted:
            raise Http404
        score_startup(startup)
        return Response(status=status.HTTP_204_NO_CONTENT)

    # -- documents ----------------------------------------------------------
    @action(
        detail=True,
        methods=["get", "post"],
        url_path="documents",
        parser_classes=[MultiPartParser, FormParser],
    )
    def documents(self, request, slug=None):
        startup = self.get_object()
        if request.method == "GET":
            documents = [doc for doc in startup.documents.all() if doc.deleted_at is None]
            return Response(
                DocumentSerializer(documents, many=True, context={"request": request}).data
            )

        self._require_member(startup)
        if not request.user.has_cap(Cap.DOCUMENT_UPLOAD_OWN):
            raise PermissionDenied("Your role cannot upload documents.")
        serializer = DocumentUploadSerializer(
            data=request.data, context={"request": request, "startup": startup}
        )
        serializer.is_valid(raise_exception=True)
        document = serializer.save()

        ReviewQueueItem.objects.create(
            item_type=ReviewQueueItem.ItemType.DOCUMENT_VERIFICATION,
            startup=startup,
            document=document,
            submitted_by=request.user,
        )
        record(
            AuditAction.DOCUMENT_UPLOADED,
            request=request,
            subject=document,
            tenant=startup.tenant,
            metadata={"doc_type": document.doc_type, "size_bytes": document.size_bytes},
        )
        score_startup(startup)
        return Response(
            DocumentSerializer(document, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"], url_path="documents/(?P<document_id>[^/.]+)/grant")
    def grant_document(self, request, slug=None, document_id=None):
        """Give one named investor access to one document."""
        startup = self.get_object()
        self._require_member(startup)
        document = Document.objects.filter(pk=document_id, startup=startup).first()
        if document is None:
            raise Http404

        investor_id = request.data.get("investor_id")
        if not investor_id:
            raise ValidationError({"investor_id": "Name the investor to grant access to."})

        from django.contrib.auth import get_user_model

        investor = get_user_model().objects.filter(pk=investor_id, role="investor").first()
        if investor is None:
            raise ValidationError({"investor_id": "No investor account with that id."})

        grant, created = DocumentGrant.objects.update_or_create(
            document=document,
            investor=investor,
            defaults={"granted_by": request.user, "revoked_at": None},
        )
        record(
            AuditAction.DOCUMENT_ACCESSED,
            request=request,
            subject=document,
            tenant=startup.tenant,
            metadata={
                "operation": "granted",
                "investor": str(investor.pk),
                "created": created,
            },
        )
        return Response(
            {"granted": True, "investor_id": str(investor.pk), "granted_at": grant.granted_at},
            status=status.HTTP_201_CREATED,
        )

    # -- publication --------------------------------------------------------
    @action(detail=True, methods=["get"], url_path="readiness")
    def readiness(self, request, slug=None):
        startup = self.get_object()
        report = score_startup(startup)
        publication = check_publication(startup, refresh=False)
        return Response(
            {
                "readiness_score": startup.readiness_score,
                "completeness_pct": startup.completeness_pct,
                "report": report.as_dict(),
                "publication": publication.as_dict(),
            }
        )

    @action(detail=True, methods=["post"], url_path="submit")
    def submit_for_review(self, request, slug=None):
        startup = self.get_object()
        self._require_member(startup)
        if not request.user.has_cap(Cap.STARTUP_SUBMIT_REVIEW):
            raise PermissionDenied("Your role cannot submit a company for review.")

        report = check_publication(startup)
        if not report.allowed:
            return Response(
                {
                    "error": {
                        "code": "not_ready",
                        "detail": "This profile cannot be published yet. Clear the blocking items and submit again.",
                    },
                    "blockers": [outcome.as_dict() for outcome in report.blockers],
                    "readiness_score": startup.readiness_score,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        startup.status = PublicationStatus.IN_REVIEW
        startup.save(update_fields=["status", "updated_at"])
        ReviewQueueItem.objects.create(
            item_type=ReviewQueueItem.ItemType.STARTUP_PUBLICATION,
            startup=startup,
            submitted_by=request.user,
            rules_snapshot=report.as_dict(),
        )
        return Response(
            {
                "status": startup.status,
                "readiness_score": startup.readiness_score,
                "warnings": [outcome.as_dict() for outcome in report.warnings],
                "detail": "Submitted for review. A reviewer checks your documents before the profile goes live.",
            }
        )


class DocumentDownloadView(APIView):
    """
    Serve a private document.

    Access is: the owning organisation, a console role with DOCUMENT_READ_ANY,
    or an investor holding a live DocumentGrant. Every successful download is
    audited before the file is streamed.
    """

    permission_classes = [IsAuthenticatedAndActive]

    def get(self, request, document_id):
        document = (
            Document.objects.filter(pk=document_id, deleted_at__isnull=True)
            .select_related("startup__tenant")
            .prefetch_related("grants")
            .first()
        )
        if document is None:
            raise Http404

        user = request.user
        reason = None
        if document.startup.tenant_id in getattr(request, "member_tenant_ids", set()):
            reason = "own_organisation"
        elif user.has_cap(Cap.DOCUMENT_READ_ANY):
            reason = "review"
        elif any(
            grant.is_live and grant.investor_id == user.pk for grant in document.grants.all()
        ):
            reason = "granted"

        if reason is None:
            record(
                AuditAction.DOCUMENT_ACCESSED,
                request=request,
                subject=document,
                tenant=document.startup.tenant,
                metadata={"outcome": "denied"},
            )
            raise PermissionDenied(
                "This document is private. Ask the company for access from the "
                "company profile."
            )

        if not document.file:
            raise Http404

        record(
            AuditAction.DOCUMENT_ACCESSED,
            request=request,
            subject=document,
            tenant=document.startup.tenant,
            metadata={"outcome": "served", "reason": reason, "doc_type": document.doc_type},
        )
        response = FileResponse(document.file.open("rb"), as_attachment=True,
                                filename=document.original_filename or "document")
        response["X-Content-Type-Options"] = "nosniff"
        return response


class PublicStartupListView(viewsets.ReadOnlyModelViewSet):
    """
    Published companies, readable without an account.

    The landing page and share links use this. Listing returns cards; a single
    company returns the full profile, because standardised disclosure on a
    published company is public information and the whole argument of the
    product is that it should be readable before you sign up.

    Nothing sensitive leaks by doing so: StartupDetailSerializer returns
    `contact: null` for anyone without an accepted introduction, and marks every
    document `access: "request"` for an anonymous reader.
    """

    permission_classes = [AllowAny]
    filterset_class = StartupFilter
    lookup_field = "slug"

    def get_serializer_class(self):
        return StartupCardSerializer if self.action == "list" else StartupDetailSerializer

    def get_queryset(self):
        return (
            Startup.objects.filter(
                status=PublicationStatus.PUBLISHED, deleted_at__isnull=True
            )
            .select_related("sector", "region", "tenant")
            .prefetch_related(
                "verifications",
                "campaigns",
                # The detail serializer walks these; without the prefetch a
                # single profile costs one query per document and per field.
                "team_members",
                "documents__grants",
                "disclosure_values__field",
            )
            .order_by(*SORTS.get(self.request.query_params.get("sort", "readiness"), SORTS["readiness"]))
        )


class MyStartupsView(APIView):
    """Every company in the organisations the caller belongs to."""

    permission_classes = [HasCapability]
    required_capabilities = [Cap.STARTUP_EDIT_OWN]

    def get(self, request):
        startups = (
            Startup.objects.filter(
                tenant_id__in=getattr(request, "member_tenant_ids", set()),
                deleted_at__isnull=True,
            )
            .select_related("sector", "region", "tenant")
            .prefetch_related("verifications", "campaigns")
        )
        return Response(
            StartupCardSerializer(startups, many=True, context={"request": request}).data
        )
