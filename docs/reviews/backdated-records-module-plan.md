# Backdated Records — user-defined tables for historical well data

**Plan — reviewed and approved for implementation**
**Date:** 10 December 2026 · **Branch:** `arena/42c34462-wellsenseiq` · **Base:** `431e149`

> **Decisions recorded (10 December 2026).** **D1** Well strategy: *no creation, optional match* (§4 Option 3). **D2** Module name: **"Backdated records"**. **D3** Delivery: **P1 + P2 as one delivery** (the module and its reporting windows land together). **D4** Starter templates: *Well summary (planned vs actual)*, *NPT & UPA history*, *Rig availability history*.

**Read with:** [`.agent/memory/design-system.md`](../../.agent/memory/design-system.md) (tokens and conventions) · [`docs/operations-module-plan.md`](operations-module-plan.md) (the precedent for "new modules in this workspace, behind RBAC") · [`docs/reviews/well-operations-console-plan.md`](well-operations-console-plan.md) (the mock-up style used here)

> **Status.** This is a plan and a set of rendered mock-ups. No product code, schema, migration, page or test was changed to produce it. The six figures are **rendered interface mock-ups** (Pillow, the app's own light-mode tokens, the bundled Inter and IBM Plex Mono), not screenshots of a running build. Regenerate them with `python3 docs/reviews/backdated-records-figures/_generate_mockups.py`.

| Figure | Page it defines | What you should look at first |
| --- | --- | --- |
| [01 · overview.png](backdated-records-figures/01-overview.png) | **The module landing** — the dataset library | KPI strip, the dataset list, and the footnote: history never enters the live registers |
| [02 · designer.png](backdated-records-figures/02-designer.png) | **Dataset designer** — your custom table and its columns | 16 pre-filled columns from the starter template, types, required/visible dots, the "links to Wells" chip |
| [03 · import.png](backdated-records-figures/03-import.png) | **Upload** — map headers, validate, commit | The auto-matched mapping arrows, the 4,798 / 14 validation split, the four import modes |
| [04 · grid.png](backdated-records-figures/04-grid.png) | **The data grid** — filters, search, pagination, drill-through | Filter chips, the row-detail rail with provenance, the link chips in the Well column |
| [05 · report.png](backdated-records-figures/05-report.png) | **Report Builder** — a dataset as a first-class source | "Backdated Records" in the source list, RELATED columns through the linked well, plan-vs-actual chart and totals |
| [06 · architecture.png](backdated-records-figures/06-architecture.png) | **How it fits together** and the three well strategies | The pipeline, why rows are JSON, and the recommended well option in the middle |

---

## 1. Your words, restated as a contract

| # | What you said | What it becomes |
| --- | --- | --- |
| **R1** | "Backdated records for rigs, blocks, wells — planned days, actual days, planned costs clubbed services + consumables + tangibles, actual costs, NPT & UPA days and costs." | A **generic typed dataset**, plus a **starter template** ("Well summary — planned vs actual") pre-filled with exactly these 16 columns. The module never hard-codes this shape; the template just gets you started in one click. |
| **R2** | "I don't have all the data where the application currently captures." | Columns are **optional unless you mark them required**; missing values are blanks, not errors. You define the schema from the data you actually have. |
| **R3** | "Create customized table and its columns, name it and upload the data." | **Dataset = a named custom table.** A four-step designer (Details → Columns → Links & keys → Review) defines name, columns, types and links; xlsx/csv upload fills it. |
| **R4** | "Drill through, filters, advanced search, pagination." | The grid ships with quick search, an advanced filter builder (column · operator · value · AND/OR), sortable columns, server-side pagination, a row **detail rail** (drill-through), entity chips (click a well → all its rows) and CSV/XLSX/PDF export. Feature matrix in §5.4. |
| **R5** | "In future, we can correlate those data with the current data using report builder for reporting and visuals." | Every active dataset becomes a **first-class Report Builder source** with typed columns, filters, grouping, aggregates, matrix reports and charts — and its link columns become **declared joins to live Wells/Rigs/Blocks**, so one report can show backdated and live facts together. §5.5. |
| **R6** | "I cannot create the wells separately… too many wells. Better to upload without creation of wells. Or if we need to create the wells, I don't want it to be confused with the current modules." | **No well is ever created by uploading.** `well_name` stays your own text; an optional *match* links a row to a well that already exists. Three strategies compared in §4 — the recommended one creates nothing. |
| **R7** | "Complete flexibility and at the same time structured and robust." | Typed columns, validation on every write, immutable keys after first import, batch records, RBAC per action, tenant scoping on every query, audit on every change, two-step delete, row/storage caps. |
| **R8** | "Explain in detail with some example images. Once I review, then we can proceed." | This document + six figures. **No code, schema or configuration has been changed.** |

---

## 2. What the code does today, measured

Every claim below was read from this checkout; the line numbers are where the behaviour lives.

| # | Fact | Where | Consequence for this plan |
| --- | --- | --- | --- |
| 1 | **The application database role cannot create tables.** `wellcosting_app` gets `USAGE` on `public` only; `CREATE` belongs to `wellcosting_migrator`, and "the schema stays owned by Alembic". | `scripts/postgres-init-roles.sh:31-35`, README "API and policy" | A plan that generates a physical table per user dataset at runtime would need to weaken the security baseline. It is compared honestly in §3 and rejected. |
| 2 | **The Report Builder designs against a catalogue discovered from the live database** — reflected tables, readable names, coarse types, and one declared foreign-key hop, re-validated on every save *and* every run. | `backend/app/services/report_catalog.py` (`build_catalog`, `_relations_for`, `MAX_RELATIONS = 8`, `MAX_TABLES = 200`) | A new table with `organization_id` becomes reportable by adding one prefix mapping — but a JSON row store needs one small engine extension to expose *typed columns* (§5.5). |
| 3 | **The engine builds SQL by indexing the physical table**: `base.table.c[ref.column_name]` for data columns, `base.table.c[relation.key_column]` for joins, with date-range push-down on real date columns. | `backend/app/services/report_engine.py:838-896` | This is the exact seam for the extension: one `column_expr(name)` accessor that returns either the physical column or a typed JSON extraction. Everything else (filters, grouping, aggregates, totals) already works on column expressions. |
| 4 | **Import precedent exists**: `ImportDialog` gives file → row preview → row-level errors → commit, with template download and secret scrubbing; `parseImportFile` accepts `.xlsx`/`.csv` only (legacy `.xls` refused, zip preflighted). | `frontend/src/components/ImportDialog.tsx`, `frontend/src/lib/export.ts:168-175` | The upload flow reuses this toolkit; what is *new* is the header→column **mapping** step, because the columns are user-defined. |
| 5 | **The grid precedent exists**: the shared `DataTable` provides quick search, advanced/date filters, column visibility control and CSV/XLSX/PDF export; registers elsewhere are proven UI. | `frontend/src/components/DataTable.tsx` | The dataset grid extends this language with server-side paging and a detail rail rather than inventing a new one. |
| 6 | **Wells are identified by `well_code`, not `well_name`.** Uniqueness is `(organization_id, well_code)`; `well_name` is a free 200-char label. Rigs and blocks follow the same code/name split. | `backend/app/models/rig_well.py:122,140,158` and the `Well` class | Matching history to live wells must prefer `well_code`, treat duplicate names as **ambiguous, never guessed**, and store the resolved `well_id` on the row so reports join on an id, not on text. |
| 7 | **Tables are grouped and gated by prefix**: `MODULE_GROUPS` maps a table prefix to a module label, and `TABLE_ACCESS_POLICY` maps that label to the capability that may see it. | `backend/app/services/database_browser.py:53-77` | Adding `("custom_dataset", "Backdated Records")` + one policy line makes the new tables browsable and reportable under `custom-data:read` — the same two-line integration the operations plan relied on. |
| 8 | **The platform conventions are already defined**: two-step soft delete with a Deleted Entries view, `resource:action` capabilities seeded per tenant, audit on every write, workspace-scoped queries, storage quotas, whole-database backup. | record-template service docstring, `services/provisioning.py`, `services/audit.py`, `services/storage_quota.py` | The module inherits all of them; nothing here is reinvented. |
| 9 | **Navigation and routing are data-driven lists**: one nav array in `Layout.tsx`, one route tree in `App.tsx`. | `frontend/src/components/Layout.tsx:35-124`, `frontend/src/App.tsx:135+` | A new module = one nav group + six routes + a guard on the new capability set. |
| 10 | **Visuals already drill**: a chart click drills into the well it drew (`make chart-drill-check`), and Custom Reports render any definition the engine can run. | README "Quality and structure" | Once datasets are catalogue sources, charts over backdated data come for free; the last mile (chart → dataset row) is Phase 3. |

---

## 3. Storage: three options, compared honestly

The question: where do user-defined columns and their rows physically live?

| | **A · JSON row store (recommended)** | **B · Typed EAV rows** | **C · Runtime physical tables** |
| --- | --- | --- | --- |
| Shape | One `custom_dataset_rows` table; column *definitions* are typed rows; each row's *values* are one JSON document keyed by column key | `values(dataset, row, column, text/num/date/bool)` — one row per cell | `CREATE TABLE cd_<id> (…user columns…)` per dataset |
| Respects the DML-only app role | **Yes** — pure DML | Yes | **No** — needs `CREATE`, weakens `postgres-init-roles.sh` and the cyber baseline |
| Report Builder fit | Needs the `column_expr` extension (§5.5) — a contained, testable change | Worst: every grid/report query pivots cells; catalogue shows `value_text` not your columns | Perfect out of the box — **the reason it is tempting** |
| Renames / add-column | Rename of a *label* is metadata only; adding a column is one INSERT (old rows read blank); key changes are a guarded rewrite | Same | DDL again — the reason it fails |
| Query performance | `WHERE dataset_id = ?` narrows to one tenant-bounded set; fine to the caps below. No expression indexes without DDL — accepted, and re-visitable via an Alembic migration if a dataset ever grows past the envelope | Heavy joins/pivots on every page | Best |
| Database Browser | The `data` JSON column shows as one text column — diagnostics only; the module's own grid is the real viewer | Noisy | Perfect |
| **Verdict** | **Recommended.** Column *definitions* stay column-wise and typed (the repo's "never a JSON blob" rule is about definitions and audit), while row *values* — the part only the user defines — are JSON. That is exactly what makes user-defined tables possible without touching the security boundary. | Rejected: complexity buys nothing at this volume. | Rejected for now: it buys report integration for free at the cost of the security baseline. Reopen only if you decide to change that baseline deliberately (§11, decision not on the table). |

Dialect note: SQLAlchemy's `JSON` type plus `NULLIF(data->>'key','')`-style extraction and `CAST` are written to run on **PostgreSQL in production and SQLite in local smoke tests**; the suite runs against both (the repo already runs pytest under `TEST_DATABASE_URL` for PG-only behaviour).

---

## 4. The well question — three strategies

This is decision you asked about directly. Figure [06](backdated-records-figures/06-architecture.png) shows all three.

### Option 1 — Create the wells in Rig & wells *(rejected)*
Bulk-creating hundreds of history wells would make correlation trivial (real FKs everywhere), but:
- every well register, dashboard, selector and lifecycle ladder would immediately contain wells that are **not operationally real** — precisely the confusion you said you want to avoid;
- every existing query that means "live wells" (`Rig & Well`, AFE, daily cost, operations) would have to be taught a filter — 28+ files already touch `Well`, and one missed filter leaks history into operations;
- the well status ladders (`upcoming → active → …`) have no honest state for "a well drilled in 2016 that this workspace never operated".

### Option 2 — Plain text only, never link *(rejected as the end state)*
Zero risk, zero creation — but then **no join path exists** between your history and the live `wells` table, and R5 (correlate with current data in the Report Builder) becomes manual spreadsheet work outside the product. Fine as a Phase-1 fallback, insufficient as the answer.

### Option 3 — No creation, optional match *(recommended)*
1. `well_name` (and `rig_name`, `block_name`) remain **your text** in your dataset. Nothing is written to Rig & Well — ever.
2. The module keeps an **entity index**: the distinct values of a column declared as a link, with row counts and match status.
3. **Auto-match** resolves a value to an existing master row — preferring `well_code` (case-insensitive, unique), then `well_name` **only when unambiguous** in the workspace. Ambiguous or unknown values are flagged, never guessed.
4. You can **match manually** per value (or leave unmatched) from the entity index; matches are stored once per value and denormalised onto rows as `well_id` / `rig_id` / `block_id` foreign keys.
5. Reports **outer-join through those keys** (one declared hop the engine already supports), so linked rows gain live Well facts — block, rig, status — while unlinked rows still report their own columns. Figure [05](backdated-records-figures/05-report.png) shows exactly this, including the "(not linked)" row.
6. From a row's detail rail, **"Open well in Rig & wells"** appears only when the row is matched — a cross-module drill that shows you the live record without history ever being stored there.

Nothing in this option touches `wells`, `rigs` or `blocks` except a `SELECT` for matching. If one day a history well becomes a real project in your operations, you create it the normal way and the match links the two — history and live data join up **after the fact**, with no duplication.

---

## 5. The recommended design

### 5.1 Data model — five new tables (one Alembic migration)

All five carry `organization_id` (tenant scope is then enforced by the existing browser/catalogue machinery automatically) and the standard audit columns.

**`custom_datasets`** — the named custom table
| Column | Notes |
| --- | --- |
| `id`, `organization_id` | uuid PK, FK |
| `name`, `name_key` | display name; normalised key, unique per workspace |
| `slug` | url/report key, **immutable** (e.g. `well-summary-2015-2024`) — reports reference `cd:<slug>` so renames never break a report |
| `description`, `status` | `draft → active → archived` |
| `schema_version` | increments on schema change; every import records the version it wrote |
| `row_count` | maintained counter for KPIs and caps |
| `is_deleted`, `deleted_at`, `created_by`, `updated_by`, `created_at`, `updated_at` | two-step delete lifecycle |

**`custom_dataset_columns`** — column-wise, typed (never a blob)
| Column | Notes |
| --- | --- |
| `dataset_id`, `organization_id`, `position` | order in the grid and designer |
| `key` | snake_case, unique per dataset, **immutable after first import** (labels stay editable) |
| `label`, `help_text` | what the user sees |
| `data_type` | `text · number · date · datetime · boolean · select` |
| `required`, `is_key` | validation + the key column(s) for update-by-key re-imports |
| `options` | one value per line for `select` |
| `decimals`, `prefix`, `suffix`, `width` | formatting |
| `default_visible`, `filterable`, `sortable`, `agg_hint` | grid/report behaviour per column |
| `link_target` | `'' · wells · rigs · blocks` — declares this text column as a link (§4) |

**`custom_dataset_rows`** — the data
| Column | Notes |
| --- | --- |
| `id`, `organization_id`, `dataset_id`, `row_no` | indexed `(dataset_id, row_no)` |
| `data` | JSON/JSONB: `{column_key: value}` — values validated per type before write |
| `well_id`, `rig_id`, `block_id` | nullable FKs (`RESTRICT`) — the denormalised match from §4; **these are what the Report Builder joins on** |
| `import_batch_id` | provenance for the drill-through rail |
| `is_deleted`, audit columns | row-level removal is soft and audited |

**`custom_dataset_links`** — the entity index (one row per distinct link value)
`dataset_id, column_key, value, target_type, target_id, match_status ('auto'|'manual'|'ambiguous'|'unmatched'), matched_by, matched_at` — unique `(dataset_id, column_key, value)`. Re-imports and manual matches update this table and re-denormalise onto rows in one transaction.

**`custom_dataset_imports`** — batch records
`dataset_id, mode, file_name, file_size, file_sha256, status ('preview'|'committed'|'failed'|'rolled_back'), total_rows, imported_rows, skipped_rows, mapping + error snapshots (JSON — the one legitimate serialised place, with precedent in `report_definition_versions`), created_by, committed_at`.

### 5.2 Lifecycle and schema rules (the "structured and robust" part)

- **Draft → Active → Archived.** A draft has no rows; the schema is freely editable. The **first import activates** the dataset and freezes column `key`s and `data_type`s (a type change would silently reinterpret uploaded numbers). Labels, order, visibility, formats and *new* columns remain editable for ever — old rows simply show new columns blank (a JSON strength).
- **Adding a column** is one INSERT + `schema_version += 1`. **Deleting a column** is refused while it holds data unless you confirm a destructive purge of that field only.
- **Two-step delete** for datasets (soft → Deleted Entries → permanent), matching the platform convention; restore refuses if the name is taken.
- **Caps (defaults, configurable):** 60 columns per dataset · 250,000 rows per dataset · 50,000 rows per commit · workspace storage counted through the existing quota service.

### 5.3 Upload pipeline

```
pick file (.xlsx/.csv, zip-preflighted)            → parseImportFile (existing)
 → map headers → columns (auto by name/alias; manual override; ignore option)
  → validate every cell (type, required, key uniqueness, link values)
  → preview: valid / errors / duplicates counts + per-cell errors + "download error rows CSV"
  → choose mode: Append | Update by key | Upsert | Replace all (two-step confirmed)
  → one transaction: batch record → rows → link matching → row_count
  → batch is reviewable forever under Import history (mapping, counts, skipped rows)
```

- **Error policy** (yours per import): *import valid rows and report skipped* (default; skipped rows land in the batch log) or *block until the file is fixed*.
- **Idempotency:** the file hash is recorded; re-committing the identical file in `append` mode warns before doubling rows.
- Dates accept ISO plus the common `DD/MM/YYYY`/`MM/DD/YYYY` patterns chosen once per dataset in the mapping step (shown in figure 03), so ambiguity is resolved explicitly, not guessed per cell.

### 5.4 Grid feature matrix (figure 04)

| Requirement | How it ships |
| --- | --- |
| Pagination | Server-side: page, page-size (25/50/100), total count — 48k rows never reach the browser at once |
| Quick search | One box across all `filterable` columns (text as text, numbers/dates parsed per type) |
| Advanced search / filters | Filter builder: column · operator (eq/ne/gt/gte/lt/lte/contains/in/between/is blank…) · value, AND/OR groups, shown as removable chips; date-range shortcuts |
| Sorting | Any `sortable` column, multi-column, server-side |
| Columns control | Visibility, order and width per user (mirrors `DataTable`'s columns control) |
| Drill-through | Row click → **detail rail**: every column, provenance (batch, file, user, mode), audit trail, and *Open well / Open rig* when matched |
| Entity drill | Click a link chip → grid filtered to that entity across the dataset; entity index page lists every value with counts and match status |
| Manual editing | Detail rail form: edit any cell (typed, validated, audited); add a row; soft-delete a row |
| Export | CSV / XLSX / PDF of the current filtered view (existing export toolkit) |
| Visuals | Per-dataset mini-charts (e.g. plan vs actual bars) on the overview; rich visuals live in the Report Builder (R5) |

### 5.5 Report Builder integration (the correlation engine — figure 05)

1. **Catalogue:** after the physical loop in `build_catalog`, each `active` dataset contributes one **virtual source** keyed `cd:<slug>`, labelled with the dataset name, grouped under *Backdated Records*.
2. **Typed columns:** each dataset column becomes a catalogue column whose SQL expression is `CAST(NULLIF(data->>'key','') AS <type>)` — validated types mean the cast can never fail on imported data.
3. **Seam:** `TableInfo` gains `column_expr(name)`; `report_engine` uses it for selection, filtering, date push-down and ordering instead of `base.table.c[...]` (§2, fact 3). Existing sources return the physical column unchanged — **zero behaviour change for the 134 existing tables**, which the regression suite proves.
4. **Relations for free:** the physical `well_id/rig_id/block_id` FKs on `custom_dataset_rows` are discovered by the existing `_relations_for`, so `RELATED` columns (Well name, block, status…) work through the machinery that already exists — one hop, tenant-scoped outer join, ambiguity impossible because we join on ids.
5. **Everything downstream is inherited:** filters, runtime filters, date ranges, grouping/buckets, SUM/AVG/COUNT, matrix reports, totals, sharing grants, run history, PDF export, chart rendering and chart-click drill.
6. **What is explicitly *not* in v1:** joining **backdated columns onto a live-well-based report** (the reverse direction) and two-hop chains (`dataset → well → daily cost`) need relation *paths*, not single hops. That is Phase 3 (§9), scoped separately and honestly.

### 5.6 Permissions, audit, visibility

- New capability namespace: `custom-data:read · create · update · delete · import · export · restore · permanent-delete` — seeded in `provisioning.py`, added to role templates, guarding nav, API and exports.
- Database Browser: two lines — `MODULE_GROUPS += ("custom_dataset", "Backdated Records")`, `TABLE_ACCESS_POLICY["Backdated Records"] = "custom-data:read"` — give the read-only tenant-scoped browser view and the Power BI CSV path for free.
- Audit actions: `custom-data:dataset.create/update/delete/restore/purge`, `schema.update`, `import.commit`, `row.update/delete`, `link.match`.
- The dataset grid never bypasses RBAC: a user with `custom-data:read` only sees datasets; report access additionally requires the Report Builder capability, as today.

---

## 6. API surface (v1)

| Method & path | Purpose |
| --- | --- |
| `GET/POST /api/v1/custom-data/datasets` | list (search/status filters) · create (optionally from starter template) |
| `GET/PATCH/DELETE /api/v1/custom-data/datasets/{id}` | read · edit metadata · soft-delete |
| `PUT /api/v1/custom-data/datasets/{id}/schema` | atomic column-set replace while draft; guarded add/relabel once active |
| `GET/POST /api/v1/custom-data/datasets/{id}/rows` | server-paged query (sort/filter/search) · manual row add |
| `GET/PATCH/DELETE /api/v1/custom-data/datasets/{id}/rows/{row_id}` | detail · edit · soft-delete |
| `POST /api/v1/custom-data/datasets/{id}/imports/preview` | multipart upload → mapping suggestions + validation preview |
| `POST /api/v1/custom-data/imports/{id}/commit` | mode + error policy → transactional write |
| `GET /api/v1/custom-data/imports` · `GET …/{id}` | import history incl. skipped-row CSV |
| `GET /api/v1/custom-data/datasets/{id}/entities?column=…` | entity index (values, counts, match status) |
| `POST /api/v1/custom-data/datasets/{id}/entities/match` | run auto-match / set a manual target (audited) |
| `GET /api/v1/custom-data/datasets/{id}/export?format=csv|xlsx|pdf` | filtered export |
| `GET /api/v1/custom-data/templates` | starter template catalogue |
| `GET /api/v1/custom-data/overview` | KPI strip for figure 01 |

---

## 7. Where the code would live

**Backend** — `app/models/custom_data.py` · `app/schemas/custom_data.py` · `app/services/custom_data.py` (+ `custom_data_import.py` if it grows) · `app/api/custom_data.py` · one Alembic revision · targeted edits in `services/report_catalog.py`, `services/report_engine.py`, `services/database_browser.py`, `services/provisioning.py`, `services/role_templates.py`.

**Frontend** — pages `CustomDataOverview.tsx`, `CustomDataGrid.tsx`, `CustomDataDesigner.tsx`, `CustomDataImportReview.tsx`, `CustomDataImports.tsx`, `CustomDataDeleted.tsx`; components under `components/custom-data/` (column builder, mapping step, filter builder, detail rail, entity index); nav group **"Backdated records"** inserted immediately before *Reports* in `Layout.tsx`; routes + guards in `App.tsx`.

**Checks** — `cd backend && ../.venv/bin/python -m pytest -q` (new service/API/catalogue tests, including a regression run proving existing report definitions are untouched), `cd frontend && npm run build`, `make ui-check` for the new pages, and a new `make custom-data-check` in the spirit of `catalogue-check` (designer rules, key-immutable enforcement, mapping validation, link matching, both themes).

---

## 8. Phases

| Phase | Scope | Why it is cut here |
| --- | --- | --- |
| **P1 — The module** (migration, designer, starter templates, upload with mapping/validation/batches, grid with search/filters/sort/pagination/detail rail/manual edits, entity matching, exports, RBAC, audit, Deleted Entries, checks) | You can **put all your backdated data into the database**, correctly typed, audited, tenant-safe. | End-to-end value without touching the report engine. |
| **P2 — The reporting windows** (virtual catalogue sources + `column_expr` engine seam, Report Builder grouping/preview, Database Browser integration, report → dataset drill, Power BI CSV path) | R5 lands: **correlate backdated with current** in reports and visuals. | Isolates the one delicate engine change behind P1's stable data. |
| **P3 — Deep correlation & polish** (two-hop relation paths: dataset → well → live daily cost; reverse aggregates onto well-based reports; chart-click into dataset rows; saved grid views; rolling/scheduled re-import; adopt-a-well; back-link panel on the live Well page) | The extras, each independently valuable, none blocking the core. | Keeps v1 honest about what single-hop joins can and cannot do. |

Indicative sizing for planning only: P1 ≈ 3–4 weeks · P2 ≈ 1.5–2 weeks · P3 ≈ 2 weeks, single developer, reviewed at each phase gate.

---

## 9. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| `report_engine` has more `base.table.c[...]` uses than the three obvious ones | One audit pass grepping every use, route through `column_expr`, and the existing report regression tests + new virtual-source tests run in the same PR |
| JSON extraction slower than physical columns at the cap | `dataset_id` index bounds every query to one tenant slice; caps keep the envelope small; if a dataset ever outgrows it, an *expression index via Alembic* (not runtime DDL) is an available, deliberate follow-up |
| SQLite vs PostgreSQL JSON differences | Portable constructs only (`NULLIF`, `CAST`, SQLAlchemy `JSON`), suite runs on both; PG-only behaviour caught by `TEST_DATABASE_URL` as the repo already does |
| Users expect two-hop correlation on day one | Stated plainly in the UI (figure 05's Phase-2 note) and in this plan; P3 sizes it before promising it |
| Matching wrong well on duplicate names | Prefer `well_code`; name matches only when unique; ambiguous → flagged for a human; matches are per-value, visible, editable and audited |
| Schema drift / reinterpretation | Key + type freeze after first import; every schema change bumps `schema_version` and is audited |
| History leaking into live modules | Nothing is written outside the five tables — structurally impossible, not a filter convention |
| Large file uploads | Row-per-commit cap, preflight, zip limits already enforced by `parseImportFile`, quota counting |

---

## 10. What I need from you before implementation

1. **The well strategy** — confirm Option 3 (no creation, optional match) — the question below.
2. **Module name** — "Backdated records" is my proposal for the nav label; it is a one-line change if you prefer "Historical data", "Data studio", or similar.
3. **Phase gate** — confirm P1 → P2 sequencing (report integration right after the module) so R5 lands early.
4. **Starter templates** — confirm the first three: *Well summary (planned vs actual)*, *NPT & UPA history*, *Rig availability history* — or send me one real workbook and I will shape the first template to its headers.
