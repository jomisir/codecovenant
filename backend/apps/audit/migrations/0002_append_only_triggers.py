"""
Database-level append-only enforcement.

The model classes already refuse updates and deletes. This is the second lock,
on a different layer: a management command, a data migration, a `psql` session
or an ORM path nobody anticipated all go through Postgres, and none of them go
through `Model.save()`.

The one permitted update is sealing `entry_hash`, which cannot be computed
before the insert because it covers the assigned `sequence` and `created_at`.
The trigger allows exactly that transition — empty to non-empty, with every
other column unchanged — and refuses everything else.
"""

from django.db import migrations

APPEND_ONLY_FN = """
CREATE OR REPLACE FUNCTION jebena_audit_event_append_only()
RETURNS TRIGGER AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'audit_event is append-only: rows cannot be deleted';
    END IF;

    -- Sealing the hash: permitted once, and only once.
    IF (OLD.entry_hash IS NULL OR OLD.entry_hash = '')
       AND NEW.entry_hash IS NOT NULL AND NEW.entry_hash <> ''
       AND NEW.sequence      IS NOT DISTINCT FROM OLD.sequence
       AND NEW.action        IS NOT DISTINCT FROM OLD.action
       AND NEW.actor_id      IS NOT DISTINCT FROM OLD.actor_id
       AND NEW.subject_type  IS NOT DISTINCT FROM OLD.subject_type
       AND NEW.subject_id    IS NOT DISTINCT FROM OLD.subject_id
       AND NEW.detail        IS NOT DISTINCT FROM OLD.detail
       AND NEW.outcome       IS NOT DISTINCT FROM OLD.outcome
       AND NEW.reason        IS NOT DISTINCT FROM OLD.reason
       AND NEW.previous_hash IS NOT DISTINCT FROM OLD.previous_hash
       AND NEW.created_at    IS NOT DISTINCT FROM OLD.created_at
    THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION 'audit_event is append-only: row % cannot be modified', OLD.sequence;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS jebena_audit_event_no_update ON audit_event;
CREATE TRIGGER jebena_audit_event_no_update
    BEFORE UPDATE ON audit_event
    FOR EACH ROW EXECUTE FUNCTION jebena_audit_event_append_only();

DROP TRIGGER IF EXISTS jebena_audit_event_no_delete ON audit_event;
CREATE TRIGGER jebena_audit_event_no_delete
    BEFORE DELETE ON audit_event
    FOR EACH ROW EXECUTE FUNCTION jebena_audit_event_append_only();
"""

APPEND_ONLY_FN_REVERSE = """
DROP TRIGGER IF EXISTS jebena_audit_event_no_update ON audit_event;
DROP TRIGGER IF EXISTS jebena_audit_event_no_delete ON audit_event;
DROP FUNCTION IF EXISTS jebena_audit_event_append_only();
"""

# The strictly-immutable tables: no update is ever legitimate on these.
IMMUTABLE_TABLES = [
    "identity_consent_grant",
    "identity_security_event",
    "verify_claim_decision",
    "admin_case_event",
]

STRICT_FN = """
CREATE OR REPLACE FUNCTION jebena_strict_append_only()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION '% is append-only: rows cannot be % once written',
        TG_TABLE_NAME, lower(TG_OP);
END;
$$ LANGUAGE plpgsql;
"""

STRICT_FN_REVERSE = "DROP FUNCTION IF EXISTS jebena_strict_append_only() CASCADE;"


def _strict_triggers(table: str) -> str:
    return f"""
DROP TRIGGER IF EXISTS jebena_{table}_no_update ON {table};
CREATE TRIGGER jebena_{table}_no_update
    BEFORE UPDATE ON {table}
    FOR EACH ROW EXECUTE FUNCTION jebena_strict_append_only();

DROP TRIGGER IF EXISTS jebena_{table}_no_delete ON {table};
CREATE TRIGGER jebena_{table}_no_delete
    BEFORE DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION jebena_strict_append_only();
"""


def _strict_reverse(table: str) -> str:
    return f"""
DROP TRIGGER IF EXISTS jebena_{table}_no_update ON {table};
DROP TRIGGER IF EXISTS jebena_{table}_no_delete ON {table};
"""


class Migration(migrations.Migration):
    dependencies = [
        ("audit", "0001_initial"),
        ("identity", "0001_initial"),
        ("verification", "0001_initial"),
        ("administration", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(APPEND_ONLY_FN, APPEND_ONLY_FN_REVERSE),
        migrations.RunSQL(STRICT_FN, STRICT_FN_REVERSE),
        *[
            migrations.RunSQL(_strict_triggers(table), _strict_reverse(table))
            for table in IMMUTABLE_TABLES
        ],
    ]
