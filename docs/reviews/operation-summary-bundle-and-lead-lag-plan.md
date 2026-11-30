# Operation summary restored, a bundled well report, honest lead/lag, and a 24-hour day

**Implementation plan — for approval before any code, schema or test change**
**Date:** 30 November 2026 · **Branch:** `arena/ee767d56-wellsenseiq` · **Base:** `ddee10da` · **API:** 0.26.0 · **Schema head:** `c9e4d1a82f10`

**Read with:** [`docs/operations/daily-workflow.md`](../operations/daily-workflow.md) · [`docs/operations/report-study.md`](../operations/report-study.md) (§ Q9, Q10) · [`docs/reviews/well-operations-console-plan.md`](well-operations-console-plan.md) (§ H4, the 29-column finding) · [`docs/reviews/sequence-code-lead-lag-implementation-plan.md`](sequence-code-lead-lag-implementation-plan.md) · [`.agent/memory/project.md`](../../.agent/memory/project.md) (standing conventions)

> **Implementation status (2026-11-30).** R1–R4 have been implemented on `arena/a1465885-wellsenseiq` with the day-level 23:59 reading noted in §5.1. This document remains the acceptance contract; line references in the original study predate the implementation. Python syntax, real PDF/workbook probes, generated route inventory, TypeScript and the frontend production build were checked. **No pytest or `gh` checks were run**, per instruction. The live HTTP/database workflow and rendered PDF layout still require integration review.

---

## 1. Your four requests, restated as a contract

| # | What you asked for | What it becomes | Where it is broken or missing today |
| --- | --- | --- | --- |
| **R1** | “Bring back the operation summary page … it consolidates the daily reports and gives the complete summary of the well. Better viewing, and export as PDF.” | `/operations/summary` opens as an **Operation summary**: the well’s identity and KPIs, then the daily reports *read as one document* (each day’s own operation summary, forecast and HSE note in full), then the activity log with every stored field reachable, then the aggregates — and a PDF that prints the same reading order. | The page still exists but was **rebranded and demoted**: nav says “Sequence ledger” (`Layout.tsx:86`, `OpsShellV2.tsx:65`), the ledger is the default view (`Summary.tsx:139`), and the old consolidated register is the non-default “By day” tab (`Summary.tsx:1188`). Its table is 29 columns / Σ`minWidth` 3,964 px (measured), so at 1,440 px seven fields are visible. The PDF (`operationsPdf.ts:155`) prints one truncated “24-Hr Summary” column and **no per-day narrative section at all** — the consolidation you remember is the one thing it never prints. |
| **R2** | “One single PDF bundle: analytics, well path, operation summaries, sequence ledger, and all necessary reports/details/data for a well and scope.” | Extend the existing bundle engine with four **Well Operations** modules, so one file carries the operational dossier and the cost dossier for the same well/scope. | `wellBundlePdf.ts` bundles only costing: `afe`, `daily_cost`, `drill_in`, `well_analysis`, `lih`, `ndt`, `mud` (`:45-64`). There is no module that reads `/operations/*` at all. |
| **R3** | “Fix / validate lead & lag: lag if actual days exceed planned up to the sequence in progress per the timeline; lead if actual < planned. More proper and stable.” | **One** function defines the schedule position; every surface calls it. Wording stops calling two different figures “lag”. | Three surfaces, two bases, and one column that is never written — see §4. |
| **R4** | “DDRs close at 23:59, so the system computes 23.983 hrs. Read 23:59 as next-day 00:00 so the day is exactly 24 h. Simple and automatic.” | A pure helper at intake that closes the day at 24:00, and the same rule when a draft is saved. | `resolve_period()` already makes the period 24 h (`durations.py:10-14`), but the **block clocks** are read literally: `openwells.at()` only rolls a day when end < start, so `00:00–23:59` stores 1,439 minutes and `23:59–23:59` is dropped as identical (`openwells.py:723-727`). `workbooks.py:575-577` behaves the same. Two test fixtures pin the anomaly (`test_operations_workflow.py:145`, `:236`). |

---

## 2. R1 — Restore the Operation summary as the page’s default reading

### 2.1 What the page becomes

`/operations/summary` keeps one route, one `Guard permission="ops-report:read"` (`App.tsx:207`) and the existing `?well=&scope=&from=&to=&drafts=` deep links (eight call sites: `CommandCentre.tsx:207,439`, `Analytics.tsx:258`, `ReportDetail.tsx:639`, `Reports.tsx:114`, `ops_ai.py:328,354,420-449,559`, `guide.py:426`). Only the default view and the vocabulary change.

```
Operations summary · <WELL>                      [ Export PDF ] [ Excel ] [ CSV ] [ Bundle PDF ]
Well identity bar · scope · window · spud · latest status · current MD/TVD · planned vs actual days
KPI strip: logged h/d · PT / UPA / NPT / SP · NPT % · unaccounted · ROP · footage
───────────────────────────────────────────────────────────────────────────────
[ Summary ]  [ By day ]  [ By sequence ]            (segmented, URL-backed ?view=)
```

* **Summary** (new, default) — the consolidated reading:
  1. **The well, in its own words.** One card per operating day, chronological, each printing: date, day #, report type/number, status (draft visibly provisional), window, MD from → to, footage, hours, PT/UPA/NPT split, then the **full** `current_status`, `operation_summary`, `forward_plan` and `hse_summary` text — not a truncated grid cell. Collapsible, with a “compact / full narrative” switch; a **Copy day** action copies the printed narrative.
  2. **Activity register.** The 29-column grid is replaced by a two-pane reading: the day-grouped line list (from–to, activity, allocation, hours, depth) on the left and a **detail rail** on the right that prints every stored field of the selected line in labelled groups (Time · Depth · Classification · Codes · Agency/cause · Narratives · Review state). Keyboard `↑/↓` moves the selection; `?line=<id>` deep-links it. Nothing is dropped — the same 29 fields, in a readable shape.
  3. **The aggregates.** PT/UPA/NPT by agency & code, phase & hole section, directional surveys — the existing three tables, reused unchanged.
* **By day** — the current flat multi-tab register (`Summary.tsx:1188-1300`), unchanged, including its five tabs, `columnsControl`, and `CAUTION_PAGE='operations-summary'` cautions.
* **By sequence** — the ledger exactly as it is today (`Summary.tsx:823-1180`), only re-labelled and moved to third position.

`?view=summary|day|sequence` is written to the URL (today only `day` is, `Summary.tsx:190-197`); a link with no `view` lands on **summary**. The sequence view keeps its plan-scoped behaviour (date fields disabled, `Summary.tsx:786-805`); the summary and day views honour `from/to/drafts`.

### 2.2 The PDF — the part that is genuinely missing

`operationsPdf.ts:155` gains a **reading-order** builder, and the same pure function feeds the bundle (R2) so the two can never disagree:

```
buildOperationSummaryDocument(summary, { includeNarratives = true }): ReportDocument
```

| Section | Body |
| --- | --- |
| 1. Well identification & cumulative KPIs | today’s `overviewRows` (`:160-178`), with **Schedule position** and **Sequence outcome** as separate lines (R3), each printing its basis |
| 2. **The daily record, in words** *(new)* | one block per day: date · day # · type/number · status · window · MD/TVD · hours · allocation split, then the full Operation Summary, 24-hr Forecast and HSE Summary paragraphs, set as wrapped body text |
| 3. Daily rollup | existing table (`:187-232`), keeping the 24-hr summary column as a one-line index into §2 |
| 4. Chronological activity log | existing 16-column table with the narrative column (`:270-300`) |
| 5. PT/UPA/NPT breakdown · 6. Phase & section · 7. Surveys | existing tables, unchanged |

Guards that already exist are reused, not rebuilt: `buildReportPdf` (`reportPdf.ts:130`) is the only engine, `ReportDocument.scope/readAt/notices` carries provenance (`reportPdf.ts:53-65`), and `exportReportPdf` appends the WAT date (`:492`). Every export still calls `auditSummaryExport` (`operations.ts:2530` region) before writing, under the existing `ops-report:export | ops-analytics:export` — **no new permission**.

The page also gains a **print stylesheet pass** in the Summary view (reuse `DailyCostPrintSheet`’s `@media print` conventions) so `Ctrl+P` produces the same reading order for users who print rather than download.

### 2.3 Files touched by R1

| File | Change |
| --- | --- |
| `frontend/src/pages/operations/Summary.tsx` | `LedgerView = 'summary' \| 'day' \| 'sequence'`; new Summary view (day cards + register rail + aggregates); URL sync; header copy; export actions per view |
| `frontend/src/components/operations/v2/OpsShellV2.tsx:65` | nav label → **Operation summary** |
| `frontend/src/components/Layout.tsx:86` | nav label → **Operation summary** |
| `frontend/src/lib/operationsPdf.ts` | `buildOperationSummaryDocument()` extracted; `exportWellSummaryPdf` = build + `exportReportPdf`; `Xlsx`/`Csv` unchanged except the two new day-narrative sheets/columns |
| `frontend/src/lib/operations.ts` | `OpsWellSummary.kpis`: `+ schedule_position_basis`, `+ schedule_position_source`, `+ sequence_variance_days`, `− schedule_variance_days` (see §4.5) |
| new `frontend/src/components/operations/summary/DayNarrativeCard.tsx` | the per-day reading card (used by the page and referenced by the PDF builder’s field list) |
| new `frontend/src/components/operations/summary/ActivityDetailRail.tsx` | the 29-field rail |
| `backend/app/api/operations.py:1581-1605` | `/summary` unchanged in shape; only the KPI keys in §4.5 change |

---

## 3. R2 — The bundled well report

### 3.1 Modules

`BundleModuleKey` (`wellBundlePdf.ts:45`) gains four members. They read operations only; the costing set is untouched.

| Module | Reads | Sections printed |
| --- | --- | --- |
| `ops_summary` — **1. Operation Summary** | `GET /operations/summary?well_id&scope&from&to&include_drafts` | the `buildOperationSummaryDocument` sections 1–2 (KPIs + daily record in words), verbatim |
| `ops_activity` — **2. Activity Log & Registers** | same payload | sections 3–7 (rollup, 16-column log, PT/UPA/NPT, phases, surveys) |
| `ops_sequence` — **3. Sequence Ledger & Schedule Position** | `GET /operations/plans?well_id&scope` → `GET /operations/ledger?plan_id` (per scope) | codes with plan/logged/left/outcome, skip dispositions and close source, unplanned buckets, Σ totals, and the schedule position **with its basis sentence** |
| `ops_analytics` — **4. Well Path & Time–Depth** | `GET /operations/well-path?well_id&scope` + `GET /operations/analytics/time-depth?well_id&scope` (per scope) | trajectory figure (vertical section vs TVD), station table, casing seats/open hole, survey-vs-printed TVD discrepancies; time–depth figure (plan / actual / projection) with the schedule-position series and its basis |

`BundleScope = 'drilling' | 'completion' | 'both'` is preserved. For `both`, the scope-scoped reads run once per configured scope and each is captioned with its scope, so a Drilling figure is never silently mixed with Completion data — the same rule the analytics page already applies (`Analytics.tsx:110-121`, ordinal axis for completion).

### 3.2 Figures without inventing a renderer

Cost figures are built as ECharts options and rasterised offscreen by `safeRenderFigure` → `renderChartOptionSnapshot` (`wellBundlePdf.ts:420-445`, `chartExport.ts`). The two operations figures follow that exact path — **no off-screen React root is created** (none exists in this app):

* **Time–depth.** The option is currently built inline inside `Analytics.tsx` (`:123-160`, `:487-545`). Extract it to `frontend/src/lib/operationsCharts.ts` as `buildTimeDepthOption(data, { ordinal })` and import it in both places. The page’s rendering is unchanged; the bundle gets a byte-identical figure.
* **Well path.** New `buildWellTrajectoryOption(opsWellPath)` in the same file: vertical section (m) against TVD (m) from `curve[]`, casing seats and open hole as marked bands, current depth as a labelled point, planned trajectory dashed when `planned_trajectory` is present. It reads only numbers the service already computed — no geometry in the browser.

`WellDiagram`’s `data-chart-precision` SVG capture (`WellDiagram.tsx:168-175`) stays a **screen** feature and is not used by the bundle, so a bundle can be produced with no page mounted.

### 3.3 Document assembly

* `WellBundleData` (`:77-92`) gains `opsSummary`, `opsTimeDepth: Record<scope, OpsTimeDepth>`, `opsWellPath: Record<scope, OpsWellPath>`, `opsLedger: Record<scope, OpsLedger>` — all nullable, all fetched with `silent`/`.catch`, exactly like the cost payloads, so one missing register never fails the file.
* `fetchWellBundleData` (`:135`) fetches them in the same `Promise.all`, gated by `modules.has(...)`.
* `buildWellBundleDocument` (`:452`) inserts the four sections and their figures.
* **Contents table and badges become computed.** Today the contents list and every section badge are hand-numbered `1..7` (`:518-530`, `658, 751, 812, 866, 900, 923, 1072`). Replace with a single `nextBadge()` / `nextItem()` counter driven by the selected modules, so adding a module can never leave two “REPORT 3 OF 7”. This is a mechanical refactor of strings only; no layout change.
* Ordering: operations first (`1–4`), costing after (`5–11`) — the operational dossier is the document’s spine, cost is the annexe. The dialog shows two labelled groups (“Well Operations”, “Costing”) with per-group select-all.
* `exportWellBundlePdf` (`:1101`) audits once, at `/operations/summary/export-audit` when any operations module is selected and `/daily-cost/export-audit` when any costing module is, both `silent`. Reusing existing routes means **no new route and no new capability**; the record count is the sum of the registers actually printed.

### 3.4 Entry points

`WellBundlePdfDialog` (`components/reports/WellBundlePdfDialog.tsx:22-56`) gains `initialScope` and `initialModules`, and a “Bundle PDF” action appears in the Operation summary header and beside “Export PDF” on Analytics. `Reports.tsx:120` and `DailyCostAnalysis.tsx:501` keep working unchanged.

---

## 4. R3 — One schedule position, said once, everywhere

### 4.1 What the code does today (measured)

| Surface | Function | Position basis | Reads a stored column? | Problem |
| --- | --- | --- | --- | --- |
| Time–depth chart + report table | `analytics.time_depth()` — planned `/`, series at `:390-400` | `effective[completed_plan_item_id]`, else `planned_at_depth(timeline, depth)` (`:233`) | no | correct in isolation, but the only place that does it |
| Ledger / rollup | `seq_codes._schedule_position()` `:1491-1537` | own copy of the elapsed-basis ladder, then `sequence.schedule_position()` `:878-895` | no | **third implementation** of the same ladder |
| Summary KPIs | `summary.py:263` and `:677-680` | reads `OpsDailyMetric.lag_days` | **yes** | that column is **never written**: `reports._compute_metrics` (`:766-796`) sets minutes, depth, footage, ROP, confidence, review state — and no schedule column. So `lag_days`, `schedule_position_days` and `schedule_variance_days` are permanently `null`, while `lag_basis` still prints “planned cumulative days at the confirmed checkpoint − elapsed days” (`:680`) |
| Command centre tile | `CommandCentre.tsx:312-316` | the summary’s `lag_days` | yes | shows “— / No checkpoint” for every well |
| Assistant sentences | `ops_ai.py:154-166, 320, 448, 547, 650, 756, 812, 1730-1775` | the summary’s `lag_days` | yes | says “schedule position unavailable” and cannot raise a schedule alert |

`domain/operations/metrics.py::lag_days(actual, planned)` — the correct `planned − actual` helper with the documented sign convention — **is imported nowhere**.

### 4.2 The definition this plan fixes (one sentence each)

* **Schedule position (days)** = *planned effective cumulative days at the checkpoint* − *elapsed days at that day’s cut-off*. **Positive = lead, negative = lag.** The checkpoint is the confirmed programme row, and the planned figure is read from the **effective curve** (skipped activities removed, `sequence.effective_cum_days` `:448-462`). When the day has no confirmed checkpoint but has a measured depth, the planned figure is interpolated **on that same effective curve** (`planned_at_depth`), and the basis says so.
* **“Up to the sequence in progress”** is honoured by *deepening the checkpoint*, not by inventing progress: the checkpoint is the furthest of (a) the report’s `completed_plan_item_id` and (b) the deepest **closed** code in the ledger for that day — so a month whose closes were recorded through the ledger positions the well at the sequence actually in progress rather than at a stale header field. The basis string names which was used (`confirmed checkpoint` / `deepest closed sequence`), so a reader can audit it.
* **Sequence outcome (days)** is the *other* number and keeps its own name: `planned hours − confirmed actual hours` for a **finished** code, ÷ 24, from `sequence.build_ledger`. It is never summed with, or substituted for, the schedule position.
* **Elapsed days** has exactly one ladder, owned once: programme `planned_start_at` → reported `dfs_days` (drilling only) → first submitted period; each returns its own label.

### 4.3 The single implementation

New pure module `backend/app/domain/operations/schedule.py`:

```python
@dataclass(frozen=True)
class ScheduleReading:
    position_days: Decimal | None      # positive = lead
    planned_days: Decimal | None       # planned at the checkpoint, effective curve
    elapsed_days: Decimal | None
    basis: str                         # "programme start · confirmed checkpoint"
    source: str                        # "checkpoint" | "deepest closed" | "measured depth" | "none"

def elapsed_from(origin, period_end, *, dfs_days, first_period_start, scope) -> tuple[Decimal|None, str]
def position(rows: list[PlanRow], *, checkpoint_item_id, deepest_closed_item_id, depth_m, elapsed_days) -> ScheduleReading
```

`position()` delegates the sign convention to the existing `metrics.lag_days()` (so that helper stops being dead code) and the curve to `sequence.effective_cum_days()`; no arithmetic is copied.

Then:

| Caller | Change |
| --- | --- |
| `analytics.time_depth()` `:259-410` | replace its inline `planned`/`elapsed` block with `schedule.elapsed_from(...)` + `schedule.position(...)`; the returned `lag_series` row keeps `lag_days` (positive = lead, as today and as the tests pin it) and now also carries `schedule_position_days`, `basis`, `source` |
| `seq_codes._schedule_position()` `:1491-1537` | becomes a thin adapter: find the verified report, call the shared function, return `(position_days, basis)` — 47 lines to about 12; behaviour identical where the two already agreed |
| `summary.well_operation_summary()` | **stop reading `OpsDailyMetric`**; compute one reading for the last confirmed day in the window via the shared function; emit `schedule_position_days`, `schedule_position_basis`, `schedule_position_source`, `sequence_variance_days`, and keep `lag_days` as a **documented alias** of the position for the Command centre and the assistant |
| `reports._compute_metrics()` `:766-796` | additionally write `cum_days_from_spud`, `plan_cum_days_at_depth`, `lag_days`, `lag_basis` from the same function, and re-run on submit/approve/reopen so a per-day record exists for trend work. These columns are now a **record**, never the source the summary reads |
| `api/operations.py:1100` (sequence-export notes) | replace “Lead is positive and lag is negative: variance = planned − actual hours” with two sentences that name both figures: the outcome variance (hours ÷ 24, finished codes) and the schedule position (days, ahead/behind today) |
| `ops_ai.py:154-166, 1730-1775` | `schedule_label`/`schedule_sentence` read the position and print it with the basis; the “behind baseline” alert fires on the position, and never on an outcome |
| `CommandCentre.tsx:312-316` | tile label stays **Schedule position**; value + basis from the summary; badge `Behind curve / Ahead / On baseline / No checkpoint` derived from the same reading |

### 4.4 Frontend wording (the “more stable” half of the request)

* Analytics chart title and the table header both already say **Schedule position (days)** (`Analytics.tsx:491, 568`); add the basis as a caption line under the chart and a basis column in the table.
* Operation summary KPI strip prints **Schedule position** and **Sequence outcome** side by side, each with a one-line basis, so the two can never be read as one number (`operationsPdf.ts:166` currently prints a single “Variance”).
* `OpsWellSummary.kpis` type: `+ schedule_position_basis: string`, `+ schedule_position_source: string`, `+ sequence_variance_days: number | null`, `− schedule_variance_days`. `lag_days` stays typed (alias) with a doc comment saying so.

### 4.5 What must stay true (acceptance, not re-derived)

1. `test_operations_workflow.py:241` — `lag_series[0].lag_days == round(cum_planned_days − 54, 3)` (a **positive lead** on a dated programme start) must still hold.
2. `test_operations_workflow.py:623` — two elapsed days against a three-day item is `+1`, basis `confirmed programme activity`. This is exactly your “lag if actual > planned” rule, read as a lead.
3. Skipping an earlier activity shifts the position by that row’s planned days **once**, and the basis says the skipped rows were removed.
4. A **draft** never moves the position (the series is built from `VERIFIED` reports, `analytics.py:265-268`), and reopening withdraws the day.
5. `summary.kpis.schedule_position_days` equals the last verified report’s `lag_series` value for the same well/scope — one figure, two surfaces.
6. `summary.kpis.sequence_variance_days` equals Σ `variance_days` of the `complete` codes in `GET /operations/ledger` for the active plan.

---

## 5. R4 — The day closes at 24:00, automatically

### 5.1 The rule, stated exactly

A **pure** helper in `backend/app/domain/operations/durations.py`:

```python
def normalise_end_clock(
    started_at: datetime, ended_at: datetime, *,
    period_end: datetime | None = None, boundary: int = 0,
) -> tuple[datetime, bool]:
    """Read a printed 23:59 close as the next-day 00:00 boundary."""
```

It fires **only** when all of these hold — so it can never eat a genuine clock:

1. the **day** is the printed one minute short — the whole log sums to **1,439 minutes** (`closes_printed_day`).
   A day short by any other amount is a genuinely short day and is reported as unaccounted time, never padded;
2. the *end* clock is exactly **23:59** (hour 23, minute 59, second 0);
3. the *start* is strictly earlier and on the same calendar day;
4. the normalised end lands on the report’s own `period_end` when a period is known (default `00:00` next day),
   so a `day_boundary_hour` other than 0 still closes at its own boundary.

The day-level test is the important one. The close is not necessarily the whole-day block: the supplied
`DDR- 55` prints `23:00 → 23:59`, and the printed last-minute form is often a **blank-duration**
`23:59 → 23:59` row (dropped by the old parser). In both shapes the minute is carried by the block that
ends the day — the existing last row is lengthened, or the printed closing minute becomes a one-minute
block with a plain “closing minute of the operating day” narrative. No row is fabricated beyond that
printed minute, and a complete day is never lengthened.

The legitimate next-day spill documented at `openwells.py:715` (`23:59 → 06:00`) has 23:59 as its **start**, so it is untouched — and a report that carries that spill is already whole, so nothing is added to it.

### 5.2 Where it is applied

| Intake | Change |
| --- | --- |
| `openwells.py` — `at()` at `:391-393`, used by `mode == "log"` (`:723-727`) and `"simple_log"` (`:655-656`) | after the existing `end < start` roll, apply `normalise_end_clock(start, end, period_end=…)`; append **one** warning per source page when it fired: *“Page N: end clock 23:59 read as 24:00 (next-day 00:00) so the day closes at exactly 24 h.”* |
| `workbooks.py` — `tabular_day()` `:500-610` (`moment` `:539`, roll at `:575-577`) | same call, same one-line warning; the existing `min(z, end)` clamp stays |
| `reports.py::save_report()` / `_validate_blocks()` `:71-82` | normalise the incoming blocks when the report’s period is known, **before** the positivity/inside-period/overlap checks, so a hand-entered or legacy draft cannot store 23:59 either. Same day-level test as intake; the block that ends the day moves by one minute, so durations recomputed at save (`:1174-1175`) show 1,440 |
| `durations.resolve_period()` | **unchanged** — it already returns 1,440 minutes; the defect was never here |

### 5.3 Existing data, stated honestly

Submitted and approved reports are **not** rewritten: their stored 1,439-minute days keep their numbers, so a printed historical month cannot change after the fact. Drafts are normalised on their **next save**, which is a write the engineer is already making; the save response carries a caution listing exactly which days changed (`Caution` with `signature` = affected report ids + minutes, `CAUTION_PAGE='operations-report-detail'`), and the change is audited as `ops_report` update with the reason *“23:59 close normalised to 24:00”*.

`OpsSettings.allow_block_spill` (`models/operations.py:66`) has **no reader** anywhere in `backend/app` or `frontend/src` — `.agent/memory/project.md:859` already says so. This plan **does not** make it real: normalisation is deterministic, not optional, and a setting that silently turns correctness off is the wrong control. The column stays (dropping it would be a destructive migration for a dead flag) and its docstring is amended to *“retained for schema compatibility; never read — see `durations.normalise_end_clock`”*, with the same sentence added to `docs/operations/report-study.md` § Q9/Q10.

### 5.4 Fixtures that must be restated, not silently changed

`backend/tests/test_operations_workflow.py:145` (`total_block_minutes == 1439`) and `:236` (`total_logged_hours == 23.983`) document the old behaviour. They become **1,440** and **24.0**, with the block count still 3, and the test comment changes to say *why* (the 23:59 close is read as the day boundary). `report-study.md:57-65` and `:283-284`, and `daily-workflow.md:22,75`, state the day-level reading.

---

## 6. Sequence of work, with an exit condition per phase

| Phase | Contents | Exit condition |
| --- | --- | --- |
| **P0 — the day closes at 24:00** (R4) | `normalise_end_clock`, three call sites, save-time guard, warnings, fixture restatement, study-doc amendment | A DDR whose log ends `23:59` yields 1,440 minutes and 24.000 h; a `23:59 → 06:00` spill is preserved; `23:59 → 23:59` yields 1 minute; a submitted day's stored minutes are unchanged by a later save |
| **P1 — one schedule position** (R3) | `domain/operations/schedule.py`; `analytics.time_depth`, `seq_codes._schedule_position`, `summary`, `reports._compute_metrics`, `ops_ai`, Command centre, Analytics captions; migration widening `lag_basis` | The five acceptance facts in §4.5 hold; the summary and the chart print the same number with the same basis; the phrase “schedule variance” no longer appears anywhere in `backend/app` or `frontend/src` except as the documented alias |
| **P2 — the Operation summary page** (R1) | Summary view, day cards, activity rail, URL sync, nav labels, `buildOperationSummaryDocument`, XLSX/CSV additions, print sheet | Deep links from all eight call sites land on a populated Summary; every one of the 29 fields is reachable; the PDF prints §2 in full; no horizontal page scroll at 1,440 × 900 |
| **P3 — the bundle** (R2) | four modules, `operationsCharts.ts`, computed badges/contents, dialog groups + entry points, audits | One file for one well/scope carries all four operations sections plus the costing sections when selected; deselecting a module removes its section, contents row and badge; a well with no programme still produces a file (gaps printed as named absences) |

Release chores, done once in P3 and listed in the PR body: additive Alembic revision with `down_revision = "c9e4d1a82f10"`; `API_VERSION` (`main.py:29`) and `REQUIRED_API_VERSION` (`api.ts:12`) bumped **together** to `0.27.0`; `docs/SECURITY_ROUTE_INVENTORY.json` regenerated (`cd backend && python -m app.core.route_inventory > ../docs/SECURITY_ROUTE_INVENTORY.json`) to capture the mounted routes — this feature adds no route or capability (the inventory was stale relative to the branch baseline); `docs/exports.md` and `docs/operations/daily-workflow.md` updated; `.agent/memory/project.md` gains the decisions below.

### Rules we are not allowed to break along the way

Every figure still comes from one server function. The browser renders payloads; it does not sum hours, days or positions. No costing figure enters an operations page, and no operations figure enters a costing page. No new permission: reads stay `ops-report:read` / `ops-analytics:read`, exports stay `ops-report:export` / `ops-analytics:export`. `DataTable` remains the grid (pagination 20/50/100, columns control, export menu). Cautions use `Caution` with `CAUTION_PAGE='operations-summary'`, already registered.

---

## 7. Verification (run after approval, not now)

**Backend, as a written test list I would add — to be run only on your say-so:** the two restated period fixtures; `normalise_end_clock` cases (23:59 close, 23:59–23:59, 23:59→06:00 spill preserved, boundary hour 6, non-23:59 end untouched); one schedule test asserting summary == chart == ledger for the same well; a draft/submit/reopen test proving the position only moves on verified reports; a skip test proving the position moves once by the skipped row's days and the basis names it; a bundle-audit test proving one audit row per export with the right capability.

**Frontend, `make well-operation-summary-check`** (new target, same esbuild → node pattern as `well-visuals-check`, Node ≥ 22.23.4): mounts `Summary` with a fixture and asserts (1) the default view is Summary and the URL carries no `view`; (2) each day card prints its own operation summary text, including a long paragraph with no truncation; (3) the activity rail reaches all 29 fields for a selected line, and `↑/↓` changes the selection and the URL; (4) `buildOperationSummaryDocument` returns seven sections, section 2 has one block per day and §5 keeps every narrative; (5) `buildWellBundleDocument` produces the four operations sections **and** the seven costing sections when all modules are selected, and exactly the four when only operations are; (6) badges are `1..n` with no duplicates; (7) light and dark render with no literal colour in the new components.

**Manual pass, by you, on a real well:** open `?well=&scope=` from the command centre → Summary; read one day’s narrative end to end; export PDF and confirm the same reading order; export the bundle for *both* scopes and confirm each scope is captioned; open a DDR whose log closes at 23:59 and confirm 24.000 h with the one-line note; confirm a submitted historical day still reads 23.983 h; check light/dark, keyboard only, and 1,440 × 900 with no page-level horizontal scroll.

---

## 8. Risks and their controls

| Risk | Control |
| --- | --- |
| Two “lag” numbers remain in the product | Only two names survive — **Schedule position** and **Sequence outcome** — and each prints its basis. Any occurrence of “schedule variance” is removed; a grep is part of P1's exit condition. |
| The summary page becomes a fourth place that computes a figure | The Summary view renders `OpsWellSummary` + `OpsLedger` + the two chart payloads; the only arithmetic on screen is formatting. |
| Historical months change | No stored minute, hour or day is rewritten. The period fix is intake-time only; drafts change on their next deliberate save, with a caution and an audit line. |
| The bundle grows into an unreadable file | Modules are opt-in per group, the contents table lists exactly what is inside, and any missing register prints as a named absence followed by its table header — never as a silent gap. |
| A large well produces a very long activity log | `buildWellBundleDocument` reports progress per section and prints the log's row count before the table; the dialog states the estimate before the write. |
| The nav rename breaks a user's muscle memory | The route and every deep link are unchanged; only the label changes, and the page keeps three views under one header. |

---

## 9. Decisions I need from you

| # | Decision | Options | My recommendation |
| --- | --- | --- | --- |
| **D1** | Default view of `/operations/summary` | (a) **Summary** (consolidated), with By day and By sequence beside it; (b) keep the ledger default and add Summary as a third tab | **(a)** — your first sentence is that the consolidated page is what went missing; a default is what makes it exist again. |
| **D2** | Which number the KPI strip leads with | (a) **Schedule position**, with Sequence outcome beside it; (b) sequence outcome first | **(a)** — “are we ahead today” is the daily question; the outcome answers “did the work take the hours it was given”, which is the ledger's. |
| **D3** | Bundle order | (a) **Well Operations 1–4, costing 5–11**, badges computed; (b) costing 1–7 unchanged, operations appended 8–11 | **(a)** — with badges computed rather than typed, the order becomes a cosmetic choice instead of a maintenance trap. |
| **D4** | Drafts that still carry a 23:59 close | (a) **normalise on next save**, with a caution listing the affected days and an audit line; (b) leave the draft untouched and only fix new intake | **(a)** — it is a write the engineer is already making, it is visible, and it is reversible by nothing but a re-save. |
| **D5** | Nav wording | (a) **“Operation summary”** everywhere, page subtitle “the well, consolidated”; (b) “Operation summary & ledger” | **(a)** — the ledger is still one click in, and a compound label reads like two products bolted together. |

If you approve D1–D5 as recommended, P0 and P1 can start on this branch immediately, and P2 lands for your review before P3 begins.

---

## Appendix A — where each piece of evidence lives

`Summary.tsx:139, 190-197, 502-503, 713-724, 786-805, 1188-1300` · `Layout.tsx:86` · `OpsShellV2.tsx:65` · `App.tsx:207` · `operationsPdf.ts:148-152, 155-340` · `reportPdf.ts:28-65, 130, 492` · `wellBundlePdf.ts:45-92, 135, 420-445, 452-530, 658-1072, 1101-1121` · `WellBundlePdfDialog.tsx:22-56` · `Analytics.tsx:110-160, 258, 487-568` · `CommandCentre.tsx:207, 312-316, 439` · `ReportDetail.tsx:639` · `Reports.tsx:114` · `summary.py:85-98, 263, 677-680` · `analytics.py:80-200, 233-268, 300-410` · `seq_codes.py:268, 1257-1360, 1486-1537` · `sequence.py:448-462, 878-895` · `metrics.py:lag_days` · `reports.py:71-82, 726-796, 1147-1175` · `openwells.py:391-393, 655-656, 715, 723-727` · `workbooks.py:500-610` · `durations.py:7, 10-37` · `models/operations.py:66, 776-811` · `api/operations.py:987, 1044-1100, 1581-1625, 1671-1681` · `main.py:29` · `api.ts:12` · `test_operations_workflow.py:145, 236, 241, 623` · `report-study.md:57-65, 283-284`.

## Appendix B — deliberately not in this scope

Server-side PDF generation (no reportlab/weasyprint in `backend/requirements.txt`; every PDF in this product is jsPDF, browser-side) · rewriting the saved baseline curve or `hours ÷ 24` · any change to the sequence outcome arithmetic in `domain/operations/sequence.py` · new permissions, new routes or tenancy rules · costing pages, the assistant’s model, or the guide’s content beyond the two sentences in §4.3 · making `allow_block_spill` a live setting · rewriting any submitted or approved report’s stored durations.
