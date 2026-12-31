# Backdated Records — Power BI readiness

Backdated Records datasets can feed a BI tool through a **documented flat
projection** exposed as an authenticated, tenant-scoped API. There is **no
live Power BI connection, no embedded credential and no service-principal
secret** in this design: Power BI (or any HTTP client) refreshes by calling
the extract endpoints with a normal signed-in user's token, so workspace
isolation and dataset grants are enforced by the same checks as the grid.

## Publication from API 0.52.0

The dictionary remains available for review. Extraction requires an active dataset with its current schema published. Existing drafts require explicit approval before their first extract. Use **Backdated records → Design → Publish for reporting**. The API requires dataset write access, `custom-data:export` and `custom-data:publish-reporting`. The designer page also requires `custom-data:update`.

Send `PUT /api/v1/custom-data/datasets/{dataset_id}/reporting/publication` with `{"publish":true,"expected_schema_version":2}` using the actual version from the dictionary. Send false to withdraw. Archiving, soft deletion and design saves withdraw publication. Restoring or reactivating does not republish. Treat HTTP 409 on an unpublished extract as a signal to suspend refresh and review the current contract. Existing grid exports and Report Builder retain their own access checks.

## The flat projection

One projected row = one logical record (one dataset row). Columns are stable
**machine keys** — display renames never break a downstream model. Every row
carries these system fields first:

| Field | Meaning |
| --- | --- |
| `dataset_id`, `dataset_slug` | The dataset the row belongs to |
| `row_id`, `row_no` | Stable row identity (UUID) and its 1-based display number |
| `schema_version` | The schema version the row was last written under |
| `business_key` | The normalized length-delimited business key, when the dataset has key columns |
| `record_date` | The designated business-date column's value (ISO date), when one is designated |
| `well_id`, `rig_id`, `block_id` | Matched master ids (null when unmatched — the raw text value is still present in its own column) |
| `revision` | Optimistic-concurrency revision, bumped on every edit |
| `created_at`, `updated_at` | UTC ISO timestamps; `updated_at` is the incremental-refresh clock |
| `is_deleted` | Tombstone flag (only present with `include_deleted=true`) |

…followed by one field per dataset column, keyed by the column's machine
key. Values are typed: exact decimals arrive as JSON numbers when a float
holds them exactly and as decimal **strings** otherwise; dates are ISO;
booleans are true/false; missing values are preserved as null. Empty is
never conflated with zero or false.

## Endpoints

Both sit under the existing `/api/v1/custom-data` route family and require
the `custom-data:export` permission plus read access to the dataset
(restricted datasets need a read/write grant — the designer sees the same
404 as everyone else).

- `GET /datasets/{dataset_id}/reporting/dictionary` — the data dictionary:
  dataset identity, schema version, reporting status, and per-field
  `key, label, data_type, semantic, unit, currency, required, nullable,
  is_key, is_record_date, link_target, agg_hint, decimals, position`.
- `GET /datasets/{dataset_id}/reporting/extract?since=&cursor=&through=&limit=&include_deleted=`
  — one bounded page of the projection (default 1,000 rows, hard cap 5,000).

## Incremental refresh protocol

Rows are ordered deterministically by `(updated_at, row_id)`. A refresh:

1. Calls the extract with the previous page's `next_since` + `next_cursor`
   (both empty for a full refresh).
2. Upserts returned rows by `row_id`. Keep the first response’s UTC `through` value on subsequent requests in this refresh. URL-encode the timestamp, including any plus sign. Omit it on the first page of the next refresh. Use the same deletion option across all pages. Check the schema version on each page and restart if it changes.
3. Repeats while `has_more` is true, then stores the last `next_since` /
   `next_cursor` pair as the high-water mark.

The upper bound limits the refresh window. It does not preserve past row versions. An edit made after the cutoff can move a pending row into the next refresh. For a point-in-time reconciliation, pause writes or use a verified database snapshot.

Backdated inserts are discoverable because `updated_at` is the change clock,
not the business date: a 2016 spud imported today still surfaces, in order,
on the next incremental pass. Deletes are applied from tombstones:
`include_deleted=true` includes soft-deleted rows with `is_deleted=true`
(and their last values), so a refresh can remove them from the model.
Revoking a dataset grant revokes the extract (404) — access changes are
never cached downstream by us, and consumers should treat a 404 as
"remove this dataset from the model".

## Bounds and integrity

- Pages are capped (`limit` ≤ 5,000). Oversized datasets are **segmented**
  through `has_more`, never silently truncated.
- Counts reconcile cheaply: the dictionary's dataset plus the grid's
  `row_count` (system fields on every page) let a consumer assert
  completeness per refresh.
- Decimal totals per currency must be computed from the exact string values
  where present; never sum across currencies or incompatible units (the
  dictionary carries `unit`/`currency` per field for exactly this reason).

## Breaking changes

Schema versions are monotonic. A consumer should pin expectations to
`schema_version` from the dictionary: label-only changes keep field keys
stable; type/key/unit changes are breaking and bump the major narrative in
the dictionary's `published_schema_version` lineage. The full-refresh
fallback (empty `since`) always works against any version.

## Deferred (deliberately)

A dedicated least-privileged BI identity, a database view, and push/direct
connectors are future work. The contract above is the one they would serve;
nothing here exposes raw tables, cells, or production credentials.
