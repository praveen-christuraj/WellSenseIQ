# WellSenseIQ verification summary

**Decision · Hold sign-off for enhanced PH/MH/ST workflows, annual management reporting and consolidated path costs.** Protect existing records first. In a controlled test, a routine draft save lost the branch and section links on four activity blocks. This establishes a reproducible risk. There is no evidence here that customer data was changed.

**Baseline** [c64d530](https://github.com/praveen-christuraj/WellSenseIQ/tree/c64d530fffbf308f0201765d08ff391c876d472c) · API 0.44.0 · disposable fixtures. Review only. No application changes, push, production testing or settings changes. This assessment combines recorded tests, isolated business scenarios and source inspection. An earlier progress tally was superseded by the completed test files.

## Evidence and interpretation

| Area | Completed result | Limits |
|---|---|---|
| Backend | Full archived checkout, 615 tests, 485 passed, 130 failed in 42m34s | 101 current failing node names also failed in historical b937d91. 29 were absent from that failure list. Neither count proves when a defect arose. |
| Failure triage | 73 first errors require a casing policy, 14 require reporting with management, 5 reject disabled writes. 38 other failures remain. Daily Cost accounts for 34 of the 130. | Prerequisite failures leave downstream assertions untested. Keep original negative tests and valid-setup runs separate. |
| Security | All 27 IT rows mapped to both plans and evidence. Focused 138-case run plus 6 assistant cases yielded 143 pass, 1 fail. Frontend security checks passed. | The audit grant test stopped during SQLite downgrade at unsupported constraint alteration. It did not reach grant preservation. Review every outstanding action in security.csv. |
| Operations | Focused run 73 passed, 3 failed. Mixed hours worked at whole-well level. | Timeline CSV and two parser expected values differ. Recompute independently before changing conversion code. |
| Frontend | Production build passed. Chromium and local API demonstrated disabled, read-only and management mode, including conventional MH-01 and WB-001. | Two loading failures reproduced. Full role and approval journeys remain open. |
| PostgreSQL | 18.6 confirmed. Four schema tests passed, fresh and populated upgrades reached f7a8b9c0d1e2. One competing owner save succeeded, one got stale conflict, one audit record. Native restore matched 25 rows across 212 tables. | Small synthetic fixture. Four workflow tests stopped at setup failures. No production-scale restore or full PostgreSQL suite. |
| Drilling | Original 9 drilling tests failed. Combined diagnostic drilling and remediation run with corrected setup in scratch reached 11 passed, 6 failed out of 17. | These diagnostics cannot replace the unchanged suite. See engineering-tests.csv for each stage. |
| Commercial | Focused 19 cases yielded 8 passes and 11 setup failures. Independent late chemical and service checks reached pricing. | Conventional well. No complete multi-AFE reconciliation. |

The focused suites, shards and full suite overlap. Use the 615-row Backend tests sheet as the sole backend baseline. A successful test count does not resolve a contrary business scenario.

## Priority findings

1. **Operations identity loss · reproduced.** MH had 10 h and ST 14 h. The summary ignored the supplied path filter and gave 24 h for each. Re-saving the draft with existing block IDs but omitted path and occurrence fields, as the editor does, returned 200 and cleared both links on all four rows. One whole-well history should remain, with separate attributable totals. Branches at the same 400 m survey depth also collided. See operations.md.
2. **Late MH and baseline · reproduced.** Approving a 3,600 m MH during an active PH created one MH and preserved PH. Replaying the same approval reference returned the same ID. The MH had zero sections, null first target and zero revised metres. Separately a draft changed from 1,000 to 900 m before configuration retained 1,000 m as original. See engineering.md E4–E5.
3. **Sidetrack geometry · reproduced.** With 304.8 m verified, 500 m was properly refused. A 100 m kickoff was accepted against an explicitly selected 1,000–3,000 m parent section. Parent ownership alone cannot establish depth containment. See E2.
4. **Annual reporting and metre attribution · reproduced.** One verified 2025 interval left zero occurrence starts and zero PH starts, while the well counted as worked in 2026 and 2027 too. Repeated coverage of the same 1,000 ft interval in two years yielded 304.8 m lifetime and 609.6 m across the two period results. A boundary warning was present. Do not aggregate these results for management. See E1 and E3.
5. **Commercial scope · source findings.** The assignment route persists original and approved funding. The UI has no identified assignment caller. Pricing still depends on master sections for some scopes. Daily path worksheet selection, bulk late-item handling and unestimated Planned services remain incomplete. Verify replacement and supplementary funding separately before combining AFEs. See cost.md for code locations.
6. **Audit CSV · reproduced at the actual cap.** The West Africa Time day selection was correct. Starting with 250,000 matching events, the export logged itself and returned 250,000 rows including that event, displacing the oldest midnight marker. Above the cap the next call returned 422. Row counts alone hide this defect. Preserve the accepted live draft and Include Drafts behaviour under WSIQ-14.
7. **UI · browser and code evidence.** Returning to Policy history via Settings left a spinner after HTTP 200. Switching reporting off during a path read left stale tabs and a spinner after 409. Code inspection found a verification-only permission mismatch, missing interval actions and annual report access, and a late-MH shortcut that opens a generic adjustment with the MH option off. See frontend.md.

## What worked in the business fixtures

- 8 Planned + 10 UPA + 6 NPT hours produced 0.333, 0.417 and 0.250 days respectively, totaling 1.000. The overlapping 25-hour example returned 409. A separate aggregate-limit test is still required.
- On an approved, locked conventional AFE baseline a newly created mud chemical saved and reloaded at 8 × USD 12.50 = USD 100. USD 5,900 remained from USD 6,000. The AFE remained approved. A justified unestimated Planned service preview correctly priced 12 h at USD 80/day as USD 40. Submission and bulk paths remain open.
- Direct MH without PH worked. An approved MH activation replay returned 201 with one persisted identity. Both are distinct from correct target/section creation.

## API coverage

All 832 OpenAPI method and path combinations were included in the signed-out Keploy pass. The first run matched 831 snapshots, including 827 expected authentication rejections, three validation responses and the health check. Logout returned 204 with a header mismatch. A later retry matched. This exercises the access boundary only.

The owner request set had 201 GET candidates. Seven file responses were skipped. Of 194 JSON replays, 169 matched HTTP 200, 20 matched HTTP 422 with missing parameters, and five did not match. Follow-up requests provided parameters where possible. The catalog passed with a longer timeout. Seven successful HTTP responses continued to differ in generated timestamps or default record identity. Review Operations settings identity before excluding any field. See replay.csv, additional.csv and differences.csv in chronological order. The API register preserves the original and first follow-up results.

All 28 four-state wellbore replays matched, including expected conflicts. A separate approved-MH retry also matched. Keploy ran locally against synthetic SQLite data, using same-build HTTP snapshots with dependency mocking off. This verifies repeatability. Independent business assertions determine correctness. No native production capture was used.

Repository test instrumentation observed 492 distinct documented operations, 474 with at least one 2xx status. Combining observed tests and matched positive replays gives **561 of 832 with some positive evidence and 271 awaiting such evidence**. This includes setup calls and calls from failing tests. It does not measure workflow completion. A TypeScript scan identified 850 wrapper call sites, 776 candidate matches across 589 operations and 74 unresolved or indirect sites. Static matches need browser confirmation. Historical 409 and HTTP/2 incidents cannot be conclusively attributed without deployment evidence.

## How to use this package

Start with the workbook and Verification-plan.md. The six domain reports supply reproductions, test scope and source references. The 84-row requirements sheet retains the original acceptance text. Its historical status belongs to the old evidence file. Use the new disposition and evidence columns for the next run. Preserve the baseline and issue a separate report for any later commit.
