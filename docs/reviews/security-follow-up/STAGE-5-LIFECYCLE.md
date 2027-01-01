# Stage 5 — Well lifecycle verification

Starting revision `7567248`. The pre-review run on `2bbf4d6` identified 33 lifecycle failures. The affected fixtures expected a first sheet or spud to start operations implicitly, or expected policy validation before the Upcoming restriction. The corrected scenarios start each configured scope through the register transition endpoint with a reason and check its returned state. Authorization rules and production status transitions are unchanged.

## Corrections

- Removed the unused automatic start helper. Updated the in-app guide for newly seeded workspaces and corrected the previous shipped onboarding steps when displayed. The compatibility rule matches the old system instructions for the first-well workflow only. It leaves stored records and custom guidance intact.
- Covered refusal of premature spud and daily cost creation, refusal to start without a policy, and independent activation of completion while drilling is active. Verified a spud prevents deferral.
- Replaced a fixed future date in the catalogue test with tomorrow according to the catalogue's UTC clock. The test also checks the rejection reason. Rate calculations are unchanged.

## Targeted results

| Local check | Result |
| --- | --- |
| Usage reports | 9 passed |
| LIH, scoped activities and deletion, SOW reopen | 8 passed |
| Depth and currency, supplemental rates, AI-backed reporting scenarios | 7 passed |
| Progress and independent scope transitions | 11 passed |
| Lifecycle rules including permissions and tenant boundaries, daily sheet status ladder, catalogue date | 14 passed |
| Assistant guidance and workspace memory | 7 passed |

56 distinct backend checks passed on disposable SQLite databases. All 33 original lifecycle cases were matched by test name. The status ladder check includes editing existing sheets in Final Review, refusing new sheets and redating, blocking sign-off with drafts, locking Completed sheets and reopening through rollback.

Frontend security import/export checks and TypeScript/Vite production build passed with browser compatibility and chunk size warnings. No frontend, Android, database schema, Docker or port changes.

This is a focused rerun. The lifecycle migration test was deliberately excluded with the other migration work. Fourteen migration-related results and one decimal precision result from the earlier run remain for Stage 6. The separate Operations accounting check and outstanding environment and container verification remain outside this stage. Final security sign-off is pending.
