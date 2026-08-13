"""
Database-level guard on the campaign ledger.

The Python model already refuses to update or delete a ledger row, but the model
layer is only in force for code that goes through the ORM. This trigger makes
the ledger append-only for anything that can reach the database at all —
a management shell, a psql session, a future service in another language.

Money history that can be edited is not a ledger, it is a spreadsheet.
"""

from django.db import migrations

FORBID_MUTATION = """
CREATE OR REPLACE FUNCTION jebena_ledger_append_only()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION
        'campaigns_ledger_entry is append-only: % is not permitted. '
        'Write a compensating ADJUSTMENT entry instead.', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS jebena_ledger_no_update ON campaigns_ledger_entry;
CREATE TRIGGER jebena_ledger_no_update
    BEFORE UPDATE ON campaigns_ledger_entry
    FOR EACH ROW EXECUTE FUNCTION jebena_ledger_append_only();

DROP TRIGGER IF EXISTS jebena_ledger_no_delete ON campaigns_ledger_entry;
CREATE TRIGGER jebena_ledger_no_delete
    BEFORE DELETE ON campaigns_ledger_entry
    FOR EACH ROW EXECUTE FUNCTION jebena_ledger_append_only();
"""

REVERSE = """
DROP TRIGGER IF EXISTS jebena_ledger_no_update ON campaigns_ledger_entry;
DROP TRIGGER IF EXISTS jebena_ledger_no_delete ON campaigns_ledger_entry;
DROP FUNCTION IF EXISTS jebena_ledger_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [("campaigns", "0001_initial")]

    operations = [migrations.RunSQL(sql=FORBID_MUTATION, reverse_sql=REVERSE)]
