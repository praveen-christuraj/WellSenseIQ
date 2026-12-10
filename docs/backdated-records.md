# Backdated records

*Backdated records → Overview* brings a legacy well, NPT or rig-availability
workbook into the workspace as a named dataset: its columns are designed in the
product, its rows are uploaded through a mapping and validation preview, and
every value that names a well, rig or block is matched against the records the
workspace already holds. Nothing here ever creates a well, rig or block.

## Access

| Capability | Allows |
| --- | --- |
| `custom-data:read` | Open the module, datasets, grids, rows, entities and import history |
| `custom-data:create` | Create datasets and add rows |
| `custom-data:update` | Edit schema, metadata, row values and manual links |
| `custom-data:delete` | Delete datasets and rows (two-step, restorable) |
| `custom-data:import` | Preview and commit file imports |
| `custom-data:export` | Export rows (CSV/XLSX) and download refused import rows |
| `custom-data:restore` | Restore deleted datasets and rows |
| `custom-data:permanent-delete` | Purge deleted datasets and rows for good |

Migration `e5f7a9c3d1b4` creates the capability records; in an existing
workspace only **owner roles** receive them. New workspaces get them through the
role templates: costing entry roles hold read/create/update/import/export,
reconciliation and cost-controller hold read, operations entry holds
read/import/export and operations read holds read. The capability set is also
in `CAPABILITIES["custom-data"]` (provisioning), and the Database Browser lists
the `Backdated Records` table behind `custom-data:read`.

## The flow

1. **Overview** (`/backdated`) — KPI strip (datasets, rows, matched rows, last
   import), a rows-by-dataset bar, one card per dataset and the starter
   templates: `well_summary` (*Well summary (planned vs actual)*), `npt_upa`
   (*NPT & UPA history*) and `rig_availability` (*Rig availability history*).
2. **Designer** (`…/design`) — label, key, type, required/key/visible flags,
   link target, decimals, affixes, aggregation, filterable/sortable, help text,
   order. A key must be `lowercase_with_underscores` and unique. **Keys and
   data types freeze once the dataset holds rows** — the controls lock and the
   API refuses the change (`the type cannot change while the dataset holds
   rows`); labels, order, help text and new columns stay editable.
3. **Import** (`…/import`) — upload `.csv/.xlsx` → header mapping (each file
   header pointed at a column or ignored), date order (DMY/MDY/ISO, guessed
   when not chosen), mode and problem policy → validation preview (valid rows,
   problem rows with row/column/value/reason, in-file duplicate keys, a sample
   of what will be written, the identical-file warning) → **Commit** writes and
   reports imported/skipped/linked counts plus the refused rows. Nothing is
   written before Commit; `block` policy refuses the whole file (409) instead of
   importing part of it.
4. **Grid** (`…/datasetId`) — server-paged rows (25/50/100), quick search,
   typed filter builder (operators follow the column type), multi-column sort,
   column visibility, a detail rail with provenance (import batch, who touched
   it, matched links) and inline edit/delete/restore, the **entity index**
   (per link column: value, row count, match status, matched-to, re-run
   matching, manual link), live/deleted toggle, and CSV/XLSX (server, audited)
   or PDF (client-side, current view, ≤ 5,000 rows) export of exactly the view
   on screen.
5. **Deleted entries** (`…/deleted`) — soft-deleted rows with a value preview;
   *Restore* brings a row back intact, *Purge* shows the values and asks for
   confirmation before erasing them. Deleting a row never touches the well, rig
   or block it was matched to.

## Import rules

- Modes: **Append** (duplicate keys skipped and reported), **Update by key**
  (only existing keys change; needs a key column), **Upsert**, **Replace**
  (clears the dataset first — confirmed on the page).
- Caps: 50,000 rows per file, 250,000 rows per dataset, first 500 problems kept
  in the snapshot. Booleans accept true/false, yes/no, 1/0; dates follow the
  chosen order.
- The preview validates under the mapping on screen; Commit re-sends the file
  with that mapping (a deliberate contract — the written snapshot belongs to
  exactly what was mapped). The same file SHA-256 as the last committed import
  raises a duplicate warning before anything is written.
- Skipped rows never enter the dataset. Every committed batch is listed under
  *Import history* with its counts, and its refused rows re-download as CSV
  (`GET /datasets/{id}/imports/{batch}/errors.csv`, `custom-data:export`).

## Matching

`POST /datasets/{id}/match` (per link column) indexes every distinct value
against the workspace's wells, rigs or blocks: **code first, then an
unambiguous name**. A value with several matches is *ambiguous* — it waits for
a person; a value with none is *unmatched* and offers **Link** (search and pick
an existing record) or **Leave unmatched**. A manual choice is recorded against
the row with the person who made it. There is no path, anywhere in the module,
that creates a well, rig or block.

## Report Builder

Each dataset appears as a virtual source `cd:<slug>` over
`custom_dataset_rows`, workspace-scoped, in the report group **Backdated
Records**, so a backdated workbook correlates with live data in one report.
Date filters push down to the source, and report rows come back flattened as
`{key: value}`.

## API surface

`GET /api/v1/custom-data/overview`, `/starter-templates`, `/datasets`,
`/datasets/deleted`; `POST/GET/PUT/DELETE /datasets[/{id}]`,
`PUT /datasets/{id}/schema`; `POST /datasets/{id}/rows`,
`PUT/DELETE /datasets/{id}/rows/{rowId}`, `POST …/restore`,
`PUT …/target`; `POST /datasets/{id}/rows/query`;
`POST /datasets/{id}/imports/preview|commit`, `GET /datasets/{id}/imports`,
`GET /datasets/{id}/imports/{batch}/errors.csv`;
`GET /datasets/{id}/entities`, `POST /datasets/{id}/match`;
`GET /datasets/{id}/export/{csv|xlsx}?q=…`. Reads need `custom-data:read`;
schema and rows need update/create; imports need `custom-data:import`;
exports and the errors file need `custom-data:export`; purge needs
`custom-data:permanent-delete`. (Deliberate deltas from the plan: PUT rather
than PATCH, and the commit re-sends the file.)

## Checks

`make custom-data-check` — designer rules (frozen keys and types, duplicate and
bad keys, the never-creates copy), import mapping validation (problems,
sample, keyless mode refusal, both themes), typed filter operators, and the
full manual link flow against mocked endpoints. Backend coverage lives in
`backend/tests/test_custom_data.py`.
