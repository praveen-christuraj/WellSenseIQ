# Operator runbook — apply, verify, roll back, restore (Revision 3.1)

Audience: the operator who will take this branch from review to the deployment
stack. Scope: the database change only (`b41f7c9d2e63`), its forward repair, its
verification queries and its rollback. Nothing here changes PostgreSQL, compose,
volumes or deployment settings.

**Status of this revision: HOLD.** Do not apply it to production on the strength of
this branch alone. Eleven rows of `results.csv` are Blocked on the PostgreSQL 18.6
harness (`PG18.6-HARNESS.md`), 46 are Open and 18 are In progress; see
`CHANGE-REPORT.md` for the exact list.

## 1. Pre-flight

1. Confirm the target server: `SHOW server_version_num;` must return `180006`.
2. Confirm the application is stopped or in maintenance mode for the migration
   window: the forward repair writes to `well_drilling_paths`,
   `well_section_instances`, `wellbore_mapping_batches` and `well_sections`.
3. Confirm the current revision:
   `cd backend && alembic current` → expect `d1e2f3a4b5c6` (or older).
4. Take a **fresh logical backup** of the database and store it outside the
   volume:
   ```bash
   pg_dump --format=custom --file=r311-pre-$(date +%Y%m%dT%H%M%S).dump "$DATABASE_URL"
   ```
5. Record `alembic heads` and the row counts you are about to change:
   ```sql
   SELECT count(*) FROM wells WHERE drilling_is_deleted IS NOT TRUE;
   SELECT count(*) FROM well_sections WHERE scope = 'drilling';
   SELECT count(*) FROM well_drilling_paths;
   SELECT count(*) FROM well_section_instances;
   ```

## 2. Dry run (writes nothing)

1. `alembic upgrade --sql head > r311-preview.sql` and read the emitted DDL. The
   migration is inspection-guarded: it only adds what is missing.
2. In a scratch copy of the production dump, run the mapping preview through the
   API (`GET /api/v1/drilling-paths/mapping/preview`, role `rig-well:read`). The
   response lists every well, its proposed path, the configured sections without an
   occurrence, a confidence and an exception reason. Wells with a deleted or
   purged drilling scope, or with no configured sections, are listed as exceptions
   and are never remapped.
3. Review the exceptions with the drilling engineer. A mapping exception is a
   decision, not a defect: it is the well whose history cannot be inferred.

## 3. Apply

```bash
cd backend
alembic upgrade head          # applies b41f7c9d2e63, including the forward repair
alembic current               # expect b41f7c9d2e63
```

The repair records itself in `wellbore_mapping_batches` (mode `applied`, status
`completed`, `wells_examined`, `paths_created`, `instances_created`, `exceptions`).
Re-running `alembic upgrade head` is a no-op, and
`POST /api/v1/drilling-paths/mapping/apply` is idempotent: a second run creates no
path and no occurrence.

## 4. Verify

```sql
-- one head, no duplicate defaults
SELECT well_id, path_type, count(*) FROM well_drilling_paths
 GROUP BY well_id, path_type HAVING count(*) > 1;          -- expect 0 rows
-- every configured drilling row names one occurrence
SELECT count(*) FROM well_sections
 WHERE scope = 'drilling' AND instance_id IS NULL;         -- expect 0 rows
-- occurrence references resolve and are never shared
SELECT instance_id, count(*) FROM well_sections
 WHERE scope = 'drilling' GROUP BY instance_id HAVING count(*) > 1;  -- expect 0
-- inherited scope columns now exist and are populated for new rows
SELECT count(*) FROM afe_sow_service_scope_rates WHERE plan_side IS NULL;  -- 0
-- evidence provenance survives
SELECT count(*) FROM well_drilled_intervals WHERE verified_at IS NOT NULL;
```

Then run the read-only smoke: open one well's path tree, one path's metreage
rollup (numbers frozen before the migration must be identical to the figures the
same user saw yesterday) and one daily cost sheet. Any difference in a frozen
figure is a stop signal.

## 5. Roll back

**Preferred, before any new revision or evidence is authored after the migration:**
```bash
cd backend
alembic downgrade -1     # b41f7c9d2e63 -> d1e2f3a4b5c6
```
The downgrade drops the mapping ledger, the occurrence columns it added to plan
revisions, the evidence-provenance columns and their constraints. It does **not**
delete paths, occurrences or intervals created by the forward repair; a rollback of
the *data* is a restore, not a downgrade.

**After the workspace has accepted new drilling work:**
```bash
pg_restore --clean --if-exists --dbname="$DATABASE_URL" r311-pre-<timestamp>.dump
alembic current          # expect d1e2f3a4b5c6 or older, matching the dump
```
Restoring is the only correct rollback once data was authored on the new schema.

**Never** hand-edit `alembic_version`, and never drop `well_section_instances` to
"clean up": the WB numbers are the permanent identity of the wellbore history.

## 6. Restore drill (must be rehearsed before release)

1. Restore the pre-change dump into a **separate disposable** database.
2. `alembic upgrade head` on that copy and repeat every query in section 4.
3. Compare frozen plan targets, approved metreage and certified cost totals with
   the live snapshot taken in section 1. The drill is complete only when every
   frozen figure is identical.
4. Repeat with an archive produced by the backup feature, not only `pg_dump`, so
   that both archive generations are covered (F28/A45 remain Blocked until this
   is done on the 18.6 fixture).

## 7. Decision record

| Question | Answer for this revision |
| --- | --- |
| Can this be applied to production today? | **No — HOLD.** |
| What blocks it? | PostgreSQL 18.6 execution of the schema/mapping rehearsal (F01/F02/F27), concurrency traces (F29/A43), restore rehearsal (F28/A45), plus the Open commercial/workflow rows F04/F05/F15–F25. |
| Is the database change reversible? | Yes: `alembic downgrade -1` before new work; a restore afterwards. |
| Does it touch infrastructure? | No. No compose, Dockerfile, Dependabot, volume or deployment change. |
