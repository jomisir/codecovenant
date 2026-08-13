"""Reference data: sectors and Ethiopian regions/sub-cities. Bilingual throughout."""

from __future__ import annotations

import uuid

from django.db import models


class Sector(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=64, unique=True)
    name_en = models.CharField(max_length=120)
    name_am = models.CharField(max_length=120)
    description_en = models.TextField(blank=True)
    description_am = models.TextField(blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "catalog_sector"
        ordering = ["display_order", "name_en"]

    def __str__(self) -> str:
        return self.name_en


class Region(models.Model):
    """
    A region or city administration. Addis Ababa sub-cities are children of the
    Addis Ababa row, so a filter on the city returns every sub-city under it.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    slug = models.SlugField(max_length=64, unique=True)
    name_en = models.CharField(max_length=120)
    name_am = models.CharField(max_length=120)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="children"
    )
    is_sub_city = models.BooleanField(default=False)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "catalog_region"
        ordering = ["display_order", "name_en"]

    def __str__(self) -> str:
        if self.parent_id:
            return f"{self.parent.name_en} — {self.name_en}"
        return self.name_en
