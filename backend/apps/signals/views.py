"""
Community signal.

The endpoint returns the aggregate count and whether *you* signalled. It never
returns who else did — that would turn a visibility mechanic into a popularity
leaderboard, which is exactly what the design brief forbids.
"""

from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import F
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.permissions import HasCapability
from apps.accounts.roles import Cap
from apps.startups.models import Startup

from .models import Signal

DISCLAIMER = (
    "Signal affects how often a startup is seen. It does not decide who gets funded."
)


class SignalView(APIView):
    permission_classes = [HasCapability]
    required_capabilities = [Cap.SIGNAL_CAST]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "signal"

    def post(self, request, slug: str):
        """Idempotent toggle. One signal per person per company, always."""
        startup = Startup.objects.filter(
            slug=slug, deleted_at__isnull=True, status="published"
        ).first()
        if startup is None:
            return Response(
                {"error": {"code": "not_found", "detail": "No published company with that identifier."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        with transaction.atomic():
            existing = Signal.objects.filter(startup=startup, user=request.user).first()
            if existing:
                existing.delete()
                Startup.objects.filter(pk=startup.pk, signal_count__gt=0).update(
                    signal_count=F("signal_count") - 1
                )
                signalled = False
            else:
                try:
                    Signal.objects.create(startup=startup, user=request.user)
                except IntegrityError:
                    # Lost a race with the same user in another tab. The unique
                    # constraint did its job; report the state, not an error.
                    signalled = True
                else:
                    Startup.objects.filter(pk=startup.pk).update(
                        signal_count=F("signal_count") + 1
                    )
                    signalled = True

        startup.refresh_from_db(fields=["signal_count"])
        return Response(
            {
                "startup": startup.slug,
                "signal_count": startup.signal_count,
                "has_signalled": signalled,
                "disclaimer": DISCLAIMER,
            }
        )

    def get(self, request, slug: str):
        startup = Startup.objects.filter(slug=slug, deleted_at__isnull=True).first()
        if startup is None:
            return Response(
                {"error": {"code": "not_found", "detail": "No company with that identifier."}},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(
            {
                "startup": startup.slug,
                "signal_count": startup.signal_count,
                "has_signalled": Signal.objects.filter(
                    startup=startup, user=request.user
                ).exists(),
                "disclaimer": DISCLAIMER,
            }
        )
