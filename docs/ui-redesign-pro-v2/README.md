# WellSenseIQ UI redesign v2 — "Instrument"

**A proposal, not an implementation.** Nothing here imports into `frontend/`. It exists so the
redesign can be argued about with pictures and numbers instead of adjectives.

| What | Where |
| --- | --- |
| The plan (study → diagnosis → design → implementation → verification) | [`PLAN.md`](PLAN.md) |
| Seven artboards — fourteen renders, light and dark, at true pixel sizes | [`assets/`](assets/) |
| Gallery — open this first | [`index.html`](index.html) |
| The drawing harness that produced the artboards | [`prototype/`](prototype/) |

Open the gallery with `python3 -m http.server` in this folder and visit `index.html`, or open
`index.html` directly — it references the PNGs relatively and needs no build, no network and no CDN.

---

## 0. The one-line thesis

> The shipped interface already has a **token layer**. Three-quarters of its 99,173 lines of
> interface code ignore it — 997 hand-typed font sizes across 36 distinct values, 311 hand-typed
> radii — so no two screens built by two engineers agree on the size of a 12px label.
> v2 closes the gap between the token layer and the code, using SAP Fiori's **page anatomy** and
> Siemens iX's **layer model** as the standard to hold it to.

This is deliberately not a third structure proposal. `docs/ui-redesign/` ("Petrol & Porcelain")
already changed *how pages get their data* and it shipped. v2 changes *how components are built*,
which is what still makes the product read as designed rather than engineered.

## 1. What was studied

Both repositories were cloned at HEAD and read at file level; every rule in the plan cites its
source.

- **[SAP/fundamental-styles](https://github.com/SAP/fundamental-styles)** — `dynamic-page`,
  `tool-header`, `object-status`, `form-item`, `table` + mixins, `object-number`, `message-page`,
  `side-nav`/`shellbar`, and the `theming/` folder (Horizon light/dark/HCB/HCW from one token set).
  Breakpoints `320/600/1024/1440/1920`, control heights `2.25rem` / `1.625rem` compact, one
  animation speed `0.125s`.
- **[siemens/ix](https://github.com/siemens/ix)** — the 338-token system manifest
  (`background-0…4`, `border-1…4`, `text-*`, `background-{success,warning,caution,critical,danger,info}-*`
  with `-hover`/`-active`/`-subtle`), `kpi`, `card`, `empty-state`, `workflow-steps`,
  `key-value-list`, `filter-chip`, `message-bar`, and the way iX themes **AG Grid and ECharts from
  its own tokens** rather than shipping a separate skin.

Two ideas do the heavy lifting:

> *Colour is a layer, not a shade.* A card is `background-1` on `background-0` with a `border-4`
> hairline — it separates without a shadow.

> *A component is a contract, not a style.* `ix-kpi` takes `label`, `value`, `unit`, `state`; it
> does not take `sx`.

## 2. What is wrong today, in numbers

| Measurement | `frontend/src` | Standard |
| --- | --- | --- |
| `fontSize:` literals | **997 · 36 distinct values** (7.5 … 30, incl. 10.8/11.8/12.2/12.6) | 6–8 steps, no px in a page |
| `borderRadius:` literals | **311** (263 × `1.5`, plus 10 other values) | one radius per component kind |
| Files importing `designSystem.ts` | 28 of 296 | near-universal |
| `<Paper>` used as a card | 213 sites | one `Surface` / `Panel` |
| `<Tag>` sites | 315, no status enum | audited, closed vocabulary |
| `DatasetState` mounts with a next step | **4 of 35** | every empty/failed state has one |
| Rail | 8 groups, **73 links** flat | short visible list + ⌘K |

Full diagnosis — twelve findings, each with files and counts — is §2 of [`PLAN.md`](PLAN.md).

## 3. The artboards

| # | Board | Shows |
| --- | --- | --- |
| 01 | Dashboard | five KPIs read as one sentence; a chart that is a filter; attention ranked by money |
| 02 | Register | list-opens-as-query, count before rows, both totals named in the footer |
| 03 | Analysis | object header, variance on a centre axis, findings that end in a figure |
| 04 | Component sheet | 24 primitives, closed set, eight states each |
| 05 | Overlays | dialog anatomy, slide-over drill, toasts, palette, history trail |
| 06 | Mobile | the register as a metered action, five bottom destinations |
| 07 | Density | one register at 44 and 36 rows, plus a narrow column, at 100% |

Every board is drawn from the token set in `prototype/lib/tokens.js` with the origin of each change
in a comment, at 1600×1120 ×1.5 (2400×1680) so it can be zoomed to real pixels.

## 4. Cost

≈ **16.5 working days** in five phases, each shippable on its own and each cut with a tag:

| Phase | Scope | Days |
| --- | --- | --- |
| 0 | Tokens + MUI theme + design-lint gate (no visual change) | 1.5 |
| 1 | 24 primitives, `StatCard`/`SectionCard` become aliases (54 sites improve untouched) | 4 |
| 2 | Shell: rail 248/64 with disclosure, top bar 56, page bands, phone | 3 |
| 3 | Ten registers, dashboard re-frame, four chart forms, workflow strips | 5 |
| 4 | Literal sweep (997/311), 31 empty states, theme/keyboard audit, docs | 3 |

## 5. What will not change

Every route and permission check, every filter and pagination option, every import/export path,
the dialog close rule (Cancel only, no ✕), the `DataTable` behaviour list, the caution grammar, the
composition rules in `.agent/memory/design-system.md`, and **every number's arithmetic**. If a
visual idea needed a behaviour removed it was dropped — nothing in the artboards needs one.

## 6. Decisions asked for

`PLAN.md` §9: scope (full / phases 0–2 / pilot), radius 8 vs 12, title 22 vs 25, rail disclosure,
high-contrast theme now or later, and accepting the closed set of 24 primitives.

---

*Superseded by this folder where the two disagree: [`docs/ui-redesign/`](../ui-redesign/) —
that proposal's structure is shipped; its visual layer is replaced here.*
