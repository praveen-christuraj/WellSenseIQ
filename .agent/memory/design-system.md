# Design system — WellSenseIQ UI

Read this before writing or reviewing any interface code. It is the committed record of the
design decisions, in the spirit of the `docs/UI_skills` cheatsheet (frontend-design, UI/UX Pro
Max, taste-skill, impeccable, interface-design, Vercel web-design-guidelines). It does not
replace the **Standing product conventions** in `project.md`; where they conflict, the standing
conventions win.

**Rollback:** the whole layer is reversible with `make ui-rollback`. See `project.md` →
*UI design layer (roll back if disliked)*.

## 1. Direction

**Slate & Indigo** — a quieter cockpit for heavy data. A Slate Ink navigation frame around white
paper, one indigo action colour, Lavender Mist for the chosen thing, and saturation reserved for
exception. The four brand colours come from the Tech & SaaS palette the client supplied (White
`#FFFFFF`, Slate Ink `#0F172A`, Indigo `#4F46E5`, Lavender Mist `#EEF2FF`) and are **re-derived for
dark mode**, never used verbatim: a hex that clears AA on white cannot clear it on `#070B16`.
Hierarchy is carried by weight, size and hairlines rather than by colour; it must look like a
costing system used for eight hours a day, not a marketing site.

Consequences that follow automatically:

- No centred hero, no three-card row, no gradient, no glass, no emoji, no decorative motion.
- One action colour (`--wcp-primary` / `brand[600]` light, `brand[300]` dark). Status colours appear only to say something
  about data; a second colour is a *measured* emphasis, never decoration.
- Whitespace is generous around groups of controls, tight inside tables.
- The app draws at **1:1**. Anything the user must read is at least 11.5px (13.5px while working);
  anything they must read twice is a layout bug, not a user problem.
- The number and its scope travel together: "1,432 rows · counted now", never "1,432" alone.

## 2. Where the tokens live

| Layer | File | Purpose |
| --- | --- | --- |
| JS tokens | `frontend/src/designSystem.ts` | single source of truth: navy ramp, surfaces, semantics, type scale, spacing, radii, shadows, motion, AG Grid skin |
| MUI theme | `frontend/src/theme.ts` | composes the tokens into `createTheme` + component overrides |
| CSS tokens | `frontend/src/styles.css` | `--wcp-*` mirror of the same values for plain CSS (nav, cards, print, status chips) |

Rules:

1. **Never hardcode a colour, radius, shadow or font stack in a page.** Import a token, use a
   `--wcp-*` variable, or use a palette path (`text.secondary`, `divider`, …).
2. Keep `designSystem.ts` and the `--wcp-*` block in sync. The CSS mirror exists only because
   plain CSS cannot read the MUI theme.
3. Status chips (`Tag`) read `--wcp-tone-<tone>-{bg,fg,border}` **CSS variables**, not the
   theme: chips are rendered inside AG Grid cell renderers, where the React theme context is not
   guaranteed to reach the component.
4. Adding a token means adding it to both layers and using it; do not land an unused token.

## 3. Colour

Brand ramp `brand[50…950]` (the `navy` alias still resolves to it); `brand[600] = #4F46E5` is the
primary action colour in light mode and `brand[300] = #A5B4FC` is its counterpart on dark surfaces.
Backgrounds: canvas `#F6F7FB` / `#070B16`, paper `#FFFFFF` / `#0F172A`, raised `#FFFFFF` /
`#16213C`; sunken `#F8FAFC` / `#0B1222`. Rules: `#E4E8F2` / `#21304F` (hairline), `#C9D1E3` /
`#31456B` (control borders). Text: `#0F172A` / `#F1F5F9`, muted `#475569` / `#C3CEDF`, meta and
disabled `#54627A` / `#AEBACE`. The accent **as ink** is `brand[700] = #4338CA` light / `brand[300]`
dark (`brassInk` / `--wcp-brass` keeps its old name for 29 importing files, but it is indigo now —
nothing brass survives anywhere). Lavender Mist `#EEF2FF` / `#1E2A4D` is selection and chip wash.

The dark CTA is lavender-filled with Slate Ink label, *not* white on indigo: `#4F46E5` on `#070B16`
separates only 2.1:1 as a surface. Same accent, opposite duty. There is **one bright accent**; no
rainbow gradients; every filled button's label is white (light) or Slate Ink (dark).

Every pair is measured against the surface it is actually drawn on: 5.15–17.99:1 light,
5.23–15.22:1 dark. `make ui-check` recomputes the ratios from the tokens, so a future edit cannot
quietly lower one below AA. The status tones live in `styles.css` as
`--wcp-tone-{neutral,info,success,warning,error}-{bg,fg,border}`, and the fg/bg pairs clear 4.5:1 in
both themes.

- Never green branding; green is a status colour only.
- Never pair one tone's foreground with another tone's background.
- Accent ink and accent fill are different tokens. `brassInk` / `--wcp-brass` is for glyphs and
  labels (`#4338CA` / `#C4B5FD`); `--wcp-primary` is for areas (`#4F46E5` / `#A5B4FC`).
- Operations (`/operations/*`, `.ops-v2`) is **not** a second brand: every `--ops-*` token aliases a
  global `--wcp-*` one, and its five telemetry signals are the shared semantic family. Only its
  *scale* is module-specific.
- Charts are the deliberate colour exception. Planned / actual / adjusted values keep their
  stable semantic positions, while categorical and multi-series visuals use the 12-colour,
  colour-blind-aware `chartPalette(mode).series` sequence. Those colours belong only to data
  visualization, never application actions, navigation, status chips or decoration. Grid lines
  remain the `divider` colour.

The text, muted text, primary action and status pairs are selected to clear WCAG AA in both
themes; disabled text is exempt for inactive controls. Re-check contrast before changing a pair.
`make ui-check` recomputes them; **`make design-lint`** refuses a hex that is not already in the
palette, an off-scale `fontSize`/`borderRadius`, and a hand-written `boxShadow` — so a colour can
only enter the system by being added to `designSystem.ts`/`styles.css` under review.

## 4. Type

One locally bundled variable family, **Inter**, is used for headings, forms, grids and KPI values.
Weight and size carry hierarchy without a visible typeface switch. A mono stack remains for codes,
order numbers and CLI snippets. Do not reintroduce a remote font dependency.

| Role | Size / line-height | Weight |
| --- | --- | --- |
| h1 (page title) | 25 / 1.2 | 700, tracking −0.032em |
| h2–h4 | 21 / 18 / 16 | 700, −0.028 → −0.018em |
| h5 / h6 | 14.5 / 13.25 | 700 |
| subtitle1 / subtitle2 | 13.5 / 12.5 | 600 / 650 |
| body1 / body2 | 13.5 / 12.5 | 400 |
| KPI value | 25 / 1.15 | 690, −0.8px, tabular |
| caption / overline (eyebrow) | 11.5 / 9.75 | 600 / 700, +1.56px tracking |
| table body / header | 12 / 11 | 400 / 800 |

Rules: numbers use `font-variant-numeric: tabular-nums` (`.tnum`, `.stat-value`); a page has one
h1-level title; **11.5px is the floor** for anything a user must read, and 13.5px for what they read
while working (form labels, filter values, table body prose). Below 11.5px is reserved for the
eyebrow, rail section labels and chart axis ticks. `text-transform: uppercase` is reserved for
eyebrows, table headers and tiny labels. Sizes are fluid with `clamp()` rather than breakpoint
jumps.

## 5. Spacing, radius, elevation, motion

- **4pt rhythm** (`space[1..10]`): gaps and paddings are multiples of 4. Cards 22–24px, card
  gaps 17px, page gutter 16/24/32px.
- **Radii:** 4 / 6 / 8 / 12 / 16 / pill — controls 6–8, cards 12, overlays/dialogs 16. Never mix
  two radii in one component.
- **Elevation:** three shadows only — resting hairline (`subtle`), hover lift (`raised`), overlay.
  A resting card does not float; never stack two elevated surfaces, never animate elevation.
- **Motion is state feedback only:** `fast` 120ms, `base` 170ms, `enter` 260ms (overlays, enter
  only), easing `cubic-bezier(0.2, 0, 0, 1)` and `(0.16, 1, 0.3, 1)`. Nothing longer than 260ms;
  a list never staggers more than five rows. Limited to `background-color`, `border-color`,
  `color`, `box-shadow`, `opacity`. No transform-based movement, no springs, no loops.
  `prefers-reduced-motion` disables all of it in `styles.css` — do not add `!important`
  transitions that would survive that.

## 6. Density

**The app draws at 1:1. Never zoom `html`, `body` or `#root`** — MUI and AG Grid measure anchors in
viewport pixels, and a zoomed host displaces every popover. Density comes from the type scale and
row heights instead. `--wcp-screen-h` is `100vh / 100dvh`; keep
`html, body { overflow-x: clip }` so wide content scrolls inside its own table instead of the page.
`DataTable` and `InteractiveChart` still *measure* the effective zoom rather than assuming it, so
the fill-height and pointer math stay correct if a density zoom is ever reintroduced.

Application working pages use the complete available width with no fixed maximum or centering
margin.

Control heights: compact 28, standard 32, comfortable 38. AG Grid rows are **42 comfortable or 34
compact** — a per-browser preference (`wcp-grid-density`) toggled in the register toolbar — with a
36px header. Plain MUI tables are padded to the same density (`MuiTableCell` in `theme.ts`). 42 is
the default, not a taste choice: the tallest cell content in the registers is a two-line name/email
stack (~36px), and row action buttons are ~28–30px. On touch devices
(`@media (pointer: coarse)`) nav items and menu items grow to a 44px hit area; desktop density is
unchanged.

## 7. Patterns

- **Navigation:** the permission-aware left rail (264px, 76 collapsed) is expanded by default and can collapse to icons;
  that preference persists per browser. Expanded modules disclose their page links in place, while
  collapsed module icons open the same links in a menu. Below `md`, the rail becomes a temporary
  drawer. The contextual top bar shows current module/page plus theme and account actions. The
  page's own `PageHeading` remains the only full title block.
- **Interactive charts:** every ECharts visual renders through `InteractiveChart`. The shared SVG
  renderer is mandatory because `#root` is zoomed: canvas hit-testing measures rendered pixels
  against an unzoomed scene and can select adjacent points. Tooltip movement is immediate so the
  displayed value never trails the pointer. Do not import `echarts-for-react` directly in a page.
- **Page heading:** eyebrow → title → subtitle → actions on the right, `align-items: flex-end`.
- **Lists:** `DataTable` is the only list surface — quick search, advanced filters, a separate
  date/date-range group, 20/50/100 pagination, CSV/XLSX/PDF export, checkbox selection, a
  remembered comfortable/compact density, and the AG Grid skin from `gridThemeParams()`. When the
  view has no rows it renders the shared `DatasetState` inside the grid frame, naming the state
  and offering *Reset filters* (or the page's `emptyAction`) — never a blank grid. Zebra striping
  comes from `oddRowBackgroundColor`.
  AG Grid popups use `document.body` as their popup parent so the 20/50/100 pagination menu is
  positioned in viewport coordinates outside the zoomed `#root`; do not remove that override.
  Register pages whose last (or only) content is the table pass `fillHeight` so the grid's bottom
  edge meets the bottom of the page (measured in `DataTable`, zoom-compensated); pages that stack
  several tables (AFE estimate, daily cost sheet) leave it off and size to content. A footnote
  under a filled grid is kept on screen with `fillReserve`. The `ACTIONS` column (Database
  Browser: `OPEN`) is pinned to the right edge by `DataTable`, so row buttons stay visible while
  data columns scroll; plain MUI tables freeze the same column with `.sticky-action-cell`.
- **Tabs:** the selected tab's underline is drawn by the tab itself (`MuiTab` `::after` in
  `theme.ts`), and MUI's sliding indicator is hidden. MUI positions that indicator from
  `getBoundingClientRect()`, which the `#root` zoom makes wrong by exactly the zoom factor —
  further out the further right the tab sits — so never re-enable it while the zoom exists.
  Segmented-control tabs (consumable category picker) opt out of the underline locally.
- **Dialogs:** `FormDialog` (submit forms) and `PanelDialog` (everything else) from
  `components/Common.tsx`. They close only via **Cancel**, have no close icon, ignore Escape and
  the backdrop, and expose `aria-labelledby` (the title `<h2>`) plus `aria-describedby` (the
  subtitle paragraph). They use more of the viewport (default `md`/`lg`, 94vh ceiling) and become
  full-screen on small phones to reduce nested scrolling. Destructive, irreversible actions pass
  `danger` so the primary button is the error colour; soft deletes stay primary.
- **Errors:** inline next to the field or action (`ErrorMessage`, `Alert`) plus a persistent
  top-right pop-up for failed API actions; never a detached page banner. Structured validation
  errors name their field path, and permission/not-found/conflict/server/network failures use
  actionable fallbacks. Long-running actions show a spinner in the button and a real label
  (`busyLabel`).
- **Status:** `Tag` tones `neutral | info | success | warning | error`, each a dot/word + tinted
  chip whose CSS variables clear 4.5:1. One status per row; do not stack chips.
- **Cautions have a grammar:** fact (`children`) → `consequence` → `action` → optional
  `ifNothing`. Never just "be careful"; never red unless the answer is "stop".

## 8. Accessibility (pre-ship checklist)

- Every interactive element is keyboard reachable with the single focus ring from the theme
  (`:focus-visible` / `.Mui-focusVisible`); never `outline: none` without a replacement.
- `Skip to main content` link → `#main-content` on the layout's `<main>`.
- Icon-only buttons have `aria-label`; disclosure buttons have `aria-expanded`; menus have
  `aria-haspopup`; the record count is `aria-live="polite"`; errors are `role="alert"`.
- Form controls have a real label (MUI `label`, or `component="label" htmlFor` on the login form).
- Do not nest headings (a `<h6>` inside `DialogTitle`'s `<h2>` is invalid; keep one id per node).
- `color-scheme` follows the theme so native widgets (date pickers, scrollbars) do not flash
  white in dark mode; autofill is re-tinted for dark mode.
- No information is carried by colour alone — every status chip also has text.

## 9. Verification

1. `cd frontend && npm run build` — TypeScript + bundle.
2. `bash -c 'cd frontend && npm ci && NODE_PATH="$PWD/node_modules" ./node_modules/.bin/esbuild ../.agent/tools/ui-check.jsx --bundle --platform=node --format=esm --jsx=automatic --outfile=node_modules/.cache/ui-check.mjs --loader:.jsx=jsx --log-level=error --external:jsdom && node node_modules/.cache/ui-check.mjs'`
   — renders the real theme and shared components in a DOM and asserts the rules above (103 checks
   across light/dark shared components, shell/feedback contracts, and recomputed WCAG contrast,
   type-floor, radius, density and motion assertions). The app's own dependencies are untouched.
3. `cd backend && ../.venv/bin/python -m pytest -q` — a UI change must not move the API tests.
4. Look at it: run the API and `npm run dev`, and check the dashboards, one list page, one
   dialog, one AG Grid filter panel, in **both themes**, at 1440 / 1024 / 768px, and once with
   `prefers-reduced-motion` on.
