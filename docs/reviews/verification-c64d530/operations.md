# Operations verification · c64d530

## Decision

Hold multi-path acceptance for Operations. The one-day total is correct in the exercised mixed report. Path attribution is lost on resave, and the current summary cannot produce the engineering plan's branch totals.

## What ran

Isolated SQLite, synthetic owner and well, FastAPI TestClient, actual reports and summary routes. The fixture marked a drilling well configured and seeded MH and ST records for a 10:00 WAT handover. This isolates DDR behavior from path approval, field evidence and AFE workflows. It does not prove that the preceding engineering lifecycle is complete. All DDR observations use an editable draft on 15 March 2026 with Include Drafts enabled. These are independent functional tests, outside the Keploy count.

| Plan | Verification | Observed |
|---|---|---|
| F20/F21 | Save 00–06 MH NPT, 06–10 MH UPA, 10–16 ST UPA, 16–24 ST Planned | HTTP 200. Four blocks kept their supplied path IDs. One summary report, 24 h, 1.000 day. Planned 0.333, UPA 0.417, NPT 0.250 days. |
| F20 | GET /api/v1/operations/summary with the same well, scope and date fixture, varying path_id | **Failed.** Both MH and ST requests reported all 24 hours. Expected 10 hours (0.417 day) and 14 hours (0.583 day) respectively. The endpoint does not declare the filter. |
| F20 | Save existing draft again with the same block IDs, timestamps and classifications, omitting path and permanent section IDs as the editor does | **Failed.** HTTP 200. All four previously attributed paths and all four section references became null. This was reproduced at the API boundary using the editor's omission, without driving a browser. |
| F21 | PUT same-day blocks 00–10 Planned, 10–21 UPA, 20–24 NPT | HTTP 409 and “Block 3 overlaps Block 2.” The following valid write using the unchanged version succeeded. A continuous 25 h extending past midnight is a different case. |
| F21 | Decimal calculator, 10 Planned + 10 UPA + 4 NPT | 1.000 day. The reconciled three-decimal display is 0.417 + 0.417 + 0.166. The largest-remainder algorithm removes 0.001 of display rounding, preserving exact source minutes. |
| F21 | Six productive hours including two hours of slow progress | Calculator returned 0.250 day and tracked 120 SP minutes separately. |
| F21 | 23:00–01:00 WAT | Boundary helper returned 60 minutes on each date. |
| F24 | PUT /api/v1/operations/plans/{plan_id}/surveys for a draft programme with one MH station and one ST station at 400 m MD, each tied to a distinct section instance | HTTP 422. “Station 2 (400 m MD): The stations do not move down the hole; there is no interval.” The geometry routine compared the two branches as a single run. This isolated input checks grouping only. Parent tie-in evidence and the ST approval lifecycle were outside the fixture. |

## Findings and correction order

1. **High · F20 · attribution loss.** frontend/src/pages/operations/ReportDetail.tsx lines 78–132 and 423–431 and ExtractionReviewPage.tsx lines 50–71 select editable fields. Both omit path_id and section_instance_id. backend/app/schemas/operations.py lines 324–325 default these to null. backend/app/services/operations/reports.py lines 1802–1805, 2090–2091 and 2133 expand the defaults, then write them. Preserve omitted values on existing blocks. Require an explicit validated reassignment for changes. Carry both identifiers through quick entry, extraction, bulk editing, split, rollover and revision. Provide explicit common-work handling. For historical missing identities require reviewed evidence before repair. Never assign the latest path automatically.
2. **High · F20 · history and filters.** backend/app/api/operations.py lines 1762–1781 accepts well, scope, dates and draft options. It lacks branch and section filters. Add both, using one selection across timeline, summary, totals, prints and exports. Reconcile branch totals, explicitly unallocated work and whole-well totals. Keep the report and metric unique keys in backend/app/models/operations.py lines 509 and 799. Revision block snapshots at line 1153 onward lack path and permanent occurrence columns. Preserve both when reopening. Recheck the 10 h / 14 h split after revision.
3. **High · F24 · planned surveys.** backend/app/models/operations.py line 1017 enforces uniqueness by programme version and measured depth alone. backend/app/services/operations/plan_surveys.py lines 16–20 and 48–61 order and compare stations across the whole version. Scope station uniqueness and geometry by the required branch, run, reference and version. Preserve disjoint stations at identical depth. Resolve missing tie-ins explicitly.
4. **Review required · F23 · rig history.** backend/app/services/operations/scope.py lines 30–43 uses the current well rig without an event date. reports.py lines 1332, 2810, 2884 and 3218 call this resolver. Exercise assignment handovers and reopen old DDRs with the historical rig. Preserve the signed rig snapshot and resolve assignments by event time for new work. This finding is from code review.

## Boundaries

The one-day checks do not certify concurrent editing, submission, approval, revision bundles, printed or exported data, cross-scope reconciliation, migrated records, or isolation of Costing writes. The broad Operations suite is separately identified from the targeted checks above.
