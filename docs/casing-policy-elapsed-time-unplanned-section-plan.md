# Implementation plan: Casing & Completion Policies, Elapsed Time pages, Unplanned sections, Policy reports

**Status:** approved 2026-12-01. Decisions D1–D11 are recorded in §10 below and override the recommendations in §9 where they differ (D6 changed). Implementation follows §8.
**Base:** `main` at `5c8af53`, branch `arena/ff4abf85-wellsenseiq`.
**Current API:** 0.28.0. **Alembic head:** `c7d8e9f0a1b2` (the new migrations chain after it).
**Standing rules:** the Operations and Costing modules stay separate (`docs/operations-costing-decoupling.md`). Nothing new may create a foreign key or read path between `ops_*` and `afe*`/`daily_cost*` tables. Reports, which sit in layer 3, may read both.

---

## 0. What the repository already has (findings that shape the plan)

| Area | Finding | Consequence |
|---|---|---|
| Hole Sections master | Config-driven module in `api/master_data.py` (`MODULES`). Activities already uses a typed `type_field` with fixed values. | A "Casing & Completion Policies" module can use the same generic CRUD, import, export, soft-delete and audit path. The Scope field is a `type_field`. |
| Well status ladder | `services/well_lifecycle.py` is the single state machine. "Active" is reached by the `start` and `reactivate` moves, **and automatically** by `auto_start()`. `auto_start()` is called from the first daily cost sheet (`services/daily_cost.py` ~L1214) and from a recorded spud (~L5971). | Requiring a policy before a scope becomes Active must cover all three paths. A check only on the Start button would be bypassed by the first daily sheet. |
| Well create | `POST /rig-well/wells` accepts `status: upcoming \| active`, so a well can be created already Active. | The policy requirement also applies on create when `status=active`. |
| Well import | `POST /rig-well/wells/import` (~L2553) has its own row parser. | The import template gains two policy-code columns, and the same rule applies to rows that import as Active. |
| Operations Log | Operation Summary → **By day** → **Operations Log** tab (`pages/operations/Summary.tsx`, `activityCols` ~L389) already shows Date, From/To (WAT), Hole Section, Phase, Sub-phase, Activity, Allocation, Cause, Operations and Agency. | The table you described already exists. Per your instruction it is **not** rebuilt. Only the KPI strip is added. |
| Costing allocation | Daily cost lines already carry Activity, Sub Activity, Hole Section and Phase (`DailyCostLine`). Hours exist only on **Day Rate service lines whose quantity unit is `hours`**. `services/operational_time.py::record_service_allocation` is the canonical hour definition used by MIS. | The Costing Elapsed Hours page can read existing data with no new input. Its limitation is listed in §2.4. |
| Section validation | `_validate_scope()` (`services/daily_cost.py` ~L1300) rejects any section that is not in the AFE's **locked** well plan (`DailyCostBaselineSection`, immutable). | This is the reason an unplanned section cannot be entered today. It is also why the fix must not edit the locked baseline. |
| Existing "unplanned" concept | `manual_unplanned` services with budget key `unplanned:service:<id>` are *unbudgeted items* (no AFE rate). They count as out of scope (`out_of_scope`, ~L6969). | This is different from an unplanned section. The plan keeps both and names them differently (§3.1). |
| Planned vs actual comparison | `pages/WellCostComparisonReport.tsx` computes its figures **in the browser**, from five API calls (~L107–116). | The new policy report should compute money and days **on the server** (`Decimal`) rather than copy this pattern. |
| Reports nav | Reports overview (`pages/Reports.tsx`) lists report cards. | The new policy report gets a card and a route. |
| Migration head | Verified by parsing the revision chain: `c7d8e9f0a1b2`. | New migrations use `down_revision = "c7d8e9f0a1b2"`. |

---

## 1. Casing & Completion Policies (request 1)

### 1.1 Master data

- New master-data module key `casing-policies`, label **Casing & Completion Policies**, placed in Master Data next to Hole Sections.
- Model `CasingCompletionPolicy(MasterDataRecord)`, table `casing_completion_policies`:
  - `policy_code` String(50), required
  - `policy_name` String(150), required
  - `policy_scope` String(20), required, one of **`Drilling`** or **`Completion`** (`type_field` pattern, like Activity type)
  - `description`, `is_deleted`, `deleted_at` (inherited)
- Unique key: `(organization_id, policy_scope, policy_code)`. This lets Drilling and Completion each have a code `STD-01` without clashing. See decision D1.
- Standard Master Data behaviour: create, edit, soft delete, restore, permanent delete, bulk actions, import (.xlsx/.csv with preview and row errors), export (.xlsx/.csv/PDF), audit, pagination 20/50/100, quick search and advanced filters. The module reuses `master-data:*` permissions, as all other master modules do.
- Soft delete is **refused while any live well references the policy**. This uses the existing `assert_no_dependencies` pattern. Deleted policies are never silently detached from wells.

### 1.2 Well data

Migration 1 (see §5) adds to `wells`:

- `drilling_casing_policy_id` (FK → `casing_completion_policies.id`, `ON DELETE RESTRICT`, nullable)
- `completion_casing_policy_id` (same FK, nullable)

Columns are typed FKs, with no JSON. The service layer checks that the drilling field points to a `Drilling` policy and the completion field to a `Completion` policy. The database cannot express this check cheaply, so the write path enforces it and tests cover it.

### 1.3 Entry rules

| Moment | Rule |
|---|---|
| Create well (`POST /rig-well/wells`) | Form shows **Casing policy** when Drilling is in scope and **Completion policy** when Completion is in scope (matching the existing "Drilling & Completion / Drilling only / Completion only" presets). Both are **optional** while the scope is Upcoming. |
| Create or import with `status = active` | Policy for each created scope is **mandatory**. |
| Edit well | Policies can be set or changed while a scope is Upcoming. Once Active, a policy can be changed but not cleared (see D2). Every change is audited with before and after values. |
| Start scope (`start`, Upcoming → Active) | **Mandatory** for that scope. Refused with a 409 that names the missing policy and says where to set it. |
| Reactivate (Final review → Active) | Mandatory if the policy is somehow empty. Normally it is already set. |
| Automatic start (first daily cost sheet, recorded spud) | Mandatory. The save fails with a clear message and a link to Rig & Well. The sheet is not created in a half state. This is the path the user most likely meets, so it is covered explicitly (D3). |
| Legacy active wells | Already Active with no policy, so no transition is triggered. They appear in the register with a dismissible caution "Policy not set" and in the policy report under **Not assigned**. A bulk action **Set casing / completion policy** on the register fixes them in one step (D4). |

The rule is written once, in `well_lifecycle._state_reason()` and `auto_start()`, so every module shares it. This matches the existing "one state machine" rule in the memory file.

### 1.4 API

- `GET /rig-well/wells` and `GET /rig-well/wells/{id}` return `drilling_casing_policy` and `completion_casing_policy` as `{id, code, name} | null`.
- `WellCreate`, `WellUpdate` and import rows accept `drilling_casing_policy_id`, `completion_casing_policy_id` (or the codes on import).
- `GET /rig-well/wells` gains `casing_policy_id` and `completion_policy_id` filters, and `policy_status=set|missing`.
- The Wells register gains two columns and two filters.
- Permissions: unchanged. Create and edit use `rig-well:create` and `rig-well:update`. Master data uses `master-data:*`.

### 1.5 UI

- **Master Data → Casing & Completion Policies** page, same layout as Hole Sections, with a Scope column and Scope filter.
- **Wells → Add well / Edit well**: two selects, each filtered to its scope, with helper text "Select when known. Required before this scope can become Active."
- **Status change dialog**: when the move is Start (or a daily sheet is about to start a scope), a policy select is shown inside the dialog if the policy is missing. Saving the policy and starting the scope happens in one action. Unsaved-changes protection applies (convention 15).
- **Register**: policy columns, a "Policy not set" tag on Active scopes that lack one, and the bulk action.

---

## 2. Elapsed time pages (request 2)

### 2.1 Operation module

**Operations Log table: no new page.** The Operation Summary → By day → Operations Log tab already contains the columns you listed. The only addition is a KPI strip above the table, showing totals for the rows on screen: rows, total hours, total days (hours ÷ 24, three decimals), PT / UPA / NPT hours and days, and number of hole sections and phases. This is a small change inside the existing tab.

**New page: Elapsed days** (route `/operations/elapsed-days`, nav item between **Daily reports** and **Operation summary**, permission `ops-report:read`).

- Filters: Rig, Well, Scope, From/To (WAT date range as its own control group), include draft reports toggle, plus the standard quick search and advanced filters.
- Table, one row per **Phase × Activity × Sub-phase** within a hole section:
  - Hole section, Phase, Sub-phase, Activity, Activity type
  - Entries (count of log lines), Elapsed hours, **Elapsed days** (three decimals), share of total %
  - Split columns: PT days, UPA days, NPT days (from Allocation)
- KPIs at top: total elapsed days, total hours, number of phases, number of activities, PT / UPA / NPT share, and the first and last log date.
- Source: the same operations activity rows that feed the Operation Summary, computed by a new function in `services/operations/summary.py` (or a sibling module). It reads **only `ops_*` tables**.
- Export: XLSX, CSV, PDF, with audit.
- No cost figure appears on this page, consistent with the decoupling record.

Definition to confirm (D5): elapsed days = Σ log-line duration ÷ 24 (includes NPT and UPA, as the Operation Summary's "Phase & Section" tab does), and only confirmed reports are counted unless the draft toggle is on.

### 2.2 Costing module

**New page: Elapsed Hours** in **Daily cost** navigation, placed immediately **before Well Cost Analysis** (route `/daily-cost/elapsed-hours`, permission `daily-cost:read`).

- Filters: **Rig → Well → Scope** (Drilling / Completion), From/To date range, plus quick search and advanced filters.
- Table, one row per **Date × Hole Section × Phase × Activity & Sub Activity**:
  - Date, Elapsed Hours, Hole Section, Phase, Activity & Sub Activity (exactly your column set).
- KPIs at top: total elapsed hours, elapsed days (hours ÷ 24), days with allocated time, average hours per allocated day, hours by classification (Planned, UPA, NPT), number of sections, phases and activities, and the number of days that have less than 24 allocated hours.
- Calculation: the canonical definition in `services/operational_time.py` (`record_service_allocation`). Within each allocation (date, sheet, classification, activity, sub-activity, section, phase, owner), the greatest hour value is taken once, so repeated service charges are not double counted. The 24-hour limit is already enforced on save.
- Reads **only `daily_cost_*` tables and master data**. It does not read any `ops_*` table.

### 2.3 Why the two pages calculate separately

As you asked, each module calculates from its own input. The two pages will not be reconciled automatically. The page headers will say so, which avoids confusion later when the modules are merged.

### 2.4 Limitation to decide (D6)

Costing hours exist only on Day Rate service lines booked in **hours**. A line booked in **days** (quantity 1 per day) contributes no hours. A sheet that uses only day units would show zero elapsed hours for that allocation. The page will show a warning on any date that has allocations but no hours. Options:

- **A (recommended, no schema change):** keep the derivation from existing lines and show the warning. Users book the rig-hours service in hours.
- **B:** add an explicit "Elapsed hours" input per allocation on the line dialog. This is a new data-entry field and needs its own validation and migration.

### 2.5 The Costing example image

I checked the repository for the Costing reference image you mentioned. The only candidate, `MODEL REPORTS/REVISED DAILY REPORT TABLE PLACEMENTS.jpg`, is the Daily Cost **print layout** (blocks such as Services cost, Consumables cost, LIH and UPA summary). It is not the elapsed-hours example. The Costing page layout will be built from your example once you upload it. The rest of the plan does not depend on it.

---

## 3. Unplanned sections without changing the SOW or AFE (request 3)

### 3.1 The problem and the distinction

Today a daily line can only use a section, phase or service that is in the **locked** AFE well plan. A drilled section that was never planned cannot be entered at all.

The plan keeps four categories distinct, and every line belongs to exactly one:

| Category | Meaning | Where its cost goes | Status |
|---|---|---|---|
| AFE-budgeted | Section and phase are in the locked plan, service/item is in the AFE | Group total, planned against AFE allowance | Unchanged |
| **Unplanned section** (new) | The section is **not** in the locked plan, but the work is services or consumables | **Services or Consumables total**, highlighted, AFE unchanged | New |
| Unbudgeted item (existing) | Service or consumable not in the AFE, entered with a manual rate | Group total, counted as out of scope | Unchanged |
| Other expense (existing) | LIH, hole problem, fishing, claims and so on | Own group, deducted from AFE | Unchanged |

Precedence: an unplanned-section line is never also counted as an unbudgeted item, so no amount is counted twice.

### 3.2 Options considered

| Option | Description | Verdict |
|---|---|---|
| A. Use **Other expenses** | Enter section work as other expenses | Rejected. It puts the work in a separate group, but you asked for Services and Consumables totals. |
| B. Free-text section on the line | Type a section name | Rejected. No Master Data link, so reports and filters cannot group it. |
| C. Add to the AFE or SOW automatically | Create a SOW change | Rejected. You said the AFE must stay the same. The existing SOW adjustment remains the route for formal plan changes. |
| D. Edit the locked baseline | Let users add sections to the baseline | Rejected. It breaks the immutable-baseline rule. |
| **E. Unplanned section register on the sheet's well scope (recommended)** | A small, explicit record per well scope, linked to Master Data hole sections. Lines reference it and go to Services or Consumables. | **Recommended.** |

### 3.3 Recommended design (E)

**Declaring an unplanned section.** A new panel on the daily cost register for the well (scope-aware): **Unplanned sections (outside AFE)**. Fields: Hole section (Master Data), phases (Master Data, optional), from depth and to depth, first date used (defaults to the sheet date), and a **mandatory reason** (≤500 characters). Creating it does **not** touch the AFE, the locked baseline, planned days or the SOW.

- Available only while the scope accepts costing (`accepts_planning` / `planning_blocker`), so Final review and Completed scopes are refused, as for every other cost entry.
- Soft delete and restore, using the Deleted Entries flow. Delete is refused while live lines reference the section.
- One live record per well, scope and hole section.

**Entering costs against it.**

- On the daily sheet's section dropdown, AFE sections come first. A separate group **Unplanned sections (outside AFE)** follows, each with an amber tag.
- Only **Services** and **Consumables** lines may use an unplanned section. Tangibles and other expenses are refused for it (D7).
- Service rate: if the service has an AFE rate on another section, that rate is offered as the default and the line is marked as using an AFE rate outside its section. If there is no rate, the line needs a manual rate and a reason, as unbudgeted services do today.
- Consumable rate: the locked catalogue rate snapshot, as today.
- Remarks are mandatory on unplanned-section lines.
- Phase: chosen from the phases declared for that section, or from Master Data if none are declared.

**What changes in totals.**

- `services_total` and `consumables_total` on the entry include these lines, as you asked.
- Two new stored totals on the entry, `unplanned_services_total` and `unplanned_consumables_total`, carry the highlighted amount. The stored-total pattern already matches the existing columns.
- AFE allowance, planned days, SOW and locked baseline are unchanged.
- These lines are **excluded from** `out_of_scope`, because they have their own category (D8). The AFE-vs-actual panel shows the group overrun and a separate line "of which unplanned section".

**Where it is highlighted.**

- Sheet: amber row tint, an "Unplanned section" chip, and a subtotal row in the Services and Consumables groups.
- Analysis page (`DailyCostAnalysis`): a KPI card "Unplanned section cost", and a panel listing unplanned sections with their cost, days and share.
- Print sheet: a labelled sub-line in the Services and Consumables schedules.
- Reports: a column in service-wise and consumables reports, and a filter.

### 3.4 Data model (migration 2)

- `daily_cost_unplanned_sections`: `id`, `organization_id`, `well_id`, `scope`, `hole_section_id` (FK `hole_sections`), `section_code_snapshot`, `section_name_snapshot`, `from_depth`, `to_depth`, `reason`, `is_deleted`, `deleted_at`, `created_by`, `created_at`, `updated_at`. Check constraints on scope and depths.
- `daily_cost_unplanned_section_phases`: `unplanned_section_id`, `phase_id`, `sort_order`.
- `daily_cost_service_lines` and `daily_cost_consumable_lines`: add `unplanned_section_id` (nullable FK). Add a check that it is set only for Services or Consumables.
- `daily_cost_entries`: add `unplanned_services_total`, `unplanned_consumables_total` (Numeric, default 0).
- No JSON columns, as required.

### 3.5 Permissions

Propose reusing `daily-cost:update` for creating or deleting unplanned sections, and `daily-cost:read` for viewing (D9). A new dedicated permission would need a migration backfill to owner roles, following the existing pattern.

### 3.6 Risks and mitigations

- **Overrun looks like a fault.** Services and Consumables will exceed AFE. Mitigation: the highlight, the separate "of which unplanned section" line, and a caution on the analysis page.
- **Double counting with unbudgeted items.** Mitigated by the precedence rule (§3.1) and a test for each case.
- **Locked baseline and history.** Nothing in `daily_cost_baseline_*` is written. Old sheets remain valid.
- **Rate mismatch.** Mitigated by using AFE rates where they exist and requiring a reason otherwise.

---

## 4. Reports by casing and completion policy (request 4)

### 4.1 Page

- Route `/reports/casing-policy-comparison`, card on the Reports overview titled **Casing & completion policy**.
- Permission: `rig-well:read` plus (`afe:read` or `daily-cost:read`), the same gate as the Well-wise cost comparison.
- Two tabs: **Casing policy (Drilling)** and **Completion policy (Completion)**.

**Summary table (one row per policy):** policy code, name, wells, rigs, planned days, actual days, days variance, planned cost, actual cost, variance, utilisation %, average actual days per well. A **Not assigned** row collects wells with no policy for that scope.

**Drill-through.** Selecting a policy row lists its wells: Rig, Block, Well code, Well name, scope, well status, planned days, adjusted planned days, actual days, days variance, planned cost (AFE, with SOW adjustment), actual cost, cost variance, utilisation %, and first and last cost dates. Selecting a well opens the existing well cost analysis.

### 4.2 Computation

- A **new backend endpoint** `GET /reports/casing-policy-comparison?scope=&policy_id=&from=&to=` computes all money and day values with `Decimal`, server-side. It reuses the existing progress and AFE totals logic (`progress_days_for_wells`, AFE totals), so the figures match the Well-wise comparison.
- It does not copy the browser-side arithmetic of `WellCostComparisonReport.tsx`. That copy is a known divergence risk and is not repeated here.
- Export: XLSX, CSV and PDF, with audit (`POST /reports/.../export-audit`).

### 4.3 Dependencies

Depends on Phase A (well policy columns). Unplanned-section cost (Phase C) adds one optional column to the drill-through. The report works without it.

---

## 5. Migrations and platform housekeeping

| # | Migration | Contents |
|---|---|---|
| 1 | `casing_completion_policies` | New table, unique key, two nullable FK columns on `wells`, index on each FK. Downgrade drops them. |
| 2 | `daily_cost_unplanned_sections` | Two new tables, `unplanned_section_id` on service and consumable lines, two entry totals. Downgrade reverses them. |
| 3 | Only if a new permission is chosen (D9) | Backfill to owner roles, with `permissions.created_at` set explicitly, as the memory file requires. |

Each migration follows the revision chain from `c7d8e9f0a1b2`. All Numeric columns use the existing `NUMERIC(28,10)` contract.

Housekeeping:

- API version bump to **0.29.0** (`app/main.py`), with the frontend requiring the matching API.
- Regenerate the route inventory (`make` route inventory target) and check for violations.
- `make graph` after structural changes.
- Update `.agent/memory/project.md` with the durable decisions after implementation, and register any new caution page keys (`CAUTION_PAGE`).
- Add a short operator note to `docs/operations/daily-workflow.md` or `docs/daily-cost-management.md` for the new steps.

---

## 6. Standing conventions checklist (applies to every new page)

Audit on every create, update, delete, restore, import, export and sign-in change · Light and dark themes · Permission-aware navigation entry · No JSON in the database · Pagination 20 / 50 / 100 · Quick search and advanced filters, with dates as a separate control group · Import (.xlsx/.csv, preview, inline row errors) where data is entered, and export (.xlsx/.csv/PDF) everywhere · Module dashboard tiles where relevant · Navy Blue & White theme, no animations or emojis · Alerts next to the field, failure pop-up top-right · RBAC on every action · Dialogs close only through Cancel · Unsaved-changes protection · Currency dropdowns preload the workspace default · Cautions dismissible via `Caution` with a `signature`.

---

## 7. Verification plan (no pytest and no `gh` checks, as instructed)

- **Backend without pytest:**
  - `alembic upgrade head` and `downgrade` on a fresh SQLite database, for each migration.
  - A service-level script in a throwaway directory (outside the repo) that drives the real models and services. It covers: start blocked without policy; first daily sheet blocked without policy; policy on create with `status=active`; policy scope mismatch refused; policy soft delete refused while in use; unplanned section accepted in Services and Consumables only; tangibles and other expenses refused; out-of-scope excludes unplanned lines; elapsed hours match `record_service_allocation`; operations elapsed days match the log; report totals equal the sum of drill-through rows.
  - API smoke against a migrated temporary SQLite database.
- **Frontend:** `npx tsc -b --noEmit`, `npm run build`, `make ui-check`, and the relevant existing harnesses (`daily-cost-check`, `daily-cost-scope-check`, `afe-print-check`, `well-lifecycle-check`, `operations-overview-check`). New harnesses for the four new pages and the policy dialogs.
- **Browser:** a manual pass of the new pages and dialogs in light and dark at 1440, 1024 and 768 px.
- Note on AGENTS.md: it asks for backend tests. Under your instruction I will run the scripted service checks above rather than pytest, and I will say so in the delivery note.

---

## 8. Delivery order

| Phase | Scope | Why this order |
|---|---|---|
| **A** | Casing & Completion Policies master, well policy columns, lifecycle enforcement, Wells UI, import | Foundation for request 4. Carries the highest behavioural risk, so it goes first. |
| **B** | Elapsed days (Operations) and Elapsed Hours (Costing), plus Operations Log KPI strip | Read-only, independent of A, low risk. |
| **C** | Unplanned sections (sheet, totals, highlights, analysis) | Touches the daily sheet and totals, so it comes after the read-only work. Needs your sign-off on §3. |
| **D** | Casing & completion policy report and card | Needs A, and benefits from C. |

Each phase ends with its own verification, a short demo, and a memory note.

---

## 9. Decisions needed before implementation

| ID | Question | Recommended answer |
|---|---|---|
| D1 | Scope label: "Completion" (matches the app's existing scope name) or "Completions" as written? Policy code unique per scope, or per workspace? | "Completion" as the label. Unique per scope and code. |
| D2 | Once a scope is Active, may its policy be changed? May it be cleared? | Changed, never cleared, with audit. |
| D3 | When a first daily sheet or a recorded spud would make an Upcoming scope Active and no policy is set, should the save be blocked? | Yes. Block with a clear message and a link. |
| D4 | Legacy Active wells with no policy: caution plus bulk assign, or block their next daily sheet? | Caution plus bulk assign. Do not block existing operations. |
| D5 | Operations Elapsed days: is elapsed = Σ log duration ÷ 24, including NPT and UPA, confirmed reports only unless drafts are included? | Yes. |
| D6 | Costing elapsed hours: derive from hour-booked service lines with a warning (A), or add an explicit hours input (B)? | A now. Revisit B later. |
| D7 | Unplanned sections: Services and Consumables only, or also Tangibles? | Services and Consumables only, as you described. |
| D8 | Exclude unplanned-section lines from "out of scope", or include them? | Exclude, and show them separately. |
| D9 | Permission for managing unplanned sections: reuse `daily-cost:update`, or a new `daily-cost:unplanned` permission? | Reuse `daily-cost:update` to avoid RBAC churn. |
| D10 | Confirm no new Operations Log page; add the KPI strip to the existing tab. | Confirm. |
| D11 | Please upload the Costing elapsed-hours example image. | Pending. |

Once you approve this plan and answer the decisions, I will implement it in the phase order above.

---

## 10. Decisions recorded (2026-12-01)

| ID | Decision | Effect on the plan |
|---|---|---|
| D1 | Use "Completion"; policy code unique per scope. | Scope values `Drilling` / `Completion`; unique key `(organization, scope, code)`. |
| D2 | Policy may be changed once Active, never cleared. | Clearing is refused for an Active or closed scope; every change is audited. |
| D3 | Block a first daily sheet or spud that would start a scope with no policy. | Save refused with a clear message and a link to Rig & Well. |
| D4 | Caution plus bulk assignment for legacy Active wells. | No blocking of existing operations. |
| D5 | Confirmed: elapsed days = sum of log durations ÷ 24, NPT and UPA included, confirmed reports only unless drafts are on. | Operations Elapsed days definition fixed. |
| D6 | **Changed.** The final measure is **days only**. A line booked in hours is converted as hours ÷ 24. A line booked in days is taken as it is. | The Costing Elapsed page reports **Elapsed Days** and no hours column. Day-booked lines are no longer dropped (see §2.4 as amended below). |
| D7 | Unplanned sections: Services and Consumables only. | As planned. |
| D8 | Unplanned-section cost excluded from "out of scope" and shown separately. | As planned. |
| D9 | Reuse `daily-cost:update`; no new permission. | No permission migration. |
| D10 | Confirmed: no new Operations Log page; KPIs go on the existing tab. | As planned. |
| D11 | Costing example uploaded (`time.pdf`). | Layout taken from it (see §11). |
| Extra | Unplanned sections must be addable **inside the Daily Cost register itself**. **No new pages** are to be created for them. | Replaces "a panel on the register" with an action on the existing Daily Cost register page (§3.3 as amended). |

### 10.1 §2.4 as amended by D6

The Costing elapsed value per allocation is:

- hour-booked Day Rate service line: `hours ÷ 24` (days);
- day-booked Day Rate service line: `days` as entered;
- one-time categories (Mobilization, Demobilization, Fixed Charge) contribute nothing, as in MIS.

Within one allocation (date, sheet, classification, activity, sub-activity, section, phase, owner) the greatest value is taken once, so repeated service charges do not double count. The 24-hour cap remains for hour-booked lines. A day-booked allocation must not exceed 1.000 day per allocation. The warning in §2.4 is removed; a day with no allocation at all is shown as "no activity recorded".

### 10.2 Costing reference layout (`time.pdf`)

The uploaded example has columns **Date | Depth | Section | Phase | Activity | No of Hours | No of Days**. Rows show the activity classification with its code (`Planned`, `NPT -1`, `UPA -2`), and days are given to two decimals. Mapping to the app:

- Date, Depth (sheet actual depth), Hole Section, Phase, Activity & Sub Activity (activity name plus sub-activity code and name);
- **Elapsed Days** is the measure. Per D6 the hours column is not shown in the final output.
- Project convention is three decimals for days (memory file); the example uses two. The page uses **three decimals** and the difference is noted for your confirmation.

### 10.3 Unplanned sections inside the register (amends §3.3)

- The **Daily cost register** page (`/daily-cost`) gets an **Unplanned sections** control in its existing toolbar, plus a per-well "Unplanned sections" action in the register row menu. Both open a dialog on that same page. No new route, no new nav item.
- The dialog lists the well's unplanned sections (Hole section, phases, depth, reason, first date used, cost to date) and allows add, edit, soft delete and restore through Deleted Entries.
- On the sheet, unplanned sections appear in the section dropdown under their own group, as planned in §3.3. The sheet itself does not gain a page.
