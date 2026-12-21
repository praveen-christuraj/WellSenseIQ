# Engineering verification · c64d530

## Release decision

Hold certification of annual management counts, branch geometry and period metre totals. Existing operational history should be retained. Resolve the evidence rules before backfilling missing starts, tying old section identities to a branch, or publishing historical totals.

## Method

Executed isolated FastAPI requests via TestClient on fresh SQLite metadata, synthetic users and wells. No live business data. Fixtures create real section, phase, rig and block masters, persist the well, save configuration, mark the plan Configured and transition its PH to Active. These runs do not certify migration, simultaneous writes, browser behavior or PostgreSQL. Requirements are in docs/reviews/drilling-paths/IMPLEMENTATION-PLAN.md §§4.7 and 7 and remediation/FIX-PLAN.md F09–F13 and F25. All app paths below are relative to backend.

## Reproduced findings

**E1 · High · F25 / A19 · annual register.** Created one PH with intervals planned at 0–1,000 and 1,000–3,000 metres. Recorded a 0–1,000 ft new-hole advance effective 1 May 2025 on the first permanent occurrence and verified it. Meterage returned 304.800 m. Both section records remained planned with null verified starts. GET /api/v1/rig-well/wellbore-annual gave these results before any other interval was entered.

| Year | Wells worked | WB starts | PH starts |
|---|---:|---:|---:|
| 2024 | 0 | 0 | 0 |
| 2025 | 1 | 0 | 0 |
| 2026 | 1 | 0 | 0 |
| 2027 | 1 | 0 | 0 |

The single verified activity should produce an attributable 2025 physical start or an explicit unresolved record. It cannot justify drilling activity in 2027. In app/services/drilling_paths.py:1999–2145 the interval query has an upper bound only. No application writer to verified_start_at or verified_finish_at was found. Distinguish a verified activity date from the approval timestamp. Create auditable occurrence milestones, handle corrections and derive activity from measured events within both WAT limits. Keep unverified, inherited, cancelled-before-start and nonqualifying records out of certified totals.

**E2 · High · F12 · incorrect tie-in.** Used a separate well with the same PH geometry and 304.8 m verified. The ST decision API correctly rejected 500 m with 422 and accepted 100 m linked to the first section as ST-01. It also accepted 100 m explicitly linked to section 2 (1,000–3,000 m), creating ST-02 with 201. The explicit branch at app/services/drilling_paths.py:901–949 checks parent membership but skips containment. Resolve eligible sections from the authoritative geometry at the decision and constrain explicit selection to that set. Test interior, shared boundary, gap, mismatched occurrence, approval date and multiple sibling decisions. Keep incident location distinct from kick-off.

**E3 · High · F13 · new metres counted twice across years.** After the E1 observation, entered and verified a second record with the same 0–1,000 ft span on the same section, effective 1 May 2024. Lifetime remained 304.8 m. GET meterage with period_from and period_to covering each calendar year returned work_in_period_new_m of 304.8 m for 2024 and 304.8 m for 2025. The 2025 response also flagged missing_boundary_split. The combined 609.6 m exceeds lifetime new hole. In app/services/drilling_meterage.py:923–947, period candidates are selected before interval union without removing earlier credited footage. Resolve chronological coverage per branch before filtering by WAT window. Withhold unresolved increments, then verify nonoverlapping period totals reconcile to lifetime after late entries and corrections.

## Further code findings requiring verification

- The annual register includes completion spud in drilling spuds, counts a completed section as a completed drilling well and uses UTC boundaries. The cohort denominator always returns null. Use first verified drilling spud, true well drilling end and a separate completion scope. Recheck a December/January crossover and a completion-only case. The frontend annual API helper in frontend/src/lib/drillingPaths.ts:250 has no caller in frontend/src.
- In app/services/drilling_meterage.py:585–617, 887–904 the as-of cutoff is supplied to actual evidence, while planned ranges come from current WellSection rows. Establish approved, pending and void history by version before using historic variances.

## Additional confirmed engineering discrepancies

**E4 · High · F13 · original metre baseline.** Created an MH draft at 1,000 m. Re-saved the same section instance at 900 m before the first Configured transition. That transition succeeded (200), but the metre rollup reported original 1,000 and revised 900. F13 explicitly requires 900 as original. app/services/drilling_paths.py:382–385, 490–513 freezes original ranges on the first configuration save. Separate draft identity allocation from the first authoritative snapshot. Preserve older ambiguous baselines until reviewed.

**E5 · High · F09/F11/F13 · late MH.** Used the repository's _approved_mh_revision payload (tests/test_drilling_paths.py:181–215) on the active two-section PH. A different approver authorized MH with proposed rows 0–1,000 and 1,000–3,600 m. Approval created a single planned MH. The PH remained active with its two sections. Two same-revision POST retries returned 201 and the same identity, matching idempotent creation. However, immediately after approval and after retry, MH had zero sections, a null first-authorized target and revised new metres of zero. Well original and revised totals both remained 3,000 m. The payload lacks durable new-branch identifiers. Accepting this approval leaves target and section lineage unresolved. app/services/sow_adjustment.py:904–940 creates the path. app/services/drilling_meterage.py:585–617, 671–713 reads linked ranges or a fallback target. Resolve proposed path roles, occurrence IDs and work classification in the approval transaction or refuse ambiguous approval with an actionable validation message. Do not treat all 3,600 metres as new drilling by default. Reconcile MH new-hole versus enlargement and untouched PH ranges explicitly.

## Distinguishing test drift from application findings

1. Ran backend/tests/test_drilling_paths.py unchanged. All 9 failed before completing the intended assertions. Seven requests attempted writes-only enablement and received 422. Two attempted enhanced configuration with writes disabled and received 409. Those failures alone do not prove nine functional defects.
2. In temporary copies of test_drilling_paths.py and test_remediation_r311.py, changed enablement to include reporting and explicitly selected read-only for the original read scenarios. Four passed and thirteen failed. Eight failures attempted advances on a planned PH, two attempted enhanced configuration without write access, one expected the drilling evidence check before lifecycle validation and two expected 409 on a same-revision idempotent replay.
3. For deeper checks, enabled management before enhanced configuration, reverted to read-only for the read-only assertions and activated the PH through its real transition endpoint in the shared PH fixtures. Application source and test assertions were unchanged. Scratch results are diagnostic and must remain separate from checked-in test results.

With these lifecycle setup changes, 11 of 17 passed and 6 failed. A23, A25, exact conversion, repeated-footage union, protected occurrence identities, pending proposals and several correction scenarios passed. A24 and F09 still expect duplicate rejection on same-revision replay. A05 tries to record an advance before activating ST. A30/A32 and F06 use their own planned paths without activating them. A31 requests historical evidence five minutes before supersession while verification occurred only moments earlier, so it receives zero instead of 150. Use deterministic verification and supersession times and test cutoffs both before and after verification. Keep negative cases covering disabled reporting, disabled writes and invalid lifecycle transitions. None of these scratch passes supersedes E1–E5.

See engineering-tests.csv for the diagnostic progression and engineering-observations.txt for sanitized response excerpts. The separate suite label distinguishes the eight remediation tests from the nine original drilling tests run in this lane.
