from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import DocumentDownloadView, MyStartupsView, PublicStartupListView, StartupViewSet

router = DefaultRouter()
router.register("public", PublicStartupListView, basename="public-startup")
router.register("", StartupViewSet, basename="startup")

urlpatterns = [
    path("mine/", MyStartupsView.as_view(), name="my-startups"),
    path("documents/<uuid:document_id>/download/", DocumentDownloadView.as_view(), name="document-download"),
    path("", include(router.urls)),
]
