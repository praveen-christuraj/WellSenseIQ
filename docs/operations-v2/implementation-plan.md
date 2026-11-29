# Well Operations UI/UX Redesign (`.ops-v2`) — Implementation Plan & Verification

**Date:** 2026-11-29 · **Scope:** All 17 endpoints and views under `/operations/*` in WellSenseIQ · **Branch:** `arena/17de86b7-wellsenseiq`

---

## 1. Design Direction: Industrial Telemetry & Spatial Command (`.ops-v2`)

Grounded in SCADA/offshore drilling rig-floor ergonomics and WellSenseIQ's dark/light theme architecture:

1. **Zero-Padding Full-Bleed Canvas:** `Layout.tsx` detects `/operations*` routes and switches `.page-shell` to `.page-shell--ops-bleed` so the operations cockpit uses 100% of available workspace width with no competing outer gutter padding.
2. **Dark & Light Token Parity (`opsV2` in `designSystem.ts` + `styles/operationsV2.css`):**
   - Deep slate surfaces in dark mode (`#0D1117` / `#131A24` / `#1B2432`), crisp drafting-slate surfaces in light mode (`#F6F8FA` / `#FFFFFF` / `#EEF2F7`).
   - Unambiguous semantic allocation badges: `PT` (Emerald), `SP` (Amber), `NPT` (Crimson), `UPA` (Violet), `Gap` (Slate).
   - High-legibility typography floor: minimum `11.5px` across eyebrows, labels, AG Grid cells, badges, and tabular numerals (`font-variant-numeric: tabular-nums` using Inter + JetBrains/IBM Plex Mono fallback).
3. **Unambiguous WAT (`Africa/Lagos`, `UTC+01:00`) Date & Tour Formatting (`lib/time.ts`):**
   - Replaces raw ISO dates and browser-local `<input type="datetime-local">` editors with explicit WAT helpers: `formatWatDisplayDate`, `formatWatDayShort`, `formatWatInterval`, `formatTourWindow`, `formatWatAudit`, `toWatDateAndClock`, and `fromWatDateAndClock`.
   - Overnight time blocks crossing 00:00 WAT explicitly annotate date spans (`+1d` / date span) and support split date + clock pickers (`WatIntervalPicker`).

---

## 2. Shared Component Kit (`frontend/src/components/operations/v2/`)

| Component | Responsibility |
| --- | --- |
| `OpsContext.tsx` | Unified Rig / Well / Scope state provider with URL query parameter synchronization (`rig`, `well`, `scope`). |
| `OpsShellV2.tsx` | Sticky command bar featuring Well Operations breadcrumb, persistent Rig/Well/Scope switcher, factual status line, and primary CTA slot. |
| `OpsKpiTile.tsx` | Compact telemetry KPI tile with accent stripes, status pill, and crisp SVG sparkline. |
| `TourTimelineBar.tsx` | Interactive 24-hour proportional horizontal tour timeline rendering PT/SP/NPT/UPA segments and unaccounted gaps with click-to-inspect and `+ Add` gap triggers. |
| `WatIntervalPicker.tsx` | Dual-clock / split-date interval popover anchored strictly in `Africa/Lagos` WAT, replacing native browser-local `datetime-local` pickers. |
| `OpsSlideDrawer.tsx` | Slide-over inspection drawer (used alongside non-blocking split rails). |
| `SequenceBudgetGauge.tsx` | Micro-progress gauge showing planned vs logged vs overrun/released state per programme sequence. |
| `OpsAllocationBadge.tsx` | Color-coded semantic pill (`PT`, `SP`, `NPT`, `UPA`) and status badge (`OpsStatusBadge`). |

---

## 3. Page-by-Page Rollout (5 Phases)

### Phase 1 — Design Foundation & WAT Plumbing
- `frontend/src/lib/time.ts` (WAT formatters & tour helpers)
- `frontend/src/designSystem.ts` & `frontend/src/styles/operationsV2.css` + `frontend/src/main.tsx`
- `frontend/src/components/Layout.tsx` (`.page-shell--ops-bleed` full-bleed `/operations*` mode)
- `frontend/src/components/operations/v2/*`

### Phase 2 — Daily Report Workbench & Assignment Studio
- `frontend/src/components/DataTable.tsx` (optional `rowHeight` and `onRowClicked`, preserving `popupParent={document.body}`)
- `frontend/src/components/operations/report/ActivityGrid.tsx` (`rowHeight={60}`, `WatIntervalPicker`, widened WAT & duration columns, `OpsAllocationBadge`)
- `frontend/src/components/operations/report/ProgrammeRail.tsx` & `RowInspector.tsx` (`.ops-v2` palette, `SequenceBudgetGauge`, `>=11.5px` type floor)
- `frontend/src/pages/operations/ReportDetail.tsx` (`OpsShellV2`, `TourTimelineBar`, `formatTourWindow`, `formatWatAudit`, `400px` inspector rail, `.ops-v2` peek mode)
- `frontend/src/pages/operations/AssignSequencePage.tsx` (`OpsShellV2`, `.ops2-table`, `SequenceBudgetGauge`, WAT timestamps)

### Phase 3 — Command Centre & Daily Reports Register
- `frontend/src/components/operations/ScopeDirectory.tsx` (replaces empty multi-screen 2-level AG Grid drill-down with Rig filter chips, instant search, and 1-click Well Scope launcher cards while preserving `useOperationsRegister` URL params)
- `frontend/src/pages/operations/CommandCentre.tsx` (5 `OpsKpiTile` telemetry cards with sparklines, active well programme gauges & sequence ledger, Today's 24h `TourTimelineBar` + Submit Readiness checklist, Lag Provenance bar, and interactive Fleet Wells launcher cards with zero empty whitespace)
- `frontend/src/pages/operations/Reports.tsx` (`OpsShellV2`, `rowHeight={56}`, `Report Date (WAT)` + `Tour Window (WAT)`, `OpsStatusBadge`, `Updated (WAT)`, unclipped Actions bar)
- `frontend/src/pages/operations/ReportImportPage.tsx` (`.ops-v2` 2-column upload spec + staged preview table)
- `frontend/src/pages/operations/ReportReopenPage.tsx` (`.ops-v2` audit confirmation card + target record snapshot)

### Phase 4 — Programme, Sequence Ledger & Extraction Review
- `frontend/src/pages/operations/Plans.tsx` (`OpsShellV2`, `rowHeight={56}`, `OpsStatusBadge`, WAT timestamps, clean action strip preserving `?rig=...&well=...&scope=...&view=deleted` and deleted-only `Delete permanently`)
- `frontend/src/pages/operations/ProgrammePage.tsx` & `DecisionBoards` (`OpsShellV2`, 4 `OpsKpiTile`s, `.ops2-table` with `SequenceBudgetGauge`, unclipped sticky decision rail)
- `frontend/src/pages/operations/Summary.tsx` (`OpsShellV2`, `.ops2-table`, `SequenceBudgetGauge`, `OpsAllocationBadge`, `OpsStatusBadge`, `>=11.5px` inspector typography, all 5 `By day` AG Grid tabs & exports preserved)
- `frontend/src/pages/operations/ExtractionReviewPage.tsx` & `SourcePane.tsx` (`OpsShellV2`, expanded lines list, `OpsAllocationBadge`, `formatWatInterval`, readable `>=11.5px` evidence & rule blocks)

### Phase 5 — Engineering Studios & Supporting Pages
- `frontend/src/pages/operations/Analytics.tsx` (`OpsShellV2`, `.ops2-panel` control bar, preserving all 3 `<InteractiveChart>` components, `time-depth` / `lead-lag` export captions, and `Drilling` / `Completion` scope selector)
- `frontend/src/pages/operations/WellPath.tsx` (`OpsShellV2`, preserving `well-visuals-check` contract, dual MD/TVD schematics, report snapshot, provenance, and source drawers)
- `frontend/src/pages/operations/Documents.tsx` (`OpsShellV2`, `rowHeight={54}`, WAT document dates)
- `frontend/src/pages/operations/Library.tsx` (`OpsShellV2`, `rowHeight={52}`, preserving all 7 tabs, `CorrelationsPanel`, and deleted-only permanent delete)
- `frontend/src/pages/operations/Guide.tsx` (`OpsShellV2`, Offline AI controls, D&C engineering reference)
- `frontend/src/pages/operations/Settings.tsx` (`OpsShellV2`, unsaved changes guard, WAT & sequence policy controls)
- `frontend/src/pages/operations/CalculatorPage.tsx` (`OpsShellV2`, `.ops2-panel` arithmetic derivations & live well decomposition)

---

## 4. Verification Contracts Preserved & Checked

- `cd frontend && npm run build` (`tsc -b && vite build`)
- `.agent/tools/ui-check.jsx`: ALL 49 UI CHECKS PASSED (including `30 existing + 3 Operations charts; direct renderers: none`, zoomed AG Grid popup escaping, light/dark themes, shell collapse/drawer).
- `.agent/tools/well-visuals-check.jsx`: PASSED.
- `.agent/tools/planned-survey-check.jsx`: PASSED.
- `.agent/tools/chart-drill-check.jsx`: ALL 55 CHECKS PASSED.
- `.agent/tools/cautions-check.jsx`, `assistant-check.jsx`, `ollama-ai-check.jsx`: PASSED.
