"""
Private schema plane — one Postgres schema per organisation.

WHY NOT django-tenants WHOLESALE
--------------------------------
`django-tenants` routes on the request's hostname and replaces `migrate` with
`migrate_schemas` for the entire project. Neither fits here:

  * The architecture requires that the active organisation come from a
    *server-validated context identifier*, never from something the client
    controls. A hostname is client-supplied. Routing on it would mean the
    tenant boundary depends on a `Host` header, which is precisely the input an
    attacker gets to choose.

  * Only the workspace models belong in private schemas. Identity, the
    organisation registry, authorisation and the marketplace are deliberately
    cross-organisation and live in `public`. A project-wide schema router would
    have to be fought at every one of those call sites.

So the private plane is explicit and narrow: this module owns schema creation,
schema entry, and the guarantee that a workspace query cannot execute without a
schema selected. Everything else keeps normal Django migrations in `public`.

THE INVARIANT
-------------
`search_path` is connection state, and connections are pooled. A leaked
`search_path` is a cross-tenant data leak that looks like a working system, so
every entry point here is a context manager with a `finally` that restores the
previous value, and `require_schema()` raises rather than silently reading from
`public` when nothing is selected.
"""

from __future__ import annotations

import contextlib
import logging
import threading

from django.db import connection, transaction

from .models import RESERVED_SCHEMA_NAMES, validate_schema_name

logger = logging.getLogger("jebena.security")

# The active private schema, per thread. Not a module global: gunicorn's threaded
# workers and Django's test client both run concurrent requests in one process,
# and a shared value would let one request read another's tenant.
_state = threading.local()


def current_schema() -> str | None:
    return getattr(_state, "schema", None)


def require_schema() -> str:
    """
    The active private schema, or an error.

    Workspace managers call this before building a queryset. Failing loudly
    beats defaulting to `public`, which would return another tenant's rows —
    or, worse, nothing at all, which reads as "no data" rather than as a bug.
    """
    schema = current_schema()
    if not schema:
        raise RuntimeError(
            "No organisation schema is active. Workspace models may only be "
            "queried inside `with schema_context(org):`. If you reached here "
            "from a view, the request has no validated organisation context."
        )
    return schema


def _quote(schema_name: str) -> str:
    """
    Validate then quote a schema identifier for interpolation into DDL.

    Postgres has no bind parameter for an identifier, so this is the one place
    in the codebase that formats a value into SQL. The validation is repeated
    here rather than trusted from the model field, because this function is also
    reachable from management commands and tests that never went through a form.
    """
    if not isinstance(schema_name, str):
        raise TypeError(f"Schema name must be a string, got {type(schema_name)!r}.")
    if schema_name in RESERVED_SCHEMA_NAMES:
        raise ValueError(f"{schema_name!r} is a reserved schema.")
    validate_schema_name(schema_name)  # raises ValidationError on anything odd
    return f'"{schema_name}"'


def schema_exists(schema_name: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s",
            [schema_name],
        )
        return cursor.fetchone() is not None


def create_schema(schema_name: str) -> bool:
    """
    Create the schema if absent. Returns True if it was created by this call.

    `IF NOT EXISTS` rather than a check-then-create: provisioning may be retried
    concurrently after a timeout, and two workers racing on the same new
    organisation must not produce an error that looks like a real failure.
    """
    quoted = _quote(schema_name)
    existed = schema_exists(schema_name)
    with connection.cursor() as cursor:
        cursor.execute(f"CREATE SCHEMA IF NOT EXISTS {quoted}")
    if not existed:
        logger.info("provisioned private schema %s", schema_name)
    return not existed


def drop_schema(schema_name: str, *, cascade: bool = False) -> None:
    """
    Remove a schema. Deliberately not called by anything in the request path.

    Only the retention job and the test teardown drop schemas. A CASCADE here
    destroys a customer's entire workspace, so it is opt-in per call and the
    caller has to have thought about it.
    """
    quoted = _quote(schema_name)
    suffix = " CASCADE" if cascade else " RESTRICT"
    with connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA IF EXISTS {quoted}{suffix}")
    logger.warning("dropped private schema %s (cascade=%s)", schema_name, cascade)


def _set_search_path(schema_name: str | None) -> None:
    with connection.cursor() as cursor:
        if schema_name:
            cursor.execute(f"SET search_path TO {_quote(schema_name)}, public")
        else:
            cursor.execute("SET search_path TO public")


@contextlib.contextmanager
def schema_context(organisation_or_name):
    """
    Enter one organisation's private schema for the duration of the block.

    Nesting is allowed and restores the outer schema on exit, because a service
    that fans out over several organisations (a moderation sweep, say) is a
    legitimate pattern and should not have to unwind by hand.

        with schema_context(org):
            WorkspaceDocument.objects.filter(...)      # reads org's schema only
    """
    schema_name = getattr(organisation_or_name, "schema_name", organisation_or_name)
    _quote(schema_name)  # validate before touching the connection

    previous = current_schema()
    _state.schema = schema_name
    try:
        _set_search_path(schema_name)
        yield schema_name
    finally:
        # Restore unconditionally. An exception inside the block must not leave
        # the pooled connection pointing at this tenant.
        _state.schema = previous
        try:
            _set_search_path(previous)
        except Exception:  # pragma: no cover - connection already broken
            # The connection is unusable; close it so the pool hands out a
            # clean one rather than one with a foreign search_path.
            logger.exception("could not restore search_path; closing connection")
            connection.close()


@contextlib.contextmanager
def public_schema():
    """Run a block explicitly against the control plane, whatever is active."""
    previous = current_schema()
    _state.schema = None
    try:
        _set_search_path(None)
        yield
    finally:
        _state.schema = previous
        _set_search_path(previous)


# ---------------------------------------------------------------------------
# Workspace table creation
# ---------------------------------------------------------------------------
# Workspace models are ordinary Django models flagged `workspace = True` in
# their Meta-adjacent registry below. Their tables are created inside each
# organisation's schema at provisioning time by replaying the same DDL Django
# would emit, rather than by running the migration framework per schema — the
# migration framework records state in `django_migrations`, of which there is
# exactly one, in `public`.
WORKSPACE_MODELS: list[type] = []


def register_workspace_model(model):
    """Decorator: mark a model as living in every organisation's private schema."""
    WORKSPACE_MODELS.append(model)
    return model


def create_workspace_tables(schema_name: str) -> list[str]:
    """
    Create every registered workspace table inside `schema_name`.

    Idempotent: a table that already exists is left alone, so re-running
    provisioning after a partial failure completes it instead of erroring.
    Returns the names of the tables it created.
    """
    from django.db import connections

    created: list[str] = []
    with schema_context(schema_name):
        existing = _tables_in_schema(schema_name)
        editor_conn = connections[connection.alias]
        for model in WORKSPACE_MODELS:
            table = model._meta.db_table
            if table in existing:
                continue
            with editor_conn.schema_editor(atomic=False) as editor:
                editor.create_model(model)
            created.append(table)
    if created:
        logger.info("created workspace tables in %s: %s", schema_name, ", ".join(created))
    return created


def _tables_in_schema(schema_name: str) -> set[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = %s",
            [schema_name],
        )
        return {row[0] for row in cursor.fetchall()}


def provision(schema_name: str) -> dict:
    """
    Bring one organisation's private schema to the current shape.

    Atomic and idempotent. Called at organisation creation and again by
    `manage.py sync_workspaces` after a deployment that adds a workspace model —
    the second call is what stops a new table from existing for organisations
    created after the deploy but not for those created before it.
    """
    with transaction.atomic():
        fresh = create_schema(schema_name)
        tables = create_workspace_tables(schema_name)
    return {"schema": schema_name, "created_schema": fresh, "created_tables": tables}
