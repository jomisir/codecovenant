"""Chapa callback handling and payment status endpoints."""

from __future__ import annotations

import hashlib
import logging

from django.db import IntegrityError
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import HasCapability, IsAuthenticatedAndActive
from apps.accounts.roles import Cap
from apps.campaigns.models import Contribution, ContributionStatus

from .chapa import get_client, parse_webhook_body
from .models import WebhookEvent
from .services import PaymentError, settle_contribution

logger = logging.getLogger("jebena.payments")


@method_decorator(csrf_exempt, name="dispatch")
class ChapaWebhookView(APIView):
    """
    Receives Chapa callbacks.

    Three rules govern this endpoint:

      1. The signature is checked before the body is trusted for anything.
      2. The body is stored verbatim first, then acted on. A payload that
         crashes the handler is still on disk for reconciliation.
      3. The webhook is treated as a *hint*. The amount and final status are
         read back from Chapa's verify endpoint inside settle_contribution, so
         a forged callback cannot credit a campaign.

    Always answers 200 for a well-formed request, including duplicates: a
    provider that gets an error will retry forever, and a duplicate is not an
    error — it is the expected behaviour of at-least-once delivery.
    """

    permission_classes = [AllowAny]
    authentication_classes: list = []

    def post(self, request):
        raw_body = request.body or b""
        signature = (
            request.headers.get("Chapa-Signature")
            or request.headers.get("x-chapa-signature")
            or request.headers.get("X-Chapa-Signature")
            or ""
        )
        client = get_client()
        signature_valid = client.verify_webhook_signature(raw_body, signature)
        payload = parse_webhook_body(raw_body)

        tx_ref = str(payload.get("tx_ref") or payload.get("trx_ref") or "")[:64]
        event_type = str(payload.get("event") or payload.get("type") or "charge")[:64]
        body_digest = hashlib.sha256(raw_body).hexdigest()[:32]
        event_key = f"chapa:{tx_ref or 'unknown'}:{event_type}:{body_digest}"

        try:
            event = WebhookEvent.objects.create(
                event_key=event_key,
                event_type=event_type,
                tx_ref=tx_ref,
                signature_valid=signature_valid,
                payload=payload,
                headers={
                    key: value
                    for key, value in request.headers.items()
                    if key.lower() in {"content-type", "user-agent", "chapa-signature"}
                },
                source_ip=getattr(request, "client_ip", None),
            )
        except IntegrityError:
            # Already seen this exact delivery. Nothing to do, and saying so with
            # a 200 stops the retry loop.
            logger.info("chapa webhook duplicate tx_ref=%s", tx_ref)
            return Response({"status": "duplicate"}, status=status.HTTP_200_OK)

        if not signature_valid and not client.sandbox:
            event.state = WebhookEvent.ProcessingState.REJECTED
            event.processing_note = "Signature missing or invalid."
            event.processed_at = timezone.now()
            event.save(update_fields=["state", "processing_note", "processed_at"])
            logger.warning("chapa webhook rejected tx_ref=%s ip=%s", tx_ref, getattr(request, "client_ip", None))
            return Response(
                {"error": {"code": "invalid_signature", "detail": "Signature check failed."}},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not tx_ref:
            self._finish(event, WebhookEvent.ProcessingState.IGNORED, "No tx_ref in payload.")
            return Response({"status": "ignored"}, status=status.HTTP_200_OK)

        contribution = Contribution.objects.filter(tx_ref=tx_ref).first()
        if contribution is None:
            self._finish(event, WebhookEvent.ProcessingState.IGNORED, "Unknown tx_ref.")
            return Response({"status": "unknown_reference"}, status=status.HTTP_200_OK)

        if contribution.status == ContributionStatus.SETTLED:
            self._finish(event, WebhookEvent.ProcessingState.PROCESSED, "Already settled.")
            return Response({"status": "already_settled"}, status=status.HTTP_200_OK)

        try:
            settle_contribution(contribution=contribution, request=request)
        except PaymentError as exc:
            self._finish(event, WebhookEvent.ProcessingState.FAILED, str(exc))
            logger.warning("chapa webhook settle failed tx_ref=%s error=%s", tx_ref, exc)
            return Response({"status": "deferred"}, status=status.HTTP_200_OK)
        except Exception as exc:  # pragma: no cover - unexpected
            self._finish(event, WebhookEvent.ProcessingState.FAILED, repr(exc)[:255])
            logger.exception("chapa webhook crashed tx_ref=%s", tx_ref)
            return Response({"status": "error"}, status=status.HTTP_200_OK)

        self._finish(event, WebhookEvent.ProcessingState.PROCESSED, "Contribution settled.")
        return Response({"status": "processed"}, status=status.HTTP_200_OK)

    @staticmethod
    def _finish(event: WebhookEvent, state: str, note: str) -> None:
        event.state = state
        event.processing_note = note[:255]
        event.processed_at = timezone.now()
        event.save(update_fields=["state", "processing_note", "processed_at"])


class ContributionStatusView(APIView):
    """
    Poll a contribution by tx_ref.

    The return page uses this after Chapa redirects the contributor back: the
    webhook usually lands first, but a browser can beat it, and this endpoint
    will settle the contribution on the spot rather than showing "pending" to
    someone who has already paid.
    """

    permission_classes = [AllowAny]

    def get(self, request, tx_ref: str):
        contribution = Contribution.objects.filter(tx_ref=tx_ref).select_related("campaign").first()
        if contribution is None:
            return Response(
                {"error": {"code": "not_found", "detail": "No contribution matches that reference."}},
                status=status.HTTP_404_NOT_FOUND,
            )

        if contribution.status == ContributionStatus.PENDING:
            try:
                contribution = settle_contribution(contribution=contribution, request=request)
            except PaymentError as exc:
                logger.info("verify-on-return deferred tx_ref=%s reason=%s", tx_ref, exc)

        return Response(
            {
                "tx_ref": contribution.tx_ref,
                "status": contribution.status,
                "amount_birr": str(contribution.amount_birr),
                "settled_at": contribution.settled_at,
                "campaign": {
                    "slug": contribution.campaign.slug,
                    "title_en": contribution.campaign.title_en,
                    "title_am": contribution.campaign.title_am,
                    "raised_birr": str(contribution.campaign.raised_birr),
                    "target_birr": str(contribution.campaign.target_birr),
                    "progress_pct": contribution.campaign.progress_pct,
                },
            }
        )


class BankListView(APIView):
    """Banks available for campaign payouts."""

    permission_classes = [IsAuthenticatedAndActive]

    def get(self, request):
        try:
            banks = get_client().banks()
        except Exception as exc:
            logger.warning("bank list unavailable: %s", exc)
            return Response(
                {"error": {"code": "banks_unavailable", "detail": "Bank list is unavailable. Try again shortly."}},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"results": banks})


class WebhookEventListView(APIView):
    """Recent provider callbacks, for reconciliation in the console."""

    permission_classes = [HasCapability]
    required_capabilities = [Cap.CONTRIBUTION_VIEW_ANY]

    def get(self, request):
        events = WebhookEvent.objects.all()[:100]
        return Response(
            {
                "results": [
                    {
                        "id": str(event.pk),
                        "provider": event.provider,
                        "event_type": event.event_type,
                        "tx_ref": event.tx_ref,
                        "signature_valid": event.signature_valid,
                        "state": event.state,
                        "processing_note": event.processing_note,
                        "received_at": event.received_at,
                        "processed_at": event.processed_at,
                    }
                    for event in events
                ]
            }
        )
