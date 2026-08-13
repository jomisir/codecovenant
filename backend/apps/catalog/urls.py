from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import RegionViewSet, SectorViewSet

router = DefaultRouter()
router.register("sectors", SectorViewSet, basename="sector")
router.register("regions", RegionViewSet, basename="region")

urlpatterns = [path("", include(router.urls))]
