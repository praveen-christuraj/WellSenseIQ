# WellSenseIQ verification at bf06f68

**Decision — hold enhanced workflow sign-off.** The backend passed 665 of 670 cases (99.25%). Five reproducible failures and the incomplete integrated cost rehearsal need attention. This percentage measures backend tests only.

[Fix plan](FIX-PLAN.md) · [OpenCode instructions](AGENT-PROMPT.md) · [Eight-sheet workbook](WellSenseIQ-bf06f68-checkup.xlsx) · [Backend results](backend-results.csv) · [Workflow comparisons](workflow-results.csv) · [API inventory](api-replay.csv)

## Comparison

Reviewed [9f5012a through bf06f68](https://github.com/praveen-christuraj/WellSenseIQ/compare/9f5012a...bf06f68), 113 changed files. Tested commit bf06f6805400f8f6d20588ad0ebed7bfd199b9ed against the [final plan](../README.md). The [historical 615](../../verification-c55be980/backend-tests.csv) and the smaller PR 253 sample overlap.

| Cohort | Previous passes | Current passes | Current failures |
|---|---:|---:|---:|
| Previously passing names | 485/485 | 485/485 | 0 |
| Previously failing names | 0/130 | 129/130 | 1 |
| Historical total | 485/615 | 614/615 | 1 |
| Additional since historical baseline | — | 51/55 | 4 |
| Full current suite | — | 665/670 | 5 |
| PR 253 focused sample | 6/22 | 22/22 | 0 |

Python 3.12.16, four module groups on separate scratch SQLite copies. Group pass counts were 105, 212, 202 and 146. The third group had five failures. Zero skips or setup errors. All historical test names were retained. Fixtures and assertions changed in this push, so individual workflow checks add important evidence. Earlier mixed-source and setup-error runs are excluded.

## Reproduced failures

| Cases | Observation on isolated retry | Implication |
|---|---|---|
| 1 historical, daily cost line 1757 | Rig & Well bulk permanent deletion returned 409 on one owned path, one instance and two occurrence events | Final baseline assertions never ran. Verify ownership and ordering before deleting anything. |
| 3 additional, daily cost lines 2715 and 2829 | Revocation, supplementary and replacement scenarios differed only in worksheet updated_at by 3–7 microseconds in the diagnostic comparison | Compared amounts and IDs matched. Later assertions remain unproven. |
| 1 additional, Operations enhancements line 991 | One draft block differed only in updated_at by 5 microseconds on reload after rejected edits | Other compared fields matched. Investigate persistence and serialization before assigning a cause. |

Exact test names are in [backend-results.csv](backend-results.csv). The timestamp symptoms do not establish financial loss or a shared root cause.

## Verified outcomes

- Engineering supported direct MH, PH-only and late MH. With explicit work kind, two MH sections added 3,600 m to a 3,000 m original plan. Retry kept one MH. Draft correction froze 900 m. Valid ST at 100 m succeeded, wrong section and 500 m beyond verified footage were refused.
- Repeated 1,000 ft on the same path counted 304.8 m once across years. One 2025 section start and no unsupported work in 2026 or 2027. Planned stations on different paths at 400 m were accepted.
- Operations retained all four activity links. MH 10 h plus ST 14 h reconciled to 24 h, comprising Planned 8 h, UPA 10 h and NPT 6 h. Overlapping 25 h returned 409.
- Focused tests passed for path worksheets, separate ST funding, Common distribution, dated SOW, late mud chemical and cement pricing, signed survey datum rollback refusal and legacy orphan-event archive rejection.
- Node 22.23.4 clean install and production build passed. Frontend security and four mocked JSX suites passed. Vite warned about chunks above 500 kB and node:fs/promises in matrixWorkbook.ts. Browser export remains to be exercised.
- Five schema checks passed with disposable PostgreSQL 18.6 available. Three used the database fixture, one was SQLite-specific and one static. Head d91c6e3b104a. Compose and ports were unchanged by this push. Repository image 19.0 differs from the earlier VM screenshot showing 18.6. Current deployed configuration was not inspected.
- All 832 historical method/template pairs remain. GET funding and DELETE path assignment under AFE bring the total to 834. Local Keploy replay passed seven operations in each of disabled, read-only, management and configured modes. Expected conflicts were included. These 28 same-build replays do not establish production HTTP/2 reliability or full API coverage.

## Remaining evidence

The [submitted tracker](../evidence/Tracker-working.csv) records 2,260 open, 229 in progress, four verified (W05, W07, W08, W11) and A46 failed. The [handover](../evidence/implementation-status.md) and current tests cover different checkpoints. Keep both sources dated and separate.

The earlier A46 integrated fixture posted USD 400 against USD 2,000, leaving USD 1,600 instead of the expected USD 500 spent and USD 1,500 left. A USD 30 Common draft remained, and completion was blocked by an unposted MH sheet. A separate focused award of USD 400 accepted a USD 100 late chemical with USD 300 remaining. That fixture voided the unused SOW. The full journey was not repeated here. No evidence supports automatically extending a signed PH award.

Outstanding work includes full archive recovery and populated workspace recovery, cross-report survey parent links, branch studies and exports, the 27 IT controls, 850 historical UI call sites and signed-in browser journeys. See the plan for acceptance criteria. No production data or deployment was changed.
