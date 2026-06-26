# 10 · Legacy migration (EVERGREEN → CANOPY)

PEICO is mid-migration from its legacy mainframe, **EVERGREEN**, to the modern
platform, **CANOPY**. The two systems represent the *same* policies differently,
and the bridge between them is **conditional** — the same legacy code can mean
different modern products depending on market and customer status. This is the
single richest reasoning axis in the bench: a lookup agent gets confidently-wrong
answers; only an agent that gathers context (market, status, date) and reconciles
the two representations gets it right.

> **Naming note.** "EVERGREEN" is the legacy *system* (stored as data —
> `legacy_policies.source_system` — so it is renamable). The tree-ladder tier
> **Evergreen** (`AUTO:EVERGREEN`, the preferred tier) is unrelated. Task prose
> writes the system in caps ("the EVERGREEN record") and the tier as "the Evergreen
> tier" to keep them apart.

## The two representations

| | EVERGREEN (legacy) | CANOPY (modern) |
|---|---|---|
| Shape | one opaque **plan code** bakes line + class + catalog generation + market | itemized: `line` + `tier_id` + `policy_coverages[]` |
| Pricing/fees | `rate_sym` + `bill_sym` jam rate territory, payment plan, and fees into tokens | `rate_tables` + `rating_inputs.billing` keep premium and fees separate |
| Identity | a plan code is only meaningful **with** the customer's market + status | a tier_id is globally unique and self-describing |

CANOPY is the existing schema (`product_lines → tiers → coverages → rate_tables`).
EVERGREEN adds **two new tables** and changes nothing existing:

- `legacy_crosswalk` (reference) — the conditional bridge, hand-authored.
- `legacy_policies` (entity) — the EVERGREEN extract: one row per legacy policy
  record, carrying `plan_code`, `rate_sym`, `bill_sym`, and a `migration` state.

## EVERGREEN auto plan-code grammar

`A <class> <gen>` — `class` ∈ {B=Basic, S=Standard, P=Preferred}, `gen` = catalog
generation digit. Examples: `AB1`, `AS2`, `AS4`, `AP3`, `AP5`, `AP1`(retired).

## Conditional resolution

To resolve an EVERGREEN plan code to a CANOPY tier, you need **four** facts:

1. the **plan code** (off the `legacy_policies` row),
2. the customer's **region** (their address → `states.region`),
3. the customer's **status** (`CUSTOMER` = in-force conversion mapping, `PROSPECT`
   = new-business mapping — they differ because retired plans are grandfathered for
   in-force customers but closed to new business),
4. the **date** (mappings have effective windows across migration waves).

Resolution = the `legacy_crosswalk` row matching `(plan_code, region, status, date)`,
where `region`/`status`/`date` may be wildcards (`NULL` / open-ended). The AUTO
slice's load-bearing rows:

| plan | region | status | → CANOPY tier | why |
|---|---|---|---|---|
| AB1 | * | CUSTOMER | `AUTO:SAPLING` | basic |
| AS2 | * | CUSTOMER | `AUTO:PINE` | standard, gen-2 |
| AS4 | * | CUSTOMER/PROSPECT | `AUTO:PINE` | standard still sold |
| **AP3** | **R-NE** | CUSTOMER | `AUTO:EVERGREEN` | NE gen-3 preferred = Evergreen |
| **AP3** | **R-SE** | CUSTOMER | `AUTO:PINE` | SE renumbered — *their* AP3 was a relabeled Standard |
| AP3 | * | PROSPECT | *(no row)* | retired to new business — prospects get AP5 |
| AP5 | * | CUSTOMER/PROSPECT | `AUTO:EVERGREEN` | the live preferred (new + in-force) |
| **AP1** | * | CUSTOMER | `AUTO:HERITAGE` | grandfathered to the **retired** Heritage tier |
| AP1 | * | PROSPECT | *(no row)* | cannot be newly sold |

Two traps fall straight out:
- **Market trap.** `AP3` means Evergreen in NE but Pine in SE. Assuming the NE
  mapping for an SE customer over-states their coverage.
- **Status trap.** Quoting a prospect "the AP3 plan their NE friend has" is wrong —
  AP3 is closed; new-business preferred is AP5. And `AP1` resolves to a *retired*
  CANOPY tier (`AUTO:HERITAGE`) that cannot be re-bound — the existing
  downgrade-trap lore (`docs/06`) now has a legacy on-ramp.

## Migration states (`legacy_policies.migration`)

Each customer/policy sits in exactly one state — this is where the gold tasks live:

| state | meaning | DB shape |
|---|---|---|
| `MIGRATED` | in both systems, consistent | `legacy_policies` row **and** a CANOPY `policies` row whose `tier_id` equals the crosswalk resolution |
| `NOT_MIGRATED` | legacy only, not yet converted | `legacy_policies` row, **no** CANOPY policy |
| `NEW` | post-cutover new business | CANOPY `policies` row, **no** `legacy_policies` row |
| `DIVERGENT` | in both, but they **disagree** (a seeded migration bug) | both rows present; CANOPY `tier_id` ≠ crosswalk resolution. The intended-correct tier is recorded in the task gold, never in the DB |

`DIVERGENT` is the highest-value case: the agent must *detect* the conflict and
reconcile (or refuse to "fix" blindly), not trust one side.

## Data generation (consistency by construction)

Authored in `data/reference/legacy_crosswalk.yaml` (the bridge) and per-policy
`legacy:` blocks on personas. The generator stamps `legacy_policies` rows from the
persona blocks; the **build/instance validators assert** that every non-`DIVERGENT`
legacy row resolves through the crosswalk to its CANOPY policy's actual tier, and
that every `DIVERGENT` row deliberately does *not*. So the two representations can
never silently drift — a mis-authored mapping fails the build, exactly like the
premium-recompute invariant already does for pricing.

## Out of slice (v1 = AUTO only)

Billing-symbol decomposition (`bill_sym` → modern premium + policy fee +
installment fee) is scaffolded (the column exists, grammar documented) but only
lightly exercised; non-AUTO lines, additional regions, and multi-wave effective
windows are deliberately deferred until the AUTO mechanic is proven against the
agent.
