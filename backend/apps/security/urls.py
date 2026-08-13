from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AuditLogViewSet, ConsoleIPRuleViewSet, IPBlockViewSet, SecurityOverviewView

router = DefaultRouter()
router.register("ip-allowlist", ConsoleIPRuleViewSet, basename="console-ip-rule")
router.register("ip-blocks", IPBlockViewSet, basename="ip-block")
router.register("audit", AuditLogViewSet, basename="audit-log")

urlpatterns = [
    path("overview/", SecurityOverviewView.as_view(), name="security-overview"),
    path("", include(router.urls)),
]
