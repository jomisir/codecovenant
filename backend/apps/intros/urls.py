from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import IntroInboxView, IntroRequestViewSet

router = DefaultRouter()
router.register("inbox", IntroInboxView, basename="intro-inbox")
router.register("", IntroRequestViewSet, basename="intro-request")

urlpatterns = [path("", include(router.urls))]
