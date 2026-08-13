"""Root URL configuration for Jebena Link."""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from apps.accounts.views import HealthView, MetaView

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("api/v1/health/", HealthView.as_view(), name="health"),
    path("api/v1/meta/", MetaView.as_view(), name="meta"),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/catalog/", include("apps.catalog.urls")),
    path("api/v1/startups/", include("apps.startups.urls")),
    path("api/v1/disclosure/", include("apps.disclosure.urls")),
    path("api/v1/investors/", include("apps.investors.urls")),
    path("api/v1/intros/", include("apps.intros.urls")),
    path("api/v1/signals/", include("apps.signals.urls")),
    path("api/v1/campaigns/", include("apps.campaigns.urls")),
    path("api/v1/payments/", include("apps.payments.urls")),
    path("api/v1/tenancy/", include("apps.tenancy.urls")),
    path("api/v1/console/", include("apps.moderation.urls")),
    path("api/v1/console/security/", include("apps.security.urls")),
    path("api/v1/rules/", include("apps.scoring.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
