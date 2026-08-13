from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from rest_framework import serializers

from .models import (
    Campaign,
    CampaignLedgerEntry,
    CampaignReward,
    Contribution,
    Disbursement,
    FundingModel,
)

NO_SECURITY_STATEMENT = (
    "A contribution is a reward-based pledge. It gives you no shares, no "
    "ownership, no dividend, no profit share and no right to repayment."
)


class CampaignRewardSerializer(serializers.ModelSerializer):
    is_available = serializers.BooleanField(read_only=True)

    class Meta:
        model = CampaignReward
        fields = (
            "id", "title_en", "title_am", "description_en", "description_am",
            "minimum_birr", "quantity_available", "quantity_claimed",
            "is_available", "estimated_delivery", "display_order",
        )
        read_only_fields = ("id", "quantity_claimed", "is_available")


class CampaignCardSerializer(serializers.ModelSerializer):
    startup_name = serializers.CharField(source="startup.name_en", read_only=True)
    startup_slug = serializers.SlugField(source="startup.slug", read_only=True)
    sector = serializers.SlugField(source="startup.sector.slug", read_only=True, default=None)
    region = serializers.SlugField(source="startup.region.slug", read_only=True, default=None)
    progress_pct = serializers.IntegerField(read_only=True)
    is_open_for_contributions = serializers.BooleanField(read_only=True)
    funding_model_statement = serializers.SerializerMethodField()

    class Meta:
        model = Campaign
        fields = (
            "id", "slug", "title_en", "title_am", "summary_en", "summary_am",
            "startup_name", "startup_slug", "sector", "region", "funding_model",
            "funding_model_statement", "target_birr", "raised_birr",
            "progress_pct", "contributor_count", "need_index", "status",
            "starts_at", "ends_at", "is_open_for_contributions", "cover_image",
            "created_at",
        )
        read_only_fields = fields

    def get_funding_model_statement(self, obj) -> str:
        return NO_SECURITY_STATEMENT


class CampaignDetailSerializer(CampaignCardSerializer):
    rewards = CampaignRewardSerializer(many=True, read_only=True)
    verification = serializers.SerializerMethodField()
    my_contributions = serializers.SerializerMethodField()
    held_balance_birr = serializers.SerializerMethodField()
    payout_account = serializers.SerializerMethodField()

    class Meta(CampaignCardSerializer.Meta):
        fields = CampaignCardSerializer.Meta.fields + (
            "story_en", "story_am", "use_of_funds_en", "use_of_funds_am",
            "delivery_commitment_en", "delivery_commitment_am",
            "minimum_viable_birr", "rewards", "verification", "my_contributions",
            "held_balance_birr", "payout_account", "approved_at",
        )
        read_only_fields = fields

    def get_verification(self, obj) -> dict | None:
        verification = obj.verifications.filter(status="verified").order_by("-verified_at").first()
        if verification is None:
            return None
        return {
            "verified_by": verification.verified_by_name,
            "verified_at": verification.verified_at,
            "method": verification.method,
        }

    def get_my_contributions(self, obj) -> list[dict]:
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return []
        return [
            {
                "id": str(contribution.pk),
                "amount_birr": str(contribution.amount_birr),
                "status": contribution.status,
                "tx_ref": contribution.tx_ref,
                "initiated_at": contribution.initiated_at,
                "settled_at": contribution.settled_at,
            }
            for contribution in obj.contributions.filter(contributor=request.user)
        ]

    def get_held_balance_birr(self, obj) -> str | None:
        """
        Only the owning organisation and the console see the held balance.

        The public sees what has been raised; how much is still sitting with the
        platform versus already paid out is operational detail.
        """
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return None
        from apps.accounts.roles import Cap

        allowed = obj.tenant_id in getattr(
            request, "member_tenant_ids", set()
        ) or request.user.has_cap(Cap.CONTRIBUTION_VIEW_ANY)
        return str(obj.held_balance_birr) if allowed else None

    def get_payout_account(self, obj) -> dict | None:
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return None
        from apps.accounts.roles import Cap

        allowed = obj.tenant_id in getattr(
            request, "member_tenant_ids", set()
        ) or request.user.has_cap(Cap.CONTRIBUTION_VIEW_ANY)
        if not allowed:
            return None
        return {
            "account_name": obj.payout_account_name,
            "bank_code": obj.payout_bank_code,
            "account_masked": obj.payout_account_masked,
        }


class CampaignWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Campaign
        fields = (
            "startup", "title_en", "title_am", "summary_en", "summary_am",
            "story_en", "story_am", "target_birr", "minimum_viable_birr",
            "use_of_funds_en", "use_of_funds_am", "delivery_commitment_en",
            "delivery_commitment_am", "starts_at", "ends_at",
            "payout_account_name", "payout_bank_code", "payout_account_number",
            "cover_image",
        )
        extra_kwargs = {"payout_account_number": {"write_only": True}}

    def validate_target_birr(self, value):
        cap = Decimal(str(settings.JEBENA["CAMPAIGN_MAX_TARGET_BIRR"]))
        if value <= 0:
            raise serializers.ValidationError("Set a target above zero.")
        if value > cap:
            raise serializers.ValidationError(
                f"The largest campaign target is {cap} ETB. Raise the balance from "
                "investors through an introduction instead."
            )
        return value

    def validate(self, attrs):
        starts = attrs.get("starts_at") or getattr(self.instance, "starts_at", None)
        ends = attrs.get("ends_at") or getattr(self.instance, "ends_at", None)
        if starts and ends and ends <= starts:
            raise serializers.ValidationError(
                {"ends_at": "The end date must come after the start date."}
            )
        minimum = attrs.get("minimum_viable_birr")
        target = attrs.get("target_birr") or getattr(self.instance, "target_birr", None)
        if minimum is not None and target is not None and minimum > target:
            raise serializers.ValidationError(
                {"minimum_viable_birr": "The minimum cannot exceed the target."}
            )
        return attrs

    def create(self, validated):
        # The funding model is not a client-supplied field. It is set here, and
        # the rules engine blocks anything else, so a campaign cannot be created
        # as an equity offering by posting a different value.
        validated["funding_model"] = FundingModel.REWARD_DONATION
        return super().create(validated)


class ContributionCreateSerializer(serializers.Serializer):
    amount_birr = serializers.DecimalField(max_digits=12, decimal_places=2)
    reward = serializers.UUIDField(required=False, allow_null=True)
    message = serializers.CharField(max_length=280, required=False, allow_blank=True)
    display_anonymously = serializers.BooleanField(default=False)
    contributor_name = serializers.CharField(max_length=180, required=False, allow_blank=True)
    contributor_email = serializers.EmailField(required=False, allow_blank=True)
    contributor_phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    #: Must be true. The database will refuse the row otherwise, but failing
    #: here gives the contributor a sentence they can act on.
    terms_ack = serializers.BooleanField()

    def validate_terms_ack(self, value):
        if not value:
            raise serializers.ValidationError(NO_SECURITY_STATEMENT)
        return value

    def validate_amount_birr(self, value):
        if value <= 0:
            raise serializers.ValidationError("Enter an amount above zero.")
        return value


class ContributionSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)
    campaign_slug = serializers.SlugField(source="campaign.slug", read_only=True)
    campaign_title = serializers.CharField(source="campaign.title_en", read_only=True)

    class Meta:
        model = Contribution
        fields = (
            "id", "campaign_slug", "campaign_title", "display_name", "amount_birr",
            "platform_fee_birr", "net_birr", "status", "tx_ref", "chapa_reference",
            "checkout_url", "payment_method", "message", "display_anonymously",
            "initiated_at", "settled_at", "refunded_at",
        )
        read_only_fields = fields


class PublicContributionSerializer(serializers.ModelSerializer):
    """The supporters list. Never exposes an email, a phone or a reference."""

    display_name = serializers.CharField(read_only=True)

    class Meta:
        model = Contribution
        fields = ("id", "display_name", "amount_birr", "message", "settled_at")
        read_only_fields = fields


class LedgerEntrySerializer(serializers.ModelSerializer):
    entry_type_label = serializers.CharField(source="get_entry_type_display", read_only=True)

    class Meta:
        model = CampaignLedgerEntry
        fields = (
            "id", "entry_type", "entry_type_label", "amount_birr", "reference",
            "narrative", "created_at",
        )
        read_only_fields = fields


class DisbursementSerializer(serializers.ModelSerializer):
    campaign_slug = serializers.SlugField(source="campaign.slug", read_only=True)
    requested_by_email = serializers.EmailField(
        source="requested_by.email", read_only=True, default=""
    )
    approved_by_email = serializers.EmailField(
        source="approved_by.email", read_only=True, default=""
    )

    class Meta:
        model = Disbursement
        fields = (
            "id", "campaign_slug", "amount_birr", "status", "requested_by_email",
            "requested_at", "request_note", "approved_by_email", "approved_at",
            "decision_note", "executed_at", "transfer_reference",
            "transfer_status", "failure_reason", "payout_account_name",
            "payout_account_last4",
        )
        read_only_fields = fields
