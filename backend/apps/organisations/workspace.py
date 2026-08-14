"""
Workspace models — the private plane.

Every table defined here exists once per organisation, inside that
organisation's own Postgres schema. None of them exist in `public`, and none of
them carry an `organisation` foreign key: the schema *is* the scope. That is the
point. A missing `.filter(organisation=...)` is the single most common
multi-tenant data leak, and it cannot happen to a table that only ever contains
one tenant's rows.

`managed = False` keeps these out of `public` migrations. Their DDL is emitted
per schema by `schemas.provision()`; `manage.py sync_workspaces` replays it
across every existing organisation after a deployment adds a model here.

WHAT BELONGS HERE
-----------------
Working material an organisation would not expect anyone outside it to read:
drafts, internal notes, uploaded files before they are submitted, private
answers to a diligence request. The moment something is *published* — a profile
that appears in the marketplace, a disclosure that an investor may request — it
is copied into the control plane by an explicit publication step, so that
"visible to others" is a deliberate act with an audit entry rather than a side
effect of a query.
"""

from __future__ import annotations

import uuid

from django.db import models

from .schemas import register_workspace_model, require_schema


class WorkspaceQuerySet(models.QuerySet):
    """
    Queryset that refuses to run without an active organisation schema.

    Without this, a workspace query outside `schema_context` would silently
    resolve against `public`, find no such table, and raise a confusing
    ProgrammingError — or, if a table of the same name ever existed there,
    return the wrong rows. The check turns both into one clear message.
    """

    def _fetch_all(self):
        require_schema()
        return super()._fetch_all()

    def _check(self):
        require_schema()

    def count(self):
        self._check()
        return super().count()

    def exists(self):
        self._check()
        return super().exists()

    def update(self, **kwargs):
        self._check()
        return super().update(**kwargs)

    def delete(self):
        self._check()
        return super().delete()


class WorkspaceModel(models.Model):
    """Abstract base for private-plane tables."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = WorkspaceQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        require_schema()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        require_schema()
        return super().delete(*args, **kwargs)


# ---------------------------------------------------------------------------
# The models themselves
# ---------------------------------------------------------------------------
# Author references are stored as bare UUIDs, not foreign keys. A cross-schema
# FK from a private table to `public.accounts_user` would work, but it would
# also make dropping a schema during retention depend on the account still
# existing, and would let a JOIN pull control-plane rows into a workspace query.
# The indirection is worth the loss of referential integrity here; the account
# is resolved through the control plane when a name needs displaying.


class DraftStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    IN_REVIEW = "in_review", "In internal review"
    READY = "ready", "Ready to publish"
    PUBLISHED = "published", "Published"
    ARCHIVED = "archived", "Archived"


@register_workspace_model
class WorkspaceNote(WorkspaceModel):
    """Free-form internal note. Never leaves the organisation's schema."""

    title = models.CharField(max_length=200)
    body = models.TextField(blank=True)
    author_account_id = models.UUIDField(null=True, blank=True)
    pinned = models.BooleanField(default=False)

    class Meta:
        managed = False
        db_table = "ws_note"
        ordering = ["-pinned", "-updated_at"]

    def __str__(self) -> str:
        return self.title


@register_workspace_model
class WorkspaceDocument(WorkspaceModel):
    """
    A file the organisation is working on.

    `storage_key` points at object storage; the bytes are not in Postgres. The
    key is generated with the schema name as a prefix so that a mis-signed URL
    cannot walk into another organisation's prefix.
    """

    label = models.CharField(max_length=200)
    doc_kind = models.CharField(max_length=48, blank=True)
    storage_key = models.CharField(max_length=400)
    content_type = models.CharField(max_length=120, blank=True)
    byte_size = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True)
    status = models.CharField(
        max_length=12, choices=DraftStatus.choices, default=DraftStatus.DRAFT
    )
    uploaded_by_account_id = models.UUIDField(null=True, blank=True)
    # Set when a copy is promoted into the control plane for others to request.
    published_ref = models.CharField(max_length=64, blank=True)

    class Meta:
        managed = False
        db_table = "ws_document"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.label


@register_workspace_model
class WorkspaceProfileDraft(WorkspaceModel):
    """
    The editable version of the organisation's public profile.

    Editing happens here; publishing writes a snapshot to the control plane.
    Two copies is more moving parts than one, and it is the point: an
    organisation can rewrite its story without the marketplace flickering, and
    a moderator reviews a fixed snapshot rather than a document that changes
    underneath them mid-review.
    """

    payload = models.JSONField(default=dict)
    status = models.CharField(
        max_length=12, choices=DraftStatus.choices, default=DraftStatus.DRAFT
    )
    last_edited_by_account_id = models.UUIDField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)
    published_version = models.PositiveIntegerField(default=0)

    class Meta:
        managed = False
        db_table = "ws_profile_draft"
        ordering = ["-updated_at"]

    def __str__(self) -> str:
        return f"profile draft ({self.status})"


@register_workspace_model
class WorkspaceDataRoomEntry(WorkspaceModel):
    """
    An item an organisation has chosen to make available on request.

    Presence here does not grant access to anyone. It records what *could* be
    shared; each actual disclosure is a control-plane grant with its own audit
    entry and its own expiry, so "who has seen this" is answerable without
    trusting a flag on the file.
    """

    document_id = models.UUIDField()
    label = models.CharField(max_length=200)
    sensitivity = models.CharField(max_length=24, default="confidential")
    requires_nda = models.BooleanField(default=True)
    available = models.BooleanField(default=True)

    class Meta:
        managed = False
        db_table = "ws_data_room_entry"
        ordering = ["label"]

    def __str__(self) -> str:
        return self.label


@register_workspace_model
class WorkspaceActivity(WorkspaceModel):
    """
    Append-only activity feed for the organisation's own members.

    Distinct from the platform audit log: this is the "what did my team do"
    view an organisation is entitled to see, holding no platform-internal
    detail. The compliance audit trail lives in `apps.audit`, in the control
    plane, and is not readable from here.
    """

    verb = models.CharField(max_length=64)
    summary = models.CharField(max_length=300)
    actor_account_id = models.UUIDField(null=True, blank=True)
    subject_type = models.CharField(max_length=48, blank=True)
    subject_id = models.CharField(max_length=64, blank=True)
    detail = models.JSONField(default=dict, blank=True)

    class Meta:
        managed = False
        db_table = "ws_activity"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.verb}: {self.summary}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("WorkspaceActivity rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("WorkspaceActivity rows cannot be deleted.")
