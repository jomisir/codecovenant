"""
Investor profiles, investment thesis, watchlists and saved searches.

Track A only. Nothing in this app holds, routes or records money moving between
users. `typical_ticket_*_birr` and the thesis ranges are preference filters, not
balances or commitments.
"""

from __future__ import annotations

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class InvestorType(models.TextChoices):
    ANGEL = "angel", "Angel"
    INSTITUTIONAL = "institutional", "Institutional"
    DIASPORA = "diaspora", "Diaspora"
    CORPORATE = "corporate", "Corporate"
    OTHER = "other", "Other"


class InvestorProfile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="investor_profile"
    )
    display_name = models.CharField(max_length=180)
    investor_type = models.CharField(
        max_length=16, choices=InvestorType.choices, default=InvestorType.ANGEL
    )
    organisation = models.CharField(max_length=180, blank=True)
    bio_en = models.TextField(blank=True)
    bio_am = models.TextField(blank=True)
    website = models.URLField(blank=True)
    country = models.CharField(max_length=2, blank=True, default="ET")

    sectors_of_interest = models.ManyToManyField(
        "catalog.Sector", blank=True, related_name="interested_investors"
    )
    stages_of_interest = models.JSONField(default=list, blank=True)
    regions_of_interest = models.ManyToManyField(
        "catalog.Region", blank=True, related_name="interested_investors"
    )
    typical_ticket_min_birr = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )
    typical_ticket_max_birr = models.DecimalField(
        max_digits=14, decimal_places=2, null=True, blank=True
    )

    # Self-attestation gate. No public retail solicitation: an account must
    # attest to professional/accredited standing before it can request an
    # introduction. This is the §7.1 control, and it is checked in the rules
    # engine as well as in the intro serializer.
    accredited_attested_at = models.DateTimeField(null=True, blank=True)
    accreditation_statement = models.CharField(max_length=255, blank=True)

    is_verified = models.BooleanField(default=False)
    verified_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "investors_profile"
        ordering = ["display_name"]

    def __str__(self) -> str:
        return self.display_name

    @property
    def is_accredited(self) -> bool:
        return self.accredited_attested_at is not None

    def attest(self, statement: str) -> None:
        self.accredited_attested_at = timezone.now()
        self.accreditation_statement = statement[:255]
        self.save(update_fields=["accredited_attested_at", "accreditation_statement", "updated_at"])


class WatchlistItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    investor = models.ForeignKey(
        InvestorProfile, on_delete=models.CASCADE, related_name="watchlist_items"
    )
    startup = models.ForeignKey(
        "startups.Startup", on_delete=models.CASCADE, related_name="watchlist_entries"
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "investors_watchlist_item"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["investor", "startup"], name="uniq_investor_watchlist_startup"
            )
        ]

    def __str__(self) -> str:
        return f"{self.investor_id} watches {self.startup_id}"


class SavedSearch(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_searches"
    )
    name = models.CharField(max_length=120)
    filters = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "investors_saved_search"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name
