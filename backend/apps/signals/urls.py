from django.urls import path

from .views import SignalView

urlpatterns = [
    path("<slug:slug>/", SignalView.as_view(), name="signal"),
]
