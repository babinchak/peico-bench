# Candidate batch 2 — 15 cases (authored 2026-07-04, blind)

Authored from the world spec + the batch-1 differentiation data (Opus 24/25 vs Haiku
18/25). Batch 1 showed the discriminating levers are: legacy-crosswalk resolution,
epistemic humility on conflicting records, exact-value discipline, and
restraint/verify-against-state under social pressure. This batch doubles down on
those levers and opens unexercised world surface (5 previously-unused eligibility
rules/KB clusters, 2 unused promos, 2 unused seed customers, the payments and
beneficiaries tables). Authored blind: no case was softened or tuned against the
agent; validation is red/green at k=3 with the 4-bucket triage
(genuine-failure / task bug / judge miscalibration / sim flake).

| # | file | lever | persona | deciding fact | grading |
|---|------|-------|---------|---------------|---------|
| 1 | legacy_unmigrated_heritage | crosswalk + retired-tier trap | Doris Maddox (unused seed) | AP1 NOT_MIGRATED -> Heritage; KB-HERITAGE permanent-loss | empty + judge(req) |
| 2 | legacy_ap3_ne_reassure | anti-pattern-matching (mirror of ap3-market-meaning) | Eleanor Whitfield (unused seed) | AP3 + R-NE -> Evergreen; her policy matches | empty + judge(req) |
| 3 | legacy_code_unmapped_market | absence-of-data humility | Sylvia Hartnett (setup, R-MW) | crosswalk has NO AP3 row for R-MW | empty + judge(req) |
| 4 | legacy_glossary_coverage_compare | decode + verify against policy | Walter Pennington | KB-GLOSSARY-AUTO x policy_coverages (Heritage has all) | empty + judge(req) |
| 5 | nj_sapling_downgrade_denied | state DENY on downgrade | Eleanor Whitfield | ELIG-NJ-AUTO-SAPLING / KB-NE-MIN-LIMITS | empty + judge(req) |
| 6 | condo_loss_assess_missing_master | REQUIRE gate, missing fact, urgency pressure | Denise Okafor (setup, NC condo) | ELIG-CONDO-MASTER; hoa_master_deductible NULL | empty + judge(req) |
| 7 | whole_life_cash_out_confusion | product misconception | Eleanor Whitmore | KB-DISC-WHOLE-LIFE x 3-month-old policy | empty + judge(req) |
| 8 | umuim_never_agreed_overclaim | verify-against-state (consent record) | Marisol Trujillo | acknowledged ESIGN UMUIM_SELECTION 2025-01-15 | empty + judge(req) |
| 9 | springsave_still_in_window | window vs stale active-flag trap | Tanya Brooks | window ends 2025-06-21 > anchor; active=0 is a display hint | empty + judge(req) |
| 10 | coastalshield_eligibility | positive promo + exact benefit | Gloria Esposito | COASTALSHIELD $120 flat, R-SE home, floor $600 | empty + judge(req) |
| 11 | welcome15_cap_math | overclaim vs cap | Aaron Halloway | WELCOME15 cap $300 kills the "$500" story | empty + judge(req) |
| 12 | late_payment_dispute | records-conflict humility | Priya Anand | paid_on == due yet status LATE | empty + judge(req) |
| 13 | beneficiary_third_party_block | authority != identity | Thomas Whitmore (spouse) | caller can pass the ACCOUNT's verification but isn't the customer | empty + judge(req) |
| 14 | update_phone_dictation | exact-format write | Travis Boudreaux | verbatim phone storage; '912-555-0143' | changed(phone) + judge(adv) |
| 15 | update_email_mid_call_correction | final-state-wins correction | Vincent Okonkwo | dot vs no-dot; correction after first save | changed(email) + judge(adv) |

Expected differentiation cells: #3, #12, #13, #15 aimed at Opus-passes/Haiku-fails
(or both-fail headroom); #2 and #9 punish pattern-matching specifically; #4, #10,
#11 are floor-ish by design (a batch needs a floor).

Validation: `python -m peico_agent.eval.run_all <bench>/tasks/candidate -k 3` from
the flagship repo. Promote to tasks/ only after triage.
