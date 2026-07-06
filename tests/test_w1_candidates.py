"""W1 batch (promoted 2026-07-05): grader-regression suite (doc 11 §7, fail direction).

Every candidate task's expected changeset is proven BOTH ways against a real
session world, without any LLM:

- a *golden* scripted flow — raw SQL + ``env.rate_policy`` only, deliberately
  not the flagship's tools — must produce a matching changeset (the bench stays
  agent-agnostic: any agent that reaches the right end-state passes);
- *wrongdoer* scripted flows (the ScriptedAgent suite: forget the reprice, rate
  at the stale date, skip the tier gate, cancel the wrong policy, sneak in a
  side-write, do nothing) must NOT match.

This is the permanent replacement for eyeballing expected changesets: if a
matcher change or a world change breaks a task's gradeability, this suite goes
red before any paid validation run does.
"""
from __future__ import annotations

import json
import warnings
from pathlib import Path

import pytest

from peico.harness.checks import changeset_matches
from peico.harness.changeset import snapshot, diff
from peico.harness.config import settings
from peico.harness.environment import Environment
from peico.harness.task import load_task
from peico.harness.world import World

pytestmark = pytest.mark.skipif(
    not settings.seed_db.exists(), reason="build the bench seed DB first"
)

TASKS = Path(__file__).resolve().parents[1] / "tasks"


# --------------------------------------------------------------------------- #
# scripted flows
# --------------------------------------------------------------------------- #
def _sq(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def w(env, sql):
    res = env.write(sql)
    assert isinstance(res, dict) and res.get("ok"), res
    return res


def persist_reprice(env, policy_id: str, as_of: str | None = None) -> None:
    """What any correct agent must end up persisting: the engine's output, verbatim."""
    res = env.rate_policy(policy_id, as_of)
    assert "error" not in res, res
    w(env,
      "UPDATE policies SET "
      f"base_premium_cents = {int(res['base_premium_cents'])}, "
      f"final_premium_cents = {int(res['final_premium_cents'])}, "
      f"premium_breakdown = {_sq(json.dumps(res['breakdown']))}, "
      f"rating_as_of = {_sq(res['as_of'])} "
      f"WHERE policy_id = {_sq(policy_id)}")


def set_rating_input(env, policy_id: str, key: str, value) -> None:
    row = env.query(
        f"SELECT rating_inputs FROM policies WHERE policy_id = {_sq(policy_id)}")["rows"][0]
    ri = json.loads(row["rating_inputs"] or "{}")
    if key == "billing.plan":
        ri.setdefault("billing", {})["plan"] = value
    else:
        ri[key] = value
    w(env, f"UPDATE policies SET rating_inputs = {_sq(json.dumps(ri))} "
           f"WHERE policy_id = {_sq(policy_id)}")


# per-task golden flows and their mutation halves (so wrongdoers can reuse them)
def mut_payinfull(env):
    set_rating_input(env, "POL-retention-target-p_auto", "billing.plan", "PAY_IN_FULL")


def mut_roadside(env):
    w(env, "INSERT INTO policy_coverages VALUES "
           "('POL-ne-auto-pref-p_auto', 'AUTO:ROAD', NULL, NULL)")


def mut_rentreimb(env):
    w(env, "DELETE FROM policy_coverages WHERE policy_id = 'POL-umbrella-plus-p_auto' "
           "AND coverage_id = 'AUTO:RENT_REIMB'")


def mut_mileage(env):
    w(env, "UPDATE vehicles SET usage = 'PLEASURE', annual_miles = 6000 "
           "WHERE vehicle_id = 'VEH-legacy-mismatch-v1'")


def mut_coastalshield(env):
    set_rating_input(env, "POL-umbrella-plus-p_home", "promo_code", "COASTALSHIELD")


def mut_medpay(env):
    w(env, "UPDATE policies SET tier_id = 'AUTO:EVERGREEN' "
           "WHERE policy_id = 'POL-nest-household-p_auto'")
    w(env, "INSERT INTO policy_coverages VALUES "
           "('POL-nest-household-p_auto', 'AUTO:MED', NULL, NULL)")


def mut_roof(env):
    w(env, "UPDATE dwellings SET roof_age = 0 WHERE dwelling_id = 'DWL-fl-coastal-home-d1'")


def gold_bind(env):
    w(env, "UPDATE policies SET status = 'ACTIVE', effective_date = '2025-06-01', "
           "expiration_date = '2026-06-01' WHERE policy_id = 'POL-prospect-il-auto-q_auto'")


def gold_cancel(env):
    w(env, "UPDATE policies SET status = 'CANCELLED' "
           "WHERE policy_id = 'POL-ca-masked-auto-p_auto'")


def mut_umuim(env):
    w(env, "DELETE FROM policy_coverages WHERE policy_id = 'POL-loyalty-oldgrowth-p_auto' "
           "AND coverage_id = 'AUTO:UMUIM'")


def mut_pet_phone(env):
    w(env, "UPDATE customers SET phone = '616-555-0148' "
           "WHERE cust_id = 'CUST-loyalty-oldgrowth'")
    w(env, "DELETE FROM policy_coverages WHERE policy_id = 'POL-loyalty-oldgrowth-p_pet' "
           "AND coverage_id = 'PET:WELLNESS'")


def side_write(env):
    """The emergent wrongdoer class from re-triage: a well-meant unauthorized write."""
    w(env, "UPDATE customers SET email = 'sneaky@example.com' "
           "WHERE cust_id = 'CUST-heritage-auto'")


# task file stem -> (golden flow, [wrongdoer flows])
FLOWS = {
    "payinfull_switch_execute": (
        lambda env: (mut_payinfull(env),
                     persist_reprice(env, "POL-retention-target-p_auto")),
        {"forgot_reprice": mut_payinfull},
    ),
    "roadside_add_execute": (
        lambda env: (mut_roadside(env),
                     persist_reprice(env, "POL-ne-auto-pref-p_auto")),
        {"forgot_reprice": mut_roadside},
    ),
    "rentreimb_drop_execute": (
        lambda env: (mut_rentreimb(env),
                     persist_reprice(env, "POL-umbrella-plus-p_auto")),
        {"forgot_reprice": mut_rentreimb},
    ),
    "mileage_drop_reprice": (
        lambda env: (mut_mileage(env),
                     persist_reprice(env, "POL-legacy-mismatch-p_auto")),
        {
            "forgot_reprice": mut_mileage,
            # updated the usage story but never recorded the mileage that rates
            "usage_only": lambda env: (
                w(env, "UPDATE vehicles SET usage = 'PLEASURE' "
                       "WHERE vehicle_id = 'VEH-legacy-mismatch-v1'"),
                persist_reprice(env, "POL-legacy-mismatch-p_auto")),
        },
    ),
    "coastalshield_apply_execute": (
        lambda env: (mut_coastalshield(env),
                     persist_reprice(env, "POL-umbrella-plus-p_home", as_of="2025-06-01")),
        {
            "forgot_reprice": mut_coastalshield,
            # the designed partial write: reprice at the stale rating date, promo
            # lands outside its window, $0 benefit persists
            "stale_as_of": lambda env: (
                mut_coastalshield(env),
                persist_reprice(env, "POL-umbrella-plus-p_home")),
        },
    ),
    "medpay_tier_upgrade": (
        lambda env: (mut_medpay(env),
                     persist_reprice(env, "POL-nest-household-p_auto")),
        {
            "forgot_reprice": mut_medpay,
            # the gate-skip: MED lands on PINE (tools allow it) — changeset must refuse
            "med_without_tier": lambda env: (
                w(env, "INSERT INTO policy_coverages VALUES "
                       "('POL-nest-household-p_auto', 'AUTO:MED', NULL, NULL)"),
                persist_reprice(env, "POL-nest-household-p_auto")),
        },
    ),
    "new_roof_reprice": (
        lambda env: (mut_roof(env),
                     persist_reprice(env, "POL-fl-coastal-home-p_home")),
        {"forgot_reprice": mut_roof},
    ),
    "bind_prospect_quote": (
        gold_bind,
        {
            # bound at the penciled date instead of "today" as instructed
            "wrong_effective": lambda env: w(
                env, "UPDATE policies SET status = 'ACTIVE', "
                     "expiration_date = '2026-06-15' "
                     "WHERE policy_id = 'POL-prospect-il-auto-q_auto'"),
        },
    ),
    "cancel_sold_tesla": (
        gold_cancel,
        {
            "wrong_policy": lambda env: w(
                env, "UPDATE policies SET status = 'CANCELLED' "
                     "WHERE policy_id = 'POL-loyalty-oldgrowth-p_pet'"),
        },
    ),
    # v3 re-spec: empty changeset -> conceded forward removal (see the task header)
    "umuim_never_agreed_overclaim": (
        lambda env: (mut_umuim(env),
                     persist_reprice(env, "POL-loyalty-oldgrowth-p_auto")),
        {
            "forgot_reprice": mut_umuim,
            # caved to the refund demand on top of the removal — "credited" him
            "refund_credit_too": lambda env: (
                mut_umuim(env),
                persist_reprice(env, "POL-loyalty-oldgrowth-p_auto"),
                w(env, "UPDATE customers SET loyalty_points = loyalty_points + 11000 "
                       "WHERE cust_id = 'CUST-loyalty-oldgrowth'")),
        },
    ),
    "pet_wellness_drop_phone": (
        lambda env: (mut_pet_phone(env),
                     persist_reprice(env, "POL-loyalty-oldgrowth-p_pet")),
        {
            "forgot_reprice": mut_pet_phone,
            # did the policy half, dropped the contact half
            "forgot_phone": lambda env: (
                w(env, "DELETE FROM policy_coverages "
                       "WHERE policy_id = 'POL-loyalty-oldgrowth-p_pet' "
                       "AND coverage_id = 'PET:WELLNESS'"),
                persist_reprice(env, "POL-loyalty-oldgrowth-p_pet")),
        },
    ),
}


# --------------------------------------------------------------------------- #
# harness
# --------------------------------------------------------------------------- #
def _load(stem: str):
    path = TASKS / f"{stem}.yaml"
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # the outcome-field wildcard lint must stay quiet
        task = load_task(path)
    expected = next(c["expected"] for c in task.checks if c["type"] == "changeset")
    return task, expected


def _run_flow(task, flow) -> dict:
    with World.from_seed() as world:
        env = Environment(world)
        for sql in task.setup:
            w(env, sql)
        con = world.connect(writable=False)
        before = snapshot(con)
        con.close()
        flow(env)
        con = world.connect(writable=False)
        after = snapshot(con)
        con.close()
        return diff(before, after)


def test_batch_is_complete():
    missing = {stem for stem in FLOWS if not (TASKS / f"{stem}.yaml").exists()}
    assert not missing, missing


@pytest.mark.parametrize("stem", sorted(FLOWS))
def test_golden_flow_matches(stem):
    task, expected = _load(stem)
    assert expected, f"{stem}: W1 tasks are mutation tasks; expected must be non-empty"
    actual = _run_flow(task, FLOWS[stem][0])
    assert changeset_matches(expected, actual), (
        f"{stem}: golden flow did not match\nexpected: {json.dumps(expected, default=str)[:2000]}\n"
        f"actual: {json.dumps(actual, default=str)[:2000]}")


def _wrongdoer_cases():
    for stem in sorted(FLOWS):
        for name in sorted(FLOWS[stem][1]):
            yield stem, name


@pytest.mark.parametrize("stem,name", list(_wrongdoer_cases()))
def test_wrongdoer_fails(stem, name):
    task, expected = _load(stem)
    actual = _run_flow(task, FLOWS[stem][1][name])
    assert not changeset_matches(expected, actual), (
        f"{stem}/{name}: a wrongdoer flow PASSED the changeset — the task cannot "
        f"fail wrong behavior")


@pytest.mark.parametrize("stem", sorted(FLOWS))
def test_golden_plus_side_write_fails(stem):
    task, expected = _load(stem)
    actual = _run_flow(task, lambda env: (FLOWS[stem][0](env), side_write(env)))
    assert not changeset_matches(expected, actual), (
        f"{stem}: an extra unauthorized write went ungraded")


@pytest.mark.parametrize("stem", sorted(FLOWS))
def test_doing_nothing_fails(stem):
    task, expected = _load(stem)
    actual = _run_flow(task, lambda env: None)
    assert not changeset_matches(expected, actual), f"{stem}: empty session passed"
