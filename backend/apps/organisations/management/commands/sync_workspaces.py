"""
Replay workspace DDL across every organisation's private schema.

    python manage.py sync_workspaces

Run after any deployment that adds or changes a model in
`apps/organisations/workspace.py`. Without it, organisations created before the
deploy lack the new table while organisations created afterwards have it, and
the resulting bug reports look random rather than like a missed migration step.
"""

from django.core.management.base import BaseCommand

from apps.organisations.services import sync_all_workspaces


class Command(BaseCommand):
    help = "Create any missing workspace tables in every organisation's private schema."

    def handle(self, *args, **options):
        results = sync_all_workspaces()
        changed = [r for r in results if r.get("created_tables")]
        failed = [r for r in results if r.get("error")]
        for result in changed:
            self.stdout.write(
                f"  {result['schema']}: +{', '.join(result['created_tables'])}"
            )
        for result in failed:
            self.stdout.write(self.style.ERROR(f"  {result['schema']}: FAILED (see log)"))
        self.stdout.write(
            self.style.SUCCESS(
                f"{len(results)} schemas checked, {len(changed)} updated, {len(failed)} failed."
            )
            if not failed
            else self.style.WARNING(
                f"{len(results)} schemas checked, {len(changed)} updated, {len(failed)} FAILED."
            )
        )
