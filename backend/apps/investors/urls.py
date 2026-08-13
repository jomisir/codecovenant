from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AttestationView,
    InvestorDirectoryViewSet,
    MyInvestorProfileView,
    SavedSearchViewSet,
    WatchlistViewSet,
)

router = DefaultRouter()
router.register("watchlist", WatchlistViewSet, basename="watchlist")
router.register("saved-searches", SavedSearchViewSet, basename="saved-search")
router.register("directory", InvestorDirectoryViewSet, basename="investor-directory")

urlpatterns = [
    path("me/", MyInvestorProfileView.as_view(), name="investor-me"),
    path("me/attestation/", AttestationView.as_view(), name="investor-attestation"),
    path("", include(router.urls)),
]
