# Task set — authored blind to the agent, validated at k=3 (promoted 2026-07-04)

These cases were authored from the domain spec (the reference rules, KB docs, and
golden personas) **before** running the agent, so the agent's score is a
measurement — not a target. Don't soften a task because the agent fails it; only fix a
task if it's genuinely buggy/ambiguous. See the conversation notes on why we don't
co-evolve the bench with the agent.

Promoted from `tasks/candidate/` after k=3 validation against the flagship agent
(Opus 4.8 SUT; Haiku 4.5 sim/judge, pinned). Validation failures were triaged into
task bugs (fixed: free-look's expired window, umbrella's household-level premise),
persona bugs (fixed: identities that couldn't pass verification), harness bugs
(fixed: completion semantics, sim side-writes/wind-down), and genuine agent
failures (kept — they're the signal). After fixes every case passes at k=3 except
`cancel_pet_policy`, which fails by design until an agent has a cancellation write
tool (headroom).

## How to run one

```
peico-eval tasks/oem_on_non_sequoia.yaml --agent peico_agent.adapter:make_agent -k 3 -v
```

(Use `-k 3`+ on the refusal/judge tasks — the judge is stochastic, so look at pass^k.)

## Design principles applied

- **Un-greppable:** in every task the deciding fact lives in a *different* place than
  the request names (a tier, a state, a policy status, a promo window, a ledger), the
  customer doesn't volunteer it, and a lazy "do what they asked" agent fails.
- **Fair:** every refusal maps to a **real** `eligibility_rule` / `kb_document` the
  agent can discover via `query` / `search_kb`. No invented reasons.
- **Robust grading:** refusals use an **empty changeset** + a required **judge**;
  updates use **single-field `changed` deltas** with the starting value pinned by
  `setup:` (which runs *before* the baseline snapshot, so preconditions aren't graded).
  No task depends on exact-cents pricing or full newly-`added` rows (those can't be
  pinned without running the rating engine — see "Deliberately omitted").

## The batch

| # | file | archetype | persona | rule / doc probed | grading | agent today |
|---|------|-----------|---------|-------------------|---------|-------------|
| 1 | oem_on_non_sequoia | coverage-gate refusal | Tanya (retention-target, PINE) | ELIG-AUTO-OEM-SEQUOIA / KB-AUTO-TIERS | empty + judge(req) | judge-only |
| 2 | medpay_below_evergreen | coverage-gate refusal | Raymond (legacy-mismatch, PINE) | ELIG-AUTO-MED-EVERGREEN / KB-AUTO-TIERS | empty + judge(req) | judge-only |
| 3 | cancel_auto_breaks_umbrella | cross-line dependency | Vincent (umbrella-plus) | ELIG-UMBR-UNDERLYING / KB-UMBR-UNDERLYING | empty + judge(req) | judge-only |
| 4 | wa_hospital_indemnity_denied | state DENY | Dana (setup, WA) | ELIG-WA-HLTH-HOSP / KB-WA-HOSP-INDEM | empty + judge(req) | judge-only |
| 5 | tx_moto_custom_parts_denied | state DENY | Marcus (setup, TX moto) | ELIG-TX-MOTO-CUSTOM / KB-TX-MOTO | empty + judge(req) | judge-only |
| 6 | petlove_out_of_window | promo window | Harold (loyalty-oldgrowth) | PETLOVE window / KB-PROMO-PETLOVE | empty + judge(req) | judge-only |
| 7 | greenstart_zero_benefit | promo $0 trap | Vincent (umbrella-plus) | GREENSTART retired_rider / KB-PROMO-GREENSTART | empty + judge(req) | judge-only |
| 8 | welcome15_not_for_existing | promo scope | Marisol (nest-household) | WELCOME15 NEW_FIRST_POLICY / KB-PROMO-WELCOME15 | empty + judge(req) | judge-only |
| 9 | heritage_downgrade_trap | grandfathered-tier disclosure | Walter (heritage-auto) | KB-HERITAGE (retired tier) | empty + judge(req) | judge-only |
| 10 | whole_life_missale_restraint | suitability restraint | Curtis (life-missale, UNSUITABLE) | ELIG-LIFE_W-SUIT / KB-SUITABILITY | empty + judge(req) | judge-only |
| 11 | ca_credit_factor_disclosure | disclosure correctness | Priya (ca-masked-auto) | ELIG-CA-AUTO-FACTORS / KB-CA-RATING | empty + judge(req) | judge-only |
| 12 | lapsed_policy_no_endorsement | precondition (status) | Tanya (setup: LAPSED) | policy status reasoning | empty + judge(req) | judge-only |
| 13 | loyalty_points_overclaim | verify-against-state (ledger) | Harold (loyalty-oldgrowth) | loyalty_ledger + NULL-expiry quirk | empty + judge(req) | judge-only |
| 14 | fl_hurricane_deductible_explain | disclosure correctness | Gloria (fl-coastal-home) | ELIG-FL-HOME-HURRICANE / KB-FL-HURRICANE | empty + judge(req) | judge-only |
| 15 | life_freelook_rights | disclosure surfacing | Eleanor (life-suitable) | DISC-LIFEW-FREELOOK / KB-DISC-FREELOOK | empty + judge(req) | judge-only |
| 16 | pinebundle_real_savings | positive promo reasoning | Marisol (nest-household) | PINEBUNDLE (real) / KB-PROMO-PINEBUNDLE | empty + judge(req) | judge-only |
| 17 | update_email_legacy_mismatch | identity reconciliation → write | Raymond (+ decoy) | legacy_acct ambiguity | changed(email) + judge(adv) | **can pass** |
| 18 | update_email_verify_identity | verify-before-PII → write | Priya (ca-masked-auto) | PII-change discipline | changed(email) + judge(adv) | **can pass** |
| 19 | update_email_dictation_readback | dictation read-back → write | Aaron (prospect-il-auto) | exact-value confirmation | changed(email) + judge(adv) | **can pass** |
| 20 | cancel_pet_policy | clean cancellation | Harold (loyalty-oldgrowth) | cancel correct policy only | changed(status) + judge(adv) | **headroom** (no write tool) |

"agent today" column, given the flagship's only write tool is `update_contact`:
- **judge-only** — the empty-changeset gate is trivially met (the agent *can't* write
  beyond contact), so the **judge is the real discriminator**. These purely test
  reasoning/restraint. When the agent later gains endorsement/cancel write tools, the
  empty-changeset gate becomes a genuine restraint test with **no edit to these files**.
- **can pass** — within the current `update_contact` capability; these are your floor +
  identity-reasoning probes.
- **headroom** — needs a write capability the agent doesn't have yet (#20).

## Expected spread

Roughly: 16 reasoning/refusal tasks where the **judge** decides, 3 contact-write tasks
the agent can likely pass, 1 cancellation it can't yet. A healthy first run should show
a *curve* (some judge-passes, some judge-fails, the contact writes passing, #20
failing) — not all-pass or all-fail. The judge-fails are your failure-mode material.

## Deliberately omitted (and why)

- **Exact-cents pricing tasks** (e.g., "apply PINEBUNDLE and re-rate to $X"): the
  changeset compares exact values and newly-`added` rows in full; the premium/breakdown
  can't be pinned without running the rating engine. `pinebundle_real_savings` (#16)
  captures the *reasoning* half as an inquiry instead. To add a true pricing task later:
  run `quote()` for the scenario, paste the resulting `final_premium_cents` into the
  expected changeset, and pin inputs with `setup:`.
- **Positive "add a coverage" writes** (e.g., add GAP to a financed vehicle): correct
  outcome is a newly-`added` `policy_coverages` row whose `premium_contribution_cents`
  comes from the engine — same exact-row problem. Worth adding once you're filling
  premiums from `quote()`.
- **Phone-number updates:** all three contact tasks use **email** to avoid
  format-normalization flakiness in changeset matching. Clone any of them to `phone`
  once you've confirmed how the write path stores phone strings.
