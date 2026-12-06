# WellSenseIQ UI redesign v2 — "Instrument"

**Status:** proposal for approval. No implementation has started.
**Branch:** `arena/8fceb7b2-wellsenseiq` · branched from `622fe67`
**Artboards:** [`assets/`](assets/) — 7 boards, 14 rendered PNGs, light and dark · gallery: [`index.html`](index.html)
**Reference systems studied:** [SAP/fundamental-styles](https://github.com/SAP/fundamental-styles) (Fiori 3 / Horizon) and [siemens/ix](https://github.com/siemens/ix)

---

## 0. Read this first

The previous redesign (`docs/ui-redesign/`) argued about **structure**: it produced a
performance contract, a query gate for lists, a ranked attention queue and nine artboards. Most
of that is now the shipped product, and it works. What the product still lacks is what those
artboards could not show: a **discipline inside the components**. That is why the app still reads
as "designed", not as "engineered", next to a Fiori or iX application.

The evidence is countable, and it is in the code, not in the eye of the reviewer:

| Measurement | Current `frontend/src` | What a Fiori/iX codebase would show |
| --- | --- | --- |
| `fontSize:` literals in TSX | **997 occurrences, 36 distinct values** (7.5, 8, 8.6, 8.8, 9.5, 10, 10.5, 10.8, 11, 11.5, 11.8, 12, 12.2 …) | a fixed scale of 6–8 steps; a page never names a px size |
| `borderRadius:` literals | **311 occurrences**, 263 of them `1.5` | one radius per component kind, from a token |
| Modules importing `designSystem.ts` | **28 of 296 files** | token usage is near-universal |
| Hard-coded `#RRGGBB` in TSX | 10 files | zero; colours resolve through tokens |
| `<Tag>` (status chips) | 315 call sites | status vocabulary audited and closed |
| `<Paper>` used as a card | 213 call sites | a `Card`/`Surface` component, one shape |
| `DatasetState` mounts / mounts that offer an action | 35 / **4** | every empty or failed state offers a next step |
| Rail groups | 8 groups, **73 links** | 5–7 groups, progressive disclosure |

Those numbers are the actual brief. A token layer exists, but three-quarters of the interface is
still written in one-off numbers, so two screens built by two engineers do not agree on the size
of a 12px label. **v2 is not a repaint — it is closing the gap between the token layer and the
99,173 lines of interface code that ignore it.**

What this document gives you:

1. What was studied in each reference repository, with file-level citations (§1).
2. The precise diagnosis of what is wrong today, in numbers (§2).
3. The design language, token by token, with contrast measured (§3).
4. The structural changes, screen by screen, with rendered artboards (§4–§5).
5. An implementation plan in five phases, with file lists, cost and risk (§6).
6. What will *not* change — the behaviour and conventions that are protected (§7).
7. How it will be verified, including an automated design-lint gate (§8).
8. Decisions needed from you before implementation starts (§9).

---

## 1. What the reference repositories actually contain

I cloned both repositories at their current HEAD and read the parts that matter to this product.
Neither is a library we can install; both are **reference implementations of a discipline**. Where
a rule comes from one of them, the plan says so, because a rule borrowed from a named source
survives review better than one invented here.

### 1.1 SAP `fundamental-styles` (Fiori 3 / Horizon)

| What I read | What it establishes | Where it lands in v2 |
| --- | --- | --- |
| `packages/styles/src/_new-settings.scss` | Breakpoints `s 320 / m 600 / l 1024 / xl 1440 / xxl 1920`; form control height **2.25rem (36px)**, compact **1.625rem (26px)**; one animation speed `0.125s` | Breakpoint scale adopted (we already use 768/1024/1440); **control heights 26/32/38** replace the ad-hoc 28/32/38; motion capped at 110–240 ms |
| `.../dynamic-page.scss` | A page is a *title area* + *collapsible header* + *content*, each with its own padding rule (`responsive-page(y, x)`); the title area collapses on scroll | The **92px page header** with fixed internals and a sticky collapse on scroll (§4.1) |
| `.../tool-header.scss` | A toolbar that becomes sticky, with three groups: menu / centre / actions, min-height token, shadow token | The **scope strip** becomes a sticky `ToolHeader`; page actions live in the header, never the toolbar (§4.2) |
| `.../object-status.scss` | Status = one of five semantic colours **plus** accents 1–10; the word always accompanies the colour | Our 7-tone status vocabulary, audited and closed (§3.4) |
| `.../title.scss`, `form-item.scss`, `form-label.scss` | Labels above fields, helper text reserved below, one label size | Form field anatomy in the component sheet (§5.4) |
| `.../side-nav.scss`, `navigation-list.scss`, `shellbar.scss` | Shell = shellbar (56–60px) + side nav with **collapsible groups** + content; the shellbar owns search, notifications, avatar | Rail 248/64 with fly-out, top bar 56px, global search in the bar (§4.1) |
| `.../table.scss` + `mixins/table/_*` | Table states (hover, selected, focus, read-only), fixed columns, no-borders variant, pop-in for narrow screens | `DataTable` states and the three cell shapes (§5.2, §5.7) |
| `.../object-number.scss`, `numeric-content.scss` | A figure is a component: label, value, unit, scale, and an optional semantic colour | `KpiFigure` — label / value / unit / delta / share (§5.1) |
| `.../message-page.scss`, `illustrated-message.scss` | Empty and error states are a *page pattern* with an action slot, not a toast | `DatasetState` gains a mandatory next step (§5.6) |
| `.../theming/*.scss` (Horizon light/dark/HCB/HCW) | Four themes from one token set; high-contrast modes are a token swap, not a second CSS file | Dark mode becomes a **token swap**; an HC mode is cheap to add later (§3.6) |

### 1.2 Siemens `ix` (iX Design System, v6)

| What I read | What it establishes | Where it lands in v2 |
| --- | --- | --- |
| `packages/core/tokens/manifest.json` — **338 system tokens** with a description and an applicability rule for each (`--si-sys-color-background-0…4`, `-border-1…4`, `-text-primary/secondary/accent/disabled`, `-background-{success,warning,caution,critical,danger,info}-{,-hover,-active,-subtle}`) | Colour is addressed by **layer** (0 = app floor … 4 = lifted inside a card) and by **emphasis** (border 1 = strong … 4 = hairline). This is the single biggest reason iX screens look calm: nothing is "a light grey", it is `background-2` or `border-4` | We go from **3 surfaces / 2 borders** to **5 surfaces / 4 borders** (§3.1). Every existing token maps onto the new set, so no colour is re-invented |
| `.../_system.scss` | Every token is generated, documented and never edited by hand; components consume `var(--si-sys-*)` | Tokens are generated into `designSystem.ts` + `styles.css` from **one** source of truth; a lint rule forbids literals (§8) |
| `.../scss/theme/community/theme.scss` | `[data-ix-theme="community"][data-ix-color-schema="dark"]` — themes are attributes, so a page can be themed at any subtree | `data-theme="light|dark"` stays; adding `data-contrast="high"` later is additive |
| `kpi/kpi.scss` + `kpi.types.ts` | `ix-kpi` = label + value + state, with a **2px bottom rule in the state colour** — the state is a rule, not a filled card | KPI cards: the only colour on the card is a **3px severity spine** and a thin share bar (§5.1) |
| `card/card.scss` | A card is `outline` (hairline) or `filled`; radius and border from tokens; content and footer slots | `Surface` component with exactly two variants (§5.4) |
| `empty-state/`, `action-card/`, `info-page/` | Empty states come in three layouts and always carry a header, a description and an action | Same, and it fixes the 31/35-mounts-with-no-action problem (§5.6) |
| `workflow-steps/` | A process is a horizontal step strip with a current step, not a bullet list | Used for the IDVS approval ladder and reconciliation lifecycle (§5.5) |
| `key-value-list/` | Facts are a paired list (label/value), optionally striped, dividers optional | The "evidence" block in the slide-over and the object header (§4.3) |
| `filter-chip/`, `category-filter/`, `expanding-search/` | Filters are chips with a remove affordance; search expands in place | The scope strip (§4.2) |
| `message-bar/` + `utils/notification-color.ts` | A message bar has a type → icon → colour mapping, and dismissability is a property, not a style | The caution grammar (§5.6) |
| `aggrid/src/aggrid-ix-theme-params.ts`, `packages/echarts/src/themes` | **iX themes AG Grid and ECharts from its own tokens** — the grid and charts are part of the design system, not a separate skin | We already do this (`gridThemeParams`, `chartPalette`); v2 extends the same approach to the new tokens and adds a chart *style* spec (§5.8) |
| `utils/theme-switcher.ts` | Theme switching is first-class and persisted | Already present; kept |

**The two ideas worth taking from iX**, in one line each:

> *Colour is a **layer**, not a shade.* — a card is `background-1` on `background-0` with a
> `border-4` hairline, so it separates without a shadow, and a dialog is `background-3` with an
> overlay, so depth is structural rather than decorative.

> *A component is a **contract**, not a style.* — `ix-kpi` takes `label`, `value`, `unit`, `state`;
> it does not take `sx`. That is why 121 iX components produce a uniform product, while our 213
> hand-rolled `<Paper>` cards do not.

**The two ideas worth taking from Fiori:**

> *A page has an anatomy.* — title area, collapsible header, tool header, content, footer. Every
> page has the same five bands, so a reader always knows where the scope is and where the actions
> are.

> *A state is a component.* — empty, error, loading, no-permission and no-results are designed
> patterns with an action slot, not an absence of data.

---

## 2. Diagnosis: what is not professional yet, precisely

Twelve findings, ordered by how much damage each does to the impression of quality. Each names the
file(s) and the number, so it can be checked, fixed and re-checked.

### 2.1 The type scale is not a scale (997 literals, 36 values)

`designSystem.ts` defines 15 type roles, and **28 files use them**. Everywhere else, sizes are typed
by hand: 12 is used 150 times, 12.5 120 times, 11.5 116 times, 11 90 times, 10.5 61 times, and then
the long tail — 10.8, 11.8, 12.2, 12.6, 12.8, 13.6. A 12px label and a 12.5px label in two panels
of the same page is the visual equivalent of two different fonts.

**Consequence:** vertical rhythm is inconsistent, dense panels look hand-made, and every new screen
re-invents the scale. This is the single largest contributor to "not professional".

**Fix:** a closed 6-step scale (`22 / 17 / 13.5 / 12.5 / 11.5 / 10`), exposed as `text.h1…micro`,
plus `MuiTypography` variants. A design-lint rule fails the build on any `fontSize:` literal that
is not a token (§8).

### 2.2 Radii are arbitrary (311 literals; 263 × `1.5`)

`borderRadius: 1.5` is MUI's `theme.shape.borderRadius` multiple (=12px) typed by hand 263 times,
with `1`, `2`, `.75`, `2.5`, `1.6`, `3`, `4`, `6`, `99` and `999` alongside. A dialog can be 12px
(system) or 16px (hand-typed), on the same screen.

**Fix:** one radius per component kind — control 6, surface 8, popover/dialog 10, pill for tags,
dot 50% — all from `radius`, all enforced by lint.

### 2.3 Three surfaces for six kinds of depth

Today: canvas, paper, raised. A table toolbar, an inset filter block, a hovered row, a selected
row and a popover all resolve to roughly the same three greys, so **hierarchy has to be carried by
borders and headings instead of by the surface itself** — and when a page needs a fourth level
(the query rail inside the register), it invents a grey.

**Fix:** iX's five-layer model (§3.1). The register's query rail becomes `background-2` beside a
`background-1` grid; a selected row becomes `background-4`; a nested field becomes `background-2`.

### 2.4 Status vocabulary is not audited (315 `<Tag>` sites, 7 tones)

Seven tones exist, but nothing prevents a page from stacking two chips per row, using `warning`
for "informational", or inventing a tone by passing a colour. `Tag` takes `tone` and `children`
only; there is no semantic status enum, so the meaning of "Pending check" and "Draft" is decided
per page.

**Fix:** a `statusTone` map keyed by **domain status**, not by colour — one module
(`lib/status.ts`) that every register reads. The rule stays: a dot, a word, never colour alone, one
status per row; plus a hard cap: two chips per row.

### 2.5 Cards are `Paper` (213 sites) with three different paddings and no header rule

`SectionCard` is the right component and is used by 28 files. The other ~185 card-shaped surfaces
are `<Paper variant="outlined">` with a bespoke `sx`. Some have a header rule, some do not; padding
varies 8/12/14/16/18/24.

**Fix:** `Surface` (`outline` | `filled`) and `Panel` (title/subtitle/meta/action/body/footer) as
the only two card primitives; a lint rule flags `<Paper` used with `variant="outlined"` outside
those two files.

### 2.6 The page header is inconsistent across 60 pages

`PageHeading` takes `eyebrow / title / subtitle / action / meta`, which is good — but the subtitle
is optional in practice, so some pages lead with a title and no scope line, and the eyebrow is
sometimes a module name, sometimes a verb. The result is that pages do not start in the same place
vertically or rhythmically.

**Fix:** Fiori's page anatomy, enforced by the component: eyebrow (module / subject) → title (with
an optional lighter clause) → **one** subtitle line that states scope → actions on the title
baseline → optional tabs. The subtitle becomes required (`subtitle` still optional in the type, but
the lint rule flags its absence on a list page).

### 2.7 Most empty and failed states have no way out (31 of 35)

`DatasetState` already accepts `action`, and only 4 mounts pass one. A register whose filters
removed everything says "no records" and stops.

**Fix:** `DatasetState` requires a `next` prop — an action, or an explicit "nothing to do here"
statement. The four states (empty / loading / error / denied) each get a standard sentence and a
standard action derived from the page's own reset function.

### 2.8 The rail is dense and flat (8 groups, 73 links)

The rail exposes 73 page links at once. Fiori's side nav allows any number of *entries* but expects
the visible list to be short; iX's application shell uses a category menu for exactly this reason.
Today a user scrolls a 73-item list to find "Fuel Cost Register".

**Fix:** the rail keeps all routes but presents **8 groups with the active group disclosed** and the
rest collapsed, plus a ⌘K palette that reaches all 73 pages and 9 actions by name (§4.1). No route
is removed.

### 2.9 Charts have no shared style beyond colour

`chartPalette` gives series colours, and `InteractiveChart` provides the renderer, but axis weight,
grid rules, label density, legend placement, tooltip typography and the *shape* of comparison (bar
vs lollipop vs band) are decided per page. Six chart panels that disagree on grid lines look
unfinished even when each is individually correct.

**Fix:** four licensed chart forms and one chart spec (§5.8): a **category bar with a plan band**, a
**variance bar on a centre axis**, a **cumulative line against plan**, and a **heat matrix**. Every
chart states its basis in the caption and no chart is the only place a number appears.

### 2.10 Density is a per-page accident

Row heights come from the grid (42/34) but everything around them — headers, paddings, chip heights,
icon sizes — is typed inline, so compact mode makes the rows compact and leaves the rest of the
page comfortable.

**Fix:** a density context; compact mode changes all eight dependent tokens (row 36, header 32,
control 28, chip 20, icon 14, padding 8, section gap 10, page padding 12).

### 2.11 The shell's proportions are approximate

Rail 264 (module icons + label + badge), top bar 58, page gutter 20/22/24 depending on the page,
page max-width 1680 while the design memo says "no maximum". Dialogs are `md`/`lg` by feel.

**Fix:** fixed geometry — rail 248/64, top bar 56, page header 92, gutter 24, dialogs 480/640/880/
1080 — and the page always uses the full width (the memo already says so; the code still centres
some pages).

### 2.12 The last 400ms of a file does not exist

There is no `Card` hover state rule, no focus ring on the query rail's segmented control, no
"saved view" affordance state, and toasts are the only place a failure appears. The product's
polish budget is spent on colour, not on **state**.

**Fix:** every interactive primitive ships **eight states** on the sheet (§5.4): rest, hover, focus,
active, selected, disabled, busy, invalid. The component sheet is the review artefact: if a state
is missing there, it does not exist in the product.

---

## 3. Design language: "Instrument"

Named for what the product is: an instrument panel for measuring money against plan. The visual
deltas from the shipped "Petrol & Porcelain" layer are deliberate, small, and each one is traceable
to §2.

### 3.1 Colour — layers, not shades

**Unchanged:** the petrol ramp (`brand[700] #0F5C64`), brass for measured emphasis, and the
contrast pairs that already clear AA. This is not a re-brand and no page will need to relearn what
the colours mean.

**Changed:** five background layers and four border weights (iX model), so depth is structural.

| Layer | Light | Dark | Role |
| --- | --- | --- | --- |
| `bg0` floor | `#F1F4F3` | `#071210` | The app canvas behind everything |
| `bg1` surface | `#FFFFFF` | `#0D1A1C` | Cards, tables, panels |
| `bg2` inset | `#F7FAF9` | `#132225` | Toolbars, query rail, nested fields, footer strips |
| `bg3` overlay | `#FFFFFF` | `#17282B` | Dialogs, popovers, palettes |
| `bg4` selected | `#EAF1F0` | `#1C2F32` | Selected row, active tile, pressed control |

| Border | Light | Dark | Role |
| --- | --- | --- | --- |
| `line1` strong | `#A9BAB9` | `#3A565A` | Emphasised control borders, active tab rule |
| `line2` control | `#C6D3D2` | `#2C4548` | Inputs, buttons, chips |
| `line3` divider | `#DCE5E4` | `#213537` | Panel separators, table rules |
| `line4` faint | `#EDF2F1` | `#182A2C` | Group separators inside a card |

Text and emphasis (measured, not asserted — the ratios are recomputed by `ui-check`):

| Token | Light | on white | Dark | on `bg1` | Role |
| --- | --- | --- | --- | --- | --- |
| `ink` | `#0C1820` | 17.9:1 | `#E9F0EF` | 15.6:1 | Titles, figures |
| `ink2` | `#475A64` | **7.2:1** | `#A6B8B9` | 8.6:1 | Labels, secondary prose (darker than shipped `#4F616B`, which measured 6.45:1) |
| `ink3` | `#5F7079` | 5.15:1 | `#7F9599` | 5.6:1 | Meta, units, axis ticks |
| `primary` | `#0F5C64` | 7.68:1 | `#5FB4BB` | 7.4:1 | The only action colour |
| `brassInk` | `#8E6522` | 5.20:1 | `#D3AC6A` | 8.4:1 | Measured emphasis, variance labels |
| `ok` | `#1E7A4C` | 5.33:1 | `#6FC59A` | 8.6:1 | On track |
| `warn` | `#8A5A10` | 5.91:1 | `#E0B36C` | 9.2:1 | Needs a look |
| `danger` | `#A62A22` | 7.06:1 | `#EE918A` | 7.7:1 | Stop / blocked / destructive |
| `info` | `#1F5C86` | 7.16:1 | `#8DBFE3` | 9.1:1 | In flight, neutral information |

Two changes from the shipped tokens, both corrections rather than taste:

1. **`ink2` darkens from `#4F616B` to `#475A64`** (6.45:1 → 7.2:1 on white, 6.5:1 on the floor). Fiori's `sapContent_LabelColor`
   is a step darker than our secondary text, and at 12.5px in a dense table the difference is
   visible on a laptop screen at 60% brightness.
2. **Brass becomes two tokens by contract**: `brassInk` for any glyph, `brassFill` (`#A87B2D`) for
   areas and chart series only. The shipped layer says this in a comment; v2 enforces it in the lint
   rule because 3.79:1 brass text is still in the codebase.

Chart series stay as they are (`chartPalette`), because a category's colour must not change under a
filter. Series colour is assigned **by category, never by rank**.

### 3.2 Type — six steps, one family

Inter Variable stays. The scale closes:

| Step | Size / line | Weight | Used for |
| --- | --- | --- | --- |
| `h1` | 22 / 1.2, −0.6px | 700 | Page title (once per page) |
| `h2` | 17 / 1.28, −0.35px | 680 | Section / panel title |
| `h3` | 14.5 / 1.35 | 680 | Sub-section |
| `label` | 13.5 / 1.45 | 400 / 600 | Form labels, table body prose, anything read while working |
| `body` | 12.5 / 1.5 | 400 | Secondary prose, table cells |
| `meta` | 11.5 / 1.4 | 500 | Units, footnotes, counts — the **floor** for anything a user must read |
| `micro` | 10.5 / 1.35 +0.2px | 600 | Eyebrow, table header, chart axis ticks — labels, not prose |
| `figureXl` | 26 / 1.05, −0.8px | 700 | KPI value |
| `figure` | 15 / 1.2 | 650 | Inline totals |
| `tableHead` | 10.5 +0.7px | 700 | Column headers, uppercase |

3. **The page title drops from 25 to 22px.** At 25px a two-clause title ("Achara South 4MH — 9.2%
   over approved") wraps under its own actions on a 1440px screen; 22px holds the sentence and
   still outranks every section title by 5px. Fiori's `sapFontHeader2Size` (1.375rem ≈ 22px) is the
   same judgement.
4. **`h2` drops from 21 to 17px**, because a panel title is a section label, not a page title, and
   21px panel titles were competing with the page title on every dashboard.

Every figure keeps `font-variant-numeric: tabular-nums`.

### 3.3 Space, radius, control heights, elevation

- **Space:** 4pt rhythm retained (`4 8 12 16 20 24 28 32 40 48`). Page gutter 24 (was 20/22/24).
  Card padding 14–16 standard, 11 for a dense panel. Gap between panels 12.
- **Radius:** `4` tag/dot-adjacent · `6` control · `8` surface · `10` overlay · `pill`.
  **Cards go from 12 to 8.** Fiori containers are squared; 12px reads as a marketing card and
  competes with dialogs at 16px. One radius per component.
- **Control heights:** 26 small / **32 default** / 38 large (Fiori `2.25rem` default is 36; we keep
  32 for density and 38 for touch-forward actions).
- **Table:** header 36, row **44 comfortable / 36 compact**. 44 replaces 42 — it is the height at
  which a two-line cell (name + scope) plus a status line fits without clipping at 12.5px.
- **Elevation:** three only — hairline (resting), lift (hover on a clickable surface), overlay
  (dialogs). **A resting card has no shadow**; separation comes from `bg1` on `bg0` plus `line3`.
  This is the change that most improves the light theme, because 213 cards currently carry a
  1px hairline shadow each.

### 3.4 Status vocabulary (closed set)

| Tone | Means | Never used for |
| --- | --- | --- |
| `neutral` | No judgement: Draft, Not started, Not required | anything actionable |
| `info` | In flight: In progress, Pending check, Submitted | success or failure |
| `ok` | Completed successfully: Approved, Matched, On plan | "no data" |
| `warn` | Needs a human look: Flagged, Over plan, Unreviewed | blocking errors |
| `danger` | Blocked or destructive: Returned, Failed, Over AFE without amendment | soft warnings |
| `brass` | Measured variance (this is a number, not a state) | any workflow status |
| `primary` | This is the selected scope | a record's status |

`lib/status.ts` maps each domain status string to a tone in one place. A tag always renders a dot
**and** a word; a row never shows two tags.

### 3.5 Iconography

One set, 24px grid, **1.6 stroke**, round caps and joins, `currentColor`, no filled variants except
the rail's active glyph. Sizes 14 (inside a 32px control) / 16 (default) / 20 (rail, mobile tab).

The shipped app uses `@mui/icons-material` at 1.5–2px stroke with mixed weights; v2 keeps MUI as the
*component* library but standardises the glyphs to a single stroke weight via a `Glyph` wrapper that
applies `strokeWidth` — no icon font, no new dependency.

### 3.6 Themes and contrast

`data-theme="light|dark"` stays, and both themes are generated from the same token object, so a
missing token fails the build rather than rendering transparent. `data-contrast="high"` is
reserved: Fiori ships HCB/HCW variants from the same token set, and the v2 structure allows the
same addition without touching a component — worth doing for the offshore night shifts, out of
scope for this plan unless you ask for it.

---

## 4. Structure

### 4.1 Shell

![Shell](assets/01-dashboard-light.png)

| Band | Height | Contents | Change from today |
| --- | --- | --- | --- |
| Rail | 248 expanded / **64 collapsed** | Brand, workspace switcher, 8 groups with the active group disclosed, footer identity | 264/76 → 248/64; disclosure replaces the flat 73-link list; the collapsed rail gets an **icon-only column with a hover fly-out** rather than a pop-up menu |
| Top bar | **56** | Breadcrumb, global search (`⌘K`), help, notifications with count, theme, account | 58 → 56; the search field is no longer duplicated inside pages |
| Page header | **92** | Eyebrow → title (+ lighter clause) → one scope line → actions on the title's baseline → optional tabs | New bands so pages start at the same place (fixes §2.6) |
| Scope strip | 44, sticky | Filter chips, `+ Add filter`, `1,432 rows · counted 14:32`, `Save view` | The query is now *always* visible above the answer it governs (Fiori `tool-header`) |
| Content | flex | Full width, gutter 24 | No centred maximum (§2.11) |
| Status bar | **26** | `Query 1,432 → 25 rows · server 42 ms · render 12 ms · data as at …` | New; makes every performance claim checkable |

The rail keeps every route. What changes is **how many are visible at once**: the active group's
pages are disclosed, other groups are single lines, and ⌘K reaches all 73 pages plus the 9 global
actions by name. In the phone layout the rail is replaced by five bottom destinations — Cost,
Sheets, Approve (with a count), Wells, More — of which two are the reader's own work.

### 4.2 Scope, in the URL, above the answer

Every list page binds `?from&to&rig&well&status&sort&page` to the scope strip, so a view is a URL.
The strip is sticky on scroll and states the count **with its timestamp**, because a number without
its basis is how people reconcile to a wrong total.

### 4.3 Object header (detail pages)

![Analysis](assets/03-analytical-light.png)

A detail page is: **object header band** (five facts in the order a controller reconciles them:
approved → committed → actual → variance → projected) → tabs → analysis. Facts are a
`KeyValueList`, not cards, so five numbers do not read as five unrelated cards.

---

## 5. The screens

Seven artboards (fourteen PNGs, light and dark) are rendered at true pixel sizes from a token-level drawing harness
(`prototype/`), in both themes. They are the review artefact: **what you see is the geometry that
will be implemented**, not an illustration.

| # | Artboard | What it proves |
| --- | --- | --- |
| 01 | [Dashboard, light](assets/01-dashboard-light.png) · [dark](assets/01-dashboard-dark.png) | Five KPIs read as one sentence; the chart is a control; attention is ranked by money |
| 02 | [Register, light](assets/02-register-light.png) · [dark](assets/02-register-dark.png) | A list opens as a query with a count in hand; the footer names both totals |
| 03 | [Analysis, light](assets/03-analytical-light.png) · [dark](assets/03-analytical-dark.png) | Object header, variance on a centre axis, findings that end in a figure and a next step |
| 04 | [Component sheet, light](assets/04-components-light.png) · [dark](assets/04-components-dark.png) | 24 primitives, closed set, every state |
| 05 | [Overlays, light](assets/05-overlays-light.png) · [dark](assets/05-overlays-dark.png) | Dialog anatomy, slide-over drill with the line's history, toasts |
| 06 | [Mobile, light](assets/06-mobile-light.png) · [dark](assets/06-mobile-dark.png) | The register is a metered action; five bottom destinations |
| 07 | [Density, light](assets/07-density-light.png) · [dark](assets/07-density-dark.png) | One register at 44 and 36 rows, plus a narrow column, at 100% |

### 5.1 Dashboard — five figures, one chart that is a filter, one queue

![Dashboard dark](assets/01-dashboard-dark.png)

- **KPI row:** `KpiFigure` = label (micro, uppercase) → value + unit → delta + note → share bar.
  The share bar is *of the approved AFE* for the three money KPIs and is **omitted** where a share
  would be meaningless (at-risk wells, NPT hours). A 3px spine appears only on an exception.
- **Spend by cost category:** bars sorted by money; the pale band behind each bar is the approved
  estimate; only the **over-plan portion** is brass, and over-plan bars are additionally named in a
  `5 of 9 over` chip. Clicking a bar writes `category=` into the scope strip. No legend box — the
  caption names the encoding.
- **Needs attention:** ranked by money at stake, one line of what happened, one of what it is
  worth, a severity spine, and a total `4 open` with a link to all eleven. This replaces the prose
  caution list; a caution is a *sentence*, an attention item is a *row with a value*.
- **Well × category:** a heat matrix whose cells print numbers; the tint is a second channel derived
  from the column maximum, never the only channel. Every cell drills.
- **Spend against plan:** cumulative actual (solid) against plan (dashed), labels at the line ends,
  no legend box.

### 5.2 Register — a query, not a page

![Register](assets/02-register-light.png)

The layout is Fiori's `dynamic-page` with a `side-nav` inside it: a **268px query rail** (saved
views, date presets, rig/well scope, conditions, `Run query`) beside the grid. What the grid shows
before it has rows is a count: `25 of 1,432 · server-counted`, and the footer states
`Totals for this page (25 lines) $486,932.45` next to `Filtered set total: $31,204,881.60`. Both
totals are named because conflating them is the classic reconciliation error.

Three cell shapes cover every register: **stack** (name + scope), **check** (status + evidence + a
second line), **figure** (amount + its arithmetic). The `OPEN` column is 40px and pinned right; the
whole row is also clickable, so keyboard and pointer users both get a target.

When rows are selected, the toolbar is replaced by a **selection bar** carrying the actions that
belong to the selection (approve, re-price, export) and the selection's value.

### 5.3 Analysis — findings that end in a number

![Analysis](assets/03-analytical-light.png)

Variance is drawn on a **centre axis**: over plan extends right in brass, under plan left in petrol,
with `$0 · plan to date` at the axis. A waterfall was drawn first and rejected — on a 27.4M scale a
0.6M movement is 3px, which is a chart that lies about magnitude. The endpoints (`$26.2M → $27.4M`,
`+$1.24M`) sit in the footer as a sentence.

The insight column is the part most worth arguing about: every statement carries the evidence it is
derived from and the money it is worth, and ends in a next action (`Open 9 lines`,
`Start a supplement`). Nothing there is generated prose — it is a computed reading with a link.

### 5.4 Components — 24 primitives, a closed set

![Components](assets/04-components-light.png)

Fiori has ~90 components and iX ~121 because they serve unknown products. This product has a known
vocabulary, so the sheet is closed at 24: rail, top bar, page header, scope strip, status bar,
button (4 variants × 3 sizes), icon button, field, select, checkbox/radio/switch, segmented control,
tag, chip, caution, surface, panel, KPI figure, key-value list, workflow steps, data table,
pagination, dataset state, toast, dialog, slide-over, command palette.

Every interactive primitive ships eight states: **rest, hover, focus-visible, active, selected,
disabled, busy, invalid.** A state that is not on the sheet does not exist in the product.

### 5.5 Workflow steps

The IDVS approval ladder (`draft → pending_check → pending_verification → pending_approval →
approved`), the reconciliation lifecycle and the well lifecycle all become one `WorkflowSteps`
strip with a current step, signed steps, and a `Returned` branch — instead of three different
presentations of the same idea.

### 5.6 States and cautions

![Overlays](assets/05-overlays-light.png)

- **Dataset states:** four, each with a sentence and an action derived from the page (reset the
  filters, request access, retry the query, or "nothing to do here").
- **Cautions keep their grammar:** fact → consequence → action → *if nothing is done*. Never "be
  careful"; never red unless the answer is "stop".
- **Toasts** carry the failure's consequence and one action, and never auto-dismiss a danger.
- **Dialogs** close only through Cancel or their primary action — no close icon, Escape and the
  backdrop are inert — because these forms are long enough that an accidental dismiss costs real
  work. They expose `aria-labelledby`/`aria-describedby`, and the destructive variant only changes
  the primary button's tone.
- **Slide-over** (new): drill-through opens a 460px panel beside the register, keeping the row
  visible, with the evidence list and the line's history. Fiori's `dynamic-side-content`; it removes
  the "lose your place to inspect one line" problem.

### 5.7 Density

![Density](assets/07-density-light.png)

Compact mode changes **all eight** dependent tokens (§2.10), not just row height, and never removes
a column, a check or a footnote. 44/36 rows, 36 header, 13.5 minimum label size, 11.5 minimum
readable size, 24px pointer targets and 44px touch targets.

### 5.8 Charts — four licensed forms

1. **Category bar with a plan band** — comparison against an approved estimate.
2. **Variance bar on a centre axis** — signed movement, sorted by magnitude.
3. **Cumulative line against plan** — progression over time, no legend box.
4. **Heat matrix** — two dimensions, numbers in cells, tint as a second channel.

Everything else (pie, radar, 3D, dual-axis) is retired from new work. Axis and grid tokens come from
the theme; the caption always states the basis, exclusions and currency. Every chart is a drill: a
click writes a filter rather than opening a modal gallery.

### 5.9 Mobile

![Mobile](assets/06-mobile-light.png)

Below `md`: a 52px app bar, the page title with its lighter clause, one horizontally scrolling chip
row, **two KPIs per row**, the attention queue, and the register as a **metered action**
(`Not loaded. About 2.4 MB on cellular.` → `Load this month`). Five bottom destinations. Tables
become stacked fact rows with the amount right-aligned and the check on its own line.

---

## 6. Implementation plan

Five phases. Each phase is shippable on its own, leaves the app building and passes the existing
checks, and is reversible (`make ui-rollback` remains valid for the whole layer; a tag is cut at
the end of each phase).

### Phase 0 — Foundation (no visual change) · ~1.5 days

| Work | Files |
| --- | --- |
| Generate the token set once (TS + CSS mirror) from a single source | `frontend/src/designSystem.ts`, `frontend/src/styles.css` |
| Add `Palette`, `Surfaces`, `Borders`, `text`, `density`, `statusTone` exports; keep every existing export as an alias so nothing breaks | same |
| Rewrite the MUI theme against the new tokens (radius per component, heights, typography variants, button/input/tag/table overrides) | `frontend/src/theme.ts` |
| Add the **design-lint** gate (see §8) | `.agent/tools/design-lint.mjs`, `Makefile` |

**Exit:** every existing screen renders with the new values, no TS errors, `ui-check` green,
no component file touched.

### Phase 1 — Primitives (adoption begins) · ~4 days

| Work | Files |
| --- | --- |
| `Surface`, `Panel` (replaces `SectionCard`, `Paper`-as-card) | `components/ui/Surface.tsx` |
| `KpiFigure` (replaces `StatCard`; keeps the old signature as a thin wrapper) | `components/ui/KpiFigure.tsx` |
| `StatusTag` + `lib/status.ts` (tone by domain status) | `components/ui/StatusTag.tsx`, `lib/status.ts` |
| `FieldStack` decorations, `Toolbar`, `SelectionBar`, `Pagination` | `components/ui/*` |
| `DatasetState` → requires a next step | `components/ui/DatasetState.tsx` |
| `WorkflowSteps`, `KeyValueList` | `components/ui/WorkflowSteps.tsx`, `components/ui/KeyValueList.tsx` |
| `DataTable`: 44/36 rows, three cell renderers, sticky header, selection bar, AG Grid params from new tokens | `components/DataTable.tsx`, `designSystem.ts` (`gridThemeParams`) |

**Exit:** the primitives are on the sheet and `StatCard`/`SectionCard` are aliases, so 54 existing
call sites improve without being edited.

### Phase 2 — Shell · ~3 days

| Work | Files |
| --- | --- |
| Rail 248/64, group disclosure, fly-out on the collapsed rail, 8 groups | `components/Layout.tsx`, `styles.css` |
| Top bar 56, breadcrumb, single global search entry | same, `components/CommandSearch.tsx` |
| Page header + scope strip + status bar as layout bands | `components/Layout.tsx`, `components/Common.tsx` (`PageHeading` at line 10) |
| Phone: bottom destinations, app bar, metered register | `components/Layout.tsx`, `styles.css` |

**Exit:** every page inherits the bands without a page edit; `PageHeading` keeps its props.

### Phase 3 — Registers and analytics · ~5 days

| Work | Files |
| --- | --- |
| Adopt `DataTable` cell renderers on the ten highest-traffic registers (daily cost, AFE, invoices, users, wells, rigs, master data, catalogue, recon, operations reports) | `pages/DailyCostManagement.tsx`, `pages/AfeManagement.tsx`, `pages/InvoiceRegister.tsx`, `pages/Users.tsx`, `pages/Rigs.tsx`, `components/afe/AfeRegisterTab.tsx`, +4 |
| Dashboard re-frame (KPI row, ranked queue, chart-as-filter) | `pages/BusinessDashboard.tsx`, `components/ui/ChartPanel.tsx` |
| Four licensed chart forms + shared chart style | `lib/charts.ts` (new), `components/ui/InteractiveChart.tsx` |
| Analysis page header band and centre-axis variance | `pages/DailyCostAnalysis.tsx`, `pages/WellCostComparisonReport.tsx` |
| Workflow strips (IDVS, reconciliation, lifecycle) | `pages/InvoiceDetail.tsx`, `components/cost-reconciliation/*`, `components/WellLifecycle.tsx` |

**Exit:** the screens in the artboards are real, on real data.

### Phase 4 — Sweep and closure · ~3 days

| Work | Files |
| --- | --- |
| Replace remaining literal `fontSize`/`borderRadius` with tokens (the 997 / 311 literals) | ~150 files, mechanical |
| Empty-state actions on the remaining 31 mounts | 31 files |
| Both themes + reduced motion + 1440/1024/768 audit, keyboard pass | — |
| Update `design-system.md`, `project.md`, `docs/ui-redesign/README.md` (superseded) and add `docs/ui-redesign-pro-v2/IMPLEMENTED.md` | docs |

**Total: ~16.5 working days.** Phases 0–2 change the whole product's appearance in 8.5 days
without touching a page's behaviour; phases 3–4 make individual screens match the artboards.

**Risk and mitigation**

| Risk | Mitigation |
| --- | --- |
| A token migration breaks a page visually | Phases 0–2 touch no page file; the aliases mean old code compiles unchanged |
| 997 literal replacements cause churn | Mechanical, ordered by file, one commit per directory; the lint gate lists what remains so progress is measurable |
| AG Grid theme changes shift column widths | `gridThemeParams` keeps `spacing: 8`; the register artboard is the reference, and column widths are per-page data, not tokens |
| Someone re-introduces a literal | The lint gate fails CI (§8) |
| Perceived as churn | Each phase is independently reviewable, and the before/after artboards are the acceptance test |

---

## 7. Protected — what must not change

1. **Every route, permission and capability check.** 73 rail links and 683+ API routes stay.
2. **Every filter, pagination option, import/export path, and dialog close rule.** Dialogs still
   close only via Cancel, with `danger` on irreversible actions.
3. **`DataTable`'s behaviour:** quick search, advanced filters, date group, 20/50/100 pagination,
   CSV/XLSX/PDF export, checkbox selection, remembered density, pinned action column, body-portal
   popups, the `DatasetState` inside the grid frame.
4. **The composition rules already in `design-system.md`:** Inter only, no remote fonts, no glass,
   no gradient, no decorative motion, no centred hero, tabular numbers, one h1 per page.
5. **The caution grammar and the `Tag` dot+word rule.**
6. **Working arithmetic.** No number, total, allocation or reconciliation rule changes.

If a visual idea in this plan requires removing behaviour, it is out. Nothing in the artboards
needs one.

---

## 8. Verification

1. `cd frontend && npm run build` — TypeScript + bundle.
2. **`make design-lint`** — *shipped*, `.agent/tools/design-lint.mjs`. A text pass over `frontend/src`
   (303 files, ~1 s, no build and no DOM) that fails on: a hex that is **not already in the palette**
   the token files declare; an `rgba()` built from numbers; a `fontSize` off the closed scale
   (icon glyphs and the print/spreadsheet 7–10pt scale exempt); a `borderRadius` off 2/4/6/8/10/12;
   a hand-written `boxShadow`. The palette-membership rule is the one that keeps the four-colour
   mandate: a teal cannot reappear without first being admitted to `designSystem.ts` under review.
   Verified to fail on all four rule families (temporary regression in `Login.tsx`, then reverted).
   See §11 for what it does *not* cover — DOM behaviour stays with `ui-check`.
3. **`ui-check`** extended: contrast pairs for all five layers and four borders in both themes,
   type-floor assertions (nothing readable below 11.5), radius vocabulary, density token matrix,
   focus ring on every primitive, `prefers-reduced-motion`.
4. ~~`cd backend && ../.venv/bin/python -m pytest -q`~~ — **excluded at your instruction** (no pytests).
   A UI change that keeps `npm run build`, `ui-check` and `design-lint` green touches no API surface.
5. **Look at it:** `npm run dev`, all seven artboard screens' real pages, both themes, at
   1440/1024/768, plus one phone viewport, plus `prefers-reduced-motion`.
6. **Screenshot diff:** the artboards are regenerated from the running app at 1600×1120 and compared
   with the proposal PNGs; geometry drift is reviewable as an image.

---

## 9. Decisions I need from you

| # | Decision | Options | My recommendation |
| --- | --- | --- | --- |
| D1 | **Scope** | (a) full five phases · (b) phases 0–2 only (whole-app refresh in ~8.5 days, screens keep their layout) · (c) one module first as a pilot (e.g. Daily cost + AFE) | **(b) then (c)**: the foundation and shell are where the "professional" impression is won, and they carry no behaviour risk. Pilot a module before the 150-file sweep. |
| D2 | **Radius** | cards 8px (Fiori-like, proposed) vs stay at 12px | **8px** — it is the single cheapest change that stops cards reading as marketing surfaces |
| D3 | **Title size** | 22px (proposed) vs keep 25px | **22px** — two-clause titles currently wrap at 1440 |
| D4 | **Rail** | keep all 8 groups expanded, or disclose the active group only (+⌘K for the rest) | **Disclose the active group**, but this is the change most likely to be noticed on day one — say if you would rather keep everything visible |
| D5 | **High-contrast theme** | add `data-contrast="high"` now, or defer | **Defer**, but keep the token structure ready (§3.6) |
| D6 | **Component sheet** | accept the closed set of 24 primitives, with new controls added to the sheet before use | **Accept** — this is what prevents a third redesign |

---

## 10. Appendix — the artboard harness

`prototype/` renders the artboards, so the plan is reproducible and the geometry is real:

```
docs/ui-redesign-pro-v2/prototype/
  lib/tokens.js       the token set in §3, with the iX/Fiori origin of each change in comments
  lib/primitives.js   drawing primitives (icons as data-URI SVG, bars, tables, charts)
  lib/shell.js        rail, top bar, page header, scope strip, status bar, buttons, cards
  lib/table.js        table, cells, fields, segmented control, cautions, pagination
  boards/01…07*.js    one file per artboard, light and dark from the same tree
  render.mjs          node render.mjs → ../assets/*.png
```

It uses `satori` + `resvg` only (no headless browser in this environment), with Inter 400/500/600/700
bundled, and it imports nothing from `frontend/`. To regenerate:

```bash
cd docs/ui-redesign-pro-v2/prototype && npm install && npm run render
```

The PNGs are 1600px wide at 1.5× scale (2400px) so a reviewer can zoom to real pixels; board heights
vary with what each board has to say (1120 for screens, 1560 for the component sheet).

---

## 11. Implementation record — Slate & Indigo, light and dark

The four mandated colours (White, Slate Ink, Indigo, Lavender Mist) are **re-derived per theme**,
not swapped. A single hex cannot clear AA on both a white paper and a `#070B16` canvas, so each
colour has one job and two legal values — the light value *is* the palette hex, the dark value is
the same hue moved to the step that reads on the night surface.

| Role | Light | Ratio on its surface | Dark | Ratio on its surface | Job |
| --- | --- | --- | --- | --- | --- |
| White · paper | `#FFFFFF` | — | `#0F172A` | — | cards, tables, top bar |
| Slate Ink · text / rail | `#0F172A` | 17.85 on paper | `#F1F5F9` | 16.30 on `#0F172A` | body copy, the rail itself |
| Slate muted · meta | `#475569` | 7.58 | `#C3CEDF` | 11.23 | secondary lines |
| Slate disabled · meta floor | `#54627A` | 6.17 | `#AEBACE` | 9.11 | timestamps, `—` |
| Indigo · action fill | `#4F46E5` | white on it 6.29 | `#A5B4FC` | slate ink on it 8.96 | primary buttons, focus |
| Indigo · accent ink | `#4338CA` | 7.90 | `#C4B5FD` | 9.67 | links, active labels |
| Lavender Mist · wash | `#EEF2FF` | ink on it 7.90 | `#1E2A4D` | ink on it 9.67 | selection, chips, key panels |
| Canvas | `#F6F7FB` | — | `#070B16` | — | the page behind the paper |

**Why the dark CTA is lavender-on-slate and not white-on-indigo.** `#4F46E5` as a fill on a
`#070B16` canvas is a 6.29:1 *text* ratio but only a 2.1:1 *surface* separation — the button stops
looking like a button. Inverting the pair (lavender fill, Slate Ink label) keeps the accent and
gives 8.96:1 on the label and 8.4:1 separation from the canvas. Same colour, opposite duty.

**The 60/25/10/5 share survives both themes** because it is expressed as *area*, not opacity:
canvas + paper are the 60, rail and text the 25, indigo the 10 (primary action, active rail bar,
focus, chart primary), Lavender Mist the 5 (selection, chip wash, KPI spine). No gradient, one
bright accent, white (or Slate Ink, in dark) label on every filled button.

**Status is never indigo.** `info` cyan, `success` green, `warning` amber, `error` red stay a
separate non-brand family, each AA as text on paper and as a label on its own tint, in both themes.

### The operations module stopped being a second brand

`styles/operationsV2.css` used to declare a mineral/moss palette of its own (`#ECEEEA` canvas,
`#0C6E82` cyan, `#B45309` amber …). Every `--ops-*` token is now an **alias** of a global `--wcp-*`
one, and the five telemetry signals (PT / SP / NPT / UPA / lead) are the shared semantic family
(info / warning / error / accent / success). What remains module-specific is *scale* — a 40px
workbench header, an 11.5px floor on labels read at a distance — not colour. `opsV2` is now
density + type only; its private `palette()` is gone.

### Leftovers the sweep found and fixed

- `WellPathVisuals.tsx` drew casing / open hole / selection from a private five-hue set
  (`#18818a`, `#a87b2d`, `#2765a5`, `#8b5db7`, `#d45b34`); it now reads `chartPalette().series`.
- `reportPdf.ts` stamped table heads and rules in the old petrol (`[21, 81, 91]`) and ink
  (`[22, 40, 63]`); it now stamps `#4338CA` / `#0F172A` / `#C9D1E3` / `#F8FAFC` (Lavender Mist foot).
- `invoiceExport.ts` and `export.ts` used navy/teal `fillColor` arrays for PDF table heads → indigo.
- Three `var(--ops-border, rgba(128,128,128,.22))` fallbacks, an `rgba(128,128,128,.35)` border in
  the invoice editor and a `var(--wcp-control-border, #B9C6D8)` fallback all now name real tokens.
- `matrixWorkbook.ts` / `usageReports.ts` spreadsheet hairlines `#D6DDEC` / `#D6DEE2` → `#C9D1E3`
  (`--wcp-line-strong`).
- Micro-labels at **10px / 9.5px / 8.8px** (30+ call sites: `AuditLog`, `Reports`,
  `BusinessDashboard`, `DailyCostManagement`, `RigWellOverview`, `FinancialValue`, the ops console
  chip and eyebrow) were below the readable floor the plan set; all moved to 10.5px / 11.5px.

### What `design-lint` does not cover

It is a source linter: it cannot see computed contrast, focus order, a rendered tooltip or an
`aria` regression. Those stay with `ui-check` (117 assertions, both themes, real MUI + AG Grid in
jsdom). The two gates are complementary and both must pass before a commit.

---

## 12. Where to look at it

- `frontend/demo.html` (dev server route `/demo.html`) — **Shell board + register**: the real
  accordion rail, 56px top bar, page heading, KPI row with share rules, `DataTable` with two-line
  cells and tabular money, plus a States tab (empty / error / controls / status vocabulary). The
  theme toggle in the top bar switches light ↔ dark on the same page, so both palettes are one
  click apart. It renders the product's own components — it is a review surface, not a mock-up.
- `docs/ui-redesign-pro-v2/index.html` — the original proposal gallery (port 8000), unchanged.
- `make design-lint`, `make ui-check`, `cd frontend && npm run build` — the three gates.

**Honest limits of this sandbox:** there is no Chromium, so nothing here can produce a browser
screenshot; the proposal PNGs are satori renders and the demo board is the live DOM. The backend is
not installed either, so `/demo.html` is the only route the preview can render — the signed-in
screens (which need the API) were verified by `build` + `ui-check` only.
