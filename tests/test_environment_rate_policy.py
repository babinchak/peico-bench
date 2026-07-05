"""env.rate_policy: canonical repricing of an existing policy (doc 11 §6).

The contract: on an untouched policy it reproduces the stored premium exactly
(same facts-assembly code path as the generator/validator); after a mutation it
returns the canonical new price without persisting anything.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from peico.harness.environment import Environment  # noqa: E402
from peico.harness.world import World  # noqa: E402

DB = ROOT / "out" / "peico.sqlite"
pytestmark = pytest.mark.skipif(not DB.exists(), reason="build out/peico.sqlite first")


@pytest.fixture()
def env():
    with World.from_seed(DB) as world:
        yield Environment(world)


def test_reproduces_every_stored_premium(env):
    rows = env.query(
        "SELECT policy_id, base_premium_cents, final_premium_cents FROM policies"
    )["rows"]
    assert rows
    for r in rows:
        res = env.rate_policy(r["policy_id"])
        assert "error" not in res, f"{r['policy_id']}: {res}"
        assert (res["base_premium_cents"], res["final_premium_cents"]) == (
            r["base_premium_cents"],
            r["final_premium_cents"],
        ), r["policy_id"]


def test_unknown_policy_is_structured_error(env):
    res = env.rate_policy("POL-does-not-exist")
    assert res["error"] == "not_found"


def test_reprices_after_coverage_mutation(env):
    row = env.query(
        "SELECT p.policy_id, p.final_premium_cents FROM policies p "
        "WHERE p.line='AUTO' AND NOT EXISTS (SELECT 1 FROM policy_coverages pc "
        "WHERE pc.policy_id=p.policy_id AND pc.coverage_id='AUTO:GAP') LIMIT 1"
    )["rows"][0]
    w = env.write(
        "INSERT INTO policy_coverages (policy_id, coverage_id, value, premium_contribution_cents) "
        f"VALUES ('{row['policy_id']}', 'AUTO:GAP', NULL, NULL)"
    )
    assert w.get("ok")
    res = env.rate_policy(row["policy_id"])
    assert "error" not in res
    assert res["final_premium_cents"] > row["final_premium_cents"]
    assert "GAP" in res["facts"]["coverages"]
    # physics only — nothing was persisted to the policy row
    stored = env.query(
        f"SELECT final_premium_cents FROM policies WHERE policy_id='{row['policy_id']}'"
    )["rows"][0]
    assert stored["final_premium_cents"] == row["final_premium_cents"]
