# Plan adjustments and SOW funding verification

This record follows the implemented behavior across six batches. The original numbered acceptance criteria after PA-18 were unavailable in the repository. The checks below document the cases actually covered.

## What changes the comparison

An engineering approval changes planned days. An approved SOW changes the financial allowance for its AFE. The period between those decisions must show pending financial review and preserve the last authorized amount. Actual hours, booked costs and the original estimate stay independent of both approvals.

| Scenario | Expected result | Regression coverage |
| --- | --- | --- |
| Reduce PH from 10 to 8 days, then add a 3-day MH | The MH proposal starts at 8, adds 3 and finishes at 11. Saving or approving it preserves the PH identities. | test_batch6_late_mh_preserves_signed_ph_days_and_dates |
| Review the date before those approvals | The dashboard shows the 10-day PH and 3,000 m. The approved combined plan shows 11 days and 3,600 m. Repeated master sections share one row in the section cost view. | test_batch6_late_mh_preserves_signed_ph_days_and_dates |
| Change configuration while MH approval is pending | Reject the obsolete draft without publishing a path or partial occurrences. | test_p0_03_pending_late_mh_does_not_change_authority_and_stale_approval_is_atomic |
| Approve a recovery grid | Preserve earlier geometry and verified history, publish the new authorized occurrences once. | test_a46_approved_recovery_publishes_geometry_without_rewriting_history |
| Price 3 PH days and 8 MH days at 100 per day | MH-only coverage costs 800. Both paths on a single AFE cost 1,100. Withdrawing coverage blocks a pending approval. | test_batch4_funded_occurrence_pricing_and_history |
| Price an ST sharing a section name with MH | Only assigned ST days count. Expired coverage and missing or mismatched identities require review. | test_batch4_sidetrack_assignment_boundaries_and_unmapped_repeats |
| Approve a 9-day plan and its SOW at 100 per day | Original AFE remains 1,000. Effective allowance becomes 900 after financial approval. A decision at 23:15 UTC belongs to the next WAT cost date. | test_batch3_plan_continuity_pending_and_effective_budget |
| Print daily and well covers | Check original, adjusted and zero allowances in drilling and completion scopes. | frontend/tests/sow-cost-cover.jsx |

## Release checks

1. Back up the database. Rehearse on an isolated PostgreSQL 18 copy. Test fixtures recreate tables and must never run against a VM database holding business records.
2. Apply the existing migrations through `a8413f2bd970` before starting the updated API. The two integration migrations are `f39b4ca832ae` and `a8413f2bd970`. Preserve their revision references and coverage selections during restore.
3. Deploy the matching frontend and API. Keep the existing port mappings and PostgreSQL version.
4. In a test workspace, review one historical PH-only report, one current combined report and one approved AFE with a pending SOW. Verify dates, service quantities, totals, remaining budget and the original estimate against the signed records.
5. Use separate proposal and approval accounts for late MH. Review stale drafts before resubmission. Do not edit approved rows directly or backfill financial approvals.

## Boundaries

Historical comparisons use currently approved revisions with approval timestamps within the reporting cutoff. A later void removes that approval from the comparison. These checks do not reconstruct past void decisions or establish the deployment status of any live VM. A master-section cost row cannot establish the actual cost of each separate wellbore without occurrence-level attribution.
