from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import InvitationAcceptView, TenantViewSet

router = DefaultRouter()
router.register("organisations", TenantViewSet, basename="tenant")
router.register("invitations/accept", InvitationAcceptView, basename="invitation-accept")

urlpatterns = [path("", include(router.urls))]
