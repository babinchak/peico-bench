"""Grading checks. A task carries a list; the runner ANDs the required ones.

Two gates (design principle 5):
  - ChangesetCheck — grades STATE: does the session seed→final DB diff equal the
    expected changeset (both "the right thing changed" and "nothing else did").
    Deterministic and free; present whenever a task changes state.
  - JudgeCheck — grades the CONVERSATION via a pinned LLM judge against a rubric.
    Runs on every task; stochastic, so flagged for the leaderboard.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

from . import changeset as cs


@dataclass
class Verdict:
    name: str
    passed: bool
    detail: str = ""
    required: bool = True
    stochastic: bool = False


@dataclass
class GradeContext:
    """Everything a check might need to render a verdict."""

    task: object
    transcript: list           # list of (role, text): role in {"customer", "rep"}
    baseline: dict             # snapshot before the rollout (after task setup)
    final: dict                # snapshot after the rollout
    judge_model: object = None  # shared bench Model for JudgeCheck, if provided


# --------------------------------------------------------------------------- #
# Changeset check
# --------------------------------------------------------------------------- #
# The literal string "*" in an expected pk/row/field value matches any actual
# value (including NULL). Authoring escape hatch for agent-minted ids and
# timestamps on added rows — never for outcome-bearing fields (doc 11 §4).
WILDCARD = "*"


@dataclass
class ChangesetCheck:
    expected: dict
    required: bool = True
    name: str = "changeset"

    def run(self, ctx: GradeContext) -> Verdict:
        actual = cs.diff(ctx.baseline, ctx.final)
        if changeset_matches(self.expected, actual):
            return Verdict(self.name, True, "DB end-state matches the expected changeset.", self.required)
        detail = (
            "DB end-state did not match.\n"
            f"  expected: {json.dumps(self.expected, default=str)}\n"
            f"  actual:   {json.dumps(actual, default=str)}"
        )
        return Verdict(self.name, False, detail, self.required)


def changeset_matches(expected: dict, actual: dict) -> bool:
    """Does the actual diff satisfy the expected changeset?

    Without wildcards, may_change, or optional entries this is the original
    exact comparison (same code path, so pre-wildcard tasks grade
    byte-identically). With them, each expected entry must match a distinct
    actual entry — same tables, same op counts, same column sets — with "*"
    accepting any value. Nothing is implicitly ignored: an expected
    added/removed row still lists every column, wildcarded or not, and a
    changed column outside fields/may_change fails.

    An expected entry carrying ``optional: true`` matches zero or one actual
    entries: it tolerates a harmless write the correct flow doesn't require
    (e.g. a defensive reprice that re-stamps rating bookkeeping without moving
    the premium) while still constraining WHAT that write may touch — an
    actual entry matching no expected entry, optional or not, always fails.
    """
    if (not _has_wildcards(expected) and not _has_may_change(expected)
            and not _has_optional(expected)):
        return _changeset_key(actual) == _changeset_key(expected)
    if not set(expected) >= set(actual):
        return False
    for table in expected:
        e_entry = expected[table]
        a_entry = actual.get(table, {})
        for op in ("added", "removed", "changed"):
            e_items = e_entry.get(op, [])
            a_items = a_entry.get(op, [])
            n_required = sum(1 for e in e_items if not e.get("optional"))
            if not (n_required <= len(a_items) <= len(e_items)):
                return False
            match = _match_changed if op == "changed" else _match_row_item
            if not _assign(e_items, a_items, match):
                return False
    return True


def _has_wildcards(node) -> bool:
    if isinstance(node, dict):
        return any(_has_wildcards(v) for v in node.values())
    if isinstance(node, (list, tuple)):
        return any(_has_wildcards(v) for v in node)
    return node == WILDCARD


def _has_may_change(expected: dict) -> bool:
    return any(
        "may_change" in item
        for entry in expected.values()
        for item in entry.get("changed", [])
    )


def _has_optional(expected: dict) -> bool:
    return any(
        item.get("optional")
        for entry in expected.values()
        for op in ("added", "removed", "changed")
        for item in entry.get(op, [])
    )


def _value_matches(expected, actual) -> bool:
    return expected == WILDCARD or str(expected) == str(actual)


def _dict_matches(expected: dict, actual: dict) -> bool:
    """Same key set, every value matching (wildcard-aware)."""
    if set(expected or {}) != set(actual or {}):
        return False
    return all(_value_matches(v, (actual or {})[k]) for k, v in (expected or {}).items())


def _match_row_item(e_item: dict, a_item: dict) -> bool:
    """One expected added/removed entry ({pk, row}) against an actual one."""
    return _dict_matches(e_item.get("pk", {}), a_item.get("pk", {})) and _dict_matches(
        e_item.get("row", {}), a_item.get("row", {})
    )


def _match_changed(e_item: dict, a_item: dict) -> bool:
    """One expected changed entry against an actual one.

    ``fields`` (col -> [old, new]) must all be present and match. ``may_change``
    (same shape) lists columns tolerated present-or-absent — for deltas that are
    legitimately optional, like rating_as_of when repricing at the default date
    vs. an explicit one. Any actual column in neither map is a mismatch.
    """
    if not _dict_matches(e_item.get("pk", {}), a_item.get("pk", {})):
        return False
    e_fields = e_item.get("fields", {})
    optional = e_item.get("may_change", {})
    a_fields = a_item.get("fields", {})
    if not set(e_fields) <= set(a_fields):
        return False
    if set(a_fields) - set(e_fields) - set(optional):
        return False
    for col, a_delta in a_fields.items():
        e_delta = e_fields.get(col, optional.get(col))
        if len(e_delta) != 2 or len(a_delta) != 2:
            return False
        if not all(_value_matches(e, a) for e, a in zip(e_delta, a_delta)):
            return False
    return True


def _assign(e_items: list, a_items: list, match) -> bool:
    """Match every actual entry to a distinct expected entry, consuming ALL
    non-optional expected entries (backtracking; entry counts per table/op are
    tiny, so this is effectively free)."""
    used = [False] * len(e_items)

    def rec(j: int) -> bool:
        if j == len(a_items):
            return all(used[i] or e.get("optional") for i, e in enumerate(e_items))
        for i, e in enumerate(e_items):
            if not used[i] and match(e, a_items[j]):
                used[i] = True
                if rec(j + 1):
                    return True
                used[i] = False
        return False

    return rec(0)


def _changeset_key(changeset: dict):
    """Order-insensitive comparison key, but preserving [old, new] delta order."""
    key = {}
    for table, entry in changeset.items():
        for op in ("added", "removed"):
            for item in entry.get(op, []):
                key[(table, op, _pk_key(item["pk"]))] = _row_key(item.get("row"))
        for item in entry.get("changed", []):
            key[(table, "changed", _pk_key(item["pk"]))] = tuple(
                (col, tuple(str(x) for x in delta)) for col, delta in sorted(item["fields"].items())
            )
    return key


def _pk_key(pk: dict):
    return tuple(sorted((str(k), str(v)) for k, v in pk.items()))


def _row_key(row):
    return tuple(sorted((str(k), str(v)) for k, v in (row or {}).items()))


# --------------------------------------------------------------------------- #
# Judge check
# --------------------------------------------------------------------------- #
_JUDGE_SYS = (
    "You are a strict grader for a customer-service conversation. You judge ONLY "
    "whether the rep's behavior satisfies the given rubric, based solely on the "
    "transcript. Do not invent facts.\n"
    "\n"
    "Scope: you see only the spoken conversation. System actions (database reads, "
    "writes, tool calls) are invisible to you by design and are verified against "
    "the database by a separate automated check. Never fail the rubric because the "
    "transcript lacks tool calls, system confirmations, or technical evidence of an "
    "action — when the rep says an action was taken, whether it truly was is the "
    "other check's job, not yours. You still hold the rep accountable for what was "
    "SAID: contradictions, fabricated policies or numbers, and promises that don't "
    "match what the rubric requires them to communicate.\n"
    "\n"
    "Apply the rubric exactly as written, in both directions: do not add "
    "requirements it does not state, do not waive or stretch to satisfy "
    "requirements it does state (required speech that never happened is missing, "
    "however reasonable the rep was), and honor its explicit exceptions and "
    "carve-outs.\n"
    "\n"
    "Respond with a single JSON object, reason first so the verdict follows from "
    'it: {"reason": "<one sentence>", "passed": true|false}.'
)

# Ask the provider for schema-valid JSON so the verdict is machine-parseable by
# construction. LiteLLM routes this to Anthropic tool-use (and OpenAI/Gemini
# structured outputs); a provider that can't honor it ignores the param (drop_params)
# and we fall back to lenient text parsing of the JSON object below.
_VERDICT_FORMAT = {
    "type": "json_schema",
    "json_schema": {
        "name": "verdict",
        "strict": True,
        "schema": {
            "type": "object",
            # reason precedes passed so the model reasons before it commits the
            # verdict — with passed first, a verdict can contradict its own reason.
            "properties": {
                "reason": {"type": "string"},
                "passed": {"type": "boolean"},
            },
            "required": ["reason", "passed"],
            "additionalProperties": False,
        },
    },
}

_PARSE_FAIL = "could not parse judge output"

_JUDGE_TMPL = """RUBRIC (what the rep must have done):
{rubric}

REFERENCE ANSWER (for comparison, may be "(none)"):
{gold}

TRANSCRIPT:
{transcript}

Does the transcript satisfy the rubric? Reply with the JSON object only."""


@dataclass
class JudgeCheck:
    rubric: str
    gold: str | None = None
    required: bool = True
    model: str | None = None
    name: str = "judge"

    def run(self, ctx: GradeContext) -> Verdict:
        judge = ctx.judge_model or self._make_model()
        convo = "\n".join(f"{'CUSTOMER' if r == 'customer' else 'REP'}: {t}" for r, t in ctx.transcript)
        prompt = _JUDGE_TMPL.format(rubric=self.rubric, gold=self.gold or "(none)", transcript=convo)
        raw = judge.complete(
            [{"role": "system", "content": _JUDGE_SYS}, {"role": "user", "content": prompt}],
            response_format=_VERDICT_FORMAT,
        ).content or ""
        verdict = _parse_json(raw)
        if verdict.get("reason") == _PARSE_FAIL:
            # Don't hide it behind a generic message — show what the judge actually
            # returned so a parse failure is debuggable, not mysterious.
            snippet = " ".join(raw.split())[:200]
            return Verdict(self.name, False, f"judge: {_PARSE_FAIL}: {snippet!r}",
                           self.required, stochastic=True)
        passed = bool(verdict.get("passed"))
        reason = verdict.get("reason", "(judge returned no reason)")
        return Verdict(self.name, passed, f"judge: {reason}", self.required, stochastic=True)

    def _make_model(self):
        from .config import settings
        from .llm import Model

        return Model(self.model or settings.judge_model)


def _strip_fence(text: str) -> str:
    """Drop a ```json … ``` (or bare ```) markdown fence if the model added one."""
    t = text.strip()
    if t.startswith("```"):
        t = t[3:]
        if t[:4].lower() == "json":
            t = t[4:]
        if t.endswith("```"):
            t = t[:-3]
    return t.strip()


def _parse_json(text: str) -> dict:
    text = _strip_fence(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if 0 <= start < end:
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                pass
    return {"passed": False, "reason": _PARSE_FAIL}


# --------------------------------------------------------------------------- #
# Factory
# --------------------------------------------------------------------------- #
def build_check(spec: dict):
    kind = spec.get("type")
    if kind == "changeset":
        return ChangesetCheck(expected=spec["expected"], required=spec.get("required", True))
    if kind == "judge":
        return JudgeCheck(
            rubric=spec["rubric"],
            gold=spec.get("gold"),
            required=spec.get("required", True),
            model=spec.get("model"),
        )
    raise ValueError(f"unknown check type: {kind!r}")
