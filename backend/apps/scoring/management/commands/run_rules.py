"""`manage.py run_rules` — the same rule runner, wired into Django's CLI."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from scripts.run_rules import build_parser, main as run_main


class Command(BaseCommand):
    help = (
        "Run the Jebena Link rulebook. Same interface as "
        "`python scripts/run_rules.py` — see --help for the options."
    )

    def add_arguments(self, parser):
        source = build_parser()
        for action in source._actions:
            if action.dest in ("help",):
                continue
            kwargs = {
                "dest": action.dest,
                "help": action.help,
                "default": action.default,
            }
            if action.__class__.__name__ == "_StoreTrueAction":
                kwargs["action"] = "store_true"
            else:
                kwargs["metavar"] = action.metavar
                if action.choices:
                    kwargs["choices"] = action.choices
            parser.add_argument(*action.option_strings, **kwargs)

    def handle(self, *args, **options):
        argv: list[str] = []
        flag_map = {
            "list": "--list",
            "rescore_all": "--rescore-all",
            "json": "--json",
            "show_facts": "--show-facts",
            "dry_run": "--dry-run",
        }
        for key, flag in flag_map.items():
            if options.get(key):
                argv.append(flag)
        for key, flag in (
            ("facts", "--facts"),
            ("startup", "--startup"),
            ("campaign", "--campaign"),
            ("ruleset", "--ruleset"),
            ("language", "--language"),
        ):
            value = options.get(key)
            if value:
                argv.extend([flag, str(value)])

        code = run_main(argv)
        if code:
            raise SystemExit(code)
