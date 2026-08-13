"""The disclosure schema itself, readable by anyone."""

from __future__ import annotations

from rest_framework import serializers, viewsets
from rest_framework.permissions import AllowAny

from .models import DisclosureField


class DisclosureFieldSerializer(serializers.ModelSerializer):
    group_label = serializers.CharField(source="get_group_display", read_only=True)

    class Meta:
        model = DisclosureField
        fields = (
            "id", "key", "group", "group_label", "label_en", "label_am",
            "help_en", "help_am", "field_type", "enum_options", "weight",
            "display_order", "is_required", "unlocks_en", "unlocks_am",
        )


class DisclosureFieldViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Published openly, and deliberately so.

    Every startup answers the same questions; a founder should be able to read
    the whole questionnaire before they sign up, and an investor should be able
    to see that the comparison is like-for-like.
    """

    queryset = DisclosureField.objects.filter(is_active=True)
    serializer_class = DisclosureFieldSerializer
    permission_classes = [AllowAny]
    pagination_class = None
    lookup_field = "key"
    filterset_fields = ["group", "is_required"]
