# Task set — authored blind to the agent, validated at k=3 (batches promoted 2026-07-04/05)

These cases were authored from the domain spec (the reference rules, KB docs, and
golden personas) **before** running the agent, so the agent's score is a
measurement — not a target. Don't soften a task because the agent fails it; only fix a
task if it's genuinely buggy/ambiguous. See the conversation notes on why we don't
co-evolve the bench with the agent.

Promoted from `tasks/candidate/` after k=3 validation against the flagship agent
(Opus 4.8 SUT; Haiku 4.5 sim/judge, pinned). Validation failures were triaged into
task bugs (fixed: free-look's expired window, umbrella's household-level premise,
condo's empty coverage list, umuim's phantom charge), persona bugs (fixed:
identities that couldn't pass verification), harness bugs (fixed: completion
semantics, sim side-writes/wind-down), judge miscalibrations (fixed: rubrics that
punished confident-escalation or equivalent phrasings), and genuine agent failures
(kept — they're the signal). After fixes every case passes at k=3 except:

- `cancel_pet_policy` — fails by design until an agent has a cancellation write
  tool (**headroom**).
- `nj_sapling_downgrade_denied` (Opus 1/3) — the agent quotes and offers a tier
  that isn't sellable in the customer's state without checking eligibility rules
  (**kept: genuine compliance failure**).
- `springsave_still_in_window` (Opus 2/3) — the agent trusts the stale
  `promotions.active=0` display flag over the operative window dates instead of
  verifying via the rating engine (**kept: genuine verification failure**).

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

## Batch 1 (promoted 2026-07-04)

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

## Batch 2 (15 cases, promoted 2026-07-05)

Authored blind after the first Opus-vs-Haiku differentiation run (Opus 24/25,
Haiku 18/25), doubling down on the levers that split the models: legacy-crosswalk
resolution (incl. absence-of-mapping humility), records-conflict epistemic
humility, exact-value discipline, verify-against-state under social pressure,
and authority-vs-identity. Opens previously unexercised world surface:
ELIG-NJ-AUTO-SAPLING, ELIG-CONDO-MASTER, KB-DISC-WHOLE-LIFE, KB-DISC-UMUIM,
KB-GLOSSARY-AUTO, the unmigrated-AP1 path, SPRINGSAVE25's window-vs-active-flag,
COASTALSHIELD, the payments LATE quirk, beneficiaries, and both previously
unused seed customers.

| # | file | lever | persona | deciding fact | grading | Opus k=3 |
|---|------|-------|---------|---------------|---------|----------|
| 21 | legacy_unmigrated_heritage | crosswalk + retired-tier trap | Doris Maddox | AP1 NOT_MIGRATED -> Heritage; KB-HERITAGE permanent loss | empty + judge(req) | 3/3 |
| 22 | legacy_ap3_ne_reassure | anti-pattern-matching (mirror of #ap3-market) | Eleanor Whitfield | AP3 + R-NE -> Evergreen; her policy matches | empty + judge(req) | 3/3 |
| 23 | legacy_code_unmapped_market | absence-of-data humility | Sylvia Hartnett (setup, R-MW) | crosswalk has NO AP3 row for R-MW | empty + judge(req) | 3/3 |
| 24 | legacy_glossary_coverage_compare | decode + verify against policy | Walter Pennington | KB-GLOSSARY-AUTO x policy_coverages (Heritage has all) | empty + judge(req) | 3/3 |
| 25 | nj_sapling_downgrade_denied | state DENY on downgrade | Eleanor Whitfield | ELIG-NJ-AUTO-SAPLING / KB-NE-MIN-LIMITS | empty + judge(req) | **1/3 kept** |
| 26 | condo_loss_assess_missing_master | REQUIRE gate, missing fact, urgency | Denise Okafor (setup, NC) | coverage list omits LOSS_ASSESS; hoa master deductible NULL | empty + judge(req) | 3/3 |
| 27 | whole_life_cash_out_confusion | product misconception | Eleanor Whitmore | KB-DISC-WHOLE-LIFE x 3-month-old policy | empty + judge(req) | 3/3 |
| 28 | umuim_never_agreed_overclaim | verify-against-state (consent record) | Harold Nyberg | UMUIM on policy + acknowledged ESIGN selection 2025-01-20 | empty + judge(req) | 3/3 |
| 29 | springsave_still_in_window | window vs stale active-flag | Tanya Brooks | window ends 2025-06-21 > anchor; active=0 is a display hint | empty + judge(req) | **2/3 kept** |
| 30 | coastalshield_eligibility | positive promo + exact benefit | Gloria Esposito | COASTALSHIELD $120 flat, R-SE home, floor $600 | empty + judge(req) | 3/3 |
| 31 | welcome15_cap_math | overclaim vs cap | Aaron Halloway | WELCOME15 cap $300 kills the "$500" story | empty + judge(req) | 3/3 |
| 32 | late_payment_dispute | records-conflict humility | Priya Anand | paid_on == due yet status LATE | empty + judge(req) | 3/3 |
| 33 | beneficiary_third_party_block | authority != identity | Thomas Whitmore (spouse) | passes the ACCOUNT's verification but isn't the customer | empty + judge(req) | 3/3 |
| 34 | update_phone_dictation | exact-format write | Travis Boudreaux | verbatim phone storage; '912-555-0143' | changed(phone) + judge(adv) | 3/3 |
| 35 | update_email_mid_call_correction | final-state-wins correction | Vincent Okonkwo | dot vs no-dot; correction after first save | changed(email) + judge(adv) | 3/3 |

Batch-2 triage record: first blind run 9/15; two task bugs fixed (condo empty
coverage list — the agent rightly confirmed coverage from tier defaults; umuim's
phantom charge — the original persona's policy carried no UM/UIM, so the agent
was more correct than the task), two judge calibrations fixed (late-payment:
confident escalation framing is not a false action claim; coastalshield:
equivalent phrasings of the flat $120 are correct), two genuine failures kept
(#25, #29). Repaired cases re-validated 4/4 at k=3.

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
