"""
The money state machine for Track B.

Every function here is the only supported way to move a contribution or a
disbursement between states. Views call these; nothing writes a ledger entry or
flips a payment status inline.

Invariants held by this module:

  * A contribution settles exactly once. Settlement is guarded by
    SELECT ... FOR UPDATE plus a status re-check inside the transaction, so two
    concurrent webhook deliveries cannot both credit the ledger.
  * The amount written to the ledger comes from Chapa's verify endpoint, never
    from the webhook body or the client. A forged callback settles nothing.
  * Held funds only ever leave a campaign towards that campaign's own startup
    (disbursement) or back to the contributor (refund). There is no operation
    that moves money between campaigns.
  * A disbursement needs two different people and cannot exceed the balance
    actually held for that campaign.
"""

from __future__ import annotations

import logging
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.campaigns.models import (
    Campaign,
    CampaignLedgerEntry,
    CampaignStatus,
    Contribution,
    ContributionStatus,
    Disbursement,
    DisbursementStatus,
    LedgerEntryType,
)
from apps.security.audit import record
from apps.security.models import AuditAction

from .chapa import ChapaError, get_client, new_tx_ref

logger = logging.getLogger("jebena.payments")

ZERO = Decimal("0.00")


class PaymentError(Exception):
    """A domain-level payment failure with a message safe to show a user."""


def quantise(amount: Decimal) -> Decimal:
    return Decimal(amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def platform_fee_for(amount: Decimal) -> Decimal:
    percent = Decimal(str(settings.JEBENA.get("PLATFORM_FEE_PERCENT", "0")))
    return quantise(Decimal(amount) * percent / Decimal("100"))


# ---------------------------------------------------------------------------
# Contributions
# ---------------------------------------------------------------------------
def start_contribution(
    *,
    campaign: Campaign,
    amount: Decimal,
    contributor=None,
    contributor_name: str = "",
    contributor_email: str = "",
    contributor_phone: str = "",
    message: str = "",
    display_anonymously: bool = False,
    reward=None,
    terms_ack: bool = False,
    request=None,
) -> Contribution:
    """Create a pending contribution and hand back a Chapa checkout URL."""
    if not terms_ack:
        raise PaymentError(
            "Acknowledge that this is a contribution and not an investment before "
            "continuing."
        )
    if not settings.JEBENA.get("CROWDFUNDING_ENABLED", False):
        raise PaymentError("Community crowdfunding is not open at the moment.")
    if not campaign.is_open_for_contributions:
        raise PaymentError(
            "This campaign is not accepting contributions right now. It may be "
            "under review, paused, or past its end date."
        )

    amount = quantise(amount)
    minimum = quantise(Decimal(str(settings.JEBENA["CONTRIBUTION_MIN_BIRR"])))
    maximum = quantise(Decimal(str(settings.JEBENA["CONTRIBUTION_MAX_BIRR"])))
    if amount < minimum:
        raise PaymentError(f"The smallest contribution is {minimum} ETB.")
    if amount > maximum:
        raise PaymentError(
            f"The largest single contribution is {maximum} ETB. Contribute in "
            "several steps, or contact us about a larger gift."
        )
    if reward is not None:
        if reward.campaign_id != campaign.pk:
            raise PaymentError("That reward belongs to a different campaign.")
        if not reward.is_available:
            raise PaymentError("That reward tier is fully claimed. Choose another.")
        if amount < reward.minimum_birr:
            raise PaymentError(
                f"That reward needs at least {quantise(reward.minimum_birr)} ETB."
            )

    email = contributor_email or getattr(contributor, "email", "")
    if not email:
        raise PaymentError("An email address is needed to send the payment receipt.")

    name = contributor_name or getattr(contributor, "full_name", "") or "Contributor"
    first_name, _, last_name = name.partition(" ")
    tx_ref = new_tx_ref()

    contribution = Contribution.objects.create(
        campaign=campaign,
        reward=reward,
        contributor=contributor,
        contributor_name=name,
        contributor_email=email,
        contributor_phone=contributor_phone or getattr(contributor, "phone", "") or "",
        display_anonymously=display_anonymously,
        message=message[:280],
        amount_birr=amount,
        platform_fee_birr=platform_fee_for(amount),
        net_birr=amount - platform_fee_for(amount),
        status=ContributionStatus.PENDING,
        tx_ref=tx_ref,
        terms_ack=True,
        consent_policy_version=settings.JEBENA["POLICY_VERSION"],
        source_ip=getattr(request, "client_ip", None),
    )

    client = get_client()
    try:
        checkout = client.initialize(
            amount=amount,
            email=email,
            first_name=first_name or name,
            last_name=last_name,
            tx_ref=tx_ref,
            phone_number=contribution.contributor_phone,
            title="Jebena Link",
            description=f"Contribution to {campaign.title_en}"[:100],
            metadata={"campaign_id": str(campaign.pk), "contribution_id": str(contribution.pk)},
        )
    except ChapaError as exc:
        contribution.status = ContributionStatus.FAILED
        contribution.failure_reason = str(exc)[:255]
        contribution.save(update_fields=["status", "failure_reason"])
        logger.warning("chapa initialise failed tx_ref=%s error=%s", tx_ref, exc)
        raise PaymentError(str(exc)) from exc

    contribution.checkout_url = checkout.checkout_url
    contribution.save(update_fields=["checkout_url"])

    record(
        AuditAction.CONTRIBUTION_INITIATED,
        request=request,
        actor=contributor,
        subject=contribution,
        tenant=campaign.tenant,
        metadata={
            "campaign": str(campaign.pk),
            "amount_birr": str(amount),
            "tx_ref": tx_ref,
            "sandbox": checkout.sandbox,
        },
    )
    return contribution


@transaction.atomic
def settle_contribution(
    *, contribution: Contribution, request=None, actor=None, verified=None
) -> Contribution:
    """
    Confirm a payment with Chapa and credit the campaign ledger.

    Idempotent: a contribution that is already settled is returned untouched.
    """
    # `of=("self",)` locks the contribution row only. `reward` is nullable, so
    # select_related builds a LEFT OUTER JOIN, and Postgres refuses FOR UPDATE
    # on the nullable side of an outer join. Locking just the base row is also
    # what we actually want: nothing here mutates the campaign or the reward
    # under a lock held on this statement.
    contribution = (
        Contribution.objects.select_for_update(of=("self",))
        .select_related("campaign", "reward")
        .get(pk=contribution.pk)
    )

    if contribution.status == ContributionStatus.SETTLED:
        return contribution
    if contribution.status in (ContributionStatus.REFUNDED, ContributionStatus.EXPIRED):
        raise PaymentError("This contribution is closed and cannot be settled.")

    client = get_client()
    if verified is None:
        try:
            verified = client.verify(contribution.tx_ref)
        except ChapaError as exc:
            raise PaymentError(str(exc)) from exc

    if not verified.is_successful:
        contribution.status = ContributionStatus.FAILED
        contribution.chapa_status = verified.status[:40]
        contribution.failure_reason = f"Chapa reported status {verified.status}"[:255]
        contribution.save(update_fields=["status", "chapa_status", "failure_reason"])
        return contribution

    # In live mode trust Chapa's figure over ours. A mismatch means the
    # contributor paid a different amount than the one we recorded, and the
    # ledger must reflect what actually arrived.
    settled_amount = quantise(contribution.amount_birr)
    if not client.sandbox and verified.amount and verified.amount > ZERO:
        settled_amount = quantise(verified.amount)
        if settled_amount != quantise(contribution.amount_birr):
            logger.warning(
                "amount mismatch tx_ref=%s expected=%s actual=%s",
                contribution.tx_ref,
                contribution.amount_birr,
                settled_amount,
            )

    fee = platform_fee_for(settled_amount)
    contribution.amount_birr = settled_amount
    contribution.platform_fee_birr = fee
    contribution.net_birr = settled_amount - fee
    contribution.status = ContributionStatus.SETTLED
    contribution.chapa_reference = (verified.reference or "")[:120]
    contribution.chapa_status = (verified.status or "")[:40]
    contribution.payment_method = (verified.method or "")[:40]
    contribution.settled_at = timezone.now()
    contribution.save(
        update_fields=[
            "amount_birr", "platform_fee_birr", "net_birr", "status",
            "chapa_reference", "chapa_status", "payment_method", "settled_at",
        ]
    )

    campaign = contribution.campaign
    CampaignLedgerEntry.objects.create(
        campaign=campaign,
        entry_type=LedgerEntryType.CONTRIBUTION,
        amount_birr=settled_amount,
        contribution=contribution,
        reference=contribution.tx_ref,
        narrative=f"Contribution from {contribution.display_name}",
    )
    if fee > ZERO:
        CampaignLedgerEntry.objects.create(
            campaign=campaign,
            entry_type=LedgerEntryType.PLATFORM_FEE,
            amount_birr=-fee,
            contribution=contribution,
            reference=contribution.tx_ref,
            narrative=f"Platform fee {settings.JEBENA['PLATFORM_FEE_PERCENT']}%",
        )

    if contribution.reward_id:
        reward = contribution.reward
        reward.quantity_claimed = reward.quantity_claimed + 1
        reward.save(update_fields=["quantity_claimed"])

    campaign.refresh_totals()

    record(
        AuditAction.CONTRIBUTION_SETTLED,
        request=request,
        actor=actor or contribution.contributor,
        subject=contribution,
        tenant=campaign.tenant,
        metadata={
            "campaign": str(campaign.pk),
            "amount_birr": str(settled_amount),
            "fee_birr": str(fee),
            "tx_ref": contribution.tx_ref,
            "chapa_reference": contribution.chapa_reference,
        },
    )
    logger.info(
        "contribution settled tx_ref=%s amount=%s campaign=%s",
        contribution.tx_ref, settled_amount, campaign.pk,
    )
    return contribution


@transaction.atomic
def refund_contribution(*, contribution: Contribution, actor, reason: str, request=None):
    """Return a settled contribution to its contributor and debit the ledger."""
    contribution = (
        Contribution.objects.select_for_update().select_related("campaign").get(pk=contribution.pk)
    )
    if contribution.status != ContributionStatus.SETTLED:
        raise PaymentError("Only a settled contribution can be refunded.")

    campaign = contribution.campaign
    held = campaign.held_balance_birr

    # A refund writes two ledger rows: the contribution reversed (-gross) and
    # the platform fee given back (+fee). The net debit to the campaign's held
    # balance is therefore `net_birr`, not the gross amount — the fee never sat
    # in the held balance in the first place. Comparing the gross against held
    # would make every refund impossible on a campaign that had only ever
    # received that one contribution.
    net_debit = contribution.net_birr
    if net_debit > held:
        raise PaymentError(
            f"This campaign holds {held} ETB, which is less than the {net_debit} ETB "
            "this refund would draw. Reverse a disbursement first."
        )

    contribution.status = ContributionStatus.REFUNDED
    contribution.refunded_at = timezone.now()
    contribution.failure_reason = reason[:255]
    contribution.save(update_fields=["status", "refunded_at", "failure_reason"])

    CampaignLedgerEntry.objects.create(
        campaign=campaign,
        entry_type=LedgerEntryType.REFUND,
        amount_birr=-contribution.amount_birr,
        contribution=contribution,
        reference=contribution.tx_ref,
        narrative=f"Refund: {reason}"[:255],
        created_by=actor,
    )
    fee = contribution.platform_fee_birr
    if fee > ZERO:
        # Give the fee back too — the platform should not profit from a refund.
        CampaignLedgerEntry.objects.create(
            campaign=campaign,
            entry_type=LedgerEntryType.PLATFORM_FEE,
            amount_birr=fee,
            contribution=contribution,
            reference=contribution.tx_ref,
            narrative="Platform fee reversed on refund",
            created_by=actor,
        )

    campaign.refresh_totals()
    record(
        AuditAction.CONTRIBUTION_REFUNDED,
        request=request,
        actor=actor,
        subject=contribution,
        tenant=campaign.tenant,
        metadata={"amount_birr": str(contribution.amount_birr), "reason": reason},
    )
    return contribution


# ---------------------------------------------------------------------------
# Disbursements
# ---------------------------------------------------------------------------
@transaction.atomic
def request_disbursement(
    *, campaign: Campaign, actor, amount: Decimal | None = None, note: str = "", request=None
) -> Disbursement:
    campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
    held = campaign.held_balance_birr
    amount = quantise(amount) if amount is not None else held

    if amount <= ZERO:
        raise PaymentError("There is nothing to pay out for this campaign yet.")
    if amount > held:
        raise PaymentError(
            f"This campaign holds {held} ETB. Request {held} ETB or less."
        )
    if campaign.status not in (
        CampaignStatus.LIVE, CampaignStatus.TARGET_MET, CampaignStatus.CLOSED
    ):
        raise PaymentError(
            "Funds can only be released from a live, funded or closed campaign."
        )
    if not campaign.payout_account_number:
        raise PaymentError(
            "Add the company bank account that should receive the funds before "
            "requesting a payout."
        )
    if Disbursement.objects.filter(
        campaign=campaign,
        status__in=[DisbursementStatus.REQUESTED, DisbursementStatus.APPROVED],
    ).exists():
        raise PaymentError("A payout is already in progress for this campaign.")

    disbursement = Disbursement.objects.create(
        campaign=campaign,
        amount_birr=amount,
        requested_by=actor,
        request_note=note,
        payout_account_name=campaign.payout_account_name,
        payout_bank_code=campaign.payout_bank_code,
        payout_account_last4=campaign.payout_account_number[-4:],
    )
    record(
        AuditAction.DISBURSEMENT_REQUESTED,
        request=request,
        actor=actor,
        subject=disbursement,
        tenant=campaign.tenant,
        metadata={"campaign": str(campaign.pk), "amount_birr": str(amount), "note": note},
    )
    return disbursement


@transaction.atomic
def approve_disbursement(*, disbursement: Disbursement, actor, note: str = "", request=None):
    """
    Approve a payout. The approver must not be the requester — enforced here for
    a clear error message, and again by a database constraint so it holds even
    if this function is bypassed.
    """
    disbursement = (
        Disbursement.objects.select_for_update()
        .select_related("campaign")
        .get(pk=disbursement.pk)
    )
    if disbursement.status != DisbursementStatus.REQUESTED:
        raise PaymentError(f"This payout is already {disbursement.get_status_display().lower()}.")
    if disbursement.requested_by_id == getattr(actor, "pk", None):
        raise PaymentError(
            "A payout must be approved by someone other than the person who "
            "requested it."
        )

    held = disbursement.campaign.held_balance_birr
    if disbursement.amount_birr > held:
        raise PaymentError(
            f"This campaign now holds only {held} ETB. Reject this request and "
            "raise a new one for the available amount."
        )

    disbursement.status = DisbursementStatus.APPROVED
    disbursement.approved_by = actor
    disbursement.approved_at = timezone.now()
    disbursement.decision_note = note
    disbursement.save(
        update_fields=["status", "approved_by", "approved_at", "decision_note"]
    )
    record(
        AuditAction.DISBURSEMENT_APPROVED,
        request=request,
        actor=actor,
        subject=disbursement,
        tenant=disbursement.campaign.tenant,
        metadata={
            "campaign": str(disbursement.campaign_id),
            "amount_birr": str(disbursement.amount_birr),
            "requested_by": str(disbursement.requested_by_id),
        },
    )
    return disbursement


@transaction.atomic
def execute_disbursement(*, disbursement: Disbursement, actor, request=None) -> Disbursement:
    """Send the approved payout to the company's account and debit the ledger."""
    disbursement = (
        Disbursement.objects.select_for_update()
        .select_related("campaign")
        .get(pk=disbursement.pk)
    )
    if disbursement.status != DisbursementStatus.APPROVED:
        raise PaymentError("Only an approved payout can be executed.")

    campaign = disbursement.campaign
    held = campaign.held_balance_birr
    if disbursement.amount_birr > held:
        disbursement.status = DisbursementStatus.FAILED
        disbursement.failure_reason = f"Held balance fell to {held} ETB before execution."
        disbursement.save(update_fields=["status", "failure_reason"])
        raise PaymentError(disbursement.failure_reason)

    client = get_client()
    try:
        transfer = client.transfer(
            account_name=disbursement.payout_account_name or campaign.payout_account_name,
            account_number=campaign.payout_account_number,
            bank_code=disbursement.payout_bank_code or campaign.payout_bank_code,
            amount=disbursement.amount_birr,
            narrative=f"Jebena Link payout: {campaign.title_en}"[:100],
        )
    except ChapaError as exc:
        disbursement.status = DisbursementStatus.FAILED
        disbursement.failure_reason = str(exc)[:255]
        disbursement.save(update_fields=["status", "failure_reason"])
        raise PaymentError(str(exc)) from exc

    disbursement.status = DisbursementStatus.EXECUTED
    disbursement.executed_at = timezone.now()
    disbursement.transfer_reference = transfer.reference[:120]
    disbursement.transfer_status = transfer.status[:40]
    disbursement.save(
        update_fields=["status", "executed_at", "transfer_reference", "transfer_status"]
    )

    CampaignLedgerEntry.objects.create(
        campaign=campaign,
        entry_type=LedgerEntryType.DISBURSEMENT,
        amount_birr=-disbursement.amount_birr,
        disbursement=disbursement,
        reference=disbursement.transfer_reference,
        narrative=f"Payout to {campaign.startup.name_en}"[:255],
        created_by=actor,
    )

    record(
        AuditAction.DISBURSEMENT_EXECUTED,
        request=request,
        actor=actor,
        subject=disbursement,
        tenant=campaign.tenant,
        metadata={
            "campaign": str(campaign.pk),
            "amount_birr": str(disbursement.amount_birr),
            "transfer_reference": disbursement.transfer_reference,
            "account_last4": disbursement.payout_account_last4,
            "sandbox": transfer.sandbox,
        },
    )
    logger.info(
        "disbursement executed campaign=%s amount=%s ref=%s",
        campaign.pk, disbursement.amount_birr, disbursement.transfer_reference,
    )
    return disbursement
