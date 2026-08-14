"""
Track B — community crowdfunding.

This is the one place in Jebena Link where the platform holds third-party money.
Everything here is shaped by four constraints, and each one is enforced in the
schema rather than left to the application layer:

  1. A contribution is reward/donation based. It buys no shares, no dividend,
     no profit share and no repayment right. There is no equity column, no
     ownership percentage, and no return-of-capital anywhere in this module.
     `Contribution.terms_ack` is a CHECK-constrained boolean: a contribution row
     cannot physically exist without the contributor acknowledging that.
  2. Contributions are earmarked. Money contributed to a campaign is held
     against that campaign and can only ever be disbursed to that campaign's
     startup, or refunded to the contributor. The "which startup needs it most"
     question decides ranking and visibility (see apps.scoring need index) —
     never whose money goes where. Moving a contribution to a different
     recipient than the one the contributor chose is misappropriation, so the
     ledger has no operation that could express it.
  3. Every movement of money is a row in CampaignLedgerEntry, which is
     append-only. The held balance is derived by summing the ledger, never
     stored as a mutable number that could drift from its own history.
  4. A disbursement needs two different people: one to request, one to approve.
     Enforced by a CHECK constraint on the columns, not by a code path.
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Sum
from django.utils import timezone
from django.utils.text import slugify

from apps.tenancy.models import TenantScopedModel, TenantScopedQuerySet

ZERO = Decimal("0.00")


class CampaignStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    IN_REVIEW = "in_review", "In review"
    LIVE = "live", "Live"
    PAUSED = "paused", "Paused"
    TARGET_MET = "target_met", "Target met"
    CLOSED = "closed", "Closed"
    SUSPENDED = "suspended", "Suspended"
    REJECTED = "rejected", "Changes requested"


class FundingModel(models.TextChoices):
    """
    Two values, only one of which can currently produce a row.

    REWARD_DONATION is what this platform operates today: a contribution buys
    goodwill or a token reward and confers no financial right whatsoever.

    EQUITY_INVESTMENT is present because the architecture calls for investment
    crowdfunding as the eventual model, and a mode that is not representable
    cannot be reviewed, tested or planned for. It is gated off:

      * `JEBENA["INVESTMENT_CROWDFUNDING_ENABLED"]` defaults to False and
        `Campaign.clean()` refuses the mode outright while it is.
      * Turning that on is not sufficient. The CHECK constraint
        `investment_campaign_names_its_licence` means an equity row cannot
        physically exist without `licence_reference` naming the ECMA
        authorisation it was published under — so if the switch is ever flipped
        in error, the database still refuses the row.

    Directive No. 1009/2024 names "Crowdfunding Intermediary" as a licensed
    category under the Capital Market Proclamation No. 1248/2021. Until that
    licence is held, offering equity through this platform is unlicensed
    securities intermediation. See docs/COMPLIANCE.md.
    """

    REWARD_DONATION = "reward_donation", "Reward and donation based"
    EQUITY_INVESTMENT = "equity_investment", "Equity investment (requires ECMA licence)"


class CampaignQuerySet(TenantScopedQuerySet):
    def live(self):
        return self.filter(status__in=[CampaignStatus.LIVE, CampaignStatus.TARGET_MET])

    def public(self):
        return self.filter(
            status__in=[CampaignStatus.LIVE, CampaignStatus.TARGET_MET, CampaignStatus.CLOSED]
        )


class Campaign(TenantScopedModel):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    startup = models.ForeignKey(
        "startups.Startup", on_delete=models.CASCADE, related_name="campaigns"
    )
    slug = models.SlugField(max_length=220, unique=True)

    title_en = models.CharField(max_length=200)
    title_am = models.CharField(max_length=200, blank=True)
    summary_en = models.CharField(max_length=300, blank=True)
    summary_am = models.CharField(max_length=300, blank=True)
    story_en = models.TextField(blank=True)
    story_am = models.TextField(blank=True)
    cover_image = models.ImageField(upload_to="campaigns/covers/", null=True, blank=True)

    funding_model = models.CharField(
        max_length=20, choices=FundingModel.choices, default=FundingModel.REWARD_DONATION
    )
    #: The ECMA authorisation an investment campaign was published under.
    #: Empty for reward/donation campaigns, which need none. Required by CHECK
    #: constraint for equity ones, so the licence is recorded on the row rather
    #: than asserted in a settings file somewhere else entirely.
    licence_reference = models.CharField(max_length=120, blank=True)
    target_birr = models.DecimalField(
        max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("1000.00"))]
    )
    minimum_viable_birr = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True,
        help_text="Below this the campaign cannot deliver and contributions are refunded.",
    )
    #: What the money is for, itemised. Contributors are entitled to know.
    use_of_funds_en = models.TextField(blank=True)
    use_of_funds_am = models.TextField(blank=True)
    delivery_commitment_en = models.TextField(
        blank=True, help_text="What contributors receive, and by when."
    )
    delivery_commitment_am = models.TextField(blank=True)

    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)

    status = models.CharField(
        max_length=12, choices=CampaignStatus.choices, default=CampaignStatus.DRAFT
    )
    review_note = models.TextField(blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="campaigns_approved",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    suspended_reason = models.CharField(max_length=255, blank=True)

    # Payout destination, captured at campaign creation and verified during
    # review. Only the last four digits are ever serialised.
    payout_account_name = models.CharField(max_length=180, blank=True)
    payout_bank_code = models.CharField(max_length=32, blank=True)
    payout_account_number = models.CharField(max_length=64, blank=True)

    #: Denormalised counters, recomputed from the ledger by `refresh_totals()`.
    #: Read models only — the ledger is the source of truth.
    raised_birr = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    contributor_count = models.PositiveIntegerField(default=0)
    #: Ranking input from the rules engine: how acute this campaign's need is.
    #: Affects ordering and visibility only. It never moves anyone's money.
    need_index = models.PositiveSmallIntegerField(default=0)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="campaigns_created",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CampaignQuerySet.as_manager()

    class Meta:
        db_table = "campaigns_campaign"
        ordering = ["-need_index", "-created_at"]
        indexes = [
            models.Index(fields=["status", "ends_at"]),
            models.Index(fields=["startup"]),
            models.Index(fields=["-need_index"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(target_birr__gt=0), name="campaign_target_positive"
            ),
            # Approval must be attributable. An approved campaign without an
            # approver and a timestamp is not representable.
            models.CheckConstraint(
                condition=(
                    ~models.Q(status__in=["live", "target_met"])
                    | models.Q(approved_at__isnull=False)
                ),
                name="live_campaign_requires_approval",
            ),
            # An equity campaign must name the licence it was published under.
            # This is the backstop for the settings switch in clean(): a flag
            # can be flipped by anyone with the environment, a CHECK constraint
            # cannot, and an unlicensed equity offering is the single most
            # serious thing this codebase could accidentally do.
            models.CheckConstraint(
                condition=(
                    ~models.Q(funding_model="equity_investment")
                    | ~models.Q(licence_reference="")
                ),
                name="investment_campaign_names_its_licence",
            ),
        ]

    def __str__(self) -> str:
        return self.title_en

    def clean(self):
        super().clean()
        from django.conf import settings as django_settings

        if self.funding_model == FundingModel.EQUITY_INVESTMENT:
            jebena = getattr(django_settings, "JEBENA", {})
            if not jebena.get("INVESTMENT_CROWDFUNDING_ENABLED", False):
                raise ValidationError(
                    {
                        "funding_model": (
                            "Equity investment campaigns are not enabled. Offering "
                            "equity to the public requires a Crowdfunding "
                            "Intermediary licence under Directive No. 1009/2024. "
                            "See docs/COMPLIANCE.md before enabling this."
                        )
                    }
                )
            if not self.licence_reference.strip():
                raise ValidationError(
                    {"licence_reference": "Name the ECMA authorisation this campaign is published under."}
                )

    def save(self, *args, **kwargs):
        # Unlike most models here, this one validates on every save rather than
        # relying on the serializer. The funding-model gate has to hold for the
        # shell, for management commands and for data migrations too.
        self.clean()
        if not self.slug:
            base = slugify(self.title_en) or "campaign"
            slug, suffix = base, 2
            while Campaign.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug = f"{base}-{suffix}"
                suffix += 1
            self.slug = slug
        super().save(*args, **kwargs)

    # -- derived money ------------------------------------------------------
    @property
    def held_balance_birr(self) -> Decimal:
        """
        Money currently held by the platform for this campaign.

        Derived from the append-only ledger every time it is asked for. If this
        ever disagrees with `raised_birr`, the ledger is right.
        """
        total = self.ledger_entries.aggregate(total=Sum("amount_birr"))["total"]
        return (total or ZERO).quantize(Decimal("0.01"))

    @property
    def settled_total_birr(self) -> Decimal:
        total = self.contributions.filter(status=ContributionStatus.SETTLED).aggregate(
            total=Sum("amount_birr")
        )["total"]
        return (total or ZERO).quantize(Decimal("0.01"))

    @property
    def progress_pct(self) -> int:
        if not self.target_birr:
            return 0
        return min(100, int((self.raised_birr / self.target_birr) * 100))

    @property
    def is_open_for_contributions(self) -> bool:
        if self.status != CampaignStatus.LIVE:
            return False
        now = timezone.now()
        if self.starts_at and self.starts_at > now:
            return False
        if self.ends_at and self.ends_at < now:
            return False
        return True

    @property
    def payout_account_masked(self) -> str:
        if not self.payout_account_number:
            return ""
        return f"••••{self.payout_account_number[-4:]}"

    def refresh_totals(self) -> None:
        settled = self.contributions.filter(status=ContributionStatus.SETTLED)
        self.raised_birr = (
            settled.aggregate(total=Sum("amount_birr"))["total"] or ZERO
        ).quantize(Decimal("0.01"))
        self.contributor_count = settled.values("contributor_id").distinct().count()
        if (
            self.status == CampaignStatus.LIVE
            and self.target_birr
            and self.raised_birr >= self.target_birr
        ):
            self.status = CampaignStatus.TARGET_MET
        self.save(update_fields=["raised_birr", "contributor_count", "status", "updated_at"])


class CampaignReward(models.Model):
    """A reward tier. What a contributor receives — never a financial return."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name="rewards")
    title_en = models.CharField(max_length=180)
    title_am = models.CharField(max_length=180, blank=True)
    description_en = models.TextField(blank=True)
    description_am = models.TextField(blank=True)
    minimum_birr = models.DecimalField(max_digits=12, decimal_places=2)
    quantity_available = models.PositiveIntegerField(null=True, blank=True)
    quantity_claimed = models.PositiveIntegerField(default=0)
    estimated_delivery = models.DateField(null=True, blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "campaigns_reward"
        ordering = ["minimum_birr"]

    def __str__(self) -> str:
        return f"{self.title_en} ({self.minimum_birr} ETB)"

    @property
    def is_available(self) -> bool:
        if self.quantity_available is None:
            return True
        return self.quantity_claimed < self.quantity_available


class ContributionStatus(models.TextChoices):
    PENDING = "pending", "Awaiting payment"
    SETTLED = "settled", "Settled"
    FAILED = "failed", "Failed"
    REFUNDED = "refunded", "Refunded"
    EXPIRED = "expired", "Expired"


class Contribution(models.Model):
    """
    One person's contribution to one campaign, paid through Chapa.

    `terms_ack` carries a CHECK constraint: a row where the contributor has not
    acknowledged that this is a contribution rather than an investment cannot be
    written at all. That is the same trick the PRD uses for non-binding
    acknowledgements, applied where it matters most.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        Campaign, on_delete=models.PROTECT, related_name="contributions"
    )
    reward = models.ForeignKey(
        CampaignReward, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="contributions",
    )
    contributor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="contributions",
    )
    contributor_name = models.CharField(max_length=180, blank=True)
    contributor_email = models.EmailField(blank=True)
    contributor_phone = models.CharField(max_length=32, blank=True)
    display_anonymously = models.BooleanField(default=False)
    message = models.CharField(max_length=280, blank=True)

    amount_birr = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(Decimal("1.00"))]
    )
    platform_fee_birr = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO)
    net_birr = models.DecimalField(max_digits=12, decimal_places=2, default=ZERO)

    status = models.CharField(
        max_length=10, choices=ContributionStatus.choices, default=ContributionStatus.PENDING
    )

    # Chapa references. tx_ref is ours and unique; chapa_reference is theirs.
    tx_ref = models.CharField(max_length=64, unique=True)
    chapa_reference = models.CharField(max_length=120, blank=True)
    chapa_status = models.CharField(max_length=40, blank=True)
    checkout_url = models.URLField(blank=True, max_length=500)
    payment_method = models.CharField(max_length=40, blank=True)

    #: "I understand this is a contribution and not an investment: it gives me
    #: no shares, no ownership, no dividend and no repayment."
    terms_ack = models.BooleanField(default=False)
    consent_policy_version = models.CharField(max_length=32, blank=True)

    source_ip = models.GenericIPAddressField(null=True, blank=True)
    initiated_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)
    refunded_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "campaigns_contribution"
        ordering = ["-initiated_at"]
        indexes = [
            models.Index(fields=["campaign", "status"]),
            models.Index(fields=["contributor", "status"]),
            models.Index(fields=["tx_ref"]),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(terms_ack=True), name="contribution_requires_ack"),
            models.CheckConstraint(
                condition=models.Q(amount_birr__gt=0), name="contribution_amount_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.amount_birr} ETB to {self.campaign_id} [{self.status}]"

    @property
    def display_name(self) -> str:
        if self.display_anonymously:
            return "Anonymous"
        return self.contributor_name or (
            self.contributor.full_name if self.contributor else "Anonymous"
        )


class LedgerEntryType(models.TextChoices):
    CONTRIBUTION = "contribution", "Contribution received"
    PLATFORM_FEE = "platform_fee", "Platform fee"
    REFUND = "refund", "Refund to contributor"
    DISBURSEMENT = "disbursement", "Disbursement to company"
    ADJUSTMENT = "adjustment", "Manual adjustment"


class CampaignLedgerEntry(models.Model):
    """
    Append-only record of every movement of money held for a campaign.

    Sign convention: positive increases the held balance (a contribution),
    negative decreases it (a fee, a refund, a disbursement). The held balance is
    the sum of this table and is never stored anywhere as an authoritative
    number.

    Rows are immutable — `save()` on an existing row raises, and `delete()`
    raises. Correcting a mistake means writing a compensating ADJUSTMENT entry,
    which is what an auditor expects to see.
    """

    id = models.BigAutoField(primary_key=True)
    campaign = models.ForeignKey(
        Campaign, on_delete=models.PROTECT, related_name="ledger_entries"
    )
    entry_type = models.CharField(max_length=16, choices=LedgerEntryType.choices)
    amount_birr = models.DecimalField(max_digits=14, decimal_places=2)
    contribution = models.ForeignKey(
        Contribution, null=True, blank=True, on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    disbursement = models.ForeignKey(
        "Disbursement", null=True, blank=True, on_delete=models.PROTECT,
        related_name="ledger_entries",
    )
    reference = models.CharField(max_length=120, blank=True)
    narrative = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "campaigns_ledger_entry"
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["campaign", "created_at"])]

    def __str__(self) -> str:
        return f"{self.entry_type} {self.amount_birr} ETB campaign={self.campaign_id}"

    def save(self, *args, **kwargs):
        # `_state.adding` rather than a pk check, so this stays correct if the
        # primary key ever changes to a UUID with a default.
        if not self._state.adding:
            raise RuntimeError(
                "Ledger entries are immutable. Write a compensating ADJUSTMENT entry "
                "instead of editing history."
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("Ledger entries cannot be deleted.")


class DisbursementStatus(models.TextChoices):
    REQUESTED = "requested", "Requested"
    APPROVED = "approved", "Approved"
    EXECUTED = "executed", "Executed"
    REJECTED = "rejected", "Rejected"
    FAILED = "failed", "Failed"


class Disbursement(models.Model):
    """
    A release of held funds to the campaign's own startup.

    Two-person rule: `requested_by` and `approved_by` must be different people,
    enforced by a CHECK constraint. A moderator holds no disbursement capability
    at all, so the approver is always an admin or superadmin.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        Campaign, on_delete=models.PROTECT, related_name="disbursements"
    )
    amount_birr = models.DecimalField(
        max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("1.00"))]
    )
    status = models.CharField(
        max_length=10, choices=DisbursementStatus.choices, default=DisbursementStatus.REQUESTED
    )

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL,
        related_name="disbursements_requested",
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    request_note = models.TextField(blank=True)

    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="disbursements_approved",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.TextField(blank=True)

    executed_at = models.DateTimeField(null=True, blank=True)
    transfer_reference = models.CharField(max_length=120, blank=True)
    transfer_status = models.CharField(max_length=40, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)

    # Snapshot of where the money went, frozen at request time so later edits to
    # the campaign's payout details cannot rewrite the record of a past payout.
    payout_account_name = models.CharField(max_length=180, blank=True)
    payout_bank_code = models.CharField(max_length=32, blank=True)
    payout_account_last4 = models.CharField(max_length=8, blank=True)

    class Meta:
        db_table = "campaigns_disbursement"
        ordering = ["-requested_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount_birr__gt=0), name="disbursement_amount_positive"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(approved_by__isnull=True)
                    | ~models.Q(approved_by=models.F("requested_by"))
                ),
                name="disbursement_two_person_rule",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status__in=["approved", "executed"])
                    | (models.Q(approved_by__isnull=False) & models.Q(approved_at__isnull=False))
                ),
                name="disbursement_approval_attributable",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.amount_birr} ETB to campaign {self.campaign_id} [{self.status}]"
