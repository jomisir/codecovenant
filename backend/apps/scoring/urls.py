from django.urls import path

from .views import (
    CampaignAssessmentView,
    EvaluateFactsView,
    RescoreView,
    RulebookView,
    StartupAssessmentView,
)

urlpatterns = [
    path("", RulebookView.as_view(), name="rulebook"),
    path("evaluate/", EvaluateFactsView.as_view(), name="rules-evaluate"),
    path("startups/<slug:slug>/", StartupAssessmentView.as_view(), name="startup-assessment"),
    path("startups/<slug:slug>/rescore/", RescoreView.as_view(), name="startup-rescore"),
    path("campaigns/<slug:slug>/", CampaignAssessmentView.as_view(), name="campaign-assessment"),
]
