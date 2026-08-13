"""
Chapa client.

Chapa is a licensed Ethiopian payment service provider. Jebena Link uses it for
Track B only — collecting community contributions in ETB and paying the net
proceeds out to a campaign's company. Investor capital never goes through here
and never goes through the platform at all.

Two modes:

  live      a real CHAPA_SECRET_KEY is configured; requests hit the Chapa API.
  sandbox   no secret key is configured; the client returns deterministic fake
            references so the whole flow — initialise, redirect, webhook, settle,
            disburse — is demonstrable offline.

The mode is never inferred per call. If a secret key is present the client is
live, full stop; it will not silently fabricate a settlement when a real key
exists. See settings.CHAPA["SANDBOX"].
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

import requests
from django.conf import settings

logger = logging.getLogger("jebena.payments")


class ChapaError(Exception):
    """A Chapa call failed. Carries the provider's own message where available."""

    def __init__(self, message: str, *, status_code: int | None = None, payload: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload


@dataclass
class ChapaCheckout:
    tx_ref: str
    checkout_url: str
    raw: dict = field(default_factory=dict)
    sandbox: bool = False


@dataclass
class ChapaVerification:
    tx_ref: str
    status: str
    amount: Decimal
    currency: str
    reference: str = ""
    method: str = ""
    raw: dict = field(default_factory=dict)

    @property
    def is_successful(self) -> bool:
        return self.status.lower() == "success"


@dataclass
class ChapaTransfer:
    reference: str
    status: str
    raw: dict = field(default_factory=dict)
    sandbox: bool = False


def new_tx_ref(prefix: str = "jbn") -> str:
    """Our own transaction reference. Unique, greppable, and safe to log."""
    return f"{prefix}-{uuid.uuid4().hex[:20]}"


class ChapaClient:
    def __init__(self, config: dict | None = None):
        self.config = config or settings.CHAPA
        self.secret_key: str = self.config.get("SECRET_KEY", "")
        self.base_url: str = self.config.get("BASE_URL", "https://api.chapa.co/v1").rstrip("/")
        self.timeout: int = int(self.config.get("TIMEOUT_SECONDS", 20))
        self.sandbox: bool = bool(self.config.get("SANDBOX", not self.secret_key))

    # -- plumbing -----------------------------------------------------------
    @property
    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.secret_key}",
            "Content-Type": "application/json",
        }

    def _post(self, path: str, payload: dict) -> dict:
        url = f"{self.base_url}{path}"
        try:
            response = requests.post(
                url, headers=self._headers, json=payload, timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise ChapaError(
                "Could not reach Chapa. The payment was not started; try again."
            ) from exc
        return self._unwrap(response, url)

    def _get(self, path: str) -> dict:
        url = f"{self.base_url}{path}"
        try:
            response = requests.get(url, headers=self._headers, timeout=self.timeout)
        except requests.RequestException as exc:
            raise ChapaError("Could not reach Chapa to check this payment.") from exc
        return self._unwrap(response, url)

    @staticmethod
    def _unwrap(response: requests.Response, url: str) -> dict:
        try:
            body = response.json()
        except ValueError:
            raise ChapaError(
                f"Chapa returned a non-JSON response ({response.status_code}).",
                status_code=response.status_code,
                payload=response.text[:500],
            )
        if response.status_code >= 400 or body.get("status") == "failed":
            message = body.get("message") or f"Chapa rejected the request ({response.status_code})."
            if isinstance(message, dict):
                message = "; ".join(f"{k}: {v}" for k, v in message.items())
            logger.warning("chapa error url=%s status=%s body=%s", url, response.status_code, body)
            raise ChapaError(str(message), status_code=response.status_code, payload=body)
        return body

    # -- collection ---------------------------------------------------------
    def initialize(
        self,
        *,
        amount: Decimal,
        email: str,
        first_name: str,
        last_name: str = "",
        tx_ref: str | None = None,
        phone_number: str = "",
        callback_url: str | None = None,
        return_url: str | None = None,
        title: str = "Jebena Link",
        description: str = "",
        metadata: dict | None = None,
    ) -> ChapaCheckout:
        """Start a hosted checkout and return the URL to send the contributor to."""
        tx_ref = tx_ref or new_tx_ref()

        if self.sandbox:
            logger.info("chapa sandbox initialize tx_ref=%s amount=%s", tx_ref, amount)
            return ChapaCheckout(
                tx_ref=tx_ref,
                checkout_url=(
                    f"{settings.FRONTEND_BASE_URL}/campaigns/sandbox-checkout?tx_ref={tx_ref}"
                ),
                raw={"sandbox": True, "amount": str(amount)},
                sandbox=True,
            )

        payload = {
            "amount": str(Decimal(amount).quantize(Decimal("0.01"))),
            "currency": self.config.get("CURRENCY", "ETB"),
            "email": email,
            "first_name": (first_name or "Contributor")[:50],
            "last_name": (last_name or "-")[:50],
            "tx_ref": tx_ref,
            "callback_url": callback_url or self.config.get("CALLBACK_URL", ""),
            "return_url": return_url or self.config.get("RETURN_URL", ""),
            "customization": {
                "title": title[:16],  # Chapa truncates hard here; keep it short.
                "description": (description or "Community contribution")[:100],
            },
        }
        if phone_number:
            payload["phone_number"] = phone_number
        if metadata:
            # Chapa echoes these back on the webhook, which is how a settlement
            # is tied to a campaign without trusting the client.
            payload["meta"] = {str(k): str(v) for k, v in metadata.items()}

        body = self._post("/transaction/initialize", payload)
        data = body.get("data") or {}
        checkout_url = data.get("checkout_url")
        if not checkout_url:
            raise ChapaError("Chapa did not return a checkout URL.", payload=body)
        return ChapaCheckout(tx_ref=tx_ref, checkout_url=checkout_url, raw=body)

    def verify(self, tx_ref: str) -> ChapaVerification:
        """
        Ask Chapa what actually happened to a transaction.

        Always the authority. A webhook is a hint that something changed; the
        amount and status written to the ledger come from this call, so a forged
        webhook cannot settle a contribution.
        """
        if self.sandbox:
            logger.info("chapa sandbox verify tx_ref=%s", tx_ref)
            return ChapaVerification(
                tx_ref=tx_ref,
                status="success",
                amount=Decimal("0.00"),  # caller keeps the expected amount
                currency=self.config.get("CURRENCY", "ETB"),
                reference=f"sandbox-{tx_ref}",
                method="sandbox",
                raw={"sandbox": True},
            )

        body = self._get(f"/transaction/verify/{tx_ref}")
        data = body.get("data") or {}
        return ChapaVerification(
            tx_ref=data.get("tx_ref", tx_ref),
            status=str(data.get("status", body.get("status", ""))),
            amount=Decimal(str(data.get("amount", "0") or "0")),
            currency=str(data.get("currency", "ETB")),
            reference=str(data.get("reference", "") or ""),
            method=str(data.get("method", "") or ""),
            raw=body,
        )

    # -- payout -------------------------------------------------------------
    def transfer(
        self,
        *,
        account_name: str,
        account_number: str,
        bank_code: str,
        amount: Decimal,
        reference: str | None = None,
        narrative: str = "Jebena Link campaign disbursement",
    ) -> ChapaTransfer:
        """Pay campaign proceeds out to the company's bank account."""
        reference = reference or new_tx_ref("jbn-payout")

        if self.sandbox:
            logger.info("chapa sandbox transfer ref=%s amount=%s", reference, amount)
            return ChapaTransfer(
                reference=reference, status="success", raw={"sandbox": True}, sandbox=True
            )

        payload = {
            "account_name": account_name,
            "account_number": account_number,
            "amount": str(Decimal(amount).quantize(Decimal("0.01"))),
            "currency": self.config.get("CURRENCY", "ETB"),
            "reference": reference,
            "bank_code": bank_code,
            "beneficiary_name": account_name,
            "narrative": narrative[:100],
        }
        body = self._post("/transfers", payload)
        return ChapaTransfer(
            reference=reference, status=str(body.get("status", "pending")), raw=body
        )

    def banks(self) -> list[dict]:
        if self.sandbox:
            return [
                {"id": 1, "slug": "cbe", "name": "Commercial Bank of Ethiopia", "currency": "ETB"},
                {"id": 2, "slug": "awash", "name": "Awash Bank", "currency": "ETB"},
                {"id": 3, "slug": "dashen", "name": "Dashen Bank", "currency": "ETB"},
                {"id": 4, "slug": "abyssinia", "name": "Bank of Abyssinia", "currency": "ETB"},
                {"id": 5, "slug": "telebirr", "name": "telebirr", "currency": "ETB"},
            ]
        return (self._get("/banks") or {}).get("data", [])

    # -- webhook ------------------------------------------------------------
    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        """
        Chapa signs webhooks with HMAC-SHA256 over the raw request body, keyed
        on the webhook secret.

        Returns False when no secret is configured, so an unconfigured
        deployment cannot be tricked into trusting unsigned callbacks. The
        comparison is constant-time.
        """
        secret = self.config.get("WEBHOOK_SECRET", "")
        if not secret or not signature:
            return False
        expected = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature.strip())


def parse_webhook_body(raw_body: bytes) -> dict:
    try:
        return json.loads(raw_body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return {}


_client: ChapaClient | None = None


def get_client() -> ChapaClient:
    global _client
    if _client is None:
        _client = ChapaClient()
    return _client


def reset_client() -> None:
    """Test hook — drops the memoised client so settings overrides take effect."""
    global _client
    _client = None
