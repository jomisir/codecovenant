from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CampaignViewSet,
    ContributionConsoleViewSet,
    DisbursementConsoleViewSet,
    MyContributionsView,
    PublicCampaignViewSet,
)

router = DefaultRouter()
router.register("public", PublicCampaignViewSet, basename="public-campaign")
router.register("console/disbursements", DisbursementConsoleViewSet, basename="disbursement")
router.register("console/contributions", ContributionConsoleViewSet, basename="console-contribution")
router.register("", CampaignViewSet, basename="campaign")

urlpatterns = [
    path("my-contributions/", MyContributionsView.as_view(), name="my-contributions"),
    path("", include(router.urls)),
]
