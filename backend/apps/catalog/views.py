from __future__ import annotations

from rest_framework import serializers, viewsets
from rest_framework.permissions import AllowAny

from .models import Region, Sector


class SectorSerializer(serializers.ModelSerializer):
    startup_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Sector
        fields = (
            "id", "slug", "name_en", "name_am", "description_en", "description_am",
            "display_order", "startup_count",
        )


class RegionSerializer(serializers.ModelSerializer):
    parent_slug = serializers.SlugField(source="parent.slug", read_only=True, default=None)

    class Meta:
        model = Region
        fields = (
            "id", "slug", "name_en", "name_am", "is_sub_city", "parent",
            "parent_slug", "display_order",
        )


class SectorViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Sector.objects.filter(is_active=True)
    serializer_class = SectorSerializer
    permission_classes = [AllowAny]
    pagination_class = None
    lookup_field = "slug"


class RegionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Region.objects.filter(is_active=True).select_related("parent")
    serializer_class = RegionSerializer
    permission_classes = [AllowAny]
    pagination_class = None
    lookup_field = "slug"
    filterset_fields = ["is_sub_city", "parent"]
