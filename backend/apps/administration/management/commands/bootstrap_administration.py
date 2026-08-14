"""
Bring the administration tenant into existence, or bring it up to date.

    python manage.py bootstrap_administration

Idempotent. Run it on every deploy — it converges teams, system roles and
separation-of-duties rules, and leaves anything an administrator created by hand
alone.

It creates no accounts. To appoint the first administrator afterwards:

    python manage.py grant_founder_admin --email you@example.et
"""

from django.core.management.base import BaseCommand

from apps.administration.bootstrap import bootstrap


class Command(BaseCommand):
    help = "Create or update the administration organisation, teams and system roles."

    def add_arguments(self, parser):
        parser.add_argument(
            "--quiet", action="store_true", help="Print only the summary line."
        )

    def handle(self, *args, **options):
        summary = bootstrap(verbose=not options["quiet"])
        self.stdout.write(
            self.style.SUCCESS(
                "Administration ready: organisation={organisation} teams={teams} "
                "roles={roles} separation_rules={separation_rules}".format(**summary)
            )
        )
        self.stdout.write(
            "\nNo administrator account was created. Appoint the first one with:\n"
            "  python manage.py grant_founder_admin --email you@example.et\n"
        )
