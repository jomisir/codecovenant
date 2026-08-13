"""
A small declarative rule engine.

Design constraints that shaped this:

  * Rules operate on a plain dict of facts, not on Django models. That makes the
    whole rulebook runnable with no database — you can evaluate a hypothetical
    company from a JSON file, which is what backend/scripts/run_rules.py does —
    and it makes every rule trivially unit-testable.
  * A rule explains itself. Every outcome carries the message a user sees, in
    English and Amharic, plus the remedy. A score with no explanation is exactly
    the information asymmetry this product exists to attack, so "why" is not
    optional metadata here.
  * Rules are data. They live in rules.py as instances, not as branches inside a
    service, so the rulebook can be printed, diffed, and reviewed by someone who
    does not read Python well.

Two kinds of rule:

  ScoreRule   contributes points towards a 0-100 score.
  GateRule    passes or blocks an action. Severity BLOCK means the action is
              refused; WARN records a caution without refusing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Iterable, Mapping

Facts = Mapping[str, Any]


class Severity(str, Enum):
    INFO = "info"
    WARN = "warn"
    BLOCK = "block"


@dataclass(frozen=True)
class Outcome:
    rule_id: str
    group: str
    passed: bool
    severity: Severity
    points: int = 0
    max_points: int = 0
    message_en: str = ""
    message_am: str = ""
    remedy_en: str = ""
    remedy_am: str = ""
    unlocks_en: str = ""
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def is_blocking(self) -> bool:
        return not self.passed and self.severity is Severity.BLOCK

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "group": self.group,
            "passed": self.passed,
            "severity": self.severity.value,
            "points": self.points,
            "max_points": self.max_points,
            "message_en": self.message_en,
            "message_am": self.message_am,
            "remedy_en": self.remedy_en,
            "remedy_am": self.remedy_am,
            "unlocks_en": self.unlocks_en,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class Rule:
    """
    One rule.

    `test` receives the facts and returns either a bool, or a (bool, detail)
    tuple when the rule wants to explain itself with numbers.
    """

    id: str
    group: str
    test: Callable[[Facts], bool | tuple[bool, dict]]
    points: int = 0
    severity: Severity = Severity.INFO
    pass_en: str = ""
    pass_am: str = ""
    fail_en: str = ""
    fail_am: str = ""
    remedy_en: str = ""
    remedy_am: str = ""
    unlocks_en: str = ""

    def evaluate(self, facts: Facts) -> Outcome:
        try:
            raw = self.test(facts)
        except Exception as exc:  # a broken rule must not take down the report
            return Outcome(
                rule_id=self.id,
                group=self.group,
                passed=False,
                severity=Severity.WARN,
                points=0,
                max_points=self.points,
                message_en=f"Rule {self.id} could not be evaluated.",
                message_am=f"ደንብ {self.id} ማስላት አልተቻለም።",
                detail={"error": repr(exc)},
            )

        detail: dict[str, Any] = {}
        if isinstance(raw, tuple):
            passed, detail = bool(raw[0]), dict(raw[1] or {})
        else:
            passed = bool(raw)

        return Outcome(
            rule_id=self.id,
            group=self.group,
            passed=passed,
            severity=self.severity,
            points=self.points if passed else 0,
            max_points=self.points,
            message_en=self.pass_en if passed else self.fail_en,
            message_am=self.pass_am if passed else self.fail_am,
            remedy_en="" if passed else self.remedy_en,
            remedy_am="" if passed else self.remedy_am,
            unlocks_en="" if passed else self.unlocks_en,
            detail=detail,
        )


@dataclass
class Report:
    ruleset: str
    outcomes: list[Outcome]

    # -- scoring ------------------------------------------------------------
    @property
    def points(self) -> int:
        return sum(outcome.points for outcome in self.outcomes)

    @property
    def max_points(self) -> int:
        return sum(outcome.max_points for outcome in self.outcomes)

    @property
    def score(self) -> int:
        """0-100, normalised over the rules that actually carry points."""
        if self.max_points <= 0:
            return 0
        return round(100 * self.points / self.max_points)

    # -- gating -------------------------------------------------------------
    @property
    def blockers(self) -> list[Outcome]:
        return [outcome for outcome in self.outcomes if outcome.is_blocking]

    @property
    def warnings(self) -> list[Outcome]:
        return [
            outcome
            for outcome in self.outcomes
            if not outcome.passed and outcome.severity is Severity.WARN
        ]

    @property
    def allowed(self) -> bool:
        return not self.blockers

    @property
    def missing(self) -> list[Outcome]:
        """Everything not yet satisfied, worth the most first — the to-do list."""
        return sorted(
            (outcome for outcome in self.outcomes if not outcome.passed),
            key=lambda outcome: (-outcome.max_points, outcome.rule_id),
        )

    def group_breakdown(self) -> dict[str, dict[str, int]]:
        groups: dict[str, dict[str, int]] = {}
        for outcome in self.outcomes:
            bucket = groups.setdefault(outcome.group, {"points": 0, "max_points": 0})
            bucket["points"] += outcome.points
            bucket["max_points"] += outcome.max_points
        for bucket in groups.values():
            bucket["pct"] = (
                round(100 * bucket["points"] / bucket["max_points"])
                if bucket["max_points"]
                else 0
            )
        return groups

    def as_dict(self) -> dict[str, Any]:
        return {
            "ruleset": self.ruleset,
            "score": self.score,
            "points": self.points,
            "max_points": self.max_points,
            "allowed": self.allowed,
            "groups": self.group_breakdown(),
            "blockers": [outcome.as_dict() for outcome in self.blockers],
            "warnings": [outcome.as_dict() for outcome in self.warnings],
            "missing": [outcome.as_dict() for outcome in self.missing],
            "outcomes": [outcome.as_dict() for outcome in self.outcomes],
        }


@dataclass(frozen=True)
class RuleSet:
    name: str
    title: str
    description: str
    rules: tuple[Rule, ...]

    def evaluate(self, facts: Facts) -> Report:
        return Report(ruleset=self.name, outcomes=[rule.evaluate(facts) for rule in self.rules])

    def rule_ids(self) -> list[str]:
        return [rule.id for rule in self.rules]


def combine(*reports: Report) -> Report:
    outcomes: list[Outcome] = []
    for report in reports:
        outcomes.extend(report.outcomes)
    names = "+".join(report.ruleset for report in reports)
    return Report(ruleset=names, outcomes=outcomes)


def render_text(report: Report, *, language: str = "en", width: int = 78) -> str:
    """Human-readable rendering, used by the CLI and the management command."""
    lines: list[str] = []
    header = f" {report.ruleset} — score {report.score}/100 "
    lines.append(header.center(width, "="))

    for group, bucket in sorted(report.group_breakdown().items()):
        if bucket["max_points"]:
            bar_width = 24
            filled = round(bar_width * bucket["points"] / bucket["max_points"])
            bar = "█" * filled + "·" * (bar_width - filled)
            lines.append(
                f"  {group:<22} {bar} {bucket['points']:>3}/{bucket['max_points']:<3} "
                f"{bucket['pct']:>3}%"
            )
    lines.append("-" * width)

    for outcome in report.outcomes:
        mark = "✓" if outcome.passed else ("✗" if outcome.is_blocking else "○")
        message = outcome.message_am if language == "am" else outcome.message_en
        points = (
            f"[{outcome.points}/{outcome.max_points}]" if outcome.max_points else "      "
        )
        lines.append(f" {mark} {points:<9} {outcome.rule_id:<28} {message}")
        remedy = outcome.remedy_am if language == "am" else outcome.remedy_en
        if remedy and not outcome.passed:
            lines.append(f"   {'':<9} {'→':<28} {remedy}")

    lines.append("-" * width)
    if report.blockers:
        lines.append(f" BLOCKED by {len(report.blockers)} rule(s):")
        for outcome in report.blockers:
            lines.append(f"   ✗ {outcome.rule_id}")
    else:
        lines.append(" No blocking rules. Action permitted.")
    return "\n".join(lines)


def as_facts(source: Any) -> dict[str, Any]:
    """Accept a dict, a dataclass, or any object with a `.as_facts()` method."""
    if hasattr(source, "as_facts"):
        return dict(source.as_facts())
    if isinstance(source, Mapping):
        return dict(source)
    if hasattr(source, "__dict__"):
        return dict(vars(source))
    raise TypeError(f"Cannot read facts from {type(source)!r}")


def rules_index(rulesets: Iterable[RuleSet]) -> list[dict[str, Any]]:
    """Machine-readable catalogue of the whole rulebook, for docs and the API."""
    return [
        {
            "name": ruleset.name,
            "title": ruleset.title,
            "description": ruleset.description,
            "rules": [
                {
                    "id": rule.id,
                    "group": rule.group,
                    "points": rule.points,
                    "severity": rule.severity.value,
                    "pass_en": rule.pass_en,
                    "fail_en": rule.fail_en,
                    "remedy_en": rule.remedy_en,
                    "unlocks_en": rule.unlocks_en,
                }
                for rule in ruleset.rules
            ],
        }
        for ruleset in rulesets
    ]
