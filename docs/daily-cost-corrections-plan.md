# Daily cost — four corrections: tangible-add 500, report wording, tangible details, milestone report date

**Status:** Draft for approval — implementation begins only after you approve this plan
**Scope:** The four requested changes only
**Execution constraints:** No `pytest`, no `gh` checks. Verification is limited to the allowed checks listed in §5.

---

## 1. Summary table

| # | Reported issue | Root cause / target | Primary files |
|---|---|---|---|
| 1 | Adding a tangible → `PUT /api/v1/daily-cost/entries/{id}/…` **500** | **Proved:** `preview_day()` builds transient rows with `DailyCostTangibleLine(**fields)`, and the fields dict always carries `unplanned_section_id` — a column that exists only on service/consumable lines → `TypeError` → `main.py` `unexpected_error` → **500** | `backend/app/services/daily_cost.py` (`_base_fields`, `_persist_group`, `preview_day`) |
| 2 | Tangibles wording in the daily cost report must be removed | Two `<p>` paragraphs in the print sheet (page 1 quoted verbatim by you; a near-duplicate on the cumulative page) | `frontend/src/components/daily-cost/DailyCostPrintSheet.tsx` |
| 3 | Both add paths (one-by-one, advanced selector) must show tangible short description, PO rate, Manufacturer/Make, Category | The daily-cost catalogue reference carries none of manufacturer/category/PO-rate, and neither UI renders them | `backend/app/schemas/daily_cost.py`, `backend/app/services/daily_cost.py` (`reference_data`), `frontend/src/lib/dailyCost.ts`, `frontend/src/components/daily-cost/DailyCostLineDialog.tsx`, `frontend/src/components/AdvancedItemSelector.tsx` |
| 4 | When progress completion date & time exists, the report's "Current report date" (and the working report date) must default to it | The print cover hard-codes `date · 23:59 hrs` from `summary.as_of` (latest sheet date); the completion instant is already in the payload but unused | `frontend/src/components/daily-cost/DailyCostPrintSheet.tsx` (`ReportCover`) |

---

## 2. Findings (code-backed)

### 2.1 Issue 1 — the tangible 500: root cause, proved not inferred

**Console signature:** `PUT …/daily-cost/entries/{id}/… → 500`. The sheet auto-fires
`PUT /daily-cost/entries/{id}/preview` on every draft change (400 ms debounce,
`DailyCostSheet.tsx:327-346`), so adding a tangible hits **preview** first; Save is
disabled while `previewError` is set (`DailyCostSheet.tsx:316`), which is why the whole
"add a tangible" workflow blocks on this one call.

**The defect:**

1. `_base_fields()` (`daily_cost.py:1504`) returns one dict for *every* line kind and
   **always** includes the key
   `"unplanned_section_id": unplanned.id if unplanned is not None else None`
   (`daily_cost.py:1592`).
2. The column `unplanned_section_id` is mapped on **only two** models:
   `DailyCostServiceLine` (`models/daily_cost.py:530`) and
   `DailyCostConsumableLine` (`models/daily_cost.py:575`).
   `DailyCostTangibleLine` (`:605`) and `DailyCostOtherExpenseLine` (`:631`) do **not**
   have it — by design: unplanned sections are a Services/Consumables concept (D7).
3. Two construction sites pass the dict straight into the ORM constructor:
   * `preview_day().output()` — `daily_cost.py:4368`: `row = model(**clean)`
   * `_persist_group()` — `daily_cost.py:2526`: `row = model(**clean)` (new rows)
4. SQLAlchemy's declarative constructor rejects unknown kwargs:

   ```
   DailyCostTangibleLine(unplanned_section_id=None)
   → TypeError: 'unplanned_section_id' is an invalid keyword argument for DailyCostTangibleLine
   DailyCostOtherExpenseLine(unplanned_section_id=None)
   → TypeError: 'unplanned_section_id' is an invalid keyword argument for DailyCostOtherExpenseLine
   (verified by running the actual model classes in this checkout)
   ```

**Why it surfaces exactly as observed:**

* `preview_day()` has **no** exception ladder → the `TypeError` reaches
  `main.py:350 unexpected_error` → **500** with a `reference …` id. (This is the same
  known gap recorded in `.agent/memory/project.md`: "preview_day() has no wrapper".)
* `save_day()` *does* catch `TypeError` → would answer **422**
  ("The daily cost lines contain a value that cannot be saved") — but you never see it
  because preview fails first and disables Save.
* Services and consumables are unaffected (their models map the column), which is why
  the failure looks tangible-specific.
* **Same latent defect for Other expenses** — adding an other-expense line previews
  with the identical 500. The fix below repairs both groups in one place.
* The frontend already strips `unplanned_section_id` from tangible payloads before
  sending (`DailyCostSheet.tsx:399-407`, contract `extra="forbid"` on
  `DailyCostTangibleLineIn`) — the server then re-adds the key itself.

**Fix (recommended, one choke point):** filter the fields dict to the keys the target
model actually maps, at the two construction sites, via one shared helper. This fixes
preview, save, and import (`import_daily_cost` → `save_day`), and prevents the whole
class of model/field drift — without touching `_base_fields` readers such as
`base["unplanned_section_id"]` at `daily_cost.py:2110`.

Rejected alternative: stop emitting the key for these models inside `_base_fields`.
It requires changing every `base["unplanned_section_id"]` read site and would leave the
next stray field to reintroduce an opaque 500.

### 2.2 Issue 2 — report wording

Exact quoted text lives in **one place**:

* `DailyCostPrintSheet.tsx:883` — page 1, "AFE vs actual summary" panel, the
  `<p style={{ fontSize: '10px' … }}>` after "AFE available = …". This is the paragraph
  you quoted.

A near-duplicate of the same statement sits on the cumulative schedules page:

* `DailyCostPrintSheet.tsx:1001` — after "Tangibles cumulative cost · item-wise"
  (slightly different wording, same message).

Not in scope (different surfaces, deliberately untouched): the sheet-UI note
(`DailyCostSheet.tsx:1815`), the analysis-page subtitles (`DailyCostAnalysis.tsx:442,
947`), and the backend comparison note `TANGIBLE_LUMP_SUM_NOTE`
(`daily_cost.py:132`) — the print sheet never renders backend warnings.

### 2.3 Issue 3 — tangible details in both add paths

What exists today:

* One-by-one (`DailyCostLineDialog.tsx:1873-1906`): a `Tangible item` dropdown showing
  only `display_name · uom`. No description, no rate, no manufacturer, no category.
* Advanced selector (`DailyCostLineDialog.tsx:531-541`): maps
  `id/code/name/description/uom/rate/currency` — **`details` is never set**, and the
  row component (`AdvancedItemSelector.tsx` `SelectorRow`) renders `description` only
  into the search index, not on screen.
* Data: the daily-cost reference (`services/daily_cost.py:1089-1113`,
  `DailyCostCatalogueOption` at `schemas/daily_cost.py:476`) carries
  `description` (short description ✓) and `captured_rate`, but **not**
  manufacturer / category / subcategory names, not `unit_rate` (the "rate as per PO"),
  not `po_number`.
* The AFE estimate already solved the identical problem:
  `AfeReferenceTangible` (`schemas/afe.py:700-715`) exposes
  `category_name/subcategory_name/manufacturer_name/description/unit_rate/final_cost/captured_rate`,
  and `afe/TangibleLineDialog.tsx:86-99` builds the selector `details` string from them.
  We mirror that pattern.
* Terminology (Master Data catalogue UI): for uplift-priced items (tangibles),
  `unit_rate` is labelled **"Rate as per PO"** and `final_cost = rate as per PO × uplift ÷ 100`
  (`BulkPriceRevisionDialog.tsx:50`, `CatalogueItemRegister.tsx:222`). So **PO rate = `unit_rate`**;
  the daily-cost line prices from `captured_rate` (= `final_cost` when set,
  `daily_cost.py:575-578`).
* Snapshot trap: `optionsForKind()` (`DailyCostLineDialog.tsx:152-181`) merges
  **baseline snapshots first** — every tangible in the locked AFE snapshot would return
  the snapshot option (`description=""`, no manufacturer/category), so enriching only
  `reference.catalogue_items` would show blanks for exactly the items being added. The
  merge must overlay the descriptive fields from the live reference item.

### 2.4 Issue 4 — reporting milestone "Current report date"

* Print cover (`DailyCostPrintSheet.tsx:586`):
  `const reportDate = summary?.as_of ?? latest.entry.cost_date`, where
  `summary.as_of = max(cost dates)` (`daily_cost.py:7635`) — i.e. the latest sheet date.
* Milestone panel (`:850`): row 1 = saved milestone label + spud date/time;
  row 2 = **"Current report date" + `displayDate(reportDate) · 23:59 hrs`** (hard-coded
  23:59).
* The completion instant is already in the payload: `WellProgressScope.progress_completed_at`
  (`lib/dailyCost.ts:356`, backend `schemas/daily_cost.py:952`), present both on
  `DailyCostDay.progress` (daily reports) and `summary.progress` (well reports).
* Actual-days counting **already stops at completion** — no change needed there:
  `_well_progress_row()` freezes `end = completed` (`daily_cost.py:5959-5969`), docstring
  at `schemas/daily_cost.py:937-945`.
* `reportDate` is the working date of the cover: mud "today" row
  (`:317-331`), unplanned "of which" buckets (`:557-562`), "Cost on {date}" column
  header (`:773`), prior-day column (`:742`), mud fallback (`:589`).

---

## 3. Work packages

### WP1 — Fix the tangible/other-expense 500 (issue 1) — highest priority

**Files:** `backend/app/services/daily_cost.py`

**1a. Shared field filter (the fix).** Add next to `_persist_group`:

```python
def _line_fields_for(model: type[Any], fields: dict[str, Any]) -> dict[str, Any]:
    """Keys of a priced-line dict the target ORM model actually maps.

    `_base_fields()` always carries `unplanned_section_id`, but only service and
    consumable lines map that column; constructing a tangible or other-expense
    line with it raises TypeError (preview → 500, save → 422).
    """
    return {
        key: value for key, value in fields.items()
        if not key.startswith("_") and hasattr(model, key)
    }
```

Apply it at **both** construction sites:

* `_persist_group()` (`:2524`): `clean = _line_fields_for(model, fields)` — covers
  `model(**clean)` for new rows **and** the `setattr` loop for existing rows (stops the
  stray `row.unplanned_section_id` attribute being set on tangible/other rows today).
* `preview_day().output()` (`:4366`): `clean = _line_fields_for(model, fields)`.

`hasattr` is safe for every current key: columns (`id`, `entry_id`, …), relationships
(`cost_items`, `rate_items` on services) are all class attributes; `_`-prefixed audit
keys are dropped as today.

**1b. Harden `preview_day` (recommended).** Give `preview_day` the same exception
ladder `save_day` already has (`daily_cost.py:4331-4350`): re-raise `HTTPException`;
map `DecimalException/ValidationError/ValueError/TypeError/KeyError/AttributeError` →
**422** with the data message; `SQLAlchemyError` → `_database_http_error(...,
operation="previewing a daily cost sheet")`; anything else → **503** + `log.exception`.
Result: a future regression surfaces as an actionable status, never an opaque 500.
(Preview issues only SELECTs; a rollback on failure is harmless.)

**Not changed:** the request contract (`DailyCostTangibleLineIn` stays without
`unplanned_section_id`), `_base_fields` and its readers, frontend payload building.

**Acceptance criteria**

* Adding a tangible one-by-one **and** via the advanced selector: preview returns 200,
  console shows no 500/422, Save succeeds, totals/KPIs update.
* The same holds for a sheet that already contains tangible lines (the previous state:
  *any* edit on such a sheet failed preview).
* Adding an Other expense line works the same way (same latent defect, same fix).
* Import of a CSV containing tangible rows commits (it routes through `save_day`).

### WP2 — Remove the tangibles wording from the printed report (issue 2)

**File:** `frontend/src/components/daily-cost/DailyCostPrintSheet.tsx`

1. `:883` — delete the paragraph
   `<p style={{ fontSize: '10px', marginBottom: 0 }}>Tangibles are whole-well items charged … actual tangibles total.</p>`
   Keep the "AFE available = … used" line above it.
2. `:1001` — delete the near-duplicate note under "Tangibles cumulative cost · item-wise"
   on the cumulative schedules page (decision **D1**: recommended remove — same wording,
   same report).

Nothing else changes in the panel layout (the AFE vs actual table, the available/used
line, NDT block).

**Acceptance criteria:** printed daily/well cost report page 1 ends the AFE vs actual
summary with "AFE available = … used"; no tangibles explanatory paragraph anywhere in
the report; all figures unchanged.

### WP3 — Show tangible short description, PO rate, Manufacturer/Make, Category in both add paths (issue 3)

**Backend**

1. `backend/app/schemas/daily_cost.py` — extend `DailyCostCatalogueOption` with
   optional fields (defaults keep every existing constructor valid, including
   `_snapshot_option` for baseline snapshots):
   ```python
   unit_rate: Decimal | None = None   # rate as per PO
   po_number: str = ""
   manufacturer_name: str = ""
   category_name: str = ""
   subcategory_name: str = ""
   ```
2. `backend/app/services/daily_cost.py::reference_data` — before the catalogue specs
   loop, load the option names once (the model is already imported):
   ```python
   option_names = dict(db.execute(
       select(CatalogueOption.id, CatalogueOption.value)
       .where(CatalogueOption.organization_id == organization_id)
   ).all())
   ```
   Then populate per row with `getattr` (safe for every kind):
   `unit_rate=Decimal(getattr(row, "unit_rate", 0) or 0)`, `po_number`,
   `manufacturer_name=option_names.get(getattr(row, "manufacturer_id", None)) or ""`,
   `category_name=…category_id…`, `subcategory_name=…subcategory_id…`.
   One extra SELECT; payload grows slightly; the endpoint serves many pages, so fields
   must stay optional (they are).

**Frontend**

3. `frontend/src/lib/dailyCost.ts` — add the same five fields as **optional** to
   `DailyCostCatalogueOption`.
4. `DailyCostLineDialog.tsx::optionsForKind` — when a baseline snapshot wins the merge,
   overlay the descriptive fields from the live reference item (fixes the snapshot trap
   of §2.3):
   ```ts
   for (const snapshot of snapshots) {
     const live = active.find(item => item.id === snapshot.id)
     merged.set(snapshot.id, live ? {
       ...snapshot,
       description: live.description || snapshot.description,
       manufacturer_name: live.manufacturer_name ?? '',
       category_name: live.category_name ?? '',
       subcategory_name: live.subcategory_name ?? '',
       unit_rate: live.unit_rate ?? snapshot.unit_rate,
       po_number: live.po_number ?? '',
     } : snapshot)
   }
   ```
   (Snapshot-only items — soft-deleted from master — keep snapshot values.)
5. **One-by-one path** — inside the `kind === 'tangible'` block (`:1873`), under the
   `Tangible item` select, render a compact read-only details card for the selected
   item (label/value rows, 11.5 px secondary text, "—" when blank):
   * **Short description** — `description`
   * **Rate as per PO** — `dailyMoney(unit_rate, currency)` (label "PO rate" if you
     prefer; Master Data calls it "Rate as per PO")
   * **Manufacturer / Make** — `manufacturer_name`
   * **Category** — `category_name › subcategory_name`
   Source = the merged option from `optionsForKind('tangible', …)` so snapshot items
   are covered. Dropdown label itself stays `display_name · uom` (no cramped menus).
6. **Advanced selector path**
   * `DailyCostLineDialog.tsx:531-541` — add `details` mirroring the AFE dialog
     (`afe/TangibleLineDialog.tsx:86-99`) plus the PO rate:
     ```ts
     details: [
       snapshot.manufacturer_name,
       [snapshot.category_name, snapshot.subcategory_name].filter(Boolean).join(' › '),
       snapshot.unit_rate != null
         ? `Rate as per PO ${snapshot.currency || baseline.standard_currency} ${snapshot.unit_rate}`
         : '',
     ].filter(Boolean).join(' · '),
     ```
     (`description` is already mapped.)
   * `AdvancedItemSelector.tsx::SelectorRow` — render the short description as its own
     line under the code/details (it is currently search-index only):
     `{item.description && <Typography fontSize={11} color="text.secondary">{item.description}</Typography>}`
     This is a shared component: the AFE tangible selector, which already passes
     `description`, gains the same line — additive display only, no behaviour change.
   * The "Unit price" column keeps showing `captured_rate` (the rate the line actually
     prices at); PO rate travels in `details` so both rates stay truthful.

**Acceptance criteria**

* One-by-one: pick a tangible → the card shows all four fields (short description,
  PO rate, manufacturer, category); items present only in the locked baseline snapshot
  show them too.
* Advanced selector: every tangible row shows the short description line and the
  details line (manufacturer · category › subcategory · rate as per PO); search still
  matches description/details.
* AFE estimate selector and costing-set flows keep working (shared row change is
  display-only).

### WP4 — Reporting milestone: current report date defaults to progress completion (issue 4)

**File:** `frontend/src/components/daily-cost/DailyCostPrintSheet.tsx` (`ReportCover`)

**Behaviour**

| State | "Current report date" row | Working `reportDate` |
|---|---|---|
| No `progress_completed_at` (relevant scope) | unchanged: `date · 23:59 hrs` | unchanged: `summary.as_of ?? latest.entry.cost_date` |
| `progress_completed_at` present | `{displayDate(completionDate)} · {HH:MM} hrs` (same `replace('T',' ').slice(0,16)` pattern as the spud row) | **= completion date** (per your instruction: no more reports after completion) |

**Implementation**

1. Move/extend the derivation above `reportDate` (`:586`), because `progressRows` is
   currently computed later (`:639`):
   ```ts
   const progressRows = report.reportKind === 'daily' && latest.progress
     ? [latest.progress]
     : (summary?.progress ?? (latest.progress ? [latest.progress] : []))
   const completionRow = /* scope rule, decision D3 */ progressRows
     .filter(row => row.progress_completed_at)
     .sort((a, b) => String(b.progress_completed_at).localeCompare(String(a.progress_completed_at)))[0]
   const completedAt = completionRow?.progress_completed_at ?? null
   const baseReportDate = summary?.as_of ?? latest.entry.cost_date
   const reportDate = completedAt ? completedAt.slice(0, 10) : baseReportDate
   ```
2. Milestone row (`:850`):
   ```tsx
   <dt>Current report date</dt>
   <dd>{completedAt
     ? `${displayDate(completedAt.slice(0, 10))} · ${completedAt.replace('T', ' ').slice(11, 16)} hrs`
     : `${displayDate(reportDate)} · 23:59 hrs`}</dd>
   ```
3. Everything downstream of `reportDate` follows automatically and unchanged:
   "Cost on {date}" header, prior-day column, mud "today" row, unplanned "of which"
   buckets, mud fallback.
4. **No backend change.** Actual days already freeze at completion
   (`daily_cost.py:5966-5968`); `summary.as_of` stays the latest sheet date for every
   other consumer (analysis, dashboards).

**Scope rule for well reports (decision D3, recommended):** freeze only when **every
progress row that has a spud** also has `progress_completed_at`, and use the latest
completion instant; a scope never spudded is ignored. Daily reports use the sheet's own
scope row (already the current `progressRows` construction). If any active scope is
still open, behaviour stays as today.

**Acceptance criteria**

* Completion not entered → printed report byte-identical to today (date · 23:59).
* Completion entered (drilling scope, daily report) → row shows the completion date and
  its exact time; the cover's working date (Cost-on header, prior day, mud/unplanned
  buckets) uses the completion date.
* "Actual" days in the Time position panel unchanged (already capped at completion).
* Sheets dated after a completion (data anomaly) are treated as "prior" in the
  unplanned sub-row — accepted per the business rule "no reports after completion"
  (noted in §6 risks).

---

## 4. Suggested execution order

1. **WP1** (unblocks everything; smallest diff, highest value).
2. **WP2** (one-line deletions).
3. **WP4** (self-contained in `ReportCover`).
4. **WP3** (backend reference + two frontend surfaces; largest diff).

---

## 5. Verification (no pytest, no gh)

* **WP1 runtime proof (backend):** after the fix, re-run the constructor check that
  reproduced the defect — construct `DailyCostTangibleLine` /
  `DailyCostOtherExpenseLine` from a representative `_base_fields` dict through
  `_line_fields_for` → no `TypeError`. Then exercise the API by hand: add a tangible
  one-by-one and via the advanced selector on a draft sheet — network panel shows
  `PUT …/preview → 200`, `PUT …/entries/{id} → 200`, no reference-id 500.
* **WP2/WP3/WP4 UI:** open the printed daily cost report (print preview) and confirm
  the wording is gone, the milestone row behaviour per the table, and both tangible add
  paths show the four details. Advanced-selector search still finds a description word.
* **Static/build (allowed):** `npx tsc -b` and `npx vite build` in `frontend/`;
  optional repo UI checks `make ui-check` and `make daily-cost-check` (esbuild/node —
  neither pytest nor gh). Backend import sanity:
  `python -c "from app.services import daily_cost"` in the backend venv.
* No `pytest`, no `gh` checks, per instruction.

---

## 6. Open decisions (recommended defaults)

| ID | Decision | Default |
|---|---|---|
| D1 | Also remove the near-duplicate tangibles note on the cumulative schedules page (`DailyCostPrintSheet.tsx:1001`)? | **Yes, remove both** — same wording, same report. Say "page 1 only" to keep it. |
| D2 | PO-rate presentation: label it "Rate as per PO" (Master Data wording) or "PO rate"? Show it as its own labelled row in the one-by-one card and inside the advanced-selector `details` line, while the "Unit price" column keeps the priced catalogue rate (`captured_rate`). | **"Rate as per PO"**, as specified in WP3. |
| D3 | Well report covering both scopes: freeze "current report date" only when every spud'd scope is completed (latest completion wins)? | **Yes** (table in WP4). |
| D4 | Include 1b (preview error ladder → 422/503 instead of future opaque 500s)? | **Yes** — matches the standing "no opaque 500s" rule; purely additive. |

## 7. Out of scope

* No change to actual-days maths, `summary.as_of`, progress register editing, or RBAC.
* No change to the sheet-UI lump-sum notes (`DailyCostSheet.tsx:1815`,
  `DailyCostLineDialog.tsx:1901-1905`), analysis-page subtitles, or the backend
  comparison note `TANGIBLE_LUMP_SUM_NOTE`.
* No schema migrations, no new permissions, no payload-contract changes
  (`DailyCostTangibleLineIn` still forbids `unplanned_section_id`).
* No pytest runs, no GitHub checks.
