from __future__ import annotations

from django.utils import timezone
from rest_framework import serializers

from apps.catalog.views import RegionSerializer, SectorSerializer
from apps.disclosure.models import DisclosureField, DisclosureValue

from .models import Document, DocumentType, Startup, TeamMember


class TeamMemberSerializer(serializers.ModelSerializer):
    class Meta:
        model = TeamMember
        fields = (
            "id", "full_name", "role_title", "is_founder", "bio_en", "bio_am",
            "linkedin_url", "display_order",
        )


class VerificationBadgeSerializer(serializers.Serializer):
    """
    A badge is never rendered without its verifier and date.

    Both fields are non-optional in this serializer, which is what stops the UI
    from being able to show an unattributed badge even by accident.
    """

    status = serializers.CharField()
    method = serializers.CharField()
    verified_by = serializers.CharField()
    verified_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField(allow_null=True)
    evidence_reference = serializers.CharField(allow_blank=True)


class DocumentSerializer(serializers.ModelSerializer):
    """
    Metadata only.

    Investors see *that* a document exists and whether it is verified, never a
    URL. The file is served by DocumentDownloadView, which checks for a live
    DocumentGrant and writes an audit entry before streaming a byte.
    """

    verification = serializers.SerializerMethodField()
    is_verified = serializers.BooleanField(read_only=True)
    doc_type_label = serializers.CharField(source="get_doc_type_display", read_only=True)
    access = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = (
            "id", "doc_type", "doc_type_label", "title", "original_filename",
            "size_bytes", "is_verified", "verification", "access", "created_at",
        )
        read_only_fields = fields

    def get_verification(self, obj) -> dict | None:
        verification = obj.verification
        if not verification or verification.status != "verified":
            return None
        return VerificationBadgeSerializer(
            {
                "status": verification.status,
                "method": verification.method,
                "verified_by": verification.verified_by_name,
                "verified_at": verification.verified_at,
                "expires_at": verification.expires_at,
                "evidence_reference": verification.evidence_reference,
            }
        ).data

    def get_access(self, obj) -> str:
        """`granted` | `owner` | `request` — what this viewer can do right now."""
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return "request"
        if obj.startup.tenant_id in getattr(request, "member_tenant_ids", set()):
            return "owner"
        from apps.accounts.roles import Cap

        if request.user.has_cap(Cap.DOCUMENT_READ_ANY):
            return "owner"
        live = any(
            grant.is_live for grant in obj.grants.all() if grant.investor_id == request.user.pk
        )
        return "granted" if live else "request"


class DisclosureAnswerSerializer(serializers.Serializer):
    """
    One row of the standardised disclosure table.

    Every field is always returned, answered or not. An unanswered field comes
    back with `answered: false` and a null value so the UI renders an explicit
    gap rather than omitting the row. Absence is information.
    """

    key = serializers.CharField()
    group = serializers.CharField()
    label_en = serializers.CharField()
    label_am = serializers.CharField()
    help_en = serializers.CharField(allow_blank=True)
    help_am = serializers.CharField(allow_blank=True)
    field_type = serializers.CharField()
    enum_options = serializers.JSONField()
    is_required = serializers.BooleanField()
    weight = serializers.IntegerField()
    display_order = serializers.IntegerField()
    unlocks_en = serializers.CharField(allow_blank=True)
    unlocks_am = serializers.CharField(allow_blank=True)
    answered = serializers.BooleanField()
    value = serializers.JSONField(allow_null=True)
    updated_at = serializers.DateTimeField(allow_null=True)


def build_disclosure_rows(startup) -> list[dict]:
    values = {
        value.field_id: value
        for value in startup.disclosure_values.select_related("field")
    }
    rows = []
    for field in DisclosureField.objects.filter(is_active=True):
        value = values.get(field.pk)
        answered = bool(value and value.is_answered)
        rows.append(
            {
                "key": field.key,
                "group": field.group,
                "label_en": field.label_en,
                "label_am": field.label_am,
                "help_en": field.help_en,
                "help_am": field.help_am,
                "field_type": field.field_type,
                "enum_options": field.enum_options,
                "is_required": field.is_required,
                "weight": field.weight,
                "display_order": field.display_order,
                "unlocks_en": field.unlocks_en,
                "unlocks_am": field.unlocks_am,
                "answered": answered,
                "value": value.display_value if answered else None,
                "updated_at": value.updated_at if value else None,
            }
        )
    return rows


class StartupCardSerializer(serializers.ModelSerializer):
    """The wide horizontal card in the discovery column."""

    sector = SectorSerializer(read_only=True)
    region = RegionSerializer(read_only=True)
    stage_label = serializers.CharField(source="get_stage_display", read_only=True)
    verification = serializers.SerializerMethodField()
    has_signalled = serializers.SerializerMethodField()
    is_watched = serializers.SerializerMethodField()
    active_campaign = serializers.SerializerMethodField()

    class Meta:
        model = Startup
        fields = (
            "id", "slug", "name_en", "name_am", "tagline_en", "tagline_am",
            "sector", "stage", "stage_label", "region", "sub_city", "founded_year",
            "capital_sought_birr", "readiness_score", "completeness_pct",
            "signal_count", "verification", "has_signalled", "is_watched",
            "active_campaign", "published_at",
        )
        read_only_fields = fields

    def get_verification(self, obj) -> dict | None:
        verification = obj.active_verification
        if not verification:
            return None
        return VerificationBadgeSerializer(
            {
                "status": verification.status,
                "method": verification.method,
                "verified_by": verification.verified_by_name,
                "verified_at": verification.verified_at,
                "expires_at": verification.expires_at,
                "evidence_reference": verification.evidence_reference,
            }
        ).data

    def get_has_signalled(self, obj) -> bool:
        signalled = self.context.get("signalled_ids")
        return obj.pk in signalled if signalled is not None else False

    def get_is_watched(self, obj) -> bool:
        watched = self.context.get("watched_ids")
        return obj.pk in watched if watched is not None else False

    def get_active_campaign(self, obj) -> dict | None:
        campaigns = [
            campaign
            for campaign in obj.campaigns.all()
            if campaign.status in ("live", "target_met")
        ]
        if not campaigns:
            return None
        campaign = campaigns[0]
        return {
            "slug": campaign.slug,
            "title_en": campaign.title_en,
            "title_am": campaign.title_am,
            "target_birr": str(campaign.target_birr),
            "raised_birr": str(campaign.raised_birr),
            "progress_pct": campaign.progress_pct,
            "need_index": campaign.need_index,
            "ends_at": campaign.ends_at,
        }


class StartupDetailSerializer(StartupCardSerializer):
    team_members = TeamMemberSerializer(many=True, read_only=True)
    documents = serializers.SerializerMethodField()
    disclosure = serializers.SerializerMethodField()
    contact = serializers.SerializerMethodField()
    intro_state = serializers.SerializerMethodField()

    class Meta(StartupCardSerializer.Meta):
        fields = StartupCardSerializer.Meta.fields + (
            "description_en", "description_am", "use_of_funds_en", "use_of_funds_am",
            "website", "team_size", "legal_form", "status", "team_members",
            "documents", "disclosure", "contact", "intro_state", "created_at",
        )
        read_only_fields = fields

    def get_documents(self, obj) -> list[dict]:
        documents = [doc for doc in obj.documents.all() if doc.deleted_at is None]
        return DocumentSerializer(documents, many=True, context=self.context).data

    def get_disclosure(self, obj) -> list[dict]:
        return build_disclosure_rows(obj)

    def get_contact(self, obj) -> dict | None:
        """
        Contact details, and only through an accepted introduction.

        This is the single most important rule in the schema. The check is
        deliberately verbose rather than clever: it looks for an accepted
        IntroRequest involving exactly this viewer and this startup, and returns
        None in every other case, including for the platform's own admins.
        """
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return None

        if obj.tenant_id in getattr(request, "member_tenant_ids", set()):
            return self._contact_payload(obj, reason="own_organisation")

        from apps.intros.models import IntroRequest, IntroStatus

        investor_profile = getattr(request.user, "investor_profile", None)
        if investor_profile is None:
            return None

        accepted = IntroRequest.objects.filter(
            startup=obj, investor=investor_profile, status=IntroStatus.ACCEPTED
        ).exists()
        if not accepted:
            return None
        return self._contact_payload(obj, reason="accepted_introduction")

    @staticmethod
    def _contact_payload(obj, *, reason: str) -> dict:
        owner = (
            obj.tenant.memberships.filter(is_active=True, tenant_role="owner")
            .select_related("user")
            .first()
        )
        user = owner.user if owner else None
        return {
            "unlocked_because": reason,
            "email": obj.tenant.contact_email or (user.email if user else ""),
            "phone": obj.tenant.contact_phone or (user.phone if user else ""),
            "contact_name": user.full_name if user else "",
            "website": obj.website,
        }

    def get_intro_state(self, obj) -> dict | None:
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return None
        investor_profile = getattr(request.user, "investor_profile", None)
        if investor_profile is None:
            return None
        from apps.intros.models import IntroRequest

        latest = (
            IntroRequest.objects.filter(startup=obj, investor=investor_profile)
            .order_by("-created_at")
            .first()
        )
        if latest is None:
            return {"status": None, "can_request": True}
        return {
            "id": str(latest.pk),
            "status": latest.status,
            "created_at": latest.created_at,
            "responded_at": latest.responded_at,
            "can_request": latest.status not in ("pending", "accepted"),
        }


class StartupWriteSerializer(serializers.ModelSerializer):
    """
    Founder-side write serializer.

    Note what is absent: `readiness_score`, `completeness_pct`, `signal_count`,
    `status` and `published_at`. Those are owned by the rules engine and the
    moderation flow. A founder changes their company's facts; the platform
    decides what those facts add up to.
    """

    class Meta:
        model = Startup
        fields = (
            "name_en", "name_am", "tagline_en", "tagline_am", "description_en",
            "description_am", "sector", "stage", "region", "sub_city",
            "founded_year", "website", "team_size", "legal_form",
            "licence_number", "tin", "capital_sought_birr", "use_of_funds_en",
            "use_of_funds_am",
        )
        extra_kwargs = {"tin": {"write_only": True}, "licence_number": {"write_only": True}}

    def validate_founded_year(self, value):
        if value and value > timezone.now().year:
            raise serializers.ValidationError("A founding year cannot be in the future.")
        return value

    def validate_capital_sought_birr(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError("Capital sought cannot be negative.")
        return value


class DisclosureWriteSerializer(serializers.Serializer):
    """Write one disclosure answer. Typed by the field's own declared type."""

    key = serializers.SlugField()
    value = serializers.JSONField(allow_null=True)

    def validate(self, attrs):
        field = DisclosureField.objects.filter(key=attrs["key"], is_active=True).first()
        if field is None:
            raise serializers.ValidationError({"key": f"No disclosure field named {attrs['key']!r}."})
        attrs["field"] = field

        from apps.disclosure.models import FieldType

        value = attrs["value"]
        if value is None:
            return attrs

        if field.field_type == FieldType.BOOLEAN and not isinstance(value, bool):
            raise serializers.ValidationError({"value": "This field takes true or false."})
        if field.field_type in (FieldType.NUMBER, FieldType.MONEY):
            try:
                attrs["value"] = float(value)
            except (TypeError, ValueError):
                raise serializers.ValidationError({"value": "This field takes a number."})
        if field.field_type == FieldType.ENUM:
            allowed = {option.get("value") for option in (field.enum_options or [])}
            if str(value) not in allowed:
                raise serializers.ValidationError(
                    {"value": f"Choose one of: {', '.join(sorted(allowed))}."}
                )
        return attrs

    def save(self, **kwargs):
        from apps.disclosure.models import FieldType

        startup = self.context["startup"]
        user = self.context["request"].user
        field = self.validated_data["field"]
        value = self.validated_data["value"]

        if value is None:
            # Clearing an answer deletes the row. It does not write an empty
            # string — an unanswered question and an empty answer are different
            # facts, and the score treats them differently.
            DisclosureValue.objects.filter(startup=startup, field=field).delete()
            return None

        defaults = {
            "value_text": "",
            "value_number": None,
            "value_boolean": None,
            "value_date": None,
            "updated_by": user,
        }
        if field.field_type == FieldType.BOOLEAN:
            defaults["value_boolean"] = bool(value)
        elif field.field_type in (FieldType.NUMBER, FieldType.MONEY):
            defaults["value_number"] = value
        elif field.field_type == FieldType.DATE:
            defaults["value_date"] = value
        else:
            defaults["value_text"] = str(value)

        entry, _ = DisclosureValue.objects.update_or_create(
            startup=startup, field=field, defaults=defaults
        )
        return entry


class DocumentUploadSerializer(serializers.ModelSerializer):
    class Meta:
        model = Document
        fields = ("id", "doc_type", "title", "file")

    def validate_file(self, value):
        max_bytes = 15 * 1024 * 1024
        if value.size > max_bytes:
            raise serializers.ValidationError("Files must be 15 MB or smaller.")
        allowed = {"application/pdf", "image/png", "image/jpeg", "image/webp"}
        content_type = getattr(value, "content_type", "")
        if content_type and content_type not in allowed:
            raise serializers.ValidationError(
                "Upload a PDF or an image (PNG, JPEG or WebP)."
            )
        return value

    def create(self, validated):
        upload = validated["file"]
        return Document.objects.create(
            startup=self.context["startup"],
            doc_type=validated["doc_type"],
            title=validated.get("title", "") or DocumentType(validated["doc_type"]).label,
            file=upload,
            original_filename=getattr(upload, "name", "")[:255],
            content_type=getattr(upload, "content_type", "")[:100],
            size_bytes=getattr(upload, "size", 0),
            uploaded_by=self.context["request"].user,
        )
