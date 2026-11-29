# WellSenseIQ — UI/UX Redesign & Implementation Plan

**Purpose:** Upgrade WellSenseIQ into a polished, highly usable enterprise drilling and well-cost intelligence platform. The redesigned experience should feel as smooth and coherent as Hydrocarbon Accounting OTMS, while going further in dashboard quality, data visualisation, discoverability, analytics and day-to-day operational workflows.

**Target repository:** `https://github.com/praveen-christuraj/WellSenseIQ`

**Internal UX reference:** `https://github.com/praveen-christuraj/hydrocarbon-accounting-otms`

**Implementation approach:** Improve the existing WellSenseIQ frontend. Do not replace its backend, business logic, permissions, database schema or established UI stack merely to obtain a new visual appearance.

---

## 1. Product vision and desired outcome

WellSenseIQ should look and behave like a purpose-built drilling intelligence workbench, not a collection of administration pages. A user should be able to open the application, understand the current state of wells and rigs, identify cost or operational exceptions, navigate to the relevant record, complete an entry and return to the dashboard without unnecessary page hunting.

The target experience must combine:

1. **OTMS-style smoothness:** predictable navigation, clear page hierarchy, consistent forms, quick filters, understandable actions, responsive menus, useful feedback and minimal interaction friction.
2. **A stronger visual identity:** a refined enterprise interface with excellent typography, alignment, spacing, contrast, restrained colour, consistent icons and clear information hierarchy.
3. **Much stronger visual analytics:** meaningful charts and operational visuals using Apache ECharts and Plotly where each library adds value.
4. **A coherent component system:** common design rules across dashboards, operational pages, costing pages, master data, reports and administration.
5. **Confidence in operational data:** every KPI and chart must have a clear metric, time basis, units, filters, source and appropriate empty/error state.

### Definition of success

A user should not need training to understand the navigation, recognise the main action on a page, understand the meaning of a chart or know whether an operation has been saved. Frequently used tasks should require fewer clicks and less scrolling than today. The interface should feel intentional and consistent across the complete application, not just the main dashboard.

---

## 2. Findings from the current repositories

The following is the implementation baseline observed in the public repository sources. Re-check the current `main` branch before making changes because the repositories may continue to evolve.

### 2.1 WellSenseIQ baseline

Repository: `praveen-christuraj/WellSenseIQ`

Frontend currently includes:

- React 19, TypeScript, Vite and React Router.
- Material UI 7 with Emotion.
- A central design-token file at `frontend/src/designSystem.ts`.
- Theme composition at `frontend/src/theme.ts` and theme state in `frontend/src/context/ThemeContext.tsx`.
- A large application shell and module navigation in `frontend/src/components/Layout.tsx`.
- Shared global styling in `frontend/src/styles.css`.
- AG Grid through `frontend/src/components/DataTable.tsx`.
- Apache ECharts through `echarts` and `echarts-for-react`.
- Existing chart-related components including `ChartPanel`, `InteractiveChart`, `ChartInspector`, `VisualExpand`, `SectionCard` and `StatCard` under `frontend/src/components/ui/`.
- A business dashboard at `frontend/src/pages/BusinessDashboard.tsx`.
- A large route set for user management, master data, rigs and wells, AFE, daily costing, reports, operations and cost intelligence.
- Lazy-loaded routes in `frontend/src/App.tsx`.

The current visual direction is described in the code as a **deep petrol instrument panel**: dark ink navigation, paper-like work surfaces, petrol teal as the primary action colour and brass for limited emphasis. Keep the useful parts of this identity rather than replacing it with a generic template.

The design system already contains useful spacing, typography, radius, motion, colour and shell tokens. Reuse and improve those tokens instead of introducing a second competing design system.

**Important technical investigation:** `frontend/src/styles.css` currently applies `zoom: 0.875` to `#root`. There is chart-specific compensation code in `InteractiveChart.tsx` because CSS zoom affects chart pointer-coordinate behaviour and portal positioning. Do not remove or alter the zoom rule blindly. Evaluate a normal 100% layout in a separate, measured change, then test menus, dialogs, date pickers, tooltips, AG Grid, chart hover/click/brush and print/export. The long-term preferred outcome is a correct responsive layout at 100% browser zoom, but preserve current behaviour until parity is demonstrated.

### 2.2 OTMS baseline and patterns worth adopting

Repository: `praveen-christuraj/hydrocarbon-accounting-otms`

Frontend currently includes:

- React 19, Vite and a custom CSS token/component system.
- A grouped top navigation with permission-aware menus in `frontend/src/components/layout/TopNavigation.jsx`.
- Keyboard-aware menu handling, Escape-to-close, outside-click handling and route-change menu closing.
- A shared application shell at `frontend/src/components/layout/AppShell.jsx`.
- Quick search and advanced filter patterns in `frontend/src/components/common/DataFilterBar.jsx` and `frontend/src/hooks/useDataFilters.js`.
- Apache ECharts and Plotly rendering components under `frontend/src/components/analytics/`.
- Responsive dashboard layout support using GridStack in `GridStackCanvas.jsx`.
- Analytics slicers in `SlicerBar.jsx` and analytical pivot-style views in `PerspectiveGrid.jsx`.
- A documented product design philosophy in `frontend/DESIGN_SYSTEM.md`.

The OTMS UI is a useful reference for operational usability: it makes dense workflows feel structured and predictable. Its navy-and-white styling is not to be copied wholesale. The intention is to retain WellSenseIQ's drilling-focused petrol identity while adopting OTMS's strongest interaction patterns and extending its visual analytics.

### 2.3 What the redesign must not do

- Do not migrate WellSenseIQ from MUI to Ant Design, Tailwind/Shadcn, Mantine or another UI framework as part of this redesign.
- Do not rebuild pages from scratch when existing components already do the job reliably.
- Do not duplicate OTMS's frontend wholesale or import its components without adapting them to WellSenseIQ's routing, permissions, tokens and data contracts.
- Do not change FastAPI endpoints, request/response contracts, PostgreSQL tables, costing formulas, operational calculations, approval rules or RBAC semantics for cosmetic reasons.
- Do not fill dashboards with decorative charts that do not support a real question or decision.
- Do not add animation for decoration. Motion should help users understand state changes and should respect reduced-motion preferences.
- Do not introduce a large always-loaded chart bundle. Heavy visualisation libraries must be lazy-loaded where appropriate.

---

## 3. Design direction: “Drilling Intelligence Workbench”

### 3.1 Visual language

Build on the current WellSenseIQ deep-petrol palette:

- **Primary identity:** deep petrol / blue-green, using the existing brand ramp as the source of truth.
- **Navigation:** dark ink/petrol rail, visually quiet and stable.
- **Workspace:** light neutral canvas with clear white working surfaces; dark theme remains fully supported.
- **Data colours:** use a consistent chart palette for planned, actual, variance, success, warning and exception states.
- **Brass/gold:** reserved for selected emphasis, not used as a competing primary action colour.
- **Typography:** keep Inter Variable as the principal UI family, with clear distinctions between page title, section title, field label, body text, metadata and numerical values.

Use the existing values in `designSystem.ts` as the starting point. Update token values only through a deliberate design-system change. Components must not hard-code new hex colours or create page-specific palettes.

### 3.2 Design principles

- Clear first, attractive second; clarity and aesthetics should reinforce each other.
- One obvious primary action per page or work area.
- Use whitespace to separate different tasks; do not make everything a card.
- Use consistent alignment for labels, numbers, totals and table columns.
- Make critical information visually prominent, not every piece of information.
- Use colour as a semantic signal, not decoration.
- Keep page controls in predictable places.
- Prefer inline context and actionable empty states over unexplained blank space.
- Avoid unnecessary modals. Use full pages for substantial workflows and dialogs for short, focused actions.
- Keep the experience comfortable for long desktop sessions and usable on tablets and smaller screens.

### 3.3 Common application shell

Retain the left-side collapsible navigation model in WellSenseIQ. It is a better fit for the number of modules than replacing it with OTMS's horizontal top navigation.

Improve the shell as follows:

**Left navigation rail**

- Maintain expanded and compact/collapsed states.
- Preserve module groupings and permission-based visibility.
- Make the current module and current page obvious.
- Make active parent modules distinguishable from active child pages.
- Allow module groups to expand/collapse predictably.
- Add a small, curated favourites/quick-access area, configurable per user if feasible without changing backend permissions.
- Include tooltips when the rail is collapsed.
- Keep navigation scroll independent from page content.
- On mobile/tablet, use a temporary drawer with a reliable close-on-navigation behaviour.

**Top application bar**

- Breadcrumbs showing the route hierarchy.
- Global search/command entry with a visible `Ctrl+K` hint.
- Notification centre with unread state.
- Theme control.
- User/profile menu.
- Optional current workspace, rig or well context where it is relevant.
- Avoid putting too many buttons in the top bar; keep module-specific actions in the page header.

**Global command/search**

Introduce a command/search overlay as a high-value UX improvement. It should open from `Ctrl+K` and provide a single search entry for available navigation destinations and, where existing APIs permit, rigs, wells, AFE references and reports. Results must respect access permissions. Do not imply that global record search exists until it is actually connected to permitted data sources. Include keyboard navigation, Escape-to-close and clear empty/loading/error states.

**Page header standard**

Every major page should use a consistent page-header pattern:

- Breadcrumb or module context.
- Clear page title.
- One-line description only when it adds useful context.
- Primary action on the right.
- Secondary actions grouped logically.
- Relevant filters/context in a separate filter row, not mixed randomly with the title.

---

## 4. Target dashboard experience

The main Business Dashboard is the first screen users should experience after login when they have the relevant costing permissions. It must immediately answer: what is happening across the wells/rigs, how much has been spent, how does actual cost compare with AFE, and where should I investigate?

### 4.1 Dashboard structure

Recommended order:

1. **Header and global filter bar** — reporting period, rig, block, well, phase and refresh where supported.
2. **KPI summary row** — 4–6 high-value metrics only.
3. **Primary analysis row** — cost trend/AFE versus actual and drilling progress/performance.
4. **Cost composition row** — cost by service group, phase, rig or well; use only metrics supported by the available data.
5. **Operational summary row** — rig/well status, depth progress, NPT/UPA or activity indicators where data is available.
6. **Exceptions and action area** — over-budget wells, incomplete records, abnormal variances or unresolved approvals if those conditions are available through existing APIs.
7. **Detail register** — searchable well/rig table with drill-through into the corresponding record.

Not every chart must be visible at once. Use a sensible hierarchy and provide tabs or links to deeper analysis where necessary.

### 4.2 KPI card standards

Each KPI card should contain:

- A concise metric label.
- A prominent formatted value.
- Unit/currency where relevant.
- Optional comparison to an explicitly stated period or target.
- A small trend line only when a meaningful time series is available.
- A tooltip or secondary hint explaining calculation basis where needed.
- A click-through action only when the destination is meaningful.

Do not display invented sample values in production. Use a skeleton while loading and a useful empty state when the data is unavailable.

Potential dashboard KPIs, subject to existing data availability: active rigs, active wells, total AFE, actual cost, remaining AFE, cost variance, actual depth, planned depth, drilling days, cost per metre, NPT time or percentage.

### 4.3 Dashboard filtering and interactions

- A single, well-organised filter bar for the main dashboard.
- Make active filters visible as removable chips or compact summaries.
- Provide a clear `Reset filters` action.
- Avoid silently changing the reporting period when a user changes another filter.
- Keep chart and register data aligned to the same filter state.
- Cross-filtering should be deliberate: selecting a rig/phase/category in one visual may filter related visuals and the detail table when the metric relationship is valid.
- Provide a visible way to clear chart selections.
- Store user preferences only if the current application has a suitable preference mechanism; do not add fragile local-only state for business-critical settings.

---

## 5. Chart and visualisation architecture

This is a major part of the redesign. WellSenseIQ already has an ECharts-based foundation. Extend that architecture and selectively introduce Plotly using the successful OTMS approach.

### 5.1 Libraries and responsibilities

**Apache ECharts — default chart engine**

Use ECharts for the majority of operational and management visuals:

- Line and area charts for daily/monthly cost and depth trends.
- Clustered/stacked bar charts for AFE versus actual, cost by rig, phase or service group.
- Donut charts for composition or status breakdowns, used sparingly.
- Scatter/bubble charts for cost-versus-depth or NPT-versus-performance comparisons where the data supports it.
- Heatmaps for rig/well/phase comparisons and exception patterns.
- Gauge/progress visuals only where a gauge conveys a meaningful target or operational threshold better than a simple progress bar.
- Mark lines/bands for targets, approved budgets, warning levels and operational thresholds.
- Data zoom/brush for long date ranges and dense series.

**Plotly — advanced/statistical visualisation engine**

Use Plotly for chart types and interactions that add genuine analytical capability beyond the existing ECharts implementation:

- Box plots and violin/distribution plots for cost, duration and performance distributions.
- Detailed scatter plots with trend/regression lines and R² where the analysis is statistically appropriate.
- Histograms and density-oriented views.
- Advanced heatmaps and statistical comparisons.
- Other specialised statistical or exploratory visuals when Plotly makes the implementation clearer or more capable.

Use dynamic import/lazy loading for `plotly.js-dist-min` or an equivalent supported package. Do not load Plotly on ordinary pages that do not render a Plotly visual. Confirm the chart engine and package versions against the current lockfile before adding or changing dependencies.

**AG Grid — tabular analysis**

Continue using AG Grid for operational registers, detail tables and record-level drill-through. Do not try to turn every tabular requirement into a chart or use Plotly as a replacement for the register.

### 5.2 Existing WellSenseIQ components to extend

Inspect and reuse these components before introducing replacements:

- `frontend/src/components/ui/ChartPanel.tsx`
- `frontend/src/components/ui/InteractiveChart.tsx`
- `frontend/src/components/ui/ChartInspector.tsx`
- `frontend/src/components/ui/VisualExpand.tsx`
- `frontend/src/components/ui/SectionCard.tsx`
- `frontend/src/components/ui/StatCard.tsx`
- `frontend/src/lib/chartExport.ts`
- `frontend/src/lib/chartInteraction.ts`
- `frontend/src/components/DataTable.tsx`

Keep the chart-panel contract consistent. Each visual should have a title, useful subtitle or metric description, units/time basis, optional toolbar, meaningful empty state, loading/error handling and a source/basis caption where it matters. Preserve existing export metadata and chart-to-record identity handling.

### 5.3 Proposed shared chart components

Build or refactor toward the following shared structure, adapting names to existing project conventions rather than creating duplicates:

- `ChartPanel`: common visual container; title, description, actions, units, caption and loading/empty/error states.
- `EChartsView`: shared ECharts wrapper with consistent theme, resizing, tooltip, legend and event handling.
- `PlotlyView`: lazy-loaded Plotly wrapper that applies the active theme and cleans up/resizes correctly.
- `VisualRenderer`: selects ECharts, Plotly or tabular visual from an explicit visual definition.
- `ChartToolbar`: common period, export, expand, reset zoom and chart-specific controls.
- `ChartLegend`: clear and consistent series labels and units.
- `ChartEmptyState`: explains why no visual can be drawn and, when possible, what filter to adjust.
- `ChartErrorBoundary`: isolates a chart failure so one broken visual cannot take down the dashboard.
- `ChartCrossFilterContext` or an equivalent page-level mechanism: maintains a controlled selection/filter state for related visuals.

The current components may already cover several of these responsibilities. Extend them rather than building duplicate abstractions.

### 5.4 Visual design standards

- All chart backgrounds should blend into the containing surface; avoid unnecessary chart borders inside an already bordered panel.
- Use the active light/dark theme colours.
- Use one consistent palette for the meaning of each series across the product.
- AFE/planned and actual must always be distinguishable and labelled clearly.
- Variance needs a consistent sign convention and explanation. Confirm whether negative variance is favourable before assigning green/red.
- Keep grid lines subtle and reduce visual noise.
- Use readable axis labels, human-readable date intervals and compact but unambiguous number formatting.
- Show tooltip values with units, period and series name.
- Do not truncate units or hide scale in the chart title/caption.
- Use legends only when there is more than one series or category that needs explanation.
- Avoid excessive donut charts; use bars when accurate comparisons between categories matter.
- Do not use 3D charts for operational or financial analysis unless there is a compelling, documented use case.
- Support resize, dark mode, keyboard accessibility where possible, and reduced motion.
- Never allow chart hover, click, brush or tooltip coordinates to drift from the pointer.

### 5.5 Advanced analytics experience

Use OTMS's analytics components as references for a more capable WellSenseIQ analytics workspace:

- Searchable slicer controls for rig, well, block, phase, service group and date.
- Responsive, configurable visual layout.
- A detail/pivot table view alongside charts.
- Ability to expand a chart for focused analysis.
- Export selected figures and a report with titles, captions and units.
- Drill-through from a visual to the underlying well, rig, AFE or cost records.
- Save/share dashboard layouts only where current authentication, permission and backend support can be reused safely.

OTMS files to study for interaction patterns:

- `frontend/src/components/analytics/EChartsRenderer.jsx`
- `frontend/src/components/analytics/PlotlyRenderer.jsx`
- `frontend/src/components/analytics/GridStackCanvas.jsx`
- `frontend/src/components/analytics/PerspectiveGrid.jsx`
- `frontend/src/components/analytics/SlicerBar.jsx`
- `frontend/src/pages/AnalyticsHome.jsx`

Do not copy OTMS analytics code directly without understanding the data contracts and permission model. Adapt the patterns to WellSenseIQ's TypeScript types and API services.

### 5.6 GridStack/dashboard builder decision

A configurable drag-and-drop dashboard can be valuable, but it should not be phase one. First make the fixed dashboard excellent, responsive and correct. In a later phase, evaluate GridStack or an equivalent layout manager for a personal analytics workspace. If introduced:

- Keep a canonical desktop layout and responsive viewer layout.
- Do not overwrite saved desktop coordinates when a mobile layout is rendered.
- Keep edit mode separate from viewing mode.
- Require explicit save/cancel for layout editing.
- Respect user permissions for creating, editing, publishing and viewing shared dashboards.
- Preserve keyboard access and offer a non-drag alternative for rearranging visuals.

---

## 6. Operational forms and data-entry UX

This is where the OTMS experience should be especially visible. A professional system is not smooth merely because it has attractive dashboards; data entry must be predictable and forgiving.

### 6.1 Standard form structure

For every major create/edit workflow:

- Start with a clear page or dialog title and a one-line purpose.
- Group related fields into logical sections.
- Place the most important fields first.
- Use consistent labels and field spacing.
- Put units directly beside or within quantity fields.
- Use short helper text only where it prevents errors or explains a specialised drilling term.
- Distinguish required and optional fields consistently.
- Keep dependent fields close to the field that controls them.
- Preserve user input when a validation error occurs.
- Show field-level validation beside the relevant field and a concise summary for complex forms.
- Make Save, Submit, Approve, Cancel and Delete actions visually distinct and predictably positioned.
- Prevent duplicate submissions while a save is in progress.
- Confirm destructive actions and explain the record affected.
- Warn before leaving a page with unsaved changes, where the form supports editing.

### 6.2 Workflow design

- Use a stepper only when a workflow truly has distinct stages. Do not turn a short form into a multi-step wizard.
- Use tabs for genuinely separate work areas, not to hide required fields.
- Keep review/summary information visible before final submission for high-impact costing or operational records.
- Clearly distinguish `Save draft`, `Submit for approval`, `Approve`, `Reject` and `Reopen` according to the existing workflow.
- Show current status and permitted next actions.
- Never expose an action merely because it is visually present; enforce the existing RBAC rules at both UI and backend levels.
- Provide clear post-save feedback and, where available, a direct link to the saved record.

### 6.3 Data entry and specialised layouts

Review OTMS's asset- and operation-specific layouts as references, then apply the same principle to WellSenseIQ workflows where it helps: a form should be shaped around the task, not a generic list of unrelated fields.

Prioritise:

1. Daily cost entry and edit.
2. AFE estimation and cost breakdown.
3. Rig and well setup/configuration.
4. Operations and daily reports.
5. Invoice processing/review.
6. Mud, fuel, LIH and other specialist cost registers.

Keep all existing calculations, units, precision rules, defaults and validation rules unchanged unless a separately approved functional change is requested.

---

## 7. Data tables, filtering and registers

WellSenseIQ already uses AG Grid. Improve the user experience around it rather than replacing it.

### 7.1 Standard register toolbar

Every major register should have a consistent toolbar containing only the actions relevant to that module:

- Quick search across appropriate fields.
- Advanced filters.
- Date range control when date fields are present.
- Active-filter count and removable filter summary.
- Reset filters.
- Column visibility and, where useful, column order.
- Export/import only where the page already supports these operations and the user's permissions allow them.
- Primary create action where permitted.

### 7.2 Advanced filtering

Use OTMS's filter model as a UX reference:

- Quick search for a simple lookup.
- Advanced conditions with field, operator and value.
- Match `all` or `any` conditions where supported.
- Date filter and date-range filter as distinct, understandable controls.
- Searchable multi-select filters for long rig, well, block, vendor or service lists.
- Display active filters so users can see why rows are excluded.
- Ensure pagination, filtered count and export use the same filtered dataset.

### 7.3 Table behaviour

- Keep important identity columns visible where useful.
- Pin action columns only when that improves interaction on wide tables.
- Provide a clear row hover/selected state.
- Use right alignment for monetary and numeric values and consistent decimal precision.
- Use status chips with readable labels, not colour alone.
- Provide row-level actions in a consistent location.
- Make empty results distinct from loading and failed requests.
- Provide useful table skeletons or loading overlays that preserve page dimensions.
- For large datasets, verify server/client pagination and filtering behaviour before changing it.

---

## 8. Interaction quality and polish

Adopt OTMS's interaction discipline across the application.

### Navigation and menus

- Menus open and close predictably.
- Escape closes the active menu/dialog and returns focus to the trigger where appropriate.
- Outside click closes transient menus.
- Route changes close transient navigation menus.
- Keyboard users can navigate top-level controls and menu items.
- Active route is always visible.

### Feedback

Create consistent states for:

- Initial page loading.
- Background refresh.
- Saving/submitting.
- Successful save/update/delete.
- Validation errors.
- Permission denied.
- Network/API failure.
- Empty search/filter results.
- Data not yet available.

Use one consistent toast/notification pattern. Avoid showing the same message in several places. Errors should explain what failed and what the user can do next without exposing sensitive backend details.

### Motion

- Small, fast transitions for hover, focus, menu open/close, tab changes and drawer movement.
- No decorative looping animation or unnecessary card lift effects.
- No animation that delays data entry or blocks the next action.
- Respect `prefers-reduced-motion`.

### Responsive layout

- Desktop is the primary target for complex drilling and costing workflows.
- Tablet must support navigation, filters, forms and common reports without horizontal page overflow.
- On smaller screens, collapse multi-column dashboards into a logical single-column reading order.
- Allow wide grids to scroll within their own region rather than pushing the entire page sideways.
- Ensure modal/dialog content fits viewport height and remains scrollable.

---

## 9. Accessibility, readability and consistency

- Maintain visible keyboard focus indicators.
- Every icon-only action must have an accessible label and a tooltip where helpful.
- Controls must have programmatic labels.
- Use semantic headings and landmarks.
- Do not rely on red/green alone to communicate status or variance.
- Check text and control contrast in both themes.
- Ensure dialogs trap and restore focus correctly.
- Ensure navigation menus and filters are operable by keyboard.
- Keep field labels, table headings and chart labels readable at normal 100% browser zoom.
- Avoid tiny typography and overly compressed rows that make long work sessions tiring.

---

## 10. Performance and maintainability

- Preserve lazy-loaded page routes in `App.tsx`.
- Lazy-load Plotly and other heavy visualisation code only when required.
- Avoid loading multiple chart engines on pages that do not use them.
- Use memoisation for expensive derived chart/table datasets, not indiscriminately.
- Dispose chart instances and listeners on unmount.
- Ensure chart resize works when drawers open/close, panels expand and responsive breakpoints change.
- Avoid repeated API calls caused by component remounts or unstable effects.
- Keep shared UI components typed and document their intended props.
- Keep design tokens as the single source of truth for MUI and custom CSS.
- Avoid broad global CSS selectors that accidentally change forms, buttons or tables in unrelated modules.
- Keep CSS/module styling scoped to the component or feature.

---

## 11. Suggested implementation phases

The agent should implement the redesign in controlled, testable phases. Do not attempt a full application-wide rewrite in one change.

### Phase 0 — Repository reconnaissance and safety baseline

1. Read the repository's current `AGENTS.md`, `README.md`, project memory/design guidance, frontend package manifest and relevant UI documentation.
2. Inspect the latest frontend route map, layout, theme, tokens, global CSS, shared components and the pages in scope.
3. Identify the current test/build commands and execute the existing frontend build and applicable tests before changing code.
4. Record the current behaviour of login, permissions, responsive navigation, dashboards, filters, forms, table exports and chart exports.
5. Review the OTMS components listed in this plan as reference only.
6. Create a short implementation inventory: what will be reused, improved, added or left unchanged.

**Exit criteria:** baseline build/test status is recorded; no backend/schema changes are planned; the component reuse strategy is clear.

### Phase 1 — Design system and shell refinement

1. Review and refine `designSystem.ts`, `theme.ts`, `ThemeContext.tsx` and `styles.css`.
2. Define consistent tokens for surfaces, borders, text, focus, semantic status, chart series, spacing, type scale, radii, control heights and motion.
3. Ensure MUI and non-MUI components consume the same token values.
4. Improve `Layout.tsx`: navigation group hierarchy, active page, expanded/collapsed state, responsive drawer, account utilities and page-content spacing.
5. Introduce or improve the global command/search interface with `Ctrl+K`.
6. Standardise page header and breadcrumb components.
7. Verify menu, tooltip, dialog and portal positioning at normal browser zoom. Investigate the existing `0.875` root zoom and decide whether it can safely be removed in a separate change.

**Exit criteria:** every route uses the refined shell consistently; navigation works by mouse and keyboard; both themes work; no horizontal overflow at supported breakpoints.

### Phase 2 — Shared interaction components

1. Standardise page headings, section panels, buttons, form fields, status chips, dialogs, toasts, confirmation patterns and loading/empty/error states.
2. Standardise register toolbars and advanced filter interactions.
3. Improve the AG Grid wrapper without breaking existing page-specific column definitions, selection, import/export or permissions.
4. Add a common searchable multi-select/slicer pattern where the same control is needed on several pages.
5. Verify unsaved-change warnings and duplicate-submit protection for existing edit workflows.

**Exit criteria:** at least one representative page from each major category uses the shared patterns and no existing action has changed its business meaning.

### Phase 3 — Dashboard redesign and ECharts improvements

1. Rework `BusinessDashboard.tsx` around the hierarchy in Section 4.
2. Refine KPI cards and chart panels using the shared token system.
3. Add only visuals supported by real API data.
4. Improve number/date formatting, legends, axis labels, tooltips, empty states and chart captions.
5. Add consistent chart toolbars for reset/zoom/expand/export where relevant.
6. Implement useful chart-to-table drill-through and controlled cross-filtering where the underlying data supports it.
7. Verify chart export and record identity handling.

**Exit criteria:** dashboard metrics are consistent with the underlying data; charts are understandable without guesswork; filters apply consistently; chart interactions and exports work in light and dark themes.

### Phase 4 — Plotly integration and advanced analytics

1. Confirm the current Plotly package/version and licensing/dependency implications before adding `plotly.js-dist-min` or another approved bundle.
2. Create a lazy-loaded Plotly wrapper with cancellation/cleanup, resize handling, theme adaptation and error fallback.
3. Establish an explicit chart/visual definition that selects ECharts or Plotly; do not make selection implicit or random.
4. Use Plotly for distributions, box/violin plots, statistical scatter/regression and other specialised visuals.
5. Use ECharts as the default for operational dashboards and common trend/comparison visuals.
6. Add analytical slicers and a pivot/detail view where the API data supports them.
7. Evaluate GridStack only after the fixed dashboard experience is stable.

**Exit criteria:** Plotly code is not downloaded on unrelated routes; a Plotly failure does not break the page; chart state/theme/resize/export behaviour is tested.

### Phase 5 — Operational workflows and forms

Prioritise daily cost entry, AFE workflows, rig/well management, operations reports and specialist cost modules.

1. Review each workflow from the user's task perspective.
2. Group fields logically and clarify units and field dependencies.
3. Improve validation and save/submit feedback.
4. Align page/dialog actions and confirmation language.
5. Preserve all existing calculation, permission and approval semantics.
6. Add review summaries to long or high-impact forms where appropriate.

**Exit criteria:** representative tasks can be completed more clearly and with fewer unnecessary interactions; regression tests show business behaviour is preserved.

### Phase 6 — Reports, exports and responsive polish

1. Improve report listing, report builder/viewer hierarchy and filter UX.
2. Ensure PDF/Excel exports preserve titles, units, filters and chart captions where applicable.
3. Check mobile/tablet layouts and keyboard access.
4. Review all loading, empty, error and permission states.
5. Validate dark theme, reduced motion and focus visibility.

**Exit criteria:** reports and exports are usable and consistent; responsive and accessibility checks pass for representative screens.

### Phase 7 — Final quality pass and documentation

1. Run the complete frontend production build and relevant tests.
2. Check console errors and failed network calls in the browser.
3. Perform visual regression checks at desktop, tablet and mobile widths.
4. Validate key workflows with users/roles having different permissions.
5. Update frontend design-system documentation and component usage notes.
6. Summarise changed files, preserved behaviours, test results and any known limitations.

**Exit criteria:** no known regression in login, RBAC, data entry, calculations, approvals, imports/exports, charts or reports.

---

## 12. Priority screens and acceptance criteria

### A. Global shell

- Sidebar is easy to scan and current page is obvious.
- Collapsed rail remains usable with tooltips.
- Mobile drawer opens/closes reliably.
- Breadcrumbs reflect the route hierarchy.
- Global command palette opens from `Ctrl+K`, supports keyboard navigation and closes with Escape.
- Theme preference behaves consistently.

### B. Business Dashboard

- Main filters are visible and understandable.
- KPI cards explain units and comparison basis.
- Every chart has a title, legend/labels as needed, units, tooltip and valid empty state.
- Selecting a chart element has a clear effect and can be cleared.
- Detail table remains aligned to the same active filters.
- User can navigate from an item/visual to the source record when permitted.

### C. Data register

- Quick search and advanced filters are easy to discover.
- Active filter state is visible and resettable.
- Numeric and monetary columns are correctly aligned and formatted.
- Create/edit/delete/export actions respect permissions.
- Empty state distinguishes no records from no matching records.

### D. Data-entry form

- Field groups follow the work sequence.
- Required fields and units are clear.
- Validation appears near the field and preserves user input.
- Save/submit cannot be triggered repeatedly while in progress.
- Success/error feedback is clear.
- Existing calculations and business rules produce the same results as before.

### E. Advanced visual analytics

- ECharts handles normal dashboards.
- Plotly handles the selected statistical visual types.
- Plotly is lazy-loaded.
- Theme and resize changes are handled correctly.
- Chart failures do not break other page content.
- Chart/export captions correctly state metric basis and units.

---

## 13. Test and regression checklist

The agent must run existing test commands discovered from the current repository scripts. Add tests for new reusable behaviour where practical.

### Functional regression

- [ ] Login/logout and session handling.
- [ ] Permission-filtered navigation and direct route protection.
- [ ] User/role/permission management.
- [ ] Rig and well navigation and record details.
- [ ] AFE entry, edits and calculations.
- [ ] Daily cost entry, edits and analysis.
- [ ] Specialist cost modules and invoice workflow.
- [ ] Operations/DDR/DCR screens where present.
- [ ] Reports, report builder and exports.
- [ ] Import and export functions.
- [ ] Notifications and account actions.

### Visual and interaction regression

- [ ] Light and dark themes.
- [ ] Expanded and collapsed sidebar.
- [ ] Mobile navigation drawer.
- [ ] Dialogs, popovers, menus and tooltips.
- [ ] Browser zoom/viewport sizing and portal placement.
- [ ] ECharts hover, click, zoom, brush, legend and resize.
- [ ] Plotly hover, selection, resize, theme and cleanup.
- [ ] AG Grid sorting, filtering, selection, pinned action columns and exports.
- [ ] Loading, empty, no-results and error states.
- [ ] Keyboard focus, Escape handling and reduced-motion preference.
- [ ] Print/PDF export layout.

### Performance checks

- [ ] Plotly is absent from the initial bundle for routes that do not use it.
- [ ] Lazy routes remain lazy-loaded.
- [ ] No repeated API calls introduced by layout or dashboard effects.
- [ ] No chart instances/listeners remain after navigation away.
- [ ] Large registers remain responsive with realistic row counts.

---

## 14. Suggested file-level work map

Use this as a starting map. The agent must verify actual current paths before editing.

### Design system and shell

- `frontend/src/designSystem.ts`
- `frontend/src/theme.ts`
- `frontend/src/context/ThemeContext.tsx`
- `frontend/src/styles.css`
- `frontend/src/components/Layout.tsx`
- `frontend/src/App.tsx`
- `frontend/src/components/Brand.tsx`
- `frontend/src/components/Common.tsx`

### Shared tables and visuals

- `frontend/src/components/DataTable.tsx`
- `frontend/src/components/ui/ChartPanel.tsx`
- `frontend/src/components/ui/InteractiveChart.tsx`
- `frontend/src/components/ui/ChartInspector.tsx`
- `frontend/src/components/ui/VisualExpand.tsx`
- `frontend/src/components/ui/SectionCard.tsx`
- `frontend/src/components/ui/StatCard.tsx`
- `frontend/src/lib/chartExport.ts`
- `frontend/src/lib/chartInteraction.ts`

### Dashboard and module pages

- `frontend/src/pages/BusinessDashboard.tsx`
- `frontend/src/pages/AfeOverview.tsx`
- `frontend/src/pages/AfeManagement.tsx`
- `frontend/src/pages/DailyCostManagement.tsx`
- `frontend/src/pages/DailyCostAnalysis.tsx`
- `frontend/src/pages/RigWellOverview.tsx`
- `frontend/src/pages/Reports.tsx`
- `frontend/src/pages/ReportBuilder.tsx`
- Operations pages under `frontend/src/pages/operations/`

### OTMS reference files — read, adapt, do not copy blindly

- `frontend/DESIGN_SYSTEM.md`
- `frontend/src/components/layout/AppShell.jsx`
- `frontend/src/components/layout/TopNavigation.jsx`
- `frontend/src/components/common/DataFilterBar.jsx`
- `frontend/src/components/analytics/EChartsRenderer.jsx`
- `frontend/src/components/analytics/PlotlyRenderer.jsx`
- `frontend/src/components/analytics/GridStackCanvas.jsx`
- `frontend/src/components/analytics/PerspectiveGrid.jsx`
- `frontend/src/components/analytics/SlicerBar.jsx`

---

## 15. Agent execution rules

The coding agent must follow these rules throughout implementation:

1. **Inspect before editing.** Read `AGENTS.md`, README and applicable project-specific instructions first. Confirm current branch and working tree; do not overwrite unrelated user changes.
2. **Use the current stack.** Continue with React, TypeScript, MUI, AG Grid and the existing ECharts foundation.
3. **Preserve backend contracts.** No FastAPI route, request/response schema, database migration, PostgreSQL table or calculation change is permitted as part of this UI-only plan unless the owner explicitly approves it.
4. **Preserve security.** Do not weaken route guards, UI permission checks, API permission checks, session handling or audit behaviour.
5. **Reuse first.** Search for existing shared components before creating a new one. Refactor duplicate patterns into shared components only when the scope is clear.
6. **One phase at a time.** Complete a phase, run the relevant build/tests, and summarise the result before moving on to the next phase. Do not silently perform a broad rewrite.
7. **No fake data in production.** Mock/sample data may be used only in isolated previews or tests and must never appear as live business values.
8. **No cosmetic-only charts.** Every chart needs a real data source, a business question, valid units and a meaningful interaction or explanatory purpose.
9. **Performance matters.** Lazy-load Plotly and keep page-level code splitting.
10. **Accessibility matters.** Keep keyboard operation, clear focus, readable contrast and reduced-motion support.
11. **Check browser behaviour.** A successful TypeScript build is not enough. Verify the actual layout, dialogs, menus, tables, chart interaction and responsive breakpoints in a browser where available.
12. **Document trade-offs.** If a requested interaction needs backend support that does not exist, do not invent an endpoint. Record the blocker and implement the best safe frontend behaviour supported by current APIs.
13. **Report precisely.** At the end of every phase, list changed files, behaviour preserved, tests/build commands and results, and remaining issues. Do not claim tests passed unless they were run.

### Recommended initial task for the agent

Start with Phase 0 only. Inspect the current `main` branch and working tree, read the repository-specific instructions, map the current layout/theme/chart components and available tests, then produce a short baseline report. Do not modify backend code or begin a wholesale redesign before that report is complete.

---

## 16. Design references

Use these repositories for visual and interaction inspiration. Treat them as references, not as mandatory dependencies.

- WellSenseIQ source: https://github.com/praveen-christuraj/WellSenseIQ
- OTMS source: https://github.com/praveen-christuraj/hydrocarbon-accounting-otms
- MUI dashboard template: https://github.com/mui/material-ui/tree/master/docs/data/material/getting-started/templates/dashboard
- MUI dashboard template preview: https://mui.com/material-ui/getting-started/templates/dashboard/
- Ant Design Pro: https://github.com/ant-design/ant-design-pro
- Ant Design Pro preview: https://preview.pro.ant.design/
- Shadcn Admin: https://github.com/satnaing/shadcn-admin
- React Admin: https://github.com/marmelab/react-admin
- Mantine analytics dashboard: https://github.com/design-sparx/mantine-analytics-dashboard

**Preferred combination:** WellSenseIQ's MUI foundation + OTMS's workflow/interaction discipline + selected MUI/Ant Design Pro layout ideas + OTMS's ECharts/Plotly analytics patterns. The final product must retain a distinct WellSenseIQ identity and should exceed OTMS in visual hierarchy, analytics depth, discoverability and consistency.

---

## 17. Final direction to the coding agent

Do not interpret this work as “make the dashboard colourful” or “change the theme”. The goal is a full experience redesign across the application shell, dashboards, forms, registers, analytics, reports and feedback states. The most important result is that users feel the difference in everyday use: faster navigation, less confusion, clearer data entry, more meaningful visuals and consistent behaviour from one module to another.

Build a product that feels like a professional drilling and well-cost intelligence platform: calm, precise, visual, responsive and exceptionally easy to use. Preserve the trusted backend and business logic while making the frontend substantially better than the current WellSenseIQ and OTMS experiences.
