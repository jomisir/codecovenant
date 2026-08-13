"""
Database-level guard on the audit log.

Same reasoning as the ledger trigger: an audit trail that can be rewritten by
whoever has a database connection is not evidence of anything. Inserts are
permitted, updates and deletes are not.
"""

from django.db import migrations

FORBID_MUTATION = """
CREATE OR REPLACE FUNCTION jebena_audit_append_only()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION
        'security_audit_log is append-only: % is not permitted.', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS jebena_audit_no_update ON security_audit_log;
CREATE TRIGGER jebena_audit_no_update
    BEFORE UPDATE ON security_audit_log
    FOR EACH ROW EXECUTE FUNCTION jebena_audit_append_only();

DROP TRIGGER IF EXISTS jebena_audit_no_delete ON security_audit_log;
CREATE TRIGGER jebena_audit_no_delete
    BEFORE DELETE ON security_audit_log
    FOR EACH ROW EXECUTE FUNCTION jebena_audit_append_only();
"""

REVERSE = """
DROP TRIGGER IF EXISTS jebena_audit_no_update ON security_audit_log;
DROP TRIGGER IF EXISTS jebena_audit_no_delete ON security_audit_log;
DROP FUNCTION IF EXISTS jebena_audit_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [("security", "0001_initial")]

    operations = [migrations.RunSQL(sql=FORBID_MUTATION, reverse_sql=REVERSE)]
