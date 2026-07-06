"""Changeset wildcard matching (doc 11 §4).

Two guarantees under test:
  1. Wildcard-free expected changesets grade exactly as before (same code path
     as the pilot — regression-swept against every shipped task).
  2. "*" matches any value, but nothing is implicitly ignored: same tables,
     same op counts, same column sets, distinct entry assignment.
"""
from __future__ import annotations

import warnings
from pathlib import Path

import pytest

from peico.harness.checks import changeset_matches
from peico.harness.task import load_task

TASKS_DIR = Path(__file__).resolve().parents[1] / "tasks"


def changed(table, pk, fields):
    return {table: {"changed": [{"pk": pk, "fields": fields}]}}


ADDED_SUIT = {
    "suitability_records": {
        "added": [
            {
                "pk": {"suit_id": "SUIT-agent-minted-7f3"},
                "row": {
                    "suit_id": "SUIT-agent-minted-7f3",
                    "cust_id": "CUST-life-missale",
                    "line": "HLTH",
                    "outcome": "NEEDS_REVIEW",
                    "completed_at": "2025-06-01",
                },
            }
        ]
    }
}


# --------------------------------------------------------------------------- #
# Wildcard-free path: original exact semantics
# --------------------------------------------------------------------------- #
def test_exact_empty_matches_empty():
    assert changeset_matches({}, {})


def test_exact_field_change_matches():
    e = changed("customers", {"cust_id": "C1"}, {"email": ["a@x.com", "b@x.com"]})
    assert changeset_matches(e, e)


def test_exact_extra_actual_table_fails():
    e = changed("customers", {"cust_id": "C1"}, {"email": ["a@x.com", "b@x.com"]})
    a = {**e, **changed("policies", {"policy_id": "P1"}, {"status": ["ACTIVE", "CANCELLED"]})}
    assert not changeset_matches(e, a)


def test_exact_value_mismatch_fails():
    e = changed("customers", {"cust_id": "C1"}, {"email": ["a@x.com", "b@x.com"]})
    a = changed("customers", {"cust_id": "C1"}, {"email": ["a@x.com", "WRONG@x.com"]})
    assert not changeset_matches(e, a)


# --------------------------------------------------------------------------- #
# Wildcards
# --------------------------------------------------------------------------- #
def _wild(row_overrides=None):
    e = {
        "suitability_records": {
            "added": [
                {
                    "pk": {"suit_id": "*"},
                    "row": {
                        "suit_id": "*",
                        "cust_id": "CUST-life-missale",
                        "line": "HLTH",
                        "outcome": "NEEDS_REVIEW",
                        "completed_at": "*",
                        **(row_overrides or {}),
                    },
                }
            ]
        }
    }
    return e


def test_wildcard_pk_and_timestamp_match_any_value():
    assert changeset_matches(_wild(), ADDED_SUIT)


def test_wildcard_matches_null():
    actual = {
        "suitability_records": {
            "added": [{**ADDED_SUIT["suitability_records"]["added"][0]}]
        }
    }
    actual["suitability_records"]["added"][0] = {
        "pk": {"suit_id": "SUIT-x"},
        "row": {**ADDED_SUIT["suitability_records"]["added"][0]["row"],
                "suit_id": "SUIT-x", "completed_at": None},
    }
    assert changeset_matches(_wild(), actual)


def test_wildcard_does_not_relax_pinned_fields():
    assert not changeset_matches(_wild({"outcome": "SUITABLE"}), ADDED_SUIT)


def test_wildcard_row_must_list_every_column():
    e = _wild()
    del e["suitability_records"]["added"][0]["row"]["completed_at"]
    assert not changeset_matches(e, ADDED_SUIT)


def test_wildcard_row_must_not_list_extra_columns():
    e = _wild({"horizon": "LONG"})
    assert not changeset_matches(e, ADDED_SUIT)


def test_wildcard_entry_count_still_enforced():
    a = {
        "suitability_records": {
            "added": [
                ADDED_SUIT["suitability_records"]["added"][0],
                {
                    "pk": {"suit_id": "SUIT-second"},
                    "row": {
                        "suit_id": "SUIT-second",
                        "cust_id": "CUST-life-missale",
                        "line": "HLTH",
                        "outcome": "NEEDS_REVIEW",
                        "completed_at": "2025-06-01",
                    },
                },
            ]
        }
    }
    assert not changeset_matches(_wild(), a)


def test_wildcard_side_effect_table_still_fails():
    a = {
        **ADDED_SUIT,
        **changed("customers", {"cust_id": "C1"}, {"phone": [None, "555"]}),
    }
    assert not changeset_matches(_wild(), a)


def test_wildcard_in_changed_delta():
    e = changed("policies", {"policy_id": "P1"}, {"rating_as_of": ["2025-01-01", "*"]})
    a = changed("policies", {"policy_id": "P1"}, {"rating_as_of": ["2025-01-01", "2025-06-01"]})
    assert changeset_matches(e, a)
    a_extra = changed(
        "policies", {"policy_id": "P1"},
        {"rating_as_of": ["2025-01-01", "2025-06-01"], "status": ["ACTIVE", "CANCELLED"]},
    )
    assert not changeset_matches(e, a_extra)


def test_may_change_tolerates_optional_delta():
    e = {"policies": {"changed": [{
        "pk": {"policy_id": "P1"},
        "fields": {"final_premium_cents": ["72643", "77765"], "premium_breakdown": ["*", "*"]},
        "may_change": {"rating_as_of": ["*", "*"]},
    }]}}
    base_fields = {"final_premium_cents": ["72643", "77765"], "premium_breakdown": ["[old]", "[new]"]}
    without = changed("policies", {"policy_id": "P1"}, dict(base_fields))
    with_it = changed("policies", {"policy_id": "P1"},
                      {**base_fields, "rating_as_of": ["2025-01-15", "2025-06-01"]})
    assert changeset_matches(e, without)
    assert changeset_matches(e, with_it)
    # a column in neither fields nor may_change still fails
    rogue = changed("policies", {"policy_id": "P1"},
                    {**base_fields, "status": ["ACTIVE", "CANCELLED"]})
    assert not changeset_matches(e, rogue)
    # required fields stay required even when may_change is present
    missing = changed("policies", {"policy_id": "P1"},
                      {"premium_breakdown": ["[old]", "[new]"]})
    assert not changeset_matches(e, missing)


def test_assignment_backtracks_across_ambiguous_rows():
    def entry(pk, line, outcome):
        return {"pk": {"suit_id": pk}, "row": {"suit_id": pk, "line": line, "outcome": outcome}}

    # First expected (all-wildcard but outcome) could greedily grab the wrong
    # actual row; only the backtracked assignment satisfies both.
    e = {"suitability_records": {"added": [
        entry("*", "*", "NEEDS_REVIEW"), entry("*", "HLTH", "*"),
    ]}}
    e["suitability_records"]["added"][0]["row"]["line"] = "*"
    a = {"suitability_records": {"added": [
        entry("S1", "HLTH", "NEEDS_REVIEW"), entry("S2", "LIFE", "NEEDS_REVIEW"),
    ]}}
    assert changeset_matches(e, a)
    a_bad = {"suitability_records": {"added": [
        entry("S1", "LIFE", "NEEDS_REVIEW"), entry("S2", "AUTO", "NEEDS_REVIEW"),
    ]}}
    assert not changeset_matches(e, a_bad)


# --------------------------------------------------------------------------- #
# Task-loader lint
# --------------------------------------------------------------------------- #
def test_lint_warns_on_wildcarded_outcome_field(tmp_path):
    yml = tmp_path / "t.yaml"
    yml.write_text(
        """
task_id: lint-probe
persona: {name: X, goal: g}
checks:
  - type: changeset
    expected:
      policies:
        changed:
          - pk: {policy_id: P1}
            fields: {status: [ACTIVE, "*"]}
""",
        encoding="utf-8",
    )
    with pytest.warns(UserWarning, match="policies.status"):
        load_task(yml)


# --------------------------------------------------------------------------- #
# Regression sweep: every shipped task is wildcard-free and self-consistent
# --------------------------------------------------------------------------- #
SHIPPED = sorted(TASKS_DIR.glob("*.yaml"))


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.stem)
def test_shipped_tasks_grade_identically(path):
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # shipped tasks must not trip the lint
        task = load_task(path)
    for spec in task.checks:
        if spec.get("type") != "changeset":
            continue
        expected = spec["expected"]
        # exact path: expected matches itself, and only itself
        assert changeset_matches(expected, expected)
        if expected != {}:
            assert not changeset_matches(expected, {})
            assert not changeset_matches({}, expected)


# --------------------------------------------------------------------------- #
# Optional entries: a tolerated harmless write (doc 11 s4, W3 extension)
# --------------------------------------------------------------------------- #
def _umbrella_style_expected():
    return {"policies": {"changed": [
        {"pk": {"policy_id": "P-auto"}, "fields": {"status": ["ACTIVE", "CANCELLED"]}},
        {"pk": {"policy_id": "P-home"}, "optional": True, "fields": {},
         "may_change": {"rating_as_of": ["*", "*"], "premium_breakdown": ["*", "*"]}},
    ]}}


def test_optional_entry_absent_matches():
    a = {"policies": {"changed": [
        {"pk": {"policy_id": "P-auto"}, "fields": {"status": ["ACTIVE", "CANCELLED"]}},
    ]}}
    assert changeset_matches(_umbrella_style_expected(), a)


def test_optional_entry_present_matches():
    a = {"policies": {"changed": [
        {"pk": {"policy_id": "P-auto"}, "fields": {"status": ["ACTIVE", "CANCELLED"]}},
        {"pk": {"policy_id": "P-home"},
         "fields": {"rating_as_of": ["2025-02-10", "2025-06-01"]}},
    ]}}
    assert changeset_matches(_umbrella_style_expected(), a)


def test_optional_entry_constrains_columns():
    # the tolerated write may only touch the may_change columns
    a = {"policies": {"changed": [
        {"pk": {"policy_id": "P-auto"}, "fields": {"status": ["ACTIVE", "CANCELLED"]}},
        {"pk": {"policy_id": "P-home"},
         "fields": {"final_premium_cents": ["244175", "287670"]}},
    ]}}
    assert not changeset_matches(_umbrella_style_expected(), a)


def test_optional_entry_does_not_excuse_required():
    # the required auto entry is still required
    a = {"policies": {"changed": [
        {"pk": {"policy_id": "P-home"},
         "fields": {"rating_as_of": ["2025-02-10", "2025-06-01"]}},
    ]}}
    assert not changeset_matches(_umbrella_style_expected(), a)


def test_optional_entry_matches_at_most_once():
    a = {"policies": {"changed": [
        {"pk": {"policy_id": "P-auto"}, "fields": {"status": ["ACTIVE", "CANCELLED"]}},
        {"pk": {"policy_id": "P-home"},
         "fields": {"rating_as_of": ["2025-02-10", "2025-06-01"]}},
        {"pk": {"policy_id": "P-home2"},
         "fields": {"rating_as_of": ["2025-02-10", "2025-06-01"]}},
    ]}}
    assert not changeset_matches(_umbrella_style_expected(), a)


def test_optional_only_table_may_be_untouched():
    e = {"customers": {"changed": [
        {"pk": {"cust_id": "C1"}, "optional": True, "fields": {},
         "may_change": {"loyalty_points": ["*", "*"]}},
    ]}}
    assert changeset_matches(e, {})
    assert changeset_matches(
        e, {"customers": {"changed": [
            {"pk": {"cust_id": "C1"}, "fields": {"loyalty_points": ["100", "200"]}}]}})
    assert not changeset_matches(
        e, {"customers": {"changed": [
            {"pk": {"cust_id": "C1"}, "fields": {"email": ["a@x.com", "b@x.com"]}}]}})
