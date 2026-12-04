# Services & Consumables Cost Reconciliation — Implementation Plan

Status: **Approved (with D3 modified — all Mud Chemicals, including unplanned-section Mud Chemicals, stay in Mud Cost Analysis only)**  
Branch: `arena/210e88ac-wellsenseiq` (base commit `7680f63`)  
Current API contract: `0.35.0` → Target API contract: **`0.36.0`**  
Current Alembic head: `f8a1c6d2e940` → Target: one additive revision chained directly from `f8a1c6d2e940`  
Verification directive: **No `pytest` and no `gh` checks** (per user instruction).

---

## 1. Purpose & Goals

Operators currently record daily actual costs for **Services**, **Consumables**, **Tangibles**, and **Other Expenses** on daily cost sheets (`daily_cost_entries` and child line tables). Once well progress completes — or when a service/job completes and the **actual vendor invoice** arrives to replace a **proforma invoice** or daily estimate — commercial reconciliation is required.

This plan introduces a dedicated, single-page **Services & Consumables Cost Reconciliation** module that achieves the following:

1. **Preserve submitted daily cost sheets untouched.** Submitted reports (`daily_cost_entries` and line rows) are never rewritten, reopened, or mutated by reconciliation. Reconciliations live in dedicated, typed, column-wise overlay tables (zero JSON columns).
2. **Keep Mud Cost Reconciliation strictly authoritative for planned Mud Chemicals.** Planned-section `Mud Chemicals` continue to be reconciled exclusively through **Mud Cost Analysis** (`/daily-cost/mud-cost-analysis`). The new module rejects planned-section Mud Chemicals to eliminate any risk of double reconciliation.
3. **Cover every Service and other Consumable — both AFE-planned and unplanned.**
   - **Services:** AFE-planned (whole-well and section/phase-scoped Day Rate, Per Service Rate, Per Section Rate, multi-cost-item lines), unbudgeted services on planned sections (`unplanned:service:<id>`), and unplanned-section services (`unplanned:section:<unplanned_section_id>:service:<id>`).
   - **Other Consumables:** `Cement Additives`, `Fuel`, and `Drill Bits` (both AFE-planned and unplanned sections). **All `Mud Chemicals`** — both planned-section **and** unplanned-section — remain managed exclusively by **Mud Cost Analysis** and are rejected here (`422` + DB `CHECK` constraint).
4. **Reconcile from a single page in two complementary modes:**
   - **Lump-sum mode** — e.g., Day Rate service recorded `50,000 USD` across the well, reconciled in lump sum to `50,155 USD` (`+155.000 USD` delta) or credited down to `49,500 USD` (`-500.000 USD` delta).
   - **Date-wise mode** — reconcile one or more specific operating dates for a service/consumable (and optionally expand into a specific daily line when multiple lines/categories/classifications exist on that date). Only the reconciled date(s) change; all other dates remain at their recorded daily cost and sum naturally.
5. **Support Proforma Invoice → Actual Invoice tracking with full revision history.** Track invoice stage (`proforma`, `actual_invoice`, `rate_adjustment`, `credit_debit_note`, `lump_sum_settlement`, `other`), proforma ref/amount, actual invoice number/date, optional link to an existing IDVS invoice (`invoice_idvs`), and an immutable revision history log so a service updated on proforma can later be updated again on final actual invoice or credit note.
6. **Propagate reconciled costs everywhere actual cost is consumed** via **one shared backend resolver** (`services/cost_reconciliation.py`), never mutating daily lines and never duplicating reconciliation arithmetic across modules.
7. **Add a visible `Reconciled cost` KPI right next to `Actual cost`** on dashboards, drill-throughs, Well Cost Analysis, Daily Cost Sheet, comparison reports, usage matrices, and printed/PDF outputs — keeping pure recorded `Actual cost` and final `Reconciled cost` (including both Mud and Services/Consumables adjustments) transparently visible side by side, while all final calculations (AFE balance, utilisation %, variances, over-budget flags, forecasts, charts) use the reconciled cost.

### Non-goals (v1)

- No modification to `daily_cost_entries`, `daily_cost_service_lines`, `daily_cost_service_rate_items`, `daily_cost_consumable_lines`, or locked AFE baseline snapshots.
- No change to `mud_cost` formulas, material balances, or WBM/OBM/SOBM/OTHERS reconciliation logic.
- No change to `LIH Cost Register`, `Other Expenses`, `Fuel Cost Register` (litres), or `NDT Inspection Register`.
- No change to **operational time durations** (`services/operational_time.py`, `services/daily_cost_elapsed.py`, NPT/UPA hours/days). Reconciliation adjusts **monetary cost only**, never hours/days or physical consumable quantities.
- No coupling to **Well Operations (`ops_*`)** — zero FKs, zero imports, zero cost figures inside Operations (preserving `test_operations_isolation.py`).
- No `pytest` execution and no GitHub (`gh`) checks in this session.

---

## 2. Current State vs Target State

| Area | Today | After Implementation |
|---|---|---|
| Daily cost changes after submit | Must reopen individual submitted daily sheet(s) (`amend`), edit line overrides, re-submit each sheet one by one. | Submitted sheets stay untouched. All reconciliations are entered from **one page** (`/daily-cost/reconciliation`), either lump-sum or date-wise. |
| Planned Mud Chemicals | Reconciled in Mud Cost Analysis (`mud_cost_*`). | Unchanged. Planned-section Mud Chemicals are blocked in Cost Reconciliation (HTTP 422) with a direct link to Mud Cost Analysis. |
| Unplanned-section Mud Chemicals | Excluded from Mud Cost reconciliation (separate row since commit `6ab3fc5`). | Eligible for Cost Reconciliation under its `unplanned_section_id` (configurable via Decision D3). |
| Services & non-mud Consumables | Always evaluated at recorded daily line totals. | Evaluated at **reconciled cost** whenever a reconciliation exists; unreconciled items/dates keep recorded actuals unchanged. |
| Proforma vs Actual Invoice | No link/stage tracking on daily costs; no revision trail for post-job invoice arrival. | Typed `invoice_stage`, `proforma_reference`, `proforma_amount`, `invoice_number`, `invoice_date`, optional `linked_invoice_id` (`invoice_idvs`), dedicated *Proforma → Actual* queue, and immutable `cost_reconciliation_events` log. |
| Dashboard & Report KPIs | Single `Actual cost` KPI (which silently folds in Mud reconciliation adjustment). | Two side-by-side KPIs: **`Actual cost`** (pure recorded daily sheets) and **`Reconciled cost`** (final effective cost = recorded + Mud adj. + S&C adj., with signed delta hint). All balances, % used, variances, forecasts, and charts compute from **Reconciled cost**. |
| Printed Daily / Well Cost Report | Page-1 cover shows mud-reconciled consumables only; pages 2+ list daily lines. | Page-1 cover shows reconciled Services & Consumables (`*` footnote indicator); `AFE vs actual summary` reconciles cleanly; pages 2+ preserve original daily sheet lines **and** append a *Services & Consumables Reconciliation Schedule* table. |

---

## 3. Architecture & Pure Domain Mathematics

Following existing layering (`domain/afe_costing.py`, `domain/mud_cost.py`, `domain/cost_intelligence.py`, `domain/operations/sequence.py`):

```text
domain/cost_reconciliation.py   (pure Python + Decimal, stdlib only, no DB/clock/FastAPI)
        ▲
services/cost_reconciliation.py (CRUD, workflow, validation, batch resolver, import/export)
        ▲
  ┌─────┴──────────────────────────────────────────────────────────────────┐
  │                                                                        │
api/cost_reconciliation.py    Shared resolver consumers:
(REST endpoints for page)     • services/daily_cost.py (_comparison, list_entries,
                                _cumulative_cost_index, overview, well_cost_summary)
                              • services/business_dashboard.py (dashboard, well_detail)
                              • services/usage_reports.py (matrix_report, npt_upa_report)
                              • services/casing_policy_report.py (both scopes)
                              • services/cost_intelligence.py (inherits + spike guard)
                              • services/cost_intelligence_ai.py & ai_context.py & assistant.py
```

All monetary values and FX rates use `Decimal`, stored as `Numeric(28, DECIMAL_PLACES)` (`DECIMAL_PLACES = 3`) and quantized at result boundaries with `ROUND_HALF_UP` (`DECIMAL_QUANT = Decimal('0.001')`), serialized as plain strings via `Decimal3` / `plain_decimal` (never scientific notation like `2E+1`).

### 3.1 Target Identity & Anti-Overlap Rules (Zero Double-Counting)

Instead of relying solely on opaque hashed `budget_key` strings, each reconciliation targets **real Master Data identity + plan bucket** scoped to `(organization_id, well_id, afe_id)`:

- **Services (`cost_group = 'Services'`, `target_kind = 'service'`):**
  - `service_id` (FK `services.id`)
  - `unplanned_section_id` (nullable FK `daily_cost_unplanned_sections.id`) — separates an unplanned section's usage of a service from its AFE-planned usage!
  - Optional narrowing: `hole_section_id` (reconcile one specific planned section of a multi-section service) and/or `charge_category` (e.g., reconcile only `Mobilization` or `Standby`). Blank means all planned sections / all categories of that service on the AFE.
- **Consumables (`cost_group = 'Consumables'`):**
  - **Item-level (`target_kind = 'consumable_item'`):** `consumable_category` + `item_kind` + `item_id` (+ optional `unplanned_section_id` / `hole_section_id`).
  - **Category-level (`target_kind = 'consumable_category'`):** `consumable_category` (+ optional `unplanned_section_id` / `hole_section_id`), e.g., one lump-sum final invoice for all `Cement Additives` on the AFE.

**Five strict anti-overlap guards** (enforced server-side with `409`/`422` naming the conflicting record, and mirrored in the UI):

1. **Planned Mud Chemicals exclusion:** `consumable_category = 'Mud Chemicals'` with `unplanned_section_id IS NULL` is rejected (`422`) — also backed by a database `CHECK` constraint.
2. **One mode per target:** A target scope holds **either** `lump_sum` **or** `date_wise`, never both active simultaneously. Switching mode requires explicit confirmation and preserves an audit event (`mode_switch`).
3. **No broad + narrow overlap on Services:** On one AFE (within the same `unplanned_section_id` bucket), a service cannot have both a whole-service reconciliation (`hole_section_id IS NULL, charge_category = ''`) and a narrower section or charge-category reconciliation active at the same time. *(Planned `RIG-01` and Unplanned-section `RIG-01` have distinct buckets and **can** coexist independently.)*
4. **No category + item overlap on Consumables:** Within the same `(afe_id, unplanned_section_id, consumable_category)`, a category-level reconciliation cannot coexist with an individual item-level reconciliation.
5. **No date-total + line-level mix on the same date:** Inside a `date_wise` reconciliation, any single `cost_date` uses either one date-total override (`source_line_id IS NULL`) or one/more line-level overrides (`source_line_id IS NOT NULL`), never both.

### 3.2 Mathematical Formulas & Worked Examples

Let $R(t, d)$ be the live recorded `standard_amount` of target $t$ on operating date $d$.

#### A. Date-wise mode (`reconciliation_mode = 'date_wise'`)
- For each reconciled date $d \in D_{\text{rec}}$:
  - **Date-total override (`source_line_id IS NULL`):**
    - Effective cost $E(t, d) = C(t, d)$ (where $C(t, d) \ge 0$).
    - Delta $\Delta(t, d) = C(t, d) - R(t, d)$ (signed: `+` upward, `−` credit/discount).
    - When date $d$ contains multiple lines of target $t$ (e.g., 18 h Planned = `7,500` + 6 h NPT = `2,500`), $\Delta(t, d)$ is distributed proportionally across those lines via **largest-remainder allocation** at `0.001` precision so `sum(line_deltas) == Δ(t, d)` exactly.
  - **Specific line override (`source_line_id` set):**
    - Only that line changes from $R(\ell)$ to $C(\ell)$; $\Delta(\ell) = C(\ell) - R(\ell)$. All other lines on that same date and all other dates remain untouched.
- For every unreconciled date $d \notin D_{\text{rec}}$: $E(t, d) = R(t, d)$, $\Delta(t, d) = 0$.
- **Worked example:** Service logged `10,000` on each of Days 1–5 (`R = 50,000`). User reconciles **Day 3** to `10,155` (`Δ = +155`).
  - Whole well: `10,000 + 10,000 + 10,155 + 10,000 + 10,000 = 50,155.000`.
  - Filtered `Day 1–Day 2`: `20,000.000` (`Δ = 0`).
  - Filtered `Day 1–Day 3`: `30,155.000` (`Δ = +155.000`).
  - Filtered `Day 3` only: `10,155.000` (`Δ = +155.000`).
  - Credit note on Day 3 (`9,500`): `Δ = -500.000`, total `49,500.000`.

#### B. Lump-sum mode (`reconciliation_mode = 'lump_sum'`)
- User enters final invoice/settlement amount $C(t) \ge 0$ (e.g., `50,155.000` vs recorded `50,000.000`).
- Live delta: $\Delta(t) = C(t) - R_{\text{live}}(t) = +155.000$.
- **Effective / anchor date (`effective_date`):** Defaults to the target's latest recorded `cost_date` on that AFE (or latest AFE sheet date / `progress_completed_at` date for zero-line invoices); editable by user.
  - Included in cumulative reports when `effective_date <= as_of` (so historical mid-well daily print sheets remain undisturbed, while the final/latest day print and full Well Cost Analysis show `50,155.000`).
  - Included in date-range queries `[date_from, date_to]` when `date_from <= effective_date <= date_to`. If a narrow date filter excludes earlier operating dates of the service but includes `effective_date`, the API returns a warning/caution explaining that the full-service lump-sum delta is anchored on `effective_date`.
  - On daily run sheets and cumulative curves, Days `1..N-1` keep their recorded sheet amounts, Day `N` (`effective_date`) carries the true-up delta (in a labelled `reconciliation_adjustment` field), and the final cumulative figure reaches `50,155.000` exactly with zero rounding scatter.
- **Dimension attribution (sections, phases, activities, sub-activities, classifications, vendors, budget keys):**
  - Default **`allocation_method = 'proportional'`:** distributes $\Delta(t)$ proportionally to target $t$'s recorded `standard_amount` shares using largest-remainder rounding at `0.001`.
  - Optional **`allocation_method = 'planned_only'`:** puts 100% of $\Delta(t)$ under `Planned` (useful when a lump-sum settlement is strictly unrelated to NPT/UPA, mirroring Mud Cost reconciliation).
  - If target $t$ has zero recorded cost (late invoice-only entry), 100% attaches to `Planned`, the record's section (or whole-well/unassigned), and the record's vendor.

#### C. Multi-Currency & USD Standardization
- Every reconciliation inherits its AFE baseline's `standard_currency`.
- User may enter the invoice in **`input_currency`** (preloaded with the AFE's `standard_currency`, or workspace default currency per Standing Convention #15c).
- If `input_currency != standard_currency`, `exchange_rate` defaults from `daily_cost_baseline_exchange_rates` and is editable (`> 0`) for the actual invoice settlement rate — **without mutating** `daily_cost_baseline_exchange_rates`.
- `reconciled_standard_amount = rounded(reconciled_native_amount * exchange_rate)`.
- For USD portfolio roll-ups (`standard_currency != 'USD'`), `usd_exchange_rate` defaults from the AFE's latest `DailyCostEntry.usd_exchange_rate` (editable, `> 0`), and `adjustment_usd = rounded(delta_standard * usd_exchange_rate)`. Different currencies are never summed without explicit conversion.

#### D. Recorded-Drift Detection
- At save time, `recorded_standard_snapshot` stores the recorded total observed by the operator.
- On every live read, if a daily sheet was later added, reopened, edited, or deleted so that $R_{\text{live}} \neq \text{recorded\_standard\_snapshot}$:
  - In `lump_sum` mode, final effective cost still equals the entered invoice amount $C(t)$ (`Δ = C(t) - R_live`).
  - In `date_wise` mode, that date's effective cost still equals the entered date amount $C(t, d)$.
  - Both emit `recorded_changed_since_reconciliation = True` and `recorded_drift = R_live - snapshot`, surfaced via a dismissible `Caution` and row indicator so the user can review and confirm.

#### E. Conservation Invariants (Always Guaranteed)
For every well, AFE, and currency:
- `raw_actual + mud_reconciliation_adjustment + cost_reconciliation_adjustment == reconciled_actual`
- `sum(Services budget lines) == Services group reconciled total`
- `sum(Consumables budget lines) == Consumables group reconciled total`
- `Planned + UPA + NPT == reconciled_actual`
- `sum(daily run sheet rows) == reconciled_actual`
- `sum(factor rows per dimension) == reconciled_actual`

#### F. Cost Intelligence False-Spike Guard
In `services/cost_intelligence.py`, a lump-sum invoice true-up anchored on the last day of a well must **not** trigger a false "unusual operational burn spike" under the modified z-score rule. `DashboardDailyPoint` will carry `lump_sum_reconciliation_adjustment` so spike/CUSUM anomaly detection evaluates pure operational daily burn + date-wise adjustments, while budget/variance/forecast/health score use the full `reconciled_amount`.

---

## 4. Database Schema (Column-Wise, Zero JSON)

**Migration:** One additive Alembic revision chained from `f8a1c6d2e940` (`backend/alembic/versions/<rev>_add_cost_reconciliations.py`). Compatible with both SQLite (`batch_alter_table` safe) and PostgreSQL 18.6, including clean `downgrade()` and typed SQLAlchemy table expressions for permission backfill (setting `permissions.created_at` explicitly).

### 4.1 `cost_reconciliations` (parent record — one active row per reconcilable target)

| Column(s) | Type / Constraints | Purpose |
|---|---|---|
| `id` | `String(36)` PK | UUID |
| `organization_id` | `String(36)` FK `organizations.id` CASCADE, indexed | Tenant isolation |
| `reconciliation_code` | `String(80)`, unique per org | Human code (`REC-<WELL>-0001`) |
| `rig_id`, `rig_code_snapshot`, `rig_name_snapshot` | FK `rigs.id` RESTRICT + snapshots | Scope & historical label |
| `well_id`, `well_code_snapshot`, `well_name_snapshot` | FK `wells.id` RESTRICT + snapshots | Scope & historical label |
| `afe_id`, `afe_code_snapshot`, `afe_name_snapshot` | FK `afes.id` RESTRICT + snapshots | Locked AFE baseline scope |
| `scope` | `String(20)` CHECK `('drilling','completion')` | Derived from AFE |
| `cost_group` | `String(20)` CHECK `('Services','Consumables')` | Cost group |
| `target_kind` | `String(30)` CHECK `('service','consumable_item','consumable_category')` | Granularity |
| `target_signature` | `String(200)` NOT NULL | Canonical composite uniqueness key |
| `service_id` | `String(36)` FK `services.id` RESTRICT, nullable | Service target |
| `consumable_category` | `String(40)` CHECK `('','Mud Chemicals','Cement Additives','Fuel','Drill Bits')` | Consumable category |
| `item_kind` | `String(30)` CHECK `('','mud_chemical','cement_additive','fuel','drill_bit')` | Catalogue item kind |
| `item_id` | `String(36)` nullable, indexed | Catalogue item UUID (matches `DailyCostConsumableLine`) |
| `is_unplanned_section` | `Boolean` NOT NULL default `false` | Separates unplanned sections |
| `unplanned_section_id` | `String(36)` FK `daily_cost_unplanned_sections.id` RESTRICT, nullable | Unplanned section bucket |
| `hole_section_id` | `String(36)` FK `hole_sections.id` RESTRICT, nullable | Optional planned section filter |
| `charge_category` | `String(40)` default `''` | Optional service category filter |
| `target_budget_key` | `String(100)` default `''`, indexed | Print/comparison row mapping hint |
| `is_afe_planned` | `Boolean` NOT NULL default `true` | Planned vs unbudgeted badge |
| `item_code_snapshot`, `item_name_snapshot`, `service_group_snapshot`, `section_code_snapshot`, `section_name_snapshot`, `uom_snapshot` | `String(...)` | Resilient display snapshots |
| `vendor_id`, `vendor_code_snapshot`, `vendor_name_snapshot` | FK `vendors.id` RESTRICT, nullable + snapshots | Vendor attribution |
| `reconciliation_mode` | `String(20)` CHECK `('lump_sum','date_wise')` | Active mode |
| `allocation_method` | `String(20)` CHECK `('proportional','planned_only')` default `'proportional'` | Lump-sum split rule |
| `effective_date` | `Date` NOT NULL, indexed | Anchor date for lump-sum / summary |
| `status` | `String(20)` CHECK `('draft','finalized')` default `'draft'`, indexed | Approval/lock state |
| `standard_currency`, `input_currency` | `String(10)` NOT NULL | Currency codes |
| `exchange_rate`, `usd_exchange_rate` | `Numeric(28, 3)` CHECK `> 0` | Explicit FX snapshots |
| `recorded_standard_snapshot` | `Numeric(28, 3)` CHECK `>= 0` | Recorded actual when saved (drift detection) |
| `lump_sum_native_amount`, `lump_sum_standard_amount` | `Numeric(28, 3)` nullable CHECK `>= 0` | Used when `mode = 'lump_sum'` |
| `reconciled_standard_total`, `reconciled_usd_total` | `Numeric(28, 3)` CHECK `>= 0` | Server-computed reconciled totals |
| `adjustment_standard_snapshot`, `adjustment_usd_snapshot` | `Numeric(28, 3)` (signed) | Server-computed variance snapshot |
| `date_line_count` | `Integer` default `0` | Count of child date lines |
| `invoice_stage` | `String(30)` CHECK `('proforma','actual_invoice','rate_adjustment','credit_debit_note','lump_sum_settlement','other')` | Commercial stage |
| `proforma_reference`, `proforma_amount` | `String(120)` / `Numeric(28, 3)` nullable | Prior proforma reference |
| `invoice_number`, `invoice_date` | `String(120)` / `Date` nullable | Actual invoice metadata |
| `linked_invoice_id`, `linked_invoice_number_snapshot` | FK `invoice_idvs.id` SET NULL, nullable + snapshot | Optional IDVS linkage |
| `remarks`, `status_remarks` | `String(1000)` NOT NULL (`TRIM > 0`) / `String(500)` | Mandatory justification |
| `revision` | `Integer` NOT NULL default `1` | Optimistic concurrency token |
| `finalized_at`, `finalized_by` | `DateTime(tz)` nullable / `String(255)` | Finalization metadata |
| `is_deleted`, `deleted_at`, `created_by`, `updated_by`, `created_at`, `updated_at` | Standard soft-delete & audit columns | Standing Convention #14 |

**Key DB constraints & indexes:**
- `ck_cost_recon_no_planned_mud`: `consumable_category <> 'Mud Chemicals' OR unplanned_section_id IS NOT NULL`
- Partial unique index `uq_cost_recon_active_target` on `(organization_id, afe_id, target_signature) WHERE is_deleted = false` (supported identically by SQLite and PostgreSQL).
- Indexes on `(organization_id, well_id, is_deleted)`, `(organization_id, afe_id, is_deleted)`, `(organization_id, invoice_stage, is_deleted)`, `(organization_id, status, is_deleted)`.

### 4.2 `cost_reconciliation_date_lines` (child rows for `mode = 'date_wise'`)

| Column(s) | Type / Constraints | Purpose |
|---|---|---|
| `id`, `organization_id` | PK / FK `organizations.id` CASCADE | Identity & tenant isolation |
| `reconciliation_id` | FK `cost_reconciliations.id` CASCADE, indexed | Parent reconciliation |
| `entry_id` | FK `daily_cost_entries.id` RESTRICT, nullable, indexed | Blocks silent deletion of referenced draft sheet |
| `cost_date` | `Date` NOT NULL, indexed | Reconciled operating date |
| `source_line_id`, `source_line_key`, `source_rate_item_id` | `String(36)` (`source_line_key = source_line_id or ''`) | Optional line-level override; NULL-safe uniqueness |
| `source_line_label_snapshot`, `classification_snapshot`, `charge_category_snapshot` | `String(...)` | Resilient labels |
| `hole_section_id`, `phase_id`, `activity_id` | Nullable FKs (`RESTRICT`) | Exact operational scope when line-level |
| `recorded_standard_snapshot` | `Numeric(28, 3)` CHECK `>= 0` | Recorded date/line cost at save |
| `input_currency`, `exchange_rate`, `reconciled_native_amount`, `reconciled_standard_amount` | `String(10)` + `Numeric(28, 3)` | Native & AFE standard amounts |
| `usd_exchange_rate`, `reconciled_usd_amount`, `adjustment_standard_snapshot` | `Numeric(28, 3)` | USD total & signed delta |
| `invoice_stage`, `invoice_number`, `invoice_date`, `remarks` | Per-date commercial note/ticket | Optional per-date invoice ref |
| `sort_order`, `created_at`, `updated_at` | Standard ordering & timestamps | |

- `UniqueConstraint("reconciliation_id", "cost_date", "source_line_key", name="uq_cost_recon_date_line")`

### 4.3 `cost_reconciliation_events` (immutable revision / proforma→actual history)

| Column(s) | Type / Constraints | Purpose |
|---|---|---|
| `id`, `organization_id`, `reconciliation_id` | PK / FKs CASCADE | Parent link |
| `revision` | `Integer` NOT NULL | Revision number |
| `action` | `String(30)` CHECK `('create','update','mode_switch','finalize','reopen','delete','restore','import')` | Event type |
| `reconciliation_mode` | `String(20)` | Mode at event |
| `previous_standard_total`, `new_standard_total`, `delta_standard` | `Numeric(28, 3)` | Before / after / change |
| `standard_currency` | `String(10)` | Currency |
| `invoice_stage`, `invoice_number`, `remarks` | `String(...)` | Commercial context |
| `actor_name`, `actor_email`, `acted_at` | Actor snapshot + UTC timestamp | Auditability |

---

## 5. Lifecycle, Workflow & RBAC

### 5.1 Well Lifecycle Integration (`backend/app/services/well_lifecycle.py`)
- **`Upcoming`:** Blocked (`409`) — no daily costs started.
- **`Active`:** Editable once the scope has at least one daily sheet (shows an info caution if `progress_completed_at` is not yet set). *(See Decision D1.)*
- **`Final review`:** **Primary reconciliation stage** — fully editable.
- **`Completed`:** **Frozen (`409`)** — identical to daily sheets (read/export allowed; mutations refused until rolled back one step to `Final review` via `rig-well:rollback`).
- **`complete` transition (`final_review → completed`):** Refused (`409`) while any active **draft** cost reconciliation exists on that scope (mirroring the existing draft daily sheet blocker).

### 5.2 Record Workflow (`draft` ↔ `finalized`)
- **`draft`:** Work in progress (e.g., collecting actual invoices). Included in reports only when `include_draft = true`. Editable, soft-deletable.
- **`finalized`:** Signed-off reconciliation. Always applied in reports (`include_draft = true` and `false`). Soft-delete requires reopening first.
- **One-click `Save & finalize`:** Allowed directly from create/edit when caller holds both `daily-cost:reconcile` and `daily-cost:reconcile-finalize`.
- **`reopen` (`finalized → draft`):** Requires mandatory remarks (e.g., revised invoice or credit note received); retains full history in `cost_reconciliation_events`.

### 5.3 Permissions (`backend/app/services/provisioning.py` & `role_templates.py`)
- Reuse **`daily-cost:read`** and **`daily-cost:export`** so existing dashboard/report readers immediately see reconciled costs and export audited reports without losing access.
- Add two separately grantable capabilities under `daily-cost` (backfilled to **Owner roles only** in migration):
  - **`daily-cost:reconcile`** — create, update, soft-delete, and import (paired with `daily-cost:import`) draft cost reconciliations.
  - **`daily-cost:reconcile-finalize`** — finalize and reopen cost reconciliations (plus bulk finalize).
- Reuse **`daily-cost:restore`** and **`daily-cost:permanent-delete`** for Deleted Entries recovery/purge.
- Add optional IDVS invoice dropdown behind **`invoice-processing:read`** (readers without it see only the saved `linked_invoice_number_snapshot` string, never querying `invoice_idvs`).
- Add a role template entry in `role_templates.py` (*Cost Reconciliation Engineer*).

### 5.4 Audit Trail & Retention (`audit.py`, `dependencies.py`, `retention.py`)
- Every create, update, mode switch, finalize, reopen, soft delete, restore, permanent delete, bulk action, import, and export writes an `AuditLog` row (`entity_type`: `cost_reconciliation`, `cost_reconciliation_import`, `cost_reconciliation_export`).
- Register all three tables in `services/dependencies.py` (`REFERENCE_LABELS`), so attempting to purge a Well, AFE, Rig, Service, Vendor, Hole Section, Unplanned Section, or referenced draft Daily Sheet raises a clear `409` naming the blocking cost reconciliation(s).
- New tables include `organization_id` and zero secret columns, so **Database Browser**, **Backup & Recovery**, and **Report Builder** automatically support them with tenant scoping.

---

## 6. REST API Surface (`/api/v1/cost-reconciliation`)

All request models use `extra="forbid"` and `Decimal3` validation (`backend/app/schemas/cost_reconciliation.py`, `backend/app/api/cost_reconciliation.py`).

| Method & Path | Permission | Purpose |
|---|---|---|
| `GET /reference` | `daily-cost:read` | Rigs, wells (with scope statuses & `progress_completed_at`), AFEs (scope, currency, FX), currencies (with `is_default`), invoice stages, allocation methods, `can_link_invoices` flag. |
| `GET /workspace` | `daily-cost:read` | Master single-page dataset for one `well_id` (+ optional `afe_id`, `scope`, `cost_group`, `status`, `unplanned`, `proforma_pending`, `include_draft`): KPIs + unified list of all AFE-planned, unbudgeted, and unplanned-section services & non-mud consumables (plus optional read-only planned Mud Chemicals row linking to Mud Cost Analysis). |
| `GET /item-dates` | `daily-cost:read` | Chronological date breakdown (+ individual daily lines/rate items) for one target item on `well_id + afe_id`, merged with any saved `date_lines`. |
| `GET /invoices` | `daily-cost:read` + `invoice-processing:read` | Active IDVS invoices for the well (optional `vendor_id`) to pre-fill actual invoice reference & suggested amount. |
| `GET /overview` | `daily-cost:read` | Single-request per-well / per-scope reconciliation totals (mirrors `/daily-cost/mud-reconciliation-overview`) for Well-wise & Casing Policy comparison reports. |
| `GET /entries` | `daily-cost:read` | Filterable register of active reconciliation records (supports `?rig_id`, `?well_id`, `?afe_id`, `?scope`, `?mode`, `?status`, `?invoice_stage`, `?from`, `?to`). |
| `GET /entries/deleted` | `daily-cost:read` | Soft-deleted reconciliation records (loads independently of active reference metadata). |
| `GET /entries/{id}` | `daily-cost:read` | Full detail including `date_lines[]` and `events[]` history. |
| `POST /entries/preview` | `daily-cost:read` | Side-effect-free server calculation: validates anti-overlap & FX, returns `reconciled_total`, `delta`, and section/classification allocation preview. |
| `POST /entries` | `daily-cost:reconcile` (+ `reconcile-finalize` if `finalize=true`) | Create a lump-sum or date-wise reconciliation. |
| `PUT /entries/{id}` | `daily-cost:reconcile` | Atomic update of a draft reconciliation (`expected_revision` optimistic lock → `409` on conflict; supports mode switch with explicit confirmation). |
| `POST /entries/{id}/finalize` | `daily-cost:reconcile-finalize` | Lock draft → `finalized`. |
| `POST /entries/{id}/reopen` | `daily-cost:reconcile-finalize` | Reopen `finalized` → `draft` (mandatory remarks). |
| `POST /entries/bulk-finalize` | `daily-cost:reconcile-finalize` | Bulk finalize selected draft reconciliations. |
| `DELETE /entries/{id}` | `daily-cost:reconcile` | Soft delete draft reconciliation to Deleted Entries. |
| `POST /entries/bulk-delete` | `daily-cost:reconcile` | Bulk soft delete selected draft reconciliations. |
| `POST /entries/{id}/restore` | `daily-cost:restore` | Restore soft-deleted reconciliation (re-checks anti-overlap → `409` if conflict). |
| `POST /entries/bulk-restore` | `daily-cost:restore` | Bulk restore. |
| `DELETE /entries/{id}/permanent` | `daily-cost:permanent-delete` | Permanent delete (only when already soft-deleted). |
| `POST /entries/bulk-permanent-delete` | `daily-cost:permanent-delete` | Bulk permanent delete. |
| `GET /import-template` | `daily-cost:read` | Downloadable XLSX/CSV header contract for bulk import. |
| `POST /import` | `daily-cost:import` + `daily-cost:reconcile` | Atomic bulk import (all-or-nothing validation with row-numbered errors; supports both `lump_sum` and `date_wise`). |
| `POST /export-audit` | `daily-cost:export` | Audit log entry (`204`) for CSV/XLSX/PDF exports. |

### Backward-Compatible Additive Fields on Existing Payloads
To avoid breaking existing consumers while clearly exposing **both** pure recorded Actual Cost and final Reconciled Cost:
- `actual_amount` / `actual` retains the authoritative effective (reconciled) value for downstream comparisons (`cost_intelligence`, formulas, exports).
- Add explicit additive fields across `DailyCostOverview`, `DailyCostEntryOut`, `DailyCostComparison`, `DailyCostBudgetComparison`, `DailyCostWellTotals`, `DailyCostDailyRow`, `DailyCostAfePosition`, `DashboardKpis`, `DashboardWellRow`, `DashboardAfeRow`, `DashboardRigRow`, `DashboardCostGroupRow`, `DashboardDailyPoint`, `UsageMatrixOut`, `CasingPolicyComparisonWellOut`, and `CasingPolicyComparisonSummaryOut`:
  - `raw_actual_amount` / `raw_actual` (pure recorded daily sheets sum, pre-reconciliation)
  - `reconciled_amount` (final effective cost = `raw_actual + mud_adj + cost_recon_adj`)
  - `mud_reconciliation_adjustment`
  - `service_reconciliation_adjustment`
  - `consumable_reconciliation_adjustment`
  - `cost_reconciliation_adjustment` (`service + consumable`)
  - `total_reconciliation_adjustment` (`mud + service + consumable`)
  - `has_cost_reconciliation`, `has_any_reconciliation`, `reconciled_items_count`
  - On `DailyCostBudgetComparison`: `is_cost_reconciled`, `cost_reconciliation_mode`, `cost_reconciliation_adjustment`, `raw_actual_to_date`, `raw_actual_today` (preserved through `_club_scoped_service_rows`).

---

## 7. Complete Propagation & KPI Placement Matrix

| # | Screen / Service | Backend Change | UI & **Reconciled Cost** KPI / Column Change |
|---|---|---|---|
| 1 | **Cost Reconciliation** (`/daily-cost/reconciliation`) | New module (`cost_reconciliation.py`) | New single-page workbench with 6 KPI cards (`Recorded actual`, `Mud recon adj.`, `S&C recon adj.`, `Final reconciled cost`, `Items reconciled`, `Awaiting actual invoice`), 4 tabs (*By Service & Consumable*, *Reconciliation Register*, *Date-wise Ledger*, *Proforma → Actual Queue*), *Deleted Entries*, History drawer, Import, XLSX/CSV/PDF export, body-portal print sheet. |
| 2 | **Costing Dashboard** (`/business-dashboard`) | `services/business_dashboard.py`: call `resolve_portfolio_cost_reconciliation` right after mud reconciliation across `per_well`, `per_afe`, `group_actual`, `classification_amounts`, `section_facts`, `daily_facts`. | **Add `Reconciled cost` `StatCard` right next to `Actual cost`** (`Actual cost` shows `raw_actual_amount`; `Reconciled cost` shows `reconciled_amount` + signed delta hint). Add `RECONCILED AMOUNT` & `RECON ADJ.` columns in Well / AFE / Rig tables. Charts (`afe-actual`, `cost-mix`, `cumulative`) use reconciled cost with tooltip showing both recorded & reconciled. PDF export updated. |
| 3 | **Dashboard Well Drill-Through** (`DrillThroughPanel.tsx`) | `business_dashboard.well_detail`: apply `resolve_well_cost_reconciliation` to `well`, `afes`, `sections`, `activities`, `daily`, `cost_groups`. | **Add `Reconciled cost` KPI next to `Actual cost`**, add per-AFE `Reconciled` column, update drill-through PDF export. |
| 4 | **Command / Combined Dashboard** (`/`) | Reads `business_dashboard` `costingKpis`. | **Add `Reconciled cost` `StatCard` right next to `Actual cost`** in the Costing KPI strip. |
| 5 | **Daily Cost Register** (`/daily-cost`) | `list_entries`, `latest_entry_per_rig`, `_cumulative_cost_index`, `overview`: keep `entry.total_cost` untouched; add `reconciled_total_cost`, `reconciled_total_cost_usd`, `reconciliation_adjustment`; include S&C adjustments in cumulative running total. | Add **Cost Reconciliation** shortcut in Working Scope strip (`scopeLink` carries `rig_id` & `well_id`). Add `RECONCILED TOTAL` column next to `DAILY TOTAL`, badge on adjusted dates, updated `CUMULATIVE TO DATE` using reconciled cumulative (tooltip shows raw vs reconciled), and `Reconcile` quick link on well folder header. |
| 6 | **Daily Cost Sheet** (`/daily-cost/entries/:id`) | `_comparison(..., as_of=entry.cost_date)`: apply active `date_wise` (`<= as_of`) and `lump_sum` (`effective_date <= as_of`). Submitted sheet lines remain unmodified. | **Add `Reconciled cumulative` `StatCard` right next to `Cumulative cost to date`** (plus `Reconciled day cost` hint when this date is overridden). Show subtle read-only badge on a submitted line if a date-wise reconciliation adjusts it, plus a quick link to `/daily-cost/reconciliation`. |
| 7 | **Printed Daily / Well / Bulk Cost Report** (`DailyCostPrintSheet.tsx`) | Consumes updated `_comparison` / `well_cost_summary` payloads + optional `costReconciliation` summary. | Page-1 cover `Services and consumables cost` reflects reconciled numbers with subtle `*` indicator & single-line legend; `AFE vs actual summary` prints reconciled `Services` & `Consumables` (`comparison_services`, `comparison_consumables`) matching `comparison_actual` + compact recorded-vs-reconciled note (without disturbing the page-1 grid placements). Pages 2+ keep original daily lines verbatim **and** append a *Services & Consumables Reconciliation Schedule* section when reconciliations exist. |
| 8 | **Well Cost Analysis** (`/daily-cost/analysis/:wellId`) | `well_cost_summary`: apply resolver across `totals`, `daily`, `afes`, `factors` (all 10 dimensions), `budget_lines`, `forecast`, `out_of_scope`, `criteria` pivot, `warnings`, and new `cost_reconciliation` block. | **Add `Reconciled cost` `StatCard` right next to `Actual to date`** (`Actual to date` = `raw_actual`, `Reconciled cost` = `comparison_actual` + delta hint). Add *Services & Consumables Reconciliation* summary panel (mirroring the Mud Reconciliation panel) with deep link. Add `Recorded` & `Recon adj.` columns to AFE position & budget comparison tables. Update PDF export. |
| 9 | **Well-wise Cost Comparison** (`/reports/well-cost-comparison`) | Batch endpoint `GET /cost-reconciliation/overview`. | **Add `RECONCILED COST` column right next to `ACTUAL COST`** (plus `RECON ADJ.`). `ACTUAL INCL. LIH`, `ACTUAL USD (STD)`, `AFE BALANCE`, and `ACTUAL / AFE %` calculate from reconciled cost. |
| 10 | **Casing & Completion Policy Comparison** (`/reports/casing-policy-comparison`) | `services/casing_policy_report.py`: apply scope-aware cost reconciliation for **both** Drilling and Completion; adjust `unplanned_amounts` for unplanned-section reconciliations. | **Add `RECONCILED COST` column right next to `ACTUAL COST`** on both policy summary and well drill-through grids. |
| 11 | **Usage & Cost Matrix Reports** (`/reports/service-wise-cost`, `vendor-wise-cost`, `drill-bits-usage`, `mud-chemicals-usage`, `npt-upa`) | `services/usage_reports.py`: merge cost-reconciliation delta facts into `_facts()` (cost only — physical quantities and NPT/UPA durations untouched; `unplanned` filter honours `is_unplanned_section`). | **Add `Reconciled cost` KPI next to `Actual cost`** in `UsageReportShell` & `NptUpaReportView`. Matrix cells show reconciled cost; detail table exposes `Recorded`, `Recon Adj.`, and `Reconciled` columns. Matrix Excel export (`matrixWorkbook.ts`) stays intact. |
| 12 | **Cost Intelligence & AI Review** (`/reports/cost-intelligence`) | Inherits reconciled figures from `business_dashboard`; excludes `lump_sum_reconciliation_adjustment` from daily z-score/CUSUM spike detection; passes `cost_reconciliation_adj` to `cost_intelligence_ai.py`. | **Show `Reconciled cost` alongside `Recorded cost`** in KPI strip, well table, and PDF export; note the reconciliation basis in Methodology. |
| 13 | **Well Bundle PDF** (`lib/wellBundlePdf.ts`) | Uses updated `cost-summary` + `cost-report`. | Inherits reconciled figures and appends a compact *Services & Consumables Reconciliation* summary block inside the Costing bundle when reconciliations exist. |
| 14 | **In-App Guide / Assistant & AI Context** (`assistant.py`, `ai_context.py`) | Add `SYSTEM_MEMORY` entry (`cost-reconciliation`); expose both recorded actual and reconciled cost (with S&C + mud deltas) in answers & multi-well comparisons. | Deterministic citations link to `/daily-cost/reconciliation`. |
| 15 | **Reports Overview** (`/reports`) | Consumes updated `DailyCostOverview`. | Surface reconciled cost / reconciled wells summary hint where `daily-cost:read` applies. |

---

## 8. Single-Page UI/UX Design (`pages/CostReconciliation.tsx`)

Follows all 16 **Standing product conventions** and the Petrol & Porcelain token layer (`designSystem.ts`, `--wcp-*` CSS variables, zero hardcoded colours/radii/emojis/animations, full Light & Dark parity):

1. **Navigation & Entry Points**
   - Sidebar (`Layout.tsx`) under **Daily Cost Management**, directly below *Mud Cost Analysis*: **Cost Reconciliation** (`/daily-cost/reconciliation`, `BalanceOutlined` or `FactCheckOutlined`, guard `daily-cost:read`).
   - Shortcut button in `DailyCostManagement.tsx` Working Scope strip with `scopeLink`.
   - Deep links from `DailyCostAnalysis.tsx` and `DailyCostSheet.tsx`.
   - `CommandSearch.tsx` (`⌘K`) entry.
2. **Scope Toolbar & Shared Memory**
   - Rig → Well → Scope (`All / Drilling / Completion`) → AFE selector → `Include draft sheets` toggle → `Deleted entries (n)` toggle.
   - Reads `?rig_id=&well_id=&afe_id=` from URL and syncs with `activeScope.ts` (`readActiveScope` / `writeActiveScope`).
   - `ContextBar` displays Well · Rig · Scope status tag (`Active` / `Final review` / `Completed`) · Progress completed date · Standard currency.
3. **Dismissible Cautions (`CAUTION_PAGE = 'cost-reconciliation'`)**
   - Frozen well notice when `Completed`.
   - Recorded-drift alert when any item's daily lines changed after reconciliation.
   - Mud Chemicals reminder linking directly to `/daily-cost/mud-cost-analysis`.
   - Open-progress note when `progress_completed_at` is blank.
   - Companion `<RestoreCautions page={CAUTION_PAGE}/>`.
4. **Main Editor Dialog (`CostReconciliationDialog.tsx`, `FormDialog maxWidth="xl"`)**
   - Cancel-only dismissal (no backdrop/Escape/X close) with unsaved-changes protection (*Save & close / Discard changes / Continue editing*).
   - Live summary ribbon (server-priced via debounced `POST /entries/preview`): `AFE Planned` · `Live Recorded` · `Reconciled Total` · `Variance (Δ)`.
   - **Mode A — Lump sum:** Input currency (preloaded AFE standard / workspace default) · FX rate · Final amount · Effective date (default latest recorded date) · Allocation rule (`Proportional` | `Planned only`) · Expandable section/classification split preview.
   - **Mode B — Date-wise (`DateWiseWorksheet.tsx`):** One row per operating date where the service/consumable ran; blank = unchanged (keeps recorded cost); typing an amount on one date updates only that date and recomputes the live total (`Enter`/`Tab`/arrow navigation + Excel paste). Optional **Expand lines** toggle on any date with multiple lines (e.g., Planned `Operation` vs NPT `Standby`) to override a single line cleanly.
   - **Commercial / Invoice Panel:** `Invoice stage`, optional **Link IDVS invoice** picker (only if caller holds `invoice-processing:read`), `Proforma reference` & `Proforma amount`, `Actual invoice number` & `Actual invoice date`, mandatory `Remarks`.
   - **Action buttons:** `Cancel`, `Save draft`, `Save & finalize` (when authorized).
5. **Four ARIA-Wired Tabs + Deleted Entries**
   - **By Service & Consumable** (default single-page workbench, filter chips: *All / Services / Consumables / AFE Planned / Unplanned / Reconciled / Unreconciled / Awaiting actual invoice / Recorded drifted*).
   - **Reconciliation Register** (cross-well flat register with quick/advanced/date filters, 20/50/100 paging, bulk actions, XLSX/CSV/PDF export).
   - **Date-wise Ledger** (flat per-date reconciled lines for audit/finance export).
   - **Proforma → Actual Queue** (items tagged `proforma`, with one-click **Update with actual invoice**).
   - **Deleted Entries** (`?view=deleted`, independent loading, Restore & Permanent Delete with `<FormDialog danger>`).
6. **History Drawer (`CostReconciliationHistoryDialog.tsx`, `PanelDialog`)**
   - Shows immutable `cost_reconciliation_events` timeline (e.g., Proforma → Revised Invoice → Finalized → Reopened → Credit Note → Re-finalized).
7. **Import & Print / PDF**
   - Reuses shared `ImportDialog` (XLSX/CSV upload, template download, preview, inline row-numbered errors).
   - `CostReconciliationPrintSheet.tsx` rendered via `createPortal(sheet, document.body)` (matching AFE/Daily/Mud print rule) and previewable through `ReportViewDialog`.

---

## 9. Phased Delivery Plan & Exact File Map

### Phase 1 — Persistence, Migration & RBAC
- **Create:** `backend/app/models/cost_reconciliation.py` (`CostReconciliation`, `CostReconciliationDateLine`, `CostReconciliationEvent`)
- **Modify:** `backend/app/models/__init__.py` (export new models)
- **Create:** `backend/alembic/versions/<rev>_add_cost_reconciliations.py` (down_revision `f8a1c6d2e940`; creates 3 tables, constraints, partial unique index, backfills `daily-cost:reconcile` & `daily-cost:reconcile-finalize` to Owner roles)
- **Modify:** `backend/app/services/provisioning.py`, `backend/app/services/role_templates.py`
- **Modify:** `backend/app/services/dependencies.py` (`REFERENCE_LABELS`), `backend/app/services/retention.py`, `backend/app/services/well_lifecycle.py` (block `complete` while draft reconciliations exist; freeze helper)

### Phase 2 — Pure Domain Engine, Service & REST API
- **Create:** `backend/app/domain/cost_reconciliation.py` (pure Decimal arithmetic: lump-sum & date-wise resolution, largest-remainder proportional allocator, anti-overlap validator, target signature builder, drift calculation)
- **Create:** `backend/app/schemas/cost_reconciliation.py` (strict `extra="forbid"`, `Decimal3` DTOs)
- **Create:** `backend/app/services/cost_reconciliation.py` (workspace builder, item-dates drill-down, preview, CRUD, finalize/reopen, bulk actions, soft-delete/restore/purge, atomic import, export audit, `resolve_well_cost_reconciliation`, `resolve_portfolio_cost_reconciliation`, `cost_reconciliation_overview`)
- **Create:** `backend/app/api/cost_reconciliation.py`
- **Modify:** `backend/app/main.py` (register router + bump `API_VERSION` to `"0.36.0"`)

### Phase 3 — Backend Propagation Across Reports & Dashboards
- **Modify:** `backend/app/schemas/daily_cost.py`, `backend/app/services/daily_cost.py` (`_comparison`, `_club_scoped_service_rows`, `_cumulative_cost_index`, `list_entries`, `latest_entry_per_rig`, `overview`, `well_cost_summary`, `get_day`)
- **Modify:** `backend/app/schemas/business_dashboard.py`, `backend/app/services/business_dashboard.py` (`dashboard`, `well_detail`)
- **Modify:** `backend/app/schemas/usage_reports.py`, `backend/app/services/usage_reports.py` (`matrix_report`, `npt_upa_report`)
- **Modify:** `backend/app/schemas/casing_policy_report.py`, `backend/app/services/casing_policy_report.py`
- **Modify:** `backend/app/schemas/cost_intelligence.py`, `backend/app/services/cost_intelligence.py` (spike-detection lump-sum guard + reconciled fields), `backend/app/services/cost_intelligence_ai.py`
- **Modify:** `backend/app/services/assistant.py` (`SYSTEM_MEMORY` entry + computed answer labels), `backend/app/services/ai_context.py`

### Phase 4 — Frontend Single-Page Reconciliation Module
- **Create:** `frontend/src/lib/costReconciliation.ts` (typed API client, formatters, import template builder, target helpers)
- **Create:** `frontend/src/components/cost-reconciliation/DateWiseWorksheet.tsx`
- **Create:** `frontend/src/components/cost-reconciliation/CostReconciliationDialog.tsx`
- **Create:** `frontend/src/components/cost-reconciliation/CostReconciliationHistoryDialog.tsx`
- **Create:** `frontend/src/components/cost-reconciliation/CostReconciliationPrintSheet.tsx`
- **Create:** `frontend/src/pages/CostReconciliation.tsx`
- **Modify:** `frontend/src/App.tsx`, `frontend/src/components/Layout.tsx`, `frontend/src/components/CommandSearch.tsx`, `frontend/src/styles.css` (print rules for `.cost-recon-print-sheet`)

### Phase 5 — Frontend Reconciled Cost KPI & Report Surfaces
- **Modify:** `frontend/src/lib/api.ts` (`REQUIRED_API_VERSION = '0.36.0'`), `frontend/src/lib/dailyCost.ts`, `frontend/src/lib/businessDashboard.ts`, `frontend/src/lib/usageReports.ts`, `frontend/src/lib/casingPolicyReport.ts`, `frontend/src/lib/costIntelligence.ts`
- **Modify:** `frontend/src/pages/BusinessDashboard.tsx`, `frontend/src/pages/CombinedDashboard.tsx`, `frontend/src/components/business-dashboard/DrillThroughPanel.tsx`
- **Modify:** `frontend/src/pages/DailyCostManagement.tsx`, `frontend/src/pages/DailyCostSheet.tsx`, `frontend/src/pages/DailyCostAnalysis.tsx`
- **Modify:** `frontend/src/components/daily-cost/DailyCostPrintSheet.tsx`, `frontend/src/components/daily-cost/WellCostPrintDialog.tsx`, `frontend/src/components/daily-cost/BulkDailyCostPrintDialog.tsx`
- **Modify:** `frontend/src/pages/WellCostComparisonReport.tsx`, `frontend/src/pages/reports/CasingPolicyComparisonReport.tsx`
- **Modify:** `frontend/src/components/reports/UsageReportShell.tsx`, `frontend/src/components/reports/NptUpaReportView.tsx`
- **Modify:** `frontend/src/pages/CostIntelligence.tsx`, `frontend/src/pages/Reports.tsx`, `frontend/src/lib/wellBundlePdf.ts`

### Phase 6 — Verification & Documentation (No `pytest`, No `gh` Checks)
- Backend `python3 -m py_compile` + AST unbound-name scan across all new/modified Python modules.
- Alembic round-trip check (`upgrade head → downgrade -1 → upgrade head`) on a throwaway SQLite database; single-head check.
- Standalone Python service-level smoke script (in `/tmp`, **not `pytest`**) covering:
  1. Lump-sum upward (`50,000 → 50,155`, `Δ = +155`) & credit note (`50,000 → 49,200`, `Δ = -800`).
  2. Date-wise single-date override (`Day 3: 10,000 → 10,155`; Days 1, 2, 4, 5 untouched; date-range windows exact).
  3. Line-level override on a multi-line date (Planned `Operation` vs NPT `Standby`).
  4. Mode switch `lump_sum ↔ date_wise` with confirmation and event log.
  5. Proforma → Actual invoice → Credit note revision chain (`cost_reconciliation_events`).
  6. Unplanned-section service + unbudgeted service reconciled independently of AFE-planned service.
  7. Non-mud consumables (item-level & category-level + anti-overlap `409`).
  8. Planned-section `Mud Chemicals` rejected (`422`); unplanned-section `Mud Chemicals` accepted.
  9. Multi-currency invoice entry & USD standardization (without altering baseline FX).
  10. Conservation invariants across `_comparison`, `well_cost_summary`, `business_dashboard`, `usage_reports`, and `casing_policy_report`.
  11. Cost Intelligence lump-sum spike guard (no false unusual-day finding).
  12. Recorded-drift detection when a daily sheet is modified after reconciliation.
  13. Submitted daily sheet immutability check (zero column mutations on `daily_cost_entries` / lines).
  14. Well lifecycle gates (`Completed` frozen `409`, draft reconciliation blocks `complete` `409`).
  15. Soft-delete, restore (including conflict `409`), permanent delete, optimistic locking (`409`), RBAC (`403`), and cross-tenant isolation (`404`).
- Regenerate route inventory (`python -m app.core.route_inventory` → `docs/SECURITY_ROUTE_INVENTORY.json`, zero violations).
- Frontend: `npx tsc -b --noEmit`, `npm run build`, and existing UI/token static checks (`make ui-check`).
- Update `.agent/memory/project.md` (including registering `CAUTION_PAGE = 'cost-reconciliation'`), write operator guide `docs/cost-reconciliation.md`, and run `make graph`.

---

## 10. Open Decisions for User Confirmation

Please confirm if you want to proceed with the **recommended defaults** below or adjust any item before implementation begins:

| # | Decision | Recommended Default | Alternative(s) |
|---|---|---|---|
| **D1** | **When can reconciliations be entered?** | Allowed whenever the scope has daily sheets (`Active` or `Final review`), with a dismissible caution if `progress_completed_at` is blank; **frozen** once `Completed`. | Strictly gate until `progress_completed_at` is set or scope is in `Final review`. |
| **D2** | **Zero-daily-line (late invoice) items** | Allow reconciling an AFE-planned or Master Data service/consumable even with `0` recorded daily lines (e.g., late demob/call-out invoice), tagged *Invoice-only*. | Allow reconciliation only for items that already have ≥ 1 daily cost line. |
| **D3** | **Eligible cost groups** *(MODIFIED BY USER)* | **Approved:** **Services** (planned, unbudgeted, unplanned sections) + **Non-mud Consumables** (`Cement Additives`, `Fuel`, `Drill Bits`). **ALL `Mud Chemicals` (both planned-section AND unplanned-section) stay exclusively in Mud Cost Analysis.** | Tangibles excluded in v1. |
| **D4** | **Workflow status** | `draft → finalized` with a one-click **Save & finalize** action and **Reopen** (remarks required). Draft reconciliations follow each report's `include_draft` toggle; draft reconciliations block marking the well `Completed`. | No draft status — every save applies immediately (like LIH register). |
| **D5** | **Lump-sum anchor date & split** | Anchored on `effective_date` (default: item's latest recorded cost date on the AFE, leaving mid-well historical daily sheets undisturbed). Split defaults to **proportional** across the item's recorded lines (largest-remainder to `0.001`), with per-record switch to **Planned only**. | Always book 100% of lump-sum delta to `Planned` (matching Mud Cost reconciliation). |
| **D6** | **KPI values when side by side** | **`Actual cost`** shows pure unadjusted recorded daily cost; **`Reconciled cost`** sits beside it showing final effective cost (`recorded + mud adj + S&C adj`, with signed delta hint — or matching actual with *"No reconciliations applied"*). All balances, % used, variances, forecasts, and charts use `Reconciled cost`. | Display `—` for `Reconciled cost` on a single well when no reconciliations exist (portfolio totals still include all wells). |
| **D7** | **RBAC permissions** | Reuse `daily-cost:read` / `export` / `restore` / `permanent-delete`; add **`daily-cost:reconcile`** (create/edit/delete/import) and **`daily-cost:reconcile-finalize`** (finalize/reopen), backfilled to Owner roles only. | (b) Reuse existing `daily-cost:create/update/submit/reopen`. (c) Separate `cost-reconciliation:*` namespace. |
