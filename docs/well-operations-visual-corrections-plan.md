# Well Operations visual corrections — implementation plan

**Status:** Approved and implemented on 3 December 2026. Two amendments were made after approval and are recorded in §3: no Planned series in WP3, and two separate Well Path panels in WP2 (no combined figure).
**Prepared:** 3 December 2026
**Scope:** the three requested changes only.
**Execution constraints:** no `pytest`, no GitHub (`gh`) checks. Implementation starts only after this plan is approved.

---

## 1. What was asked

| # | Request | Where it lives today |
| --- | --- | --- |
| 1 | Some visuals in **Portfolio Overview** and the **Operations Dashboard** hide their X-axis values; the axis only appears when the chart is expanded. | `frontend/src/pages/CombinedDashboard.tsx`, `frontend/src/pages/OperationsDashboard.tsx`, shared host `frontend/src/components/ui/InteractiveChart.tsx` |
| 2 | **Well Path:** the casing/hole visual was separated from the trajectory in the last change. Revert to the previous diagram, keep the label-overlap fix, add colour variation (cased hole, open hole, bit position, depth …), and make data labels and legends more detailed and overlap-free. | `frontend/src/pages/operations/WellPath.tsx`, `frontend/src/components/operations/WellDiagram.tsx`, `WellPathVisuals.tsx`, `WellPathPanel.tsx`, `WellVisualInspectors.tsx` |
| 3 | **Analytics:** the Lead/Lag visual is not needed. Replace it with a Planned / PT / NPT / UPA / SP bar chart. | `frontend/src/pages/operations/Analytics.tsx`, `frontend/src/lib/operationsCharts.ts`, `frontend/src/lib/operations.ts`, `backend/app/services/operations/analytics.py`, `backend/app/schemas/operations.py` |

---

## 2. Findings from the current code

### 2.1 Why the X axis disappears (root cause)

This is a layout clip, not an ECharts axis setting.

1. `ChartPanel` gives the chart a fixed-height box (`ChartPanel.tsx`: `<Box sx={{ height }}>`).
2. Inside that box `InteractiveChart` renders a two-row grid — an **Expand** toolbar row (`auto`) above the plot row (`minmax(0, 1fr)`); see `.wcp-expandable-chart` in `styles.css:1022-1024` and `InteractiveChart.tsx:224-237`. The toolbar row is about 28 px (MUI small button, `theme.ts:127`).
3. The plot host clips what does not fit: `InteractiveChart.tsx:347` — `overflow: 'hidden'`.
4. The ECharts element takes the caller's `style` **after** its own `height: '100%'` (`InteractiveChart.tsx:367` — `style={{ width: '100%', height: '100%', ...style }}`).

Four call sites pass a fixed pixel height equal to the panel height, so the chart renders at e.g. 280 px inside a 252 px row and the bottom ~28 px is cut off. Every one of those charts reserves `grid.bottom: 40` for the axis, so the cut-off band is exactly where the X-axis labels sit.

| Page | Line | Call |
| --- | --- | --- |
| Portfolio Overview (`/combined-dashboard`) | `CombinedDashboard.tsx:252-254` | `ChartPanel height={300}` → `InteractiveChart style={{ height: 300 }}` — "Expenditure against downtime" |
| Operations Dashboard (`/operations-dashboard`) | `OperationsDashboard.tsx:271` | `ChartPanel height={280}` → `style={{ height: 280 }}` — "Daily time distribution" |
| Operations Dashboard | `OperationsDashboard.tsx:321` | `ChartPanel height={300}` → `style={{ height: 300 }}` — "Time versus depth" |
| Operations Dashboard | `OperationsDashboard.tsx:343` | `ChartPanel height={320}` → `style={{ height: 320 }}` — "Well path" |

Every other chart in the application passes `height: '100%'` (Analytics, Cost Intelligence, Business Dashboard, AFE overview, Rig & Well overview, invoice, drill-through …) and is not affected.

Why it looks fine when expanded: the expanded view renders the same option through `ChartInspector` inside a box of `clamp(380px, 60vh, 750px)` (`ChartInspector.tsx`), so nothing is clipped. The expanded chart is currently only as tall as the caller's fixed height (280–320 px) rather than filling the dialog; the fix in WP1 also makes the expanded chart fill it.

Not affected: the PDF "export as shown" path re-renders the registered option off-screen at its own size (`lib/chartExport.ts`), so exported figures already show their axis.

### 2.2 Well Path — what the last change did, and what is still in the tree

* The last change was WP7 of `docs/well-operations-corrections-implementation-plan.md` ("Separate well-construction and trajectory visuals; prevent label/legend collisions"). It replaced the single **"Casing, hole and trajectory"** panel with two panels built from the new `WellPathVisuals.tsx`: `WellConstructionVisual` (MD only) and `WellTrajectoryVisual` (TVD only), with labels and legends moved out of the drawing (`WellPath.tsx:508-541`).
* **The previous diagram was not deleted.** `WellDiagram.tsx` (the combined drawing: construction on measured depth on the left, vertical section on true vertical depth on the right, in one SVG, with casing strings, shoes, open hole, hole-depth rule, bit triangle, last-station mark, symbol key, "coverage unknown" / "unsurveyed" caveats) is still in the tree. Its expand inspector `WellDiagramExpand` (`WellVisualInspectors.tsx:50-91`, with MD/TVD window controls, annotation toggle and mark inspector) is also intact. Nothing renders either of them any more.
* `WellPathPanel.tsx` was switched to the split visuals. It has no callers anywhere in the application.
* `.agent/tools/well-visuals-check.jsx` still asserts the combined diagram (`svg[aria-label*="well construction on measured depth"]`, `Expand Casing, hole and trajectory · …`), so the existing front-end check for this page fails on the current code and passes again once the page renders `WellDiagram`.
* The repository is a shallow clone with one commit, so there is no earlier revision to diff against. The "previous diagram" is therefore restored from `WellDiagram.tsx` itself, which is the drawing the page used before the split.
* The overlap the earlier request was about is real in that drawing: the hole-depth label (with report date), the bit label and the last-station label are all placed at their own depths on the left of the pipe, so when the three depths are within a few metres (the reported case was around 1,333 m MD) they print on top of each other; the two-row symbol key inside the fixed 620-unit SVG is also crowded at narrow widths.

### 2.3 Analytics — the data the new bar chart needs

* The Lead/Lag visual is `Analytics.tsx:422-453`, fed by `data.lead_lag_series`. It is the only lead/lag **visual**. The lead/lag **table columns** (`Analytics.tsx:492-495`, `510-513`) and the rest of the page (time vs depth, ROP, station table, AI review) do not depend on it.
* `GET /operations/analytics/time-depth` returns `plan`, `actual`, `projection`, `npt_bands`, `lag_series`, `lead_lag_series` — it carries no per-report hours. The service already loads every verified report's blocks (`analytics.py:394`) and walks them in the same loop that builds the series (`analytics.py:402`), so the five hour figures can be added there with no new query, route, permission or table.
* The five figures already exist with settled definitions in the Operation summary (`summary.py:552-556`) and the Operations dashboard (`analytics.py:214-216`, `277-279`):
  * `planned_hours`, `upa_hours`, `npt_hours` — by the block's Activity **classification** (`Planned` / `UPA` / `NPT`);
  * `pt_hours` — by the block's **allocation** `PT`;
  * `sp_hours` — blocks allocated `SP` (full duration) plus the slow-progress hours flagged on other blocks.
* "Planned" (classification) and PT/SP (allocation) are two different views of the same logged hours, so the five series **cannot be stacked** without double counting.

---

## 3. Decisions to confirm (each has a recommendation)

| # | Decision | Recommendation |
| --- | --- | --- |
| **D1** | What "Planned" means in the new bar chart. | **Amended by the user: no Planned series at all** ("No need for Planned. Leave this"; "Leave planned. So no double accounts"). The chart shows PT / NPT / UPA / SP only. |
| **D2** | PT / NPT / UPA / SP basis, and grouped vs stacked. | **Grouped bars**, never stacked, because SP sits inside the other buckets. The figures are the Operation summary's own: NPT and UPA by classification, PT by allocation, SP by the summary's formula (WP3.1). |
| **D3** | Do the lead/lag table columns on the Analytics page stay? | **Keep them.** Only the visual is removed; no data or column is deleted. |
| **D4** | What happens to the split visuals and `WellPathPanel.tsx`. | **Superseded by the layout answer:** the page keeps **two separate panels**, each in the previous drawing style (WP2). Deleting `WellPathVisuals.tsx` and repointing `WellPathPanel.tsx` were not decided, so both files are left untouched; nothing on the page imports the split visuals any more. |
| **D5** | Trajectory colours in the restored diagram. | **Keep the application-wide planned / actual colours for the two trajectory lines** (they must agree with the plan-view and time-vs-depth charts on the same page) and put the new colours on the construction side: casing strings, open hole, hole depth, bit, last station. |
| **D6** | API contract version. | **Bump 0.33.0 → 0.34.0** in `backend/app/main.py:30` and `frontend/src/lib/api.ts:12` together, because the time-depth response gains a field (the project convention is that API and front end move together). If you would rather not force a paired deploy for a visual fix, say so and I will leave the version alone. |
| **D7** | Checks to run after implementation. | `tsc` + production build, a Python syntax compile of the two changed back-end modules, a small in-process check of the new hour aggregation against synthetic blocks, and the two existing front-end DOM checks (`ui-check`, `well-visuals-check`). **No `pytest`, no `gh`.** A browser pass if the stack can be started in this sandbox (see §6). |

---

## 4. Work packages

### WP1 — Restore the X axis on the four clipped charts

**Files:** `frontend/src/pages/CombinedDashboard.tsx`, `frontend/src/pages/OperationsDashboard.tsx`, `frontend/src/components/ui/InteractiveChart.tsx`, `frontend/src/components/ui/ChartPanel.tsx` (comment only).

**Approach**

1. In the four call sites, replace the fixed pixel height with `style={{ height: '100%' }}`, so the plot fills the row under the Expand button — the pattern every other page already uses.
2. In `ChartPlot` (`InteractiveChart.tsx:367`), apply `maxHeight: '100%'` and `maxWidth: '100%'` **after** the caller's `style`. A caller can then never make the chart taller than its host; ECharts sizes itself from the element's real box, and `echarts-for-react`'s size sensor re-measures when the box changes. This is the durable guard against the same defect returning.
3. Add one sentence to `ChartPanel`'s doc comment: children fill the panel's `height`; do not pass a fixed pixel height.

**Acceptance criteria**

* On Portfolio Overview and the Operations Dashboard, all four charts show their X-axis labels, axis name and tick values without expanding, at 1440 / 1024 / 768 px, in light and dark.
* Expanding a chart still works and now fills the dialog.
* No other chart changes shape; the only visible difference elsewhere is that the plot area is the panel height minus the ~28 px toolbar row (already the case on every other page). Panel heights stay as they are unless you want them raised by ~24 px to compensate.
* No change to any option, series, tooltip, drill-through, figure key or export.

---

### WP2 — Well Path: two panels in the previous drawing style, no label overlaps, more colour

**Layout (the user's choice, supersedes D4's combined figure):** the page keeps **two separate, independently expandable panels** — **"Well diagram · casing and hole (MD)"** and **"Trajectory · vertical section (TVD)"** — each redrawn in the previous `WellDiagram` style. No combined figure.

**Files:** `frontend/src/pages/operations/WellPath.tsx`, `frontend/src/components/operations/WellDiagram.tsx` (now exports `WellConstructionDiagram` and `WellTrajectoryDiagram`), `frontend/src/components/operations/WellVisualInspectors.tsx` (one expand inspector per panel), `.agent/tools/well-visuals-check.jsx`. `WellPathVisuals.tsx` and `WellPathPanel.tsx` are **left untouched** (D4 undecided); the page no longer imports the split visuals.

**Approach**

1. **Two panels, previous style.** `WellDiagram.tsx` keeps the previous marks, axis semantics and caveats, split into two components that each draw on their own axis:
   * `WellConstructionDiagram` — measured depth: casing strings with wall width by pipe size and a shoe wedge, open hole as two thin walls with a hatch, the hole-depth rule, the bit triangle, the last and selected station marks, the surface line, and "coverage unknown below the last shoe".
   * `WellTrajectoryDiagram` — true vertical depth against projected distance along the vertical-section plane: surveyed line with a dot per station, planned line dashed, last and selected station, and the "unsurveyed below …" note under the axis.
   The page's depth window, selected-station sync, jump list, "Explain this" buttons, table cross-highlight and figure keys (`well-construction`, `well-trajectory-vertical-section`) are unchanged. The page's MD window filters the trajectory's stations; the expand inspector adds a TVD range.
2. **Labels never overlap.** Every mark label on the construction drawing lives in a **lane** to the right of the pipe, joined to its mark by a leader. `layoutLane` sorts the labels by depth, enforces a 15-unit gap, clamps the group inside the plot and drops the lowest-priority label only if the lane is full; the legend then still lists it. In-plot text is short (`Hole 950.00 m`, `Bit / string 880.00 m`, `Last station 902.34 m`, `13-3/8" shoe 500.00 m`); report number, date, basis, off-bottom distance and source live in the legend. The trajectory's only in-plot label ("last station") is placed on the side the path did not arrive from, and below the mark when there is no room above.
3. **Detailed legend below each drawing (responsive HTML).** A wrapping legend per drawing, each entry a small glyph in the element's own colour plus ink text:
   * *Construction · measured depth* — one entry per casing string (`13-3/8" casing (cased hole) · 0.00–500.00 m MD · shoe at 500.00 m · report header`), open hole (`Open hole (uncased) · 500.00–950.00 m MD`) or the coverage note, hole depth (`950.00 m · report 13 · 2026-11-16 · latest verified report`), bit / string (`reported operating depth — unclassified · 880.00 m · 70.00 m off bottom`), last survey station, selected station, and the axis.
   * *Trajectory · true vertical depth* — surveyed trajectory (`4 stations · 0.00–902.34 m MD · TVD …`), planned trajectory (`v2 · active`), last station, selected station, the unsurveyed gap, and both axes with the plane bearing.
   The compact symbol key stays inside each SVG as one row with measured spacing, so a captured drawing is still self-contained.
4. **Colour.** One palette helper in `WellDiagram.tsx` built only from `chartPalette(mode)` and `surface(mode)` — no hard-coded hex:

   | Element | Colour token | Shape (so meaning never depends on colour alone) |
   | --- | --- | --- |
   | Casing string (cased hole), one colour per string | `chartPalette.series` cycle `[2, 8, 3, 7, 10, 11]` | filled pipe + shoe wedge |
   | Open hole (uncased) | `series[4]` + diagonal hatch pattern | two parallel walls, ragged bottom |
   | Hole depth (report MD) | `series[6]`, dashed rule | dashed horizontal rule |
   | Bit / string | `series[5]` | filled triangle on a tick from the centreline |
   | Last survey station | `chartPalette.actual` | tick + dot |
   | Selected station | `surface.text` ring | ring |
   | Surveyed trajectory | `chartPalette.actual` (D5) | solid line + station dots |
   | Planned trajectory | `chartPalette.planned` (D5) | dashed line |
   | Grid lines | `surface.divider` | — |

   All **text stays ink** (`surface.text` / `textMuted`); palette colours are used for fills, strokes and legend glyphs only.
5. **Inspectors.** `WellConstructionExpand` (MD range, "Marker annotations", mark selector, source drawer) and `WellTrajectoryExpand` (TVD range, annotation toggle, station selector, source drawer) replace the combined `WellDiagramExpand`.

```
┌── Well diagram · casing and hole (MD) ──┐   ┌── Trajectory · vertical section (TVD) ──┐
│ MD   WELL CONSTRUCTION   │ label lane   │   │ TVD (m)        VERTICAL SECTION          │
│  0 ──┼─ surface          │              │   │   0 ──────────────────────────────────    │
│      │ 13-3/8" casing    │ 13-3/8" shoe │   │      ╲ surveyed                          │
│ 500 ─┼─▼ shoe            │ Hole 950 m   │   │       ╲── planned (dashed)               │
│      │ open hole (hatch) │ Bit 880 m    │   │  905 ───● last station                   │
│ 950 ─┼─┄┄ hole depth ┄┄┄┄│ Last stn …   │   │                                          │
└─────────────────────────────────────────┘   └──────────────────────────────────────────┘
  symbol key (one row) · detailed legend        symbol key · detailed legend
```

**Acceptance criteria**

* The Well Path page shows the two panels "Well diagram · casing and hole (MD)" and "Trajectory · vertical section (TVD)", each in the previous drawing style and each separately expandable; there is no combined figure.
* With hole depth, bit depth and last station within a few metres of each other (the ~1,333 m case), no label overlaps another label, a mark, the axis or the key — on the page and in the expanded inspector.
* Cased hole, open hole, hole depth, bit and last station are distinguishable by colour **and** by shape, in light and dark; every value is readable in the legend.
* Legends wrap and never overlap; the drawings keep their `<title>` tooltips and accessible labels.
* Zoom / depth window, selected-station highlight, jump list, "Explain this" drawer, expand inspector and the table cross-highlight behave as before.
* No API, schema, permission, route or data change.

---

### WP3 — Analytics: replace the Lead/Lag visual with PT / NPT / UPA / SP bars

**Files:** `frontend/src/pages/operations/Analytics.tsx`, `frontend/src/lib/operationsCharts.ts`, `frontend/src/lib/operations.ts`, `backend/app/services/operations/analytics.py`, `backend/app/schemas/operations.py`, `backend/app/main.py` + `frontend/src/lib/api.ts` (D6).

**Approach**

1. **Back end (additive).** In `time_depth()` (`analytics.py:313`), build `time_allocation_series` inside the existing per-report loop (`analytics.py:402`) from `blocks[r.id]`, one row per verified report, in report-date order:

   `report_id`, `report_date`, `report_no`, `logged_hours`, `npt_hours`, `upa_hours` (classification), `pt_hours` (allocation), `sp_hours` (allocation, with the summary's SP formula), `productive_hours`, `unaccounted_hours`. No `planned_hours` (D1 as amended). The arithmetic lives in one pure helper, `report_hours(rows, report_type, period_minutes)`, so the in-process check can call it directly.

   Add `time_allocation_series: list[dict[str, Any]] = Field(default_factory=list)` to `OpsTimeDepthOut` (`schemas/operations.py:1593`). No new query, route, permission, table or migration; `lead_lag_series` and `lag_series` are untouched.
2. **Front end.** Extend the `OpsTimeDepth` type; add `buildTimeAllocationOption(data, colors)` to `lib/operationsCharts.ts` so the figure has one definition; replace the Lead/Lag `ChartPanel` (`Analytics.tsx:422-453`) with **"Time allocation by report · PT / NPT / UPA / SP"** (`figureKey="time-allocation"`):
   * grouped bars, one group per report date, X = report date, Y = hours;
   * colours from tokens: PT / NPT / UPA / SP = the module's telemetry hues from `opsV2.palette(mode)` (cyan / crimson / violet / amber), the same hues `OpsAllocationBadge` and the tour timeline already use;
   * axis tooltip showing the four values plus logged and unaccounted hours for the day; click opens the report (existing `chartRowId` drill-through);
   * caption defining each series on the summary's basis and stating that SP sits inside the other buckets, so the bars are grouped and never stacked;
   * empty state when the scope has no verified report with logged hours.
3. **Left alone (D3).** The table's lead/lag columns, the time-vs-depth chart, the ROP chart, the axis-scale controls and the AI review panel.

**Acceptance criteria**

* The Analytics page has no Lead/Lag chart; the left-hand panel of that row is the new four-series bar chart.
* For any report, the four bar values equal the Operation summary's `daily_rollup` figures for the same report (same definitions, same rounding to 3 decimals).
* The chart appears for drilling and completion scopes, handles a scope with no verified reports with a named empty state, and clicking a bar opens that report when the reader has `ops-report:read`.
* Nothing else on the page changes; no permission, route or existing response field is removed.

---

## 5. Files touched

| File | Change |
| --- | --- |
| `frontend/src/pages/CombinedDashboard.tsx` | WP1 — chart fills its panel |
| `frontend/src/pages/OperationsDashboard.tsx` | WP1 — three charts fill their panels |
| `frontend/src/components/ui/InteractiveChart.tsx` | WP1 — host clamps caller size |
| `frontend/src/components/ui/ChartPanel.tsx` | WP1 — doc comment |
| `frontend/src/pages/operations/WellPath.tsx` | WP2 — two panels on the restored drawings |
| `frontend/src/components/operations/WellDiagram.tsx` | WP2 — split into the two restored drawings; label lane + de-overlap, colours, compact key, detailed legend |
| `frontend/src/components/operations/WellVisualInspectors.tsx` | WP2 — one expand inspector per panel |
| `.agent/tools/well-visuals-check.jsx` | WP2 — asserts the two drawings and the label lane |
| `frontend/src/components/operations/WellPathPanel.tsx`, `WellPathVisuals.tsx` | not touched (D4 undecided) |
| `frontend/src/pages/operations/Analytics.tsx` | WP3 — new figure replaces lead/lag |
| `frontend/src/lib/operationsCharts.ts` | WP3 — `buildTimeAllocationOption` |
| `frontend/src/lib/operations.ts` | WP3 — `time_allocation_series` type |
| `backend/app/services/operations/analytics.py` | WP3 — per-report hour series |
| `backend/app/schemas/operations.py` | WP3 — response field |
| `backend/app/main.py`, `frontend/src/lib/api.ts` | WP3 — version 0.34.0 (D6) |
| `docs/well-operations-visual-corrections-plan.md` | this plan |
| `.agent/memory/project.md` | one dated entry after implementation (project convention) |

No database migration, no new permission, no new route, no removal of any existing field, column, export or workflow.

---

## 6. Validation after approval (no `pytest`, no `gh`)

1. `cd frontend && npx tsc -b --noEmit && npm run build`.
2. `python3 -m py_compile` on the two changed back-end modules, plus a small in-process script that feeds synthetic blocks through the new hour aggregation and asserts the five figures against the summary's formulas.
3. The two existing front-end DOM checks, run manually: `ui-check` (shared components) and `well-visuals-check` (Well Path page — realigned to the two panels, and extended with a dense well whose hole, bit and last station are within two metres of each other).
4. A browser pass at 1440 / 1024 / 768 px in light and dark on Portfolio Overview, Operations Dashboard, Analytics and Well Path — **if** the API can be started here (SQLite plus the demo-data tool) and the dev server can run. This sandbox has Node 22.22.3 while the project pins ≥ 22.23.4 with `engine-strict=true`, so `npm ci` needs an explicit override; if the stack cannot be brought up, I will say exactly what was verified by build and DOM checks and what still needs a human eye.

I will not run `pytest` or any `gh` command.

---

## 7. Risks and controls

| Risk | Control |
| --- | --- |
| "Revert" drifts into a redesign. | The marks and axis semantics of `WellDiagram` are kept in both panels; the only additions are the label lane, the legend below and the colour assignment. Each is listed in WP2 so it can be rejected individually. |
| A label lane that still collides on dense wells. | The de-overlap pass is deterministic and the legend repeats every value, so a dropped label never hides a number. Verified against the ~1,333 m case and a synthetic dense case. |
| Colour without meaning, or unreadable coloured text. | Every element keeps its shape; all text is ink; legend glyphs carry the colour. Palette comes from `chartPalette` / `opsV2` tokens, so light and dark both stay inside the design system. |
| The time-depth response changes shape. | The new field is additive with a default; existing keys are untouched; front end and back end ship together (D6). |
| The new chart could be read as additive hours. | Grouped bars, never stacked, with a caption that states SP sits inside the other buckets. |
| Removing the lead/lag chart loses data. | Only the visual is removed; the table columns stay (D3). |
| A future caller re-introduces the clipped axis. | The host now clamps the chart to its box, and `ChartPanel` documents the contract. |

---

## 8. Approval

Approved by the user on 3 December 2026 ("Procced for implementation") with these amendments:

* **WP3:** no Planned series — PT / NPT / UPA / SP only (D1 as amended).
* **WP2:** two separate panels in the previous drawing style, not one combined figure (D4 superseded); deleting `WellPathVisuals.tsx` and repointing `WellPathPanel.tsx` were not decided and were not done.
* D3, D5, D6 and D7 as recommended.
