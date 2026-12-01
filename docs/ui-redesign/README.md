# WellSenseIQ — UI redesign proposal

**Petrol & Porcelain** — a quieter cockpit for heavy data.

This folder is a **proposal, not an implementation**. Nothing here imports into `frontend/`.
It exists so the redesign can be argued about with pictures and numbers instead of adjectives.

| What | Where |
| --- | --- |
| Nine rendered artboards (PNG) | [`assets/`](assets/) |
| Eight clickable HTML specimens | [`samples/`](samples/) |
| This plan | you are reading it |

**To open the specimens:** `python3 -m http.server` inside `samples/`, then visit `index.html`.
They are single-file static pages — no build, no network, no CDN. Every icon, chart and
thumbnail is hand-drawn SVG; the only assets are the Inter WOFF2 (mirrored in `samples/assets/`) and one PNG used as a specimen card.

---

## 0. The one-line thesis

> The current app is a **set of pages that each fetch things**.
> The redesign is **one query contract that every page obeys** — and the UI is shaped around it.

Everything downstream (the empty first screen, the count-before-rows rule, the status line,
the slide-over drill, the mobile "open all 214 lines" button) is that sentence made visible.

---

## 1. What is wrong today

Read [`07-before-after.png`](assets/07-before-after.png) — the left panel is the shipped generic
overview, recreated at token level; the right panel is the proposal.

**First, what already works — and must not be thrown away.** `/` already redirects to
`/business-dashboard` for anyone holding `rig-well:read`, `afe:read` or `daily-cost:read`
(`App.tsx:101`), and `BusinessDashboard.tsx` is a real costing dashboard: six chart panels,
click-to-drill into a well, dismissible cautions, AFE/actual/reconciliation tabs and a PDF export.
The redesign keeps that analysis and changes how it is **fed** and **framed**. It is not a rewrite
of the analytics.

| # | Symptom | Evidence in the current code | Cost |
| --- | --- | --- | --- |
| 1 | **A second landing page, off-topic.** | `/` redirects correctly, but the generic `/dashboard` in the rail (`Layout.tsx:33`, under *User Management*) is `Overview.tsx`: "Welcome, Adeola", total users, active roles, a role-distribution bar chart. Users without cost permissions fall back there (`App.tsx:109`). | A user who cannot see cost still needs an operational landing page, not user administration. |
| 2 | **Empty states rarely offer a way out.** | `ui/DatasetState.tsx` already accepts an `action={...}` slot — but only **2 of its 14 mount sites** pass one (`RigWellOverview.tsx:193` is the model). The other 12 say "no records" and stop. | The emptiest account is the one that needs the most guidance. |
| 3 | **Every register ships the whole dataset to the browser.** | `DataTable.tsx:498` passes `rowData={visible}`, where `visible` is a `useMemo` looping over **all** `rows` (249–256), and AG Grid paginates client-side (504–508). Pages hand it full arrays: `DailyCostManagement.tsx:174` does `api<DailyCostEntry[]>('/daily-cost/entries' + filterQuery)` then `setRows(entries)`. 64 mount sites across 41 pages. | Payload and memory scale with the tenant. A 200k-line register is downloaded to answer a question about 25 rows. **The highest-value fix in the proposal.** |
| 4 | **Query state is only half in the URL.** | 10 of 59 pages use `useSearchParams`; `BusinessDashboard.tsx` keeps filters in component state and fetches one monolithic `/dashboard/business` payload. | You cannot always send a colleague the exact view, and Back does not reliably undo a filter. |
| 5 | **One total, ambiguous scope.** | With client-side filter + paging, a footer can only describe what happens to be in memory; the API returns no `matched` / `filtered_total` to label it with. | Someone reconciles to the wrong number and finds out in an audit. |
| 6 | **Caution messages are prose.** | `ui/Caution.tsx` takes `key + prose + facts` and renders a banner. `BusinessDashboard` uses it correctly, but the component has no action slot. | It says something is wrong but not *what to do*, and it cannot be acted on. |
| 7 | **Five shades of the same grey.** | `designSystem.ts` + `styles.css` evolved separate ramps. | Hierarchy is carried by colour noise instead of by weight and space. |
| 8 | **Legibility is lost before contrast is.** | `typeScale` runs 32 → 11.5 px, but the app renders at **87.5% zoom on `#root`** (`styles.css:51`), so real sizes are 28 → 10.06 px. Anything at or below `caption` (11.5 → 10.06 css px) is ~2.5/1000 of the cap height. Separately, `textDisabled #84969D` measures **3.07:1** on paper and is used for meaningful content, not just disabled controls (`assistant/figures.tsx:28` renders "—" in it, `DoglegIntervals.tsx:167` uses it for chart labels). | Charts and dense registers are read at 10 px. This is a legibility failure that contrast ratios alone do not catch. |

The redesign does not need new features to fix any of these. It needs a **target**, a **contract**
and **restraint**.

---

## 2. Three principles (the filter for every later decision)

1. **Scan.** The first screen answers "is anything wrong, and what is it worth?" in under three
   seconds — five role-aware KPIs, one ranked queue, one chart.
2. **Query.** No page loads a dataset. A page opens as a *gate*, the user gives it a scope, and
   only then do counts, then rows, then totals arrive. The question is always visible above the answer.
3. **Emphasis.** Exactly one accent (`petrol`) means *act*, one (`brass`) means *this is measured*,
   and saturation is reserved for **exception**. If everything is coloured, nothing is.

A corollary the samples enforce: **the number and its scope travel together.** "1,432" is never
printed alone; it is *"1,432 rows · counted just now"* or *"25 of 1,432 · 42 ms"*.

---

## 3. Design language

### 3.1 Colour

Measured with the WCAG 2.1 relative-luminance formula — the ratios below are computed, not asserted.

**Light — Porcelain**

| Token | Value | Role | Contrast |
| --- | --- | --- | --- |
| `--bg` | `#F2F5F4` | canvas, one half-step warmer than white | — |
| `--surface` | `#FFFFFF` | cards, tables, inputs | ink 17.99:1 |
| `--surface-2/3` | `#F7FAF9` / `#EEF3F2` | sunken strips, zebra, disabled | — |
| `--ink` | `#0C1820` | primary text | 16.40:1 on canvas |
| `--ink-2` | `#4F616B` | secondary text, labels | 6.45:1 on white |
| `--ink-3` | **`#5F7079`** | tertiary meta, units | **5.15:1 white / 4.69:1 canvas** |
| `--primary` | `#0F5C64` | the only action colour | 7.68:1 (white on it, and it on white) |
| `--brass` | **`#8E6522`** | measured emphasis: eyebrows, "planned", pin | **5.20:1 white / 4.74:1 canvas** |
| `--ok` | `#1E7A4C` | on track | **5.33:1** on white, 4.67:1 on its own tint `#E6F3EC` |
| `--warn` | `#8A5A10` | caution | **5.91:1** on white, 5.36:1 on `#FBF3E2` |
| `--danger` | `#A62A22` | block, overrun, destructive | **7.06:1** on white, 6.10:1 on `#FBEBE9` |
| `--info` | `#1F5C86` | neutral information | **7.16:1** on white, 6.21:1 on `#E7F0F7` |
| `--rail` | `#0A171D` / text `#DDE7EC` | the ink frame around the lit paper | 14.50:1 |

**Dark — Night shift** (same roles, re-tuned; not inverted)

`bg #071210` · `surface #0D1A1C` · `ink #E7EFEE` (16.30:1) · `ink-2 #9EB1B2` (7.94:1) ·
`ink-3 #7A8F94` (5.23:1) · `primary #5FB4BB` (7.39:1, `on-primary #04201F` at 7.09:1) ·
`brass #D3AC6A` · `ok #6FC59A` (8.57:1) · `warn #E0B36C` (9.17:1) · `danger #EE918A` (7.66:1) ·
`info #8DBFE3` (9.05:1) — all measured **against `surface` `#0D1A1C`**, which is what the swatches in
`index.html` show, so the sample and this table agree.

The rail goes **darker than the canvas** (`#060F11`) so the ink frame still reads as a frame.

**What the measurement actually found.** The shipped palette is healthier than it looks:
`textMuted #52666D` is **6.03:1**, `brand[700] #15515B` is **8.90:1**, and all five status tones clear
AA comfortably (`warning` 6.50, `error` 7.16, `info` 9.20, `success` 6.79). Those are kept, not
replaced. Two things *are* wrong, and both are fixed in the proposal rather than excused:

| Finding | Measured | Fix in the proposal |
| --- | --- | --- |
| `textDisabled #84969D` is used for meaningful text and chart labels | **3.07:1** on white, 2.83:1 on canvas | the new `--ink-3` is **`#5F7079`** — **5.15:1** white / 4.69:1 canvas; `textDisabled` stays reserved for genuinely disabled controls |
| brass `#A9782B` carries 9.75–10 px eyebrows | **3.88:1** white / 3.57:1 canvas | brass-as-text becomes **`#8E6522`** (**5.20:1** / 4.74:1); the lighter `#A87B2D` survives only as chart series 2, where it is a filled area, not a glyph |

The third change is not a colour at all: **the proposal draws at 1:1 instead of at 87.5% zoom**, so
`caption` is 11.5 css px instead of 10.06. That is the cheapest legibility win available and it needs
no palette work whatsoever.

**Chart series (8, light):** `#0F5C64 #A87B2D #3B6E8F #6E8F5F #8A5A6E #C07A4A #54626C #7B8FB5`.
Series colour is assigned by *category*, never by rank — so a filter that reorders bars does not
repaint the world.

### 3.2 Type

Inter Variable everywhere. **13.5 px** base, 1.45 line-height. Page title 25/700 at `-0.032em`;
KPI value 25/690; table body 12; eyebrow 9.75 uppercase at `.16em` (brass); micro 9.5–11.
Every figure — money, depth, counts, durations — is `font-variant-numeric: tabular-nums`, so digits
do not shimmer when a value updates and columns align without tricks.

Fluid ranges, not breakpoint jumps: `h1 clamp(22px, 1.6vw, 25px)`, `KPI clamp(21px, 1.45vw, 25px)`,
`table clamp(11.5px, .82vw, 12px)`.

**A hard floor of 11.5 px for anything a user must read**, and 13.5 px for anything they must read
*while working* (table body, form labels, filter values). Below 11.5 px is reserved for legal
micro-copy and chart axis ticks. This is deliberately stricter than the current scale, whose
`caption` lands at 10.06 css px under the app's 87.5% zoom — see §3.1.

### 3.3 Space, radius, elevation

4 px base scale; control heights **28 / 32 / 38**; table row **42 comfortable / 34 compact** (toggle,
remembered per user per grid); headers 36. Radii **4 / 6 / 8 / 12 / 16 / pill** — controls stay at
6–8, cards go 12, overlays 16, and **two radii never mix inside one component**.

Three shadows only: resting hairline (`0 1px 2px`), hover lift (`0 6px 18px -6px`), overlay
(`0 22px 48px -16px`). A resting card does not float. On dark, shadows deepen and borders do the
separating.

### 3.4 Motion

| Token | Value | Used for |
| --- | --- | --- |
| `--t-fast` | 120 ms | hover, focus, colour state |
| `--t-base` | 170 ms | open/close chrome, toggles, tab underline |
| `--t-enter` | 260 ms | overlays, trays, bottom sheets (enter only) |
| `--ease` | `cubic-bezier(.2,0,0,1)` | everything stateful |
| `--ease-enter` | `cubic-bezier(.16,1,.3,1)` | things that arrive |

Rules: **nothing longer than 260 ms**; a list never staggers more than 5 rows (after that it is
latency, not delight); skeletons shimmer at 1.6 s and never pulse faster; `prefers-reduced-motion`
collapses all of it to 0.01 ms (already in `shell.css`). Motion explains a change of state; it never
performs.

### 3.5 Iconography

24 px grid, 1.7 stroke, round joins, `currentColor`. One set, ~60 glyphs, no filled variants.
Status is **dot + word**, never icon-only: colour is a second channel, not the only one.

---

## 4. The performance contract — the backbone

![Query flow](assets/08-query-flow.png)

This is the part to take to engineering **first**, because it is the only part that is expensive to
retrofit. It is also the only part that is testable.

**Every list endpoint** takes `scope`, `filters`, `sort`, `limit ≤ 100`, `cursor`.
**Every response** returns the same envelope:

```json
{
  "rows": [ ...at most `limit` objects ],
  "next_cursor": "eyJ3ZWxsIjoi…",
  "matched": 1432,
  "page_total": 486932.45,
  "filtered_total": 31204881.60,
  "took_ms": 42,
  "scope_echo": { "period": "Q4-2026", "rigs": [], "status": ["needs_review"] }
}
```

| Rule | Why it exists | How you test it |
| --- | --- | --- |
| **No fetch on mount.** A list page's first paint is a gate. | Time-to-first-paint stops being a function of tenant size. | Assert zero requests to `/lines` before the first interaction. |
| **Every list endpoint is bounded.** Today **82 endpoints declare `response_model=list[...]`** and only a handful of files accept `limit`/`offset` at all (2 in `fuel_cost.py`); `daily_cost.py`'s `service.list_entries` runs `select(...).unique().all()` and then filters the Python list (service lines 4339–4351). Phase 02 starts by giving those 82 a page. | Without this, client-side workarounds just move the cost. | Contract test: no `list[...]` response may return more than 100 items. |
| **Counts before rows.** `matched`, breakdowns and an estimated cost arrive in one call. | The user learns *how big* the question is before paying for it. | The status line must render from the count call alone. |
| **Limit ≤ 100, cursor paging.** No offset paging, no "load all". | Deep offsets degrade linearly; cursors do not. | Reject `limit > 100` at the edge with a 400. |
| **`202` above 50,000 matched.** "Narrow it, or run it in the background and we'll notify you." | Protects the database and the user's patience. | Seed 1M rows, match 60k, expect `202`, not a timeout. |
| **Aggregates server-side.** Charts read one `/aggregate?group_by=` call. | The browser never sums 1,432 rows to draw a bar. | Chart data source is one endpoint with no client reduce. |
| **Scope in the URL.** `?from&to&rig&well&status&view&sort&cursor`. | Shareable, bookmarkable, Back works, the breadcrumb can echo it. | Paste a URL in a new tab; the same gate + the same result. |
| **Search debounced 250 ms, minimum 2 chars.** | Keeps keystrokes from becoming queries. | Network panel during typing. |
| **Composite indexes by default pair.** `(org, well, date)` etc., each verified with `EXPLAIN`. | The contract is only honest if the query planner agrees. | Seeded 1M-row set, `EXPLAIN` in CI on the default sort/filter matrix. |
| **Exports queue.** A queued job + a notification, never a synchronous file. | Exports are the one place "all the rows" is legitimate. | Export 500k rows: expect a job id, then a toast. |
| **Mobile register is a metered action.** | Cellular data is a budget. | The mobile home screen shows *"Not loaded: full register"* until tapped. |

**Failure is a first-class state.** Every surface ships four: *gate* (nothing asked yet),
*loading* (skeleton shaped like the answer), *empty* (query valid, zero rows — with the filter that
emptied it named), *failure* (what broke, what survived, one action). An empty table with a spinner
is not a loading state; it is an unanswered question.

---

## 5. The screens

### 5.1 Shell — the ink frame

![Dashboard](assets/01-dashboard.png)

- **Rail 264 px** (76 collapsed), deep petrol `#0A171D`, grouped by the *work*, not by the database:
  Command · AFE & cost · Daily cost · Rigs & wells · Well operations · Invoices · Reports · Workspace.
  The ten groups / 66 paths in `components/Layout.tsx` collapse to eight; one-screen modules
  (Help & Guide, Other Managements) become a settings page and a `⌘K` entry, not a rail group.
- **Top bar 58 px**: breadcrumb (`WellSenseIQ › Cost control › Dashboard`) on the left; search
  (`Ctrl K`), help, notifications with a count, theme, avatar on the right. The breadcrumb is also
  the **scope echo** — it never says "Dashboard" when you are inside Achara South 4MH.
- **Page head**: brass eyebrow (`COST CONTROL / PORTFOLIO`), title, and a *lite* continuation in
  `--ink-3` — `Good morning, Adeola.` **`4 need you.`** The second clause is the reason the page exists.
- **Scope strip** sits directly under the head and above everything it governs: chips for period,
  rig, well, currency, `+ Add filter`, then on the right *"1,432 rows · counted just now"* and
  `Save view`. Change a chip → the strip stays put, the counts refresh, the table below re-queries.
- **Period control** (MTD/QTD/YTD/FY 26) lives in the head, not in the filter rail — it is a lens on
  the whole page, not a filter on one table.
- **Status bar** pinned to the bottom edge: `Query 1,432 → 25 rows · Render 12 ms · server 42 ms`.
  Visible, quiet, and the fastest way to win an argument about performance.

### 5.2 Dashboard — five KPIs, one chart that is a filter, one queue

**This is an evolution of `BusinessDashboard.tsx`, not a new page.** It already has the six chart
panels, the drill-through, the tabs and the PDF export; what changes is the frame around them: a
scope strip that states the query, KPIs that read as one sentence, a chart that writes filters, and a
ranked queue instead of a caution list.

Top row, in the order a controller reads them: **Approved AFE $42.8M → Committed $31.6M →
Spent $27.4M → At risk 3 of 12 → NPT 68 hrs**. Each has a delta chip *and* a thin track showing the
share of the AFE it represents — so the row reads as a sentence, not five unrelated numbers.

Middle: **Spend by cost category**, horizontal, sorted by money, with the approved estimate as a pale
band behind each actual bar. Over-estimate bars carry a brass triangle *and* are named in a
"5 of 9 over plan" chip. **Clicking a bar is a filter** — it pushes `category=` into the scope strip
and re-queries the register; the chart is not a picture, it is a control.

Right: **Needs attention**, ranked by money at stake, not by arrival time. Each row is one line of
what happened, one line of what it is worth, and a severity spine on the left. The whole card is
`4 open` with a link to all eleven.

Bottom left: **Well × category heat matrix** — cells are tabular numbers, not colour alone; every
cell drills to those cost lines. Bottom middle: cumulative **spend against plan** (actual solid,
planned dashed) — no legend box, labels sit on the line ends.

**The dashboard loads three aggregate calls.** It never touches the register.

### 5.3 Register — the query gate, done properly

![Register](assets/02-register.png)

- **Left rail (~300 px) is a query builder**, not a filter drawer: saved views at the top (pinned,
  starred, recent), then presets (Today / 7 days / MTD / Q4), then conditions (`Status = needs review`,
  `Amount > 10,000`). Conditions are readable sentences, not `key:value` chips.
- **The results area is a workbench**, not a page: sticky header, sticky first column (well + code),
  sticky last column (actions), sticky totals footer, 42 px rows, compact toggle 34.
- **Totals footer names its set.** Two figures side by side — *page total* `$486,932.45` and
  *filtered total* `$31,204,881.60` — each labelled. The old "one number, ambiguous scope" bug is
  designed out, not documented away.
- **Entry checks are a column**, not a modal: a small warn glyph with the reason on hover/peek.
- **Row actions moved out of the row.** One `peek` opens an inline 380 px panel (the record, the
  check, the last three changes, `Open full record`); the slide-over is the full record. The pinned
  ACTIONS column is no longer a wall of eight icons.
- **Pagination is honest**: `25 rows · page 1 of 58 · 42 ms`, `Rows 25` selector, cursor-based
  Prev/Next. Selecting rows puts the bulk bar in the sticky header, with the selection's money total.
- Below the fold, as part of the spec: **gate / skeleton / empty / failure** cards in the same frame.

### 5.4 Daily sheet & forms — entry is a conversation

![Daily sheet](assets/03-daily-sheet.png)

- **Context strip** under the head, always visible: well, rig, date, status (*draft*), owner.
  Scrolling never costs you your place.
- **`ON THIS SHEET` rail** (left) shows completeness per section, not a page list.
- **Header fields are locked with visible provenance**: the AFE, the cost set, the FX rate
  (`1,620.00 NGN` as a chip with its source). A lock icon on a field that cannot change is worth more
  than a tooltip explaining why.
- **Line editor** is the table: code, description, qty, unit, rate, computed amount, check state.
  `+ Add line` stays at the bottom of the last row; `Enter` adds, `Tab` moves, `⌘Enter` saves.
- **Entry checks panel** (right, 316 px): each check **quotes its evidence** — *"Barite at 412.00/sx is
  1.4× the 294.00 rate on PO-2026-091"* — and offers **Use 294.00** or **Keep, add reason**. Advice
  never becomes a block; overriding always leaves a reason in the audit trail.
- **Trace & provenance** for the sheet: who posted, which import, which checks overridden.
- **Save bar** appears on first dirty field and never moves: `3 unsaved lines · autosaved 14:31`,
  then `Discard`, `Save draft`, `Submit for review`. Leaving the page with changes triggers the
  existing `useUnsavedChangesGuard` — but now it has a save-first option, not just "are you sure".
- **Validation reserves space.** An error message never shifts the grid; the cell grows a 2 px
  underline and the hint replaces the helper text beneath it.

### 5.5 Approvals — one decision per keystroke

![Approvals](assets/04-approvals.png)

- **Stat strip**: `11 items · $2.94M awaiting you · oldest 9 d · SLA 82% (target 90%)`.
  The money and the age are on the same line as the count, because that is how the decision is made.
- **Sort as a segmented control**: *Oldest money* (default: age × value), *Mine*, *AFE*. Not a
  dropdown; not hidden in a column header.
- **Bulk bar** when rows are selected: `4 selected · $1.86M`, `Approve`, `Return`, `Assign`.
- **Cards/rows are 44 px targets**, `Return` and `Approve` as full-width halves on mobile and
  right-aligned pairs on desktop. The **reason** is in the subtitle (`Committed 9.2% over approved ·
  drilling waits on the new value`) — you never open a record to find out why it is in the queue.
- Keyboard: `J/K` move, `A` approve, `R` return, `⌘Z` undo for 6 seconds. Undo beats a confirm
  dialog for reversible decisions; a confirm dialog is reserved for irreversible ones.

### 5.6 Overlays — five tools, five jobs

![Overlays](assets/05-overlays.png)

| Tool | When | Rules |
| --- | --- | --- |
| **Command palette** (`⌘K`) | navigation, search, actions | One input, grouped results, `↵` runs the first, `⌘↵` opens in a new tab. Never contains destructive actions. |
| **Notification tray** | asynchronous results (exports, approvals, mentions, failures) | Grouped by day, unread mark, one `Mark all read`. It is a *log*, not a toast museum. |
| **Slide-over** | one record, without losing the list | 480 px from the right, list stays visible and scrollable behind a 38% scrim, `Esc` closes, focus trapped, URL updates, three metrics at the top (Invoice / Variance / Age). |
| **Toast** | confirmation of something that just happened | Bottom-right, max 3, 5 s, one action, `Esc` dismisses all. Success is quiet; failure is not. |
| **Dialog** | a decision that cannot be undone | Title says the verb, body says the consequence, primary button repeats the verb (`Delete 3 lines`), and **the safer alternative is offered** (*"Safer: post a reversal"*). Type-to-confirm only for level-2 destruction. |

**Caution messages get a grammar** — because "be careful" is not information:

> **what happened** (fact, with the number) → **what it means** (consequence) → **what to do** (one
> primary action) → **what happens if you do nothing** (optional, one line).

Example, shipping in the samples: *"AFE 2026-014 has committed $6,770,410 against an approved
$6,200,000 — 9.2% over. Drilling can continue; new commitments need an amendment. **[Raise
amendment]**"*. Dismissible by key, one per surface, never stacked, never red unless the answer is
"stop".

### 5.7 Mobile & tablet

![Mobile](assets/06-mobile.png)

The field does not get a shrunken desktop. It gets three screens and a rule.

- **Home — query-first.** Two KPIs, the one item that needs a decision, and a **counted** well list
  (`Wells in scope · All 12`). A dashed card states plainly: *"Not loaded: full register. Query it →"*.
  The register is a deliberate tap, and the app says so.
- **Drill — bottom sheet.** The well card stays visible behind the sheet, so context is never lost;
  the sheet shows committed lines and one explicit query button: *"Open all 214 lines"*.
- **Approvals — big targets.** Cards, not a table; `Return` / `Approve` as 44 px halves; the reason
  in the subtitle. Swipe left to defer, right to approve, with the same undo window.
- Bottom tab bar: Home · Register · **+** (new sheet) · Queue · Me. The centre action is the only
  thing in the product that is allowed to be round.

### 5.8 Dark theme

![Dark](assets/09-dark.png)

Not an inversion: the canvas drops to `#071210` (below the surfaces), borders do the separating,
shadows deepen, and every semantic tone is re-picked for its own background rather than filtered.
Designed for night-shift control rooms and site offices; toggled from the top bar and remembered
per user. Series colours are re-ordered for equal *perceived* weight on dark, not just lightened.

---

## 6. Component inventory (what to build)

| Family | Variants | States that must exist |
| --- | --- | --- |
| **Button** | primary, soft, ghost, danger, danger-quiet; 28/32/38; icon-only | rest, hover, active, focus-visible, disabled, loading (label stays, spinner replaces the leading icon) |
| **Scope chip** | value, `key: value`, add, saved | rest, hover, removable, invalid (danger line, keeps its value) |
| **Filter condition** | sentence form | editing, applied, conflicted (server rejected), preview count |
| **Table** | comfortable/compact, sticky L/R, zebra off by default | gate, loading skeleton, empty, filtered-empty, failure, partial (`202`) |
| **KPI tile** | value + unit + delta + track | rest, hover (reveals `→`), loading, stale (> 5 min, brass dot) |
| **Status** | dot + word | 6 tones, pulse only while live |
| **Callout / caution** | info, caution, danger, success | dismissible, actionable, with evidence line |
| **Toast** | 4 tones | auto-dismiss, action, stack of 3, paused on hover |
| **Form field** | 8 states | default, focus, error, locked (+source), calculated, suggestion (+Use/Keep), disabled, type-ahead |
| **Progress** | bar, ring, depth | with target marker, over-target tone |
| **Empty state** | gate, no-results, no-permission, failure | always one action |

---

## 7. Accessibility (built in, not audited later)

- **Contrast**: every text pair ≥ 4.5:1, every non-text indicator ≥ 3:1 — the ratios in §3.1 are
  measured against the surface each pair is actually rendered on (white for light, `#0D1A1C` for
  dark), and the two failing tokens were changed rather than excused.
- **Size floor**: nothing a user must read is set below 11.5 px — the old `caption` rendered at
  10.06 css px under the 87.5% root zoom, which Phase 01 removed.
- **Colour is never the only channel**: status = dot + word; over-plan = triangle + chip; error =
  icon + 2 px underline + text.
- **Focus**: 2 px `--primary` ring at 2 px offset, visible on every interactive element, never
  suppressed by `outline: none` without a replacement. Overlays trap focus and return it to the
  trigger.
- **Keyboard**: `⌘K` palette, `J/K` in queues, `Esc` closes the top layer only, `Tab` order follows
  visual order, skip-link to the workbench.
- **Targets**: 44 px on touch, 28 px minimum on pointer; 8 px between adjacent row actions.
- **Motion**: `prefers-reduced-motion` honoured globally; nothing flashes more than 3×/s.
- **Zoom**: usable at 200% — the rails collapse before the table does, and the table scrolls rather
  than truncating figures.

---

## 7A. Implementation status (API 0.28.0 · Phase 01 complete 2026-11-30)

This proposal was docs-only. What has actually been built from it so far is
recorded here so the plan and the code cannot drift apart. Nothing in the sections
above was edited: they remain the target.

**Phase 01 (tokens, shell, dark theme) is complete.** Phase 02 (the query
envelope and query gate) is still the open commitment: it is a backend contract
that needs decisions 2 and 3 in §9 and its own test coverage, so it was not
smuggled into the UI-only change. Phases 03 and 04 are partially present — the
role-aware dashboards, the register workbench and the long-editor/context tools
shipped under 0.28.0 — and the remaining screen detail is listed below as *open*.

| Proposed | Status | Where |
| --- | --- | --- |
| Brass text `#8E6522` (5.20:1) as a token | **done** | `designSystem.ts` → `surface(mode).brassInk` |
| Meta text at 5.15:1 instead of 3.07:1 | **done** | `surface('light').textDisabled` `#84969D` → `#5F7079`; the old value was also used for *meta*, not only disabled controls |
| Zoom removal (`#root zoom: 0.875`) | **done (Phase 01)** | `styles.css` draws at 1:1 and `--wcp-screen-h` is `100vh/100dvh`; `DataTable` and `InteractiveChart` still *measure* effective zoom, so their fill-height and pointer math remain correct if a density zoom returns. Type was rescaled to the §3.2 scale (13.5 base, 25 title, 11.5 floor) so removing the zoom makes text bigger, not the chrome unrecognisable |
| Other palette changes (canvas, primary, radius, title size) | **done (Phase 01)** | canvas `#F2F5F4` / `#071210`, primary `#0F5C64` / `#5FB4BB`, brass text `#8E6522` / `#D3AC6A` with `#A87B2D` as fill, meta `#5F7079` / `#7A8F94`, radii 4/6/8/12/16, title 25, rail 264/76, top bar 58. Mirrored in `designSystem.ts` and `styles.css`; every pair is listed in §3.1 |
| Dark theme (§5.8, decision 6) | **done** | Night shift is `#071210` canvas / `#0D1A1C` surface with its own re-picked tones, not an inversion; toggled from the top bar and remembered per browser |
| Register density and empty-state action (§3.3, §4) | **done on the shared layer** | `DataTable` remembers comfortable 42 / compact 34 with a 36px header, and renders `DatasetState` with *Reset filters* (or a page's `emptyAction`) instead of a blank grid. Every one of the 64 mounts gets it |
| Caution grammar (§5.6) | **done on the component** | `Caution` accepts `consequence` and `ifNothing` after the fact and the action; existing callers are unchanged |
| Daily-sheet context strip (§5.4) | **done for the sheet header** | `ContextBar` now carries well · rig · AFE · sheet date · status above the entry table, with the date correction beside it. The *On this sheet* completeness rail, the persistent save bar and the entry-check panel's evidence/override wording remain Phase 04 |
| Approvals queue, mobile home/drill and field keyboard map (§5.5, §5.7) | **open — Phase 04** | no approvals route exists yet; the work needs the workflow and notification endpoints that the mock-ups assume |
| Role-aware landing (§5.2) | **done** | `lib/moduleAccess.ts` → `landingRoute(can)`; see `docs/operations/dashboards-rbac-performance.md` §2.4 |
| Rail with explicit dashboard entries (§5.1) | **done** | `components/Layout.tsx` → `dashboardLinks(can)`, one entry per readable dashboard |
| Rail grouped by the work, not the database (§5.1) | **done (Phase 01)** | eight groups — Master data · Invoices · Rigs & wells · AFE & cost · Daily cost · Well operations · Reports · Workspace — plus the Command dashboards section. User Management, Other Managements and Help & Guide are one Workspace group; the generic overview stays reachable from `⌘K` (and keeps a Home rail entry for an account that may open no dashboard at all) |
| Dashboard as an evolution of `BusinessDashboard.tsx`, not a new page | **partly** | the Costing dashboard is unchanged (upgrade guarantee). The Operations Dashboard and Portfolio Overview are new pages that *compose existing endpoints*; neither duplicates a register |
| Named empty/denied states (§4, "failure is a first-class state") | **done on the new pages** | `DatasetState` `denied` kind names the missing capability on every dashboard panel |
| Query envelope, `limit ≤ 100`, cursor paging, `202` over 50k (§4) | **open — Phase 02** | the single largest backend commitment; it touches the 83 `response_model=list[...]` endpoints and needs §9 decisions 2 and 3 answered. Deliberately not attempted in a UI-only change, because it cannot be verified without the backend suite |
| Query gate: no fetch on mount | **open — depends on the envelope** | the gate is trivially drawable, but without server counts and cursors it would only hide the same full download behind one click |
| `make ui-check` contrast assertion | **done (Phase 01)** | `.agent/tools/ui-check.jsx` now recomputes WCAG 2.1 relative luminance for every text pair in §3.1 (light and dark), both status-tone sets, the semantic palette, the 11.5/13.5 type floor, the radius/density/motion scales and the absence of a root zoom — 103 assertions, all passing |
| Five KPIs, click-to-filter chart, ranked attention queue, heat matrix (§5.2) | **partly** | `BusinessDashboard.tsx` already renders the KPI tiles, *Needs attention* queue and drill-through; its analytics are deliberately unchanged (upgrade guarantee). What is still open is a bar click writing a `category` filter, which needs the category-level aggregate the current endpoint does not return |
| Scope in the URL (§4, §5.2) | **done for the Costing Dashboard** | `BusinessDashboard.tsx` reads and writes `?from&to&rig&well&afe&afe_type&status&currency&draft` (plus `all=1`); applying a scope is a history entry, Back/Forward re-reads it, and a pasted URL restores the same view |
| Scope strip, commanded scope echo, bottom status bar (§5.1) | **open** | the shell has the breadcrumb and `ContextBar`; the query-writing scope strip and the pinned query/render status line belong with Phase 02/03 so they describe a real query contract rather than a client-side filter |

Bugs found while implementing, fixed outside the proposal's scope:

* **PDF text corruption and irregular word spacing.** A single character outside
  WinAnsi (`→`) made jsPDF switch an entire text run to the symbol font, printing
  `!’` and spacing every word by the wrong metrics. Fixed with a guaranteed-
  drawable transliteration pass and a table/narrative layout rework — see
  `docs/operations/pdf-text-rendering.md`.
* **Consolidated well bundle was not permission-aware.** It offered every module
  to every account and silently produced empty sections for the ones the API
  refused. It is now sized to the caller's capabilities, refuses to *fetch* a
  module it may not read, and names the omitted families in the document.

---

## 8. Rollout — no big bang

Four phases, each leaving the app coherent and reversible. The token layer ships with
`make ui-rollback`.

| Phase | Scope | Duration | Exit criterion |
| --- | --- | --- | --- |
| **01 · Tokens & shell** | palette, type scale, spacing, radii, motion; rail + topbar + page head; dark theme | 2–3 wk | Every page looks *newer* without a layout having changed; **`make ui-check` gains a contrast assertion** (it checks focus rings and dialog semantics today, `.agent/tools/ui-check.jsx`, but measures no colour pair). |
| **02 · Register contract** | bound the 82 list endpoints; cursor + envelope + counts; **`DataTable` becomes a paged consumer instead of a whole-set filterer**; query gate; filter rail; sticky totals; peek; `202` path | 4–5 wk | The three biggest grids no longer fetch on mount; `limit ≤ 100` enforced; totals labelled. |
| **03 · Dashboards & drill** | role-aware landing, five KPIs, click-to-filter chart, attention queue, heat matrix, slide-over | 4–6 wk | Any KPI click lands on a pre-scoped register in ≤ 1 navigation; scope in the URL. |
| **04 · Forms & field** | daily sheet, entry checks, save-first guard, approvals queue + keyboard, mobile home/drill | 4–6 wk | A sheet can be entered, checked and submitted without a mouse; approvals clear at ≥ 60 items/hour. |

Total **~15–20 weeks** with two front-end engineers and one back-end engineer for phase 02.

Phase 02 is the only phase that touches every page (41 of 59 import `DataTable`) **and** the API
surface (**82 `response_model=list[...]` endpoints** across 23 routers). Sequence it by traffic, not
by module: the daily-cost register, the AFE register and the invoice register first, then the
remaining 38 — each page is a one-line change *once* `DataTable` takes a `fetchPage` callback, so the
library change and its first three consumers are the real risk, not the rollout.

Two cheap wins make the 4–5 weeks credible:

- **(a) Contract before UI.** Add `limit`/`cursor` to the endpoints *while the old pages still run*, so
  the envelope can be tested in isolation and a page can be migrated one at a time.
- **(b) Enforce at the edge, not in each service.** A middleware/app-level 400 on `limit > 100`
  cannot be forgotten by the next endpoint someone adds; the 34 `.unique().all()` calls are the
  concrete rewrite list.

**Token migration table** (what changes under existing screens):

Values in the **Now** column are read from `frontend/src/designSystem.ts` and `styles.css`, not from
memory — and where the current value is already correct, the proposal keeps it.

| Token | Now (`designSystem.ts`) | Proposed | Note |
| --- | --- | --- | --- |
| Canvas | `#F3F6F6` | `#F2F5F4` | half a step warmer so white cards separate without a shadow |
| Primary | `brand[700] #15515B` (8.90:1) | `#0F5C64` (7.68:1) | slightly bluer; both pass — this is a taste change, not an accessibility one |
| Brass (text) | `brass[500] #A9782B` (3.88:1) | `#8E6522` (5.20:1) | **the one real colour fix**; `#A87B2D` stays as series 2 |
| Muted text | `textMuted #52666D` (6.03:1) | unchanged | already fine |
| Disabled text | `textDisabled #84969D` (3.07:1) | reserved for *disabled only*; new `--ink-3 #5F7079` (5.15:1) for meta | fixes chart labels and placeholder dashes |
| Status tones | 5 pairs, 6.50–9.20:1 | unchanged | already AA |
| Radius | 4 / 6 / 8 / 10 / 14 | 4 / 6 / 8 / 12 / 16 | cards go from `lg:10` to 12; controls stay 6–8 |
| Grid row | `gridRow 42`, `gridHeader 40` | 42 / **34 compact**, header 36 | adds a compact density the current scale does not have |
| Page title | `typeScale.h1` 32 (28 css px at 87.5%) | 25 at 1:1 | hierarchy moves into weight and space |
| Body text | `body2` 13 → 11.38 css px | 13.5 at 1:1 | the zoom removal is what makes this legible |
| Motion | `fast 120 / base 160 / slow 220` | fast 120 / base 170 / **enter 260** | one extra "enter" duration for overlays; state feedback stays ≤ 170 |

---

## 9. Decisions this proposal needs from you

**Status 2026-11-30:** decision 6 (dark theme) is answered — it ships with Phase 01. Decisions
1–5 remain open, and 2 and 3 gate Phase 02.

1. **Can the generic `/dashboard` be replaced?** `/business-dashboard` already does money-first and
   `/` already routes to it. The open question is the fallback `/dashboard` (`Overview.tsx`) used by
   users without cost permissions — retire it, or rebuild it as an operational home? Phase 03
   changes shape either way.
2. **Is a `202`-and-notify path acceptable** for very large exports, or must every query resolve
   synchronously? This is the single biggest backend commitment.
3. **Can the register drop offset paging?** Cursors are what make deep pages cheap; keeping offsets
   caps how large a tenant can get before the product feels slow.
4. **Command-palette-first navigation** (`⌘K`) — adopt, or keep everything in the rail?
5. **Mobile scope**: read + approve only (as drawn), or full line entry on tablet?
6. **Dark theme**: ship with phase 01, or defer to phase 04?

---

## 10. File map

```
docs/ui-redesign/
├─ README.md                     ← this plan
├─ assets/
│  ├─ 01-dashboard.png           2160×1620  shell, KPIs, charts, attention queue
│  ├─ 02-register.png            2160×1515  query gate, filter rail, totals, states
│  ├─ 03-daily-sheet.png         2160×1350  entry, checks, provenance, save bar
│  ├─ 04-approvals.png           1860×1140  queue, bulk, keyboard
│  ├─ 05-overlays.png            1920×1410  palette, tray, slide-over, toasts, caution, confirm
│  ├─ 06-mobile.png              1680×1122  home, drill sheet, approvals
│  ├─ 07-before-after.png        1920×1050  current landing page vs proposal
│  ├─ 08-query-flow.png          1920×939   the five-step contract + response envelope
│  ├─ 09-dark.png                2160×1620  the dashboard at night
│  └─ inter-latin-wght-normal.woff2
└─ samples/
   ├─ index.html      the direction, palette, principles, four roles
   ├─ dashboard.html  KPIs, charts, drill, attention queue
   ├─ table.html      register, query gate, filter rail, states
   ├─ form.html       daily sheet, entry checks, save guard
   ├─ overlays.html   palette, tray, slide-over, dialogs, toasts, states
   ├─ approvals.html  queue, bulk bar, keyboard
   ├─ mobile.html     the field screens, phone frames
   ├─ compare.html    before → after, contract, rollout, token diff
   ├─ shell.css       tokens + components (the closest thing to spec code)
   ├─ shell.js        rail, topbar, icons, tray, toasts, annotator
   └─ assets/         Inter WOFF2 + the query-contract artboard, so a
                      `http.server` started *here* still resolves every URL
```

Every figure in these samples is fictional but internally consistent: Achara South 4MH approved
$6.20M, committed $6.77M (**+9.2%**), spent $6.91M (**+11.5%**) — two different measures, always
labelled, because conflating them is exactly the kind of ambiguity this redesign is meant to remove.
