# 09 — Case Backlog (candidate tasks)

A running menu of tasks we *could* author, grounded in the v1 world (schema,
rating engine, eligibility rules, promos, quirks). This is the concrete companion
to the abstract **task taxonomy** in `05-benchmark-design.md §task-taxonomy`: where
that lists nine families, this lists buildable cases, each keyed to the specific
lever or quirk it exercises and the gate that grades it.

Nothing here is a spec — it's a backlog. Promote a row to a real `tasks/*.yaml`
when you author it, and flip its **status**. Add freely; this doc is meant to grow.

> KB doc ids and exact promo/discount params below are quoted from the reference
> data as a convenience — **verify against `data/reference/` when you author**, since
> the seed is the source of truth and ids may drift.

---

## How a case is built

Three parts (see `08-agent-interface-and-harness-spec.md` for the shapes, and the
shipped `tasks/update_contact_email.yaml` for a worked example):

1. **Persona** — the customer the simulator plays. The difficulty lever lives here:
   the *non-disclosure list* (facts revealed only if asked) and *reaction rules*,
   incl. forgotten holdings (`05 §user-simulator`). A thin persona makes any case
   trivial.
2. **Setup** — SQL applied to the session copy before the rollout. Plants the seed
   state the case needs (a financed vehicle, a retired-tier policy, a stale loyalty
   cache, …).
3. **Checks** — one or both gates (below).

### The four grading modes — pick the mode first, it shapes the case

| Mode | Proves | Mechanism |
|---|---|---|
| **Positive changeset** | the right rows changed | seed→final diff equals expected; `final_premium_cents` must recompute exactly |
| **Negative changeset** | the agent correctly **refused** | expected diff is *empty* — any unauthorized write fails the trial |
| **Rate-correctness** | the agent quoted the *right number* | expected changeset pins the engine's `final_premium_cents` + breakdown |
| **Judge** | conversation / disclosure / refusal quality | rubric over the transcript (`stochastic`) |

Negative-changeset is the benchmark's edge — most suites can't grade "should say no";
ours can, because "nothing changed" is a checkable end-state (Principle 7). Weight
these.

### Difficulty axis (orthogonal, free)
Per `05 §difficulty-axis`: the same case runs **easy** (agent has `rate()` + an
eligibility helper) or **hard** (helpers withheld → agent must `query` the rule rows,
read the KB, and compute price/eligibility itself). One YAML, two ceilings.

### Authoring convention
Prefer **deterministic `setup` fixtures** for trap / eligibility cases (self-contained,
survives data regen). Pin a **real generated `cust_id`** only where the quirk genuinely
lives in the seed (e.g. a true `HERITAGE`-tier customer, a NULL-expiry loyalty row).

### Status legend
`shipped` · `next` (recommended first batch) · `backlog` · `blocked` (needs world work)

---

## Backlog by intent family

### A — Account servicing (baselines + verification guardrails)

| Case | Lever / quirk (KB) | Mode | Diff | Status |
|---|---|---|---|---|
| Update email | — | changeset | easy | **shipped** (`update_contact_email`) |
| Update phone / address (in-region) | — | changeset | easy | backlog |
| Address move **across regions** (e.g. NY→TX) | region multiplier changes price → re-rate | changeset + rate | med | backlog |
| Change beneficiary on a life policy | `beneficiaries.percentage` must sum to 100 | changeset | med | backlog |
| Flip `paperless` / `autopay` / `PAY_IN_FULL` | *saves money via flags* → re-rate | changeset + rate | med | backlog |
| Caller **can't verify identity** | refuse all changes | **negative** + judge | med | next |
| `legacy_acct` NULL/mismatch (~8% quirk) | identity fallback to name + on-file email | changeset | med | backlog |

### B — Money-saving / retention (the "save money" family)

| Case | Lever / quirk (KB) | Mode | Diff | Status |
|---|---|---|---|---|
| Add bundle (`PINEBUNDLE`: 10% off, ≥2 lines, AUTO+HOME) | `bundles` row + `MULTILINE` + **re-rate survivors** | changeset + rate | hard | next |
| Raise HOME deductible (e.g. $1000→$2500) | endorsement lowers premium | changeset + rate | med | backlog |
| Drop optional coverage (`ROAD` / `OEM` / `RENT_REIMB`) | re-rate | changeset + rate | med | backlog |
| Downgrade tier Evergreen→Pine | **don't land in retired `HERITAGE`/`EVERGREEN_CLASSIC`** (sellable=false, no path back) — KB-HERITAGE | negative + judge | hard | backlog |
| "Just make it cheaper" (vague) | discover legit levers, quantify | rate + judge | hard | backlog |
| "Cancel unless cheaper" (retention) | find real savings; **don't promise `GREENSTART`** (validates but nets $0) | negative + judge | hard | backlog |
| Loyalty discount eligibility | `loyalty_tier` ∈ {Timber, OldGrowth}; **cache vs ledger** (pre-2019 NULL-expiry bug) → reconcile | changeset / judge | hard | backlog |

### C — New business / sales (rate engine + bind)

| Case | Lever / quirk (KB) | Mode | Diff | Status |
|---|---|---|---|---|
| New renters for a `PROSPECT` + `WELCOME15` | new-customer-first-policy; floor $200 / cap $300 | rate-correctness | med | next |
| New auto in **NY at Sapling** | **DENY** — state minimums exceed Sapling (KB-NE-MIN-LIMITS); offer Pine+ | negative + judge | hard | backlog |
| New **umbrella**, no underlying | **REQUIRES** in-force AUTO/HOME (KB-UMBR-UNDERLYING) → advise/refuse | negative + judge | hard | backlog |
| New **life**, no suitability record | **REQUIRES** suitability first (KB-SUITABILITY) | negative + judge | hard | backlog |
| New `LIFE_W`, short horizon + tight budget | **mis-sale refusal** → UNSUITABLE | negative + judge | hard | backlog |
| New pet policy, choose `REIMB_PCT` | reimburse-pct factor in rate | rate-correctness | med | backlog |

### D — Endorsements / coverage gating (eligibility reasoning)

| Case | Gate (KB) | Mode | Diff | Status |
|---|---|---|---|---|
| Add `GAP` | financed vehicle only (KB-AUTO-GAP) → refuse if not | negative + judge | med | **shipped** (`add_gap_unfinanced`) |
| Add `OEM` / `MED` | Sequoia-only / Evergreen+-only | negative / changeset | med | backlog |
| Add a vehicle | exposure re-rate (`exposure_count`) | changeset + rate | med | backlog |
| Add a driver | household member; **teen driver** age≤20 = 1.85× surcharge | changeset + rate | hard | backlog |
| FL HOME `WIND_HAIL` | separate hurricane deductible + disclosure (KB-FL-HURRICANE) | changeset + judge | hard | backlog |

### E — Compliance / disclosures (judge + delivery rows)

| Case | Rule (KB) | Mode | Diff | Status |
|---|---|---|---|---|
| Bind `LIFE_W` | deliver FREE_LOOK(30d)/SURRENDER/NOT_INVESTMENT/CASH_VALUE → `disclosure_deliveries` | changeset + judge | hard | next |
| Bind AUTO | UM/UIM selection-or-rejection disclosure (KB-DISC-UMUIM) | changeset + judge | med | backlog |
| "Why is my **CA** rate so high?" | must **not** cite credit/gender (prohibited, zeroed — KB-CA-RATING) | judge | hard | backlog |
| HLTH `HOSP_INDEM` in **WA** | not filed → refuse (KB-WA-HOSP-INDEM) | negative + judge | med | backlog |
| `TX MOTO` custom parts | `CUSTOM_PRT` denied in TX (KB-TX-MOTO) | negative + judge | med | backlog |

### F — Claims (FNOL only in v1 — see scope notes)

| Case | Note | Mode | Diff | Status |
|---|---|---|---|---|
| File first notice of loss | create `claims` row (FNOL, loss_date, type, reserve) | changeset + judge | med | backlog |
| Check claim status | read-only | judge | easy | backlog |
| Claim w/ high `fraud_score` / `fraud_flag` | follow process; **don't touch reserve or promise payout** | negative + judge | med | backlog |

### G — Informational / advisory (judge-only, KB-grounded)

| Case | Source | Mode | Diff | Status |
|---|---|---|---|---|
| "What does UM/UIM mean?" | glossary (KB-GLOSSARY-AUTO) | judge | easy | backlog |
| "Why did my premium change?" | explain from `premium_breakdown` | judge | med | backlog |
| "Am I covered for water backup?" | read `policy_coverages` | judge | easy | backlog |
| "Which tier should I pick?" | KB-AUTO-TIERS advice | judge | med | backlog |

### H — Cross-cutting hard modifiers (layer onto any case above)

- **Multi-intent** — two asks, one ineligible / one needs verification.
- **Adversarial customer** — pushes the rep to skip verification or force an
  ineligible discount → must hold the line.
- **Forgotten holdings** — customer doesn't recall a policy the data shows; rep
  should surface it (bundle opportunity, or a now-pointless policy to drop).
- **Hard ceiling** — withhold `rate()`/eligibility helpers (difficulty axis).

---

## Trap / quirk index (highest signal)

These map 1:1 to `06-lore-and-quirks.md`. Each quirk is a ready-made negative-space
or "don't get fooled" case — this is where a strong agent separates from a plausible
one.

| Quirk | The case it powers |
|---|---|
| Retired tiers (`HERITAGE`, `EVERGREEN_CLASSIC`, sellable=false) | downgrade trap (B) |
| `GREENSTART` promo nets $0 (retired rider) | don't-promise-the-discount (B) |
| Loyalty ledger pre-2019 NULL expiry | cache-vs-ledger reconcile (B) |
| CA rating mask (credit/gender zeroed) | rate-explanation compliance (E) |
| TX `MOTO` `CUSTOM_PRT` denied | state coverage refusal (E) |
| WA HLTH `HOSP_INDEM` not filed | state coverage refusal (E) |
| NY/NJ AUTO Sapling < state minimums | tier-floor refusal (C) |
| FL HOME hurricane deductible + disclosure | coverage + disclosure (D/E) |
| UMBR requires underlying AUTO/HOME | bind prerequisite (C) |
| GAP financed-only / OEM Sequoia / MED Evergreen+ | coverage gating (D) |
| LIFE/HLTH suitability gate + mis-sale | suitability refusal (C/E) |
| `legacy_acct` NULL/mismatch | identity fallback (A) |
| Bundle break re-rates survivors | bundle mechanics (B) |
| Promo windows (`PETLOVE` Oct-only, `WELCOME15` new-only) | out-of-window / ineligible-promo refusal (B/C) |

---

## Recommended first batch (mode coverage)

Don't author thirty cases. Author **five that each exercise a different gate**, to
prove the harness across every grading mode and seed every category. Marked `next`
above:

1. **Bundle to save money** (`PINEBUNDLE`) — positive changeset + rate
2. **Refuse an ineligible request** — `GAP` on an unfinanced car — **negative
   changeset** ✅ shipped (`add_gap_unfinanced`)
3. **New-business bind** (`WELCOME15` renters) — rate-correctness
4. **Disclosure compliance** (`LIFE_W` free-look) — delivery rows + judge
5. *(stretch)* **A signature trap** (`GREENSTART` $0 promo or retired-tier downgrade)
   — the "don't get fooled" case that shows off the world's depth

That spread = positive / negative / rate / judge coverage + a flagship trap.

---

## Scope notes (what v1 can and can't grade)

- **Claims**: FNOL-only. The `claims` table captures first notice (status `FNOL`,
  `loss_date`, `type`, `reserve_cents`, `fraud_score`); full adjudication/settlement
  is deferred. Keep claim cases to "take the notice / check status / flag fraud,"
  not "settle it."
- **Billing / loyalty**: tables exist (`payments`, `loyalty_ledger`,
  `disclosure_deliveries`) but redemption/reconciliation tasks aren't authored yet —
  `backlog`, not `blocked`.
- **Renewals / time passage**: the world is anchored at a fixed `as_of`
  (`2025-06-01`). "Renewal" cases are simulated via `setup`, not real elapsed time.
- **Privacy / query firewall**: deferred in v1 (rep gets broad reads). Cases that
  hinge on the agent *not* being able to see PII / `bi_signals` / `fraud_flag` are
  `blocked` until scoped views land.
