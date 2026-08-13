"""
Trigram indexes for bilingual search.

Amharic search needs these. A plain `ILIKE '%…%'` over Ethiopic text does a
sequential scan on every row and gets slow long before the dataset is
interesting, because there is no leading-prefix index to use. GIN + pg_trgm
gives substring search an index on both the Latin and the Ethiopic name.
"""

from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.operations import TrigramExtension
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("startups", "0001_initial")]

    operations = [
        TrigramExtension(),
        migrations.RunSQL(
            sql=[
                "CREATE INDEX IF NOT EXISTS startups_name_en_trgm "
                "ON startups_startup USING gin (name_en gin_trgm_ops);",
                "CREATE INDEX IF NOT EXISTS startups_name_am_trgm "
                "ON startups_startup USING gin (name_am gin_trgm_ops);",
                "CREATE INDEX IF NOT EXISTS startups_tagline_en_trgm "
                "ON startups_startup USING gin (tagline_en gin_trgm_ops);",
                "CREATE INDEX IF NOT EXISTS startups_tagline_am_trgm "
                "ON startups_startup USING gin (tagline_am gin_trgm_ops);",
            ],
            reverse_sql=[
                "DROP INDEX IF EXISTS startups_name_en_trgm;",
                "DROP INDEX IF EXISTS startups_name_am_trgm;",
                "DROP INDEX IF EXISTS startups_tagline_en_trgm;",
                "DROP INDEX IF EXISTS startups_tagline_am_trgm;",
            ],
        ),
    ]
