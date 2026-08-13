#!/usr/bin/env python
"""
Jebena Link — rule runner.

The MVP's decision logic lives in apps/scoring/rules.py as data. This script is
how you look at it, run it, and argue with it.

Two modes:

  Offline (no database, no Django settings needed beyond the import path).
  Feed it a JSON file of facts and it evaluates any ruleset:

      python scripts/run_rules.py --ruleset campaign --facts examples/facts.json
      python scripts/run_rules.py --ruleset readiness --facts - < facts.json

  Live (reads the database):

      python scripts/run_rules.py --startup medhanit
      python scripts/run_rules.py --startup medhanit --ruleset publication
      python scripts/run_rules.py --campaign nisir-workshop-expansion
      python scripts/run_rules.py --rescore-all

  And to read the rulebook itself, which is the point of writing it as data:

      python scripts/run_rules.py --list
      python scripts/run_rules.py --list --json > rulebook.json

Exit codes: 0 when nothing blocks, 1 when a BLOCK-severity rule fails, 2 on a
usage error. That makes it usable in CI — you can assert that a seeded demo
company still passes publication after a rule change.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from decimal import Decimal
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from apps.scoring.engine import render_text, rules_index  # noqa: E402
from apps.scoring.rules import ALL_RULESETS, RULESETS_BY_NAME, get_ruleset  # noqa: E402


class DecimalEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, Decimal):
            return str(o)
        return super().default(o)


def setup_django() -> None:
    """Only called for the database-backed modes."""
    import django

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
    django.setup()


def load_facts(path: str) -> dict:
    if path == "-":
        return json.load(sys.stdin)
    file_path = Path(path)
    if not file_path.exists():
        raise SystemExit(f"No such facts file: {file_path}")
    return json.loads(file_path.read_text(encoding="utf-8"))


def cmd_list(args) -> int:
    index = rules_index(ALL_RULESETS)
    if args.json:
        print(json.dumps(index, indent=2, ensure_ascii=False))
        return 0

    for ruleset in index:
        print()
        print("=" * 78)
        print(f" {ruleset['title']}  ({ruleset['name']})")
        print("=" * 78)
        print(f" {ruleset['description']}")
        print("-" * 78)
        scored = sum(rule["points"] for rule in ruleset["rules"])
        if scored:
            print(f" {len(ruleset['rules'])} rules, {scored} points available")
        else:
            blocking = sum(1 for rule in ruleset["rules"] if rule["severity"] == "block")
            print(f" {len(ruleset['rules'])} rules, {blocking} of them blocking")
        print()
        for rule in ruleset["rules"]:
            marker = {"block": "BLOCK", "warn": " WARN", "info": " INFO"}[rule["severity"]]
            weight = f"{rule['points']:>3}pt" if rule["points"] else "  --"
            print(f"  [{marker}] {weight}  {rule['id']}")
            print(f"            {rule['group']}: {rule['fail_en'] or rule['pass_en']}")
            if rule["remedy_en"]:
                print(f"            → {rule['remedy_en']}")
        print()
    return 0


def cmd_facts(args) -> int:
    ruleset = get_ruleset(args.ruleset)
    facts = load_facts(args.facts)
    report = ruleset.evaluate(facts)
    _emit(report, args)
    return 0 if report.allowed else 1


def cmd_startup(args) -> int:
    setup_django()
    from apps.scoring.facts import json_safe, startup_facts
    from apps.scoring.services import (
        assess_risk,
        check_publication,
        score_startup,
    )
    from apps.startups.models import Startup

    startup = (
        Startup.objects.filter(slug=args.startup).select_related("tenant", "sector", "region").first()
    )
    if startup is None:
        print(f"No startup with slug {args.startup!r}.", file=sys.stderr)
        return 2

    if args.show_facts:
        print(json.dumps(json_safe(startup_facts(startup)), indent=2, ensure_ascii=False,
                         cls=DecimalEncoder))
        return 0

    name = args.ruleset or "readiness"
    if name == "readiness":
        report = score_startup(startup, persist=not args.dry_run)
    elif name == "publication":
        report = check_publication(startup)
    elif name == "risk":
        report = assess_risk(startup)
    else:
        report = get_ruleset(name).evaluate(startup_facts(startup))

    if not args.json:
        print(f"\n{startup.name_en}  ({startup.slug})  status={startup.status}")
    _emit(report, args)
    return 0 if report.allowed else 1


def cmd_campaign(args) -> int:
    setup_django()
    from apps.campaigns.models import Campaign
    from apps.scoring.facts import campaign_facts, json_safe
    from apps.scoring.services import check_campaign, score_need

    campaign = Campaign.objects.filter(slug=args.campaign).select_related("startup").first()
    if campaign is None:
        print(f"No campaign with slug {args.campaign!r}.", file=sys.stderr)
        return 2

    if args.show_facts:
        print(json.dumps(json_safe(campaign_facts(campaign)), indent=2, ensure_ascii=False,
                         cls=DecimalEncoder))
        return 0

    name = args.ruleset or "campaign"
    report = (
        score_need(campaign, persist=not args.dry_run)
        if name == "need"
        else check_campaign(campaign) if name == "campaign"
        else get_ruleset(name).evaluate(campaign_facts(campaign))
    )

    if not args.json:
        print(
            f"\n{campaign.title_en}  ({campaign.slug})  status={campaign.status}  "
            f"raised={campaign.raised_birr}/{campaign.target_birr} ETB"
        )
    _emit(report, args)
    return 0 if report.allowed else 1


def cmd_rescore_all(args) -> int:
    setup_django()
    from apps.scoring.services import rescore_all

    result = rescore_all()
    print(
        f"Rescored {result['startups']} startups and {result['campaigns']} campaigns."
    )
    return 0


def _emit(report, args) -> None:
    if args.json:
        print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False, cls=DecimalEncoder))
    else:
        print(render_text(report, language=args.language))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_rules.py",
        description="Run the Jebena Link rulebook.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--list", action="store_true", help="print the whole rulebook")
    target.add_argument("--facts", metavar="PATH", help="evaluate a JSON facts file ('-' for stdin)")
    target.add_argument("--startup", metavar="SLUG", help="evaluate a startup from the database")
    target.add_argument("--campaign", metavar="SLUG", help="evaluate a campaign from the database")
    target.add_argument("--rescore-all", action="store_true", help="rescore every startup and campaign")

    parser.add_argument(
        "--ruleset",
        choices=sorted(RULESETS_BY_NAME),
        help="which ruleset to run (required with --facts)",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--language", choices=["en", "am"], default="en")
    parser.add_argument("--show-facts", action="store_true", help="dump the facts instead of evaluating")
    parser.add_argument("--dry-run", action="store_true", help="do not persist computed scores")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.facts and not args.ruleset:
        parser.error("--facts needs --ruleset (try --list to see the options)")

    if args.list:
        return cmd_list(args)
    if args.facts:
        return cmd_facts(args)
    if args.startup:
        return cmd_startup(args)
    if args.campaign:
        return cmd_campaign(args)
    if args.rescore_all:
        return cmd_rescore_all(args)
    parser.error("nothing to do")
    return 2


if __name__ == "__main__":
    sys.exit(main())
