# Services & Consumables Cost Reconciliation

- **Original API version:** `0.36.0`
- **Mud settlement migration** `e7b290ca583d` (previous revision `d91c6e3b104a`)
- **UI route:** `/daily-cost/reconciliation` (`CAUTION_PAGE = 'cost-reconciliation'`)
- **REST prefix:** `/api/v1/cost-reconciliation`
- **Implementation plan:** `docs/reviews/cost-reconciliation-implementation-plan.md`

## Purpose & Design Principles

Field daily cost sheets capture operational rates and quantities during drilling and completion. When vendor proforma statements, actual invoices, credit notes, or invoice-only charges arrive later, **Services & Consumables Cost Reconciliation** records the monetary delta as a **non-destructive, auditable overlay** without altering submitted daily cost sheets, physical consumable quantities, or NPT/UPA hours.

Downstream dashboards, daily cost summaries, comparison reports, usage matrices, print sheets, and PDF bundles report **Actual cost** (pure recorded daily sheets) and **Reconciled cost** (recorded + applicable reconciliations) side by side.

## Scope and section-level mud settlement

Supported cost targets (scoped per organization, well, and AFE):

| Cost Group | Target Kind | Allowed Values |
|---|---|---|
| `Services` | `service` | Any active Service line/budget item |
| `Services` | `service_group` | Service group category (`Rig Operations`, `Formation Evaluation`, `Well Services`, etc.) |
| `Consumables` | `consumable_item` | `cement_additive`, `fuel`, `drill_bit` |
| `Consumables` | `consumable_category` | `Cement Additives`, `Fuel`, `Drill Bits` |

### Mud Chemicals

1. Configure the section fluid in Mud Cost Analysis. Completion sections can use Brine. Like WBM it retains actual expenditure, with cost per barrel calculated only for positive additions. The current setting is shared by hole section within the well scope. Once submitted costs exist, changing that fluid is blocked to prevent reclassifying history.
2. Enter consumption in the daily register. New lines use the latest eligible master revision on the cost date and retain that revision when saved. This includes items already on the AFE. Reopening an editable sheet does not reprice existing lines. A replacement chemical is priced as a new item. The existing catalogue rule still prevents entering a revision earlier than the previous revision.
3. In Cost Reconciliation select Mud Chemicals. Only submitted lines qualify. Select the AFE, section and fluid row. The workspace shows recorded, technical and agreed amounts. Assign a missing unplanned fluid in the settlement dialog. The server identifies the item as `mud_section` and records each source line in `mud_settlement_sources`. Generic chemical item or category settlements and spreadsheet mud imports remain unavailable.
4. Enter an agreed total or date-specific amounts. To split a lump-sum invoice within an AFE, enter this section’s share and expand the split option. Enter the other shares, invoice number and exact invoice total. Every share saves in the same transaction. Further edits and reopening are per agreement. A later submitted line starts a separate group.
5. Finalization applies the difference between agreed and technical amounts once. For example, recorded 1,000, technical 100 and invoiced 80 generate a commercial difference of −20. Reopening the agreement restores the technical amount. Remove the agreement before reopening its submitted source sheet.

The technical model values one system per hole section and scope. Across paths sharing that system, technical cost is allocated by submitted expenditure at three-decimal precision. The commercial groups retain the AFE, path, occurrence and unplanned section separately. Verify allocations before finalizing when several paths use the same fluid.

Completion daily reports retain the monetary schedule and omit the three mud panels on page one. The print command measures each cover at A4 landscape width and warns when the table would overflow. Well reports and drilling covers keep their original layout.

## Reconciliation Modes & Allocation

1. **`lump_sum`** — Reconciles a target's total amount against recorded lines on the AFE. Supports three deterministic allocation strategies (via `allocate_largest_remainder` in `backend/app/domain/cost_reconciliation.py` at 3-decimal `Decimal` precision):
   - `proportional` — Distributes the adjustment in proportion to recorded line amounts.
   - `effective_date` — Posts the full delta on the chosen `effective_date`.
   - `equal` — Splits evenly across recorded lines/days.
2. **`date_wise`** — Overrides specific `cost_date` totals via child rows in `cost_reconciliation_date_lines`. Dates not overridden keep their recorded sheet amounts.
3. **Invoice-only entries (`is_invoice_only = true`)** — Supports vendor invoices for targets with zero prior daily cost lines on the AFE.
4. **Proforma → Actual invoice & credit notes** — Records carry `invoice_stage` (`proforma`, `actual_invoice`, `credit_note`, etc.) and permit negative adjustments when invoiced totals are lower than recorded sheets.

### Conflict & Integrity Rules

- **Non-overlapping active targets:** Partial unique index `uq_cost_recon_active_target(organization_id, afe_id, target_signature)` (`WHERE is_deleted = false`) plus domain overlap checking (`targets_overlap`) prevent duplicate or item-vs-category overlapping entries on the same AFE (HTTP `409`).
- **Optimistic concurrency:** Updates require `expected_revision`.
- **Immutable history:** Every `create`, `update`, `finalize`, `reopen`, `soft_delete`, `restore`, and `import` writes an immutable `cost_reconciliation_events` audit row.
- **Finalized protection:** Finalized reconciliations cannot be edited or soft-deleted directly (HTTP `409`); reopen first with remarks.
- **Draft vs Finalized visibility:** Finalized reconciliations always propagate; draft reconciliations propagate only when `include_draft=true` is explicitly requested.
- **Operational spike guard:** In `backend/app/domain/cost_intelligence.py`, `DayCost.lump_sum_reconciliation` is subtracted from `DayCost.operational` (`max(0.0, actual - tangibles - lump_sum_reconciliation)`) so lump-sum true-ups do not distort daily operational burn/anomaly findings.

## Permissions & Well Lifecycle

| Capability | Description | Migration Backfill |
|---|---|---|
| `daily-cost:reconcile` | Create, edit, import, soft-delete, and restore draft reconciliations | Owner role only |
| `daily-cost:reconcile-finalize` | Finalize and reopen reconciliations (including bulk finalize) | Owner role only |
| `invoice-processing:read` (existing) | Required to browse or link IDVS invoices (`HTTP 403` without grant) | Unchanged |

- **Well lifecycle gates:** Mutations are rejected (`HTTP 409`/`422`) when a well is `upcoming` or `completed`. Active draft reconciliations appear as completion blockers in `well_lifecycle.py` before closing a well to `completed`.

## Database Tables

- `cost_reconciliations` — Master overlay entry (`Numeric(28, 3)` monetary/FX columns, target snapshots, workflow `status`, `revision`, optional `linked_invoice_id`, soft-delete fields).
- `cost_reconciliation_date_lines` — Per-date overrides for `date_wise` entries.
- `cost_reconciliation_events` — Append-only audit/revision trail.

## REST API Endpoints (`/api/v1/cost-reconciliation`)

All routes require authentication (`public_allowlisted: false`).

- **Reads (`GET`):** `/reference`, `/workspace`, `/item-dates`, `/invoices`, `/overview`, `/entries`, `/entries/deleted`, `/ledger`, `/import-template` (23-column CSV), `/entries/{id}`.
- **Preview & Mutations (`POST` / `PUT` / `DELETE`):** `/entries/preview`, `/entries`, `/entries/{id}`, `/entries/{id}/finalize`, `/entries/{id}/reopen`, `/entries/{id}/restore`, `/entries/{id}/permanent`, `/entries/bulk-finalize`, `/entries/bulk-delete`, `/entries/bulk-restore`, `/entries/bulk-permanent-delete`, `/import`, `/export-audit`.

## Propagated Surfaces

- **Backend services & schemas:** `daily_cost`, `business_dashboard`, `casing_policy_report`, `usage_reports` (`drill-bits`, `services`, `vendors`, `npt-upa`), `cost_intelligence`, `cost_intelligence_ai`, `ai_context`, `assistant`, and `well_lifecycle`.
- **Frontend workspace:** `frontend/src/pages/CostReconciliation.tsx` (5 tabs: Workspace, Entries, Date Ledger, Deleted, Import/Export) with `DateWiseWorksheet`, `CostReconciliationDialog`, `CostReconciliationHistoryDialog`, and body-portal A4 landscape `CostReconciliationPrintSheet`.
- **Frontend reports & exports:** `BusinessDashboard`, `CombinedDashboard`, `DrillThroughPanel`, `CostIntelligence`, `DailyCostManagement`, `DailyCostSheet`, `DailyCostPrintSheet`, `DailyCostAnalysis`, `WellCostComparisonReport`, `CasingPolicyComparisonReport`, `UsageReportShell`, `NptUpaReportView`, `Reports`, and `wellBundlePdf.ts`.

## Deployment & Rollback

1. Back up the database before applying the migration.
2. Run `alembic upgrade head` before using the new API or web client.
3. Assign `daily-cost:reconcile` and `daily-cost:reconcile-finalize` to non-owner roles as needed in Security / Role configuration.
4. A downgrade through the mud migration is blocked when Brine or mud settlement history exists. Preserve those records and use a compatible application version.
