"""What a task is, and how to load one from YAML (bench-side, never sent to the agent).

A task is a self-contained eval case: the persona that drives the customer
simulator (profile / knowledge / reactions / goal), any per-session setup SQL,
a turn budget, and the checks that grade the outcome. See doc 08 for the schema.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Persona:
    name: str
    goal: str               # the customer's success intent (drives the sim, not the grader)
    profile: str = ""       # hidden context that shapes behavior, not stated outright
    knowledge: str = ""     # what the customer will say / reveal if relevant
    reactions: str = ""     # how to react to what the rep surfaces (incl. forgotten holdings)


@dataclass
class Task:
    task_id: str
    persona: Persona
    checks: list                                 # list of check spec dicts (see checks.build_check)
    max_turns: int = 8
    setup: list = field(default_factory=list)    # SQL applied to the session copy first

    @property
    def has_changeset_check(self) -> bool:
        return any(c.get("type") == "changeset" for c in self.checks)


# Fields whose values ARE the graded outcome; a wildcard here would grade the
# shape of a mutation while ignoring its substance (doc 11 §4, rule 4).
_OUTCOME_FIELDS = frozenset(
    {"status", "tier_id", "final_premium_cents", "base_premium_cents", "outcome", "delta_points"}
)
_WILDCARD = "*"


def _lint_wildcards(task_id: str, checks: list) -> None:
    for spec in checks:
        if spec.get("type") != "changeset":
            continue
        for table, entry in (spec.get("expected") or {}).items():
            for op in ("added", "removed"):
                for item in entry.get(op, []):
                    for col, val in (item.get("row") or {}).items():
                        if val == _WILDCARD and col in _OUTCOME_FIELDS:
                            warnings.warn(
                                f"{task_id}: wildcarded outcome field {table}.{col} in {op} row",
                                stacklevel=3,
                            )
            for item in entry.get("changed", []):
                for key in ("fields", "may_change"):
                    for col, delta in (item.get(key) or {}).items():
                        if col in _OUTCOME_FIELDS and _WILDCARD in list(delta):
                            warnings.warn(
                                f"{task_id}: wildcarded outcome field {table}.{col} in changed delta",
                                stacklevel=3,
                            )


def load_task(path: str | Path) -> Task:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    p = data["persona"]
    _lint_wildcards(data["task_id"], data.get("checks", []))
    return Task(
        task_id=data["task_id"],
        persona=Persona(
            name=p["name"],
            goal=p["goal"],
            profile=p.get("profile", ""),
            knowledge=p.get("knowledge", ""),
            reactions=p.get("reactions", ""),
        ),
        checks=data.get("checks", []),
        max_turns=int(data.get("max_turns", 8)),
        setup=data.get("setup", []),
    )
