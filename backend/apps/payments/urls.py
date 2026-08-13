from django.urls import path

from .views import BankListView, ChapaWebhookView, ContributionStatusView, WebhookEventListView

urlpatterns = [
    path("chapa/webhook/", ChapaWebhookView.as_view(), name="chapa-webhook"),
    path("contributions/<str:tx_ref>/status/", ContributionStatusView.as_view(), name="contribution-status"),
    path("banks/", BankListView.as_view(), name="bank-list"),
    path("webhook-events/", WebhookEventListView.as_view(), name="webhook-events"),
]
