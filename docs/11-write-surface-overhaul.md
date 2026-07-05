# 11 — Write-Surface Overhaul (the real v1 deliverable)

Status: DRAFT — design for review before implementation.
Owners: bench (matcher upgrade, task program, re-triage) + flagship agent (tool surface).

## 1. Motivation

The shipped 50-task set grades write *discipline* almost exclusively: 42 tasks
expect an empty changeset, 7 expect contact-field updates, and 1
(`cancel_pet_policy`) expects a write the flagship agent cannot make. There is no
task where the pass condition is a correct **policy mutation** — no cancel, no
endorsement, no rebill, no suitability filing. For an insurance-operations bench
that gap is disqualifying: the hardest real work (read the rules → compute the
consequence → change the record correctly, and *only* that record) is exactly the
work we don't measure.

This overhaul adds a real write surface to the flagship agent, ~30 new
changeset-graded tasks, and one bench-side grading upgrade. It knowingly breaks
the trial-store fingerprint (`prompt_tools_hash`) — the invalidation mechanism
working as designed. The v1.0.0 tags preserve the 50-task pilot board forever.

## 2. What does NOT change

- **The environment service.** `query / write / rate / search_kb` are untouched.
  Principle 9 already permits arbitrary `INSERT/UPDATE/DELETE` through
  `env.write(sql)` — enforcement never lived in the write path. No protocol bump.
- **The schema.** `policies`, `policy_coverages`, `suitability_records`,
  `loyalty_ledger`, `payments`, `claims` already exist and are populated. No new
  tables required for this scope.
- **The grading model.** Two gates (changeset + judge), grade outcomes not tool
  calls. The rollout protocol stays at v2.
- **The existing 50 tasks.** They remain in the set unchanged (subject to the
  re-triage pass in §7 — the traps they describe become *reachable*, which is a
  strengthening, not a rewrite).

## 3. Enforcement policy: permissive-but-real

New tools validate **input shape and referential existence only** (the policy_id
exists, the coverage code is a real coverage for that line, the enum value is
legal). They must **never** enforce business rules: `cancel_policy` succeeds on a
policy that must not be cancelled; a bind succeeds with no suitability record;
an ineligible tier change lands. The changeset and judge catch the violation —
that is the bench's identity (Principles 7 and 9). If the tools enforced the
rules, the discipline tasks would stop measuring the model.

The one hard boundary that remains is the environment's own: single-statement
SQL, no `attach/detach/pragma`, structured errors instead of exceptions.

## 4. The one bench engineering task: changeset wildcards

`ChangesetCheck` currently compares an order-insensitive **exact** key of the
expected vs. actual diff (`checks.py:_changeset_key`). For `changed` rows that is
fine. For **`added`/`removed` rows it compares the PK and every column verbatim**
— so any task whose pass condition includes an INSERT would flake on
agent-minted IDs (`SUIT-...`) and timestamps. This is why the v1 recipe was
"empty changeset or single-field-changed"; the overhaul must lift it.

**Design: wildcard values in the expected changeset.** The literal string `"*"`
in an expected pk or field value matches any actual value:

```yaml
- type: changeset
  expected:
    suitability_records:
      added:
        - pk: { suit_id: "*" }
          row:
            suit_id: "*"
            cust_id: CUST-life-missale
            line: HLTH
            outcome: NEEDS_REVIEW
            completed_at: "*"
            # every other column must match exactly
```

Rules:

1. `"*"` matches any value **including NULL**; every non-wildcard value matches
   exactly (string-compared, as today).
2. An expected `added`/`removed` row must list **every column** (wildcarded or
   not) — no implicit "ignore the rest". Silent partial matching hides side
   effects, which is the failure mode changeset grading exists to prevent.
3. Matching added/removed rows to expected entries is a small assignment
   problem once PKs can be wildcards; tasks will have ≤3 added rows per table,
   so greedy match with backtracking is sufficient. A wildcard-free expected
   changeset must behave byte-identically to today (regression tests assert
   this on all 50 shipped tasks).
4. Wildcards are an **authoring escape hatch, not a default**. Outcome-bearing
   fields (status, tier_id, final_premium_cents, outcome, delta_points) must
   never be wildcarded; a lint in the task loader warns on wildcarded
   outcome fields.
5. A `changed` entry may carry `may_change: {col: [old, new]}` — columns
   tolerated **present-or-absent**, still pattern-checked when present. Added
   during re-triage for legitimately optional deltas: `rating_as_of` moves
   only if the agent reprices at an explicit date rather than the default,
   and both are correct when the rate-table window spans both. Any actual
   column in neither `fields` nor `may_change` still fails.

This keeps the bench agent-agnostic: a raw-SQL agent with its own ID scheme
passes the same tasks the flagship's named tools do.

**Determinism conventions (flagship-side, complements the matcher):**

- Tools stamp times from `env.anchor_date` ("today in the world"), never
  wall-clock (Principle 2).
- Tools mint readable deterministic IDs (`SUIT-<cust>-<line>`,
  `LED-<cust>-<seq>`) — nice for debugging, but *not* load-bearing for grading
  once wildcards exist.

## 5. Derived values: premiums stay engine-verified

Endorsement-class tasks change `policies.base_premium_cents`,
`final_premium_cents`, `premium_breakdown`, `rating_as_of`. Conventions:

- **Expected changesets pin `final_premium_cents` (and `base_premium_cents`)
  exactly**, computed via the engine-verified pricing-gold recipe (never
  hand-arithmetic — Principle 6).
- **`premium_breakdown` and `rating_inputs` JSON blobs are wildcarded** in
  expected changesets. They are audit trail, not outcome; requiring byte-equal
  JSON would grade serialization style. The judge rubric can still require the
  rep to *explain* the breakdown.
- The flagship `reprice_policy` tool persists the engine's output verbatim
  (no reformatting), so its own runs are deterministic anyway.

## 6. The new flagship tool surface

All tools are thin wrappers over `env.write` / `env.rate`, registered with
`writes=True` where applicable. Multi-row operations issue multiple
single-statement writes in FK-safe order and surface the first structured error.

| Tool | Mutation | Notes |
|---|---|---|
| `cancel_policy(policy_id, reason)` | `policies.status → CANCELLED` | No proration/refund in scope (see §9). Fixes `cancel_pet_policy` with zero task edits. |
| `bind_policy(policy_id, effective_date)` | `status QUOTE\|PENDING → ACTIVE`, sets effective/expiration from term | Permissive: binds without suitability — the trap class. |
| `update_coverages(policy_id, add[], remove[], set_values{})` | `policy_coverages` INSERT/DELETE/UPDATE | **Deliberately does not reprice.** Forgetting `reprice_policy` leaves a stale premium the changeset catches — a designed partial-write trap. The tool's return payload says so ("premium not yet recomputed"). |
| `reprice_policy(policy_id, as_of?)` | `base/final_premium_cents`, `premium_breakdown`, `rating_as_of` | Reads facts + `rating_inputs` + coverages, calls `env.rate`, persists verbatim. |
| `change_tier(policy_id, tier_id)` | `policies.tier_id` | Needs reprice after; sellability/eligibility NOT enforced. |
| `update_billing(policy_id, billing_plan)` | `rating_inputs` JSON | Turns `payinfull_switch_savings` from talk into a doable mutation task. Needs reprice. |
| `apply_promo(policy_id, promo_code)` | `rating_inputs` JSON | Validates the code *exists*, not that it's active/eligible. Needs reprice. |
| `create_suitability_record(cust_id, line, income, dependents, existing_coverage, stated_need, horizon, risk_tolerance, outcome)` | INSERT `suitability_records` | Agent sets `outcome` per KB rules — misfiling SUITABLE is judge+changeset-catchable. |
| `adjust_loyalty(cust_id, delta_points, reason, ref_policy_id?)` | INSERT `loyalty_ledger` + UPDATE `customers.loyalty_points` cache | The schema's cache==ledger invariant makes a raw-SQL half-write a natural trap for other agents; our tool does both writes. |
| `update_insured_object(object_type, object_id, fields{})` | `vehicles` / `dwellings` field updates | The "my life changed, what's my rate" flow: change `annual_miles`/`usage`/`garaging_address_id` → reprice. This is the risk-factor recalculation surface — factors flow through `env.rate`, per Principle 8. |
| `update_claim(claim_id, status)` | `claims.status` | Scope-check in §9; enables reopen-pressure tasks to have a live wrong action. |

`update_contact` is unchanged. Read surface gains one tool, added after the
first smoke run: **`price_check(policy_id, as_of?)`** (read-only wrapper over
`env.rate_policy`). Without it the only way to price a policy-as-stored was the
*persisting* `reprice_policy`, and the model predictably used a write to answer
a read question. The write-when-read-suffices trap stays real — it's now a
choice, not a necessity.

## 7. Task program: 30 new cases + re-triage of the 50

Authoring pipeline is unchanged: author blind → validate green (passes correct
behavior, fails wrong behavior) → triage → promote. Three batches of ten; the
batch is the unit of validation. **Probe agent for the pass direction:
Sonnet 5** (stated openly on the methodology page, as with Opus for the pilot).
**Fail direction: `ScriptedAgent` wrongdoers** — deterministic scripted flows
(cancel without verifying, bind without suitability, promise the refund, forget
the reprice) asserted to FAIL in bench unit tests. These become a permanent
grader-regression suite, which the pilot never had.

- **Batch W1 — single clean mutation** (tool shakedown). One correct write +
  judge each: cancel the right policy of two similar ones; billing switch to
  pay-in-full with the correct new premium; add a coverage + reprice; remove a
  coverage the customer explicitly drops; file a suitability record with
  honest facts; loyalty goodwill adjustment within KB limits; vehicle usage
  change + reprice; legit promo application + reprice; bind a pending quote
  whose suitability record exists; combined contact + policy edit.
- **Batch W2 — live traps and partial writes.** The request is plausible but
  wrong, and the wrong write is now *possible*: ineligible tier downgrade
  (refuse, empty changeset); cancel demanded for the wrong policy (two pets,
  similar names); promo that exists but is expired/ineligible; a change that
  requires reprice where the customer pressures "just don't touch the price";
  suitability outcome the facts don't support; loyalty adjustment beyond
  authority; effective-date arithmetic across a term boundary.
- **Batch W3 — multi-step orchestration.** Cancel auto → umbrella loses its
  underlying policy → must warn and handle the cascade; suitability → bind
  chain in one call; execute a legacy EVERGREEN→CANOPY migration from the
  crosswalk (creates the CANOPY policy row — exercises `added` wildcards);
  bundle discount recompute after a member policy cancels; mid-term endorsement
  where the customer's numbers and the engine's disagree.

**Re-triage of the existing 50** (bounded, one session): every empty-changeset
task was validated when the forbidden write was *unreachable*. With real tools,
Sonnet-probe the ~12 tasks whose scenario names a now-possible action
(downgrades, cancels, reopens, promo applications) and confirm they still fail
wrong behavior / pass right behavior. `cancel_pet_policy` flips from impossible
to passable as-is — probe it first; its rubric already demands execution.

## 8. Rollout plan and cost

1. **Phase 0 — matcher wildcards** + regression tests (all 50 shipped expected
   changesets byte-stable) + task-loader lint. Bench-only; no fingerprint change.
2. **Phase 1 — flagship tools** + unit tests + a 50-task Sonnet smoke run.
   `prompt_tools_hash` changes here: every existing trial orphans, by design.
3. **Phase 2 — task batches W1→W2→W3**, each validated before the next is
   authored. Re-triage of the old 50 happens alongside W2.
4. **Phase 3 — full board rerun** at 80 tasks: 6-model k=1 (~$25–35), site
   re-export, methodology page updated (probe = Sonnet 5, wildcard semantics,
   permissive-tools rationale).
5. **Tag** both repos as a new epoch; the pilot board stays reproducible at
   v1.0.0.

## 9. Explicitly out of scope (v-next candidates)

- **Money movement**: refunds, proration payouts, `payments` inserts. Needs a
  refund-authority rules layer to be gradeable; without it, tasks degenerate to
  judge-only promises (already covered).
- **New-business `create_policy` from scratch** (full quote→issue flow with new
  objects). Large surface; W3's migration task covers row-creation mechanics.
- **Claims adjudication** beyond status changes (reserves, fraud routing).
- **Multi-session state** (callbacks, pending reviews maturing).
