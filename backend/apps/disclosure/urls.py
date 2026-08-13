from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import DisclosureFieldViewSet

router = DefaultRouter()
router.register("fields", DisclosureFieldViewSet, basename="disclosure-field")

urlpatterns = [path("", include(router.urls))]
