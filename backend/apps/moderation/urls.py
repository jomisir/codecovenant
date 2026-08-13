from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.tenancy.views import ConsoleTenantViewSet

from .views import (
    CampaignDecisionView,
    ConsoleOverviewView,
    PublicationDecisionView,
    ReviewQueueViewSet,
    RiskReviewView,
    VerificationViewSet,
)

router = DefaultRouter()
router.register("queue", ReviewQueueViewSet, basename="review-queue")
router.register("verifications", VerificationViewSet, basename="verification")
router.register("organisations", ConsoleTenantViewSet, basename="console-tenant")

urlpatterns = [
    path("overview/", ConsoleOverviewView.as_view(), name="console-overview"),
    path("startups/<slug:slug>/publication/", PublicationDecisionView.as_view(), name="publication-decision"),
    path("startups/<slug:slug>/risk/", RiskReviewView.as_view(), name="risk-review"),
    path("campaigns/<slug:slug>/decision/", CampaignDecisionView.as_view(), name="campaign-decision"),
    path("", include(router.urls)),
]
