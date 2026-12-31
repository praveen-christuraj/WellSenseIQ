# Stage 3 — Backdated Records rollout

This supersedes the original implementation report and checklist for typed conversion and replacement imports.

## Deployment

1. Take and rehearse restoring a database backup. Test on an isolated PostgreSQL 18 copy first. Stop older writers during deployment. From the backend directory run `alembic upgrade head` before enabling the new API and matching frontend. Revision `e28a3bf7219d` adds two nullable recovery fields. Installations passing through `c8d3e5a71b42` now leave legacy rows on JSON reads. Previously applied revisions do not run again.
2. Run `python -m app.custom_data_backfill --verify-only`. The default is also read-only. Unconverted rows and discrepancies cause a nonzero exit. Diagnostics show up to 50 issues. Narrow to a dataset with `--dataset ID`. Compare flagged values with original source evidence. Never infer digits already lost to float storage. Check duplicate keys, missing options, required fields and deleted records.
3. After review, run `python -m app.custom_data_backfill --apply --dataset ID --batch-size 500` during a write pause. This locks one dataset and checks existing typed rows too. Page size limits reads. A single transaction commits after parity, so a failed dataset starts over on retry. Existing migrated rows are skipped for writes. Investigate any discrepancy before retrying.
4. Repeat verification, compare live and deleted counts, business keys, links, signed totals, representative reports and exports with the backup. Pilot restore before wider rollout. Leave the additive schema in place during rollback. Avoid older writers that could bypass archival protections.

## Import recovery

Use values-only XLSX or CSV with unique headers. Review the mapping, date order and live count. A replacement requires a fresh signed preview, explicit confirmation, matching schema and replacement access. Refresh after 15 minutes or any input or dataset change. Invalid rows block the whole replacement. Other modes default to blocking and may explicitly skip errors.

Import history offers Undo for an unchanged replacement. The server checks dataset write access and import, replace and restore rights. Undo archives the incoming rows and revives the previous live IDs. Previously deleted rows stay deleted. Later edits, schema changes or a subsequent replacement can invalidate recovery. For older imports without recovery metadata or a conflict, reconcile against an isolated backup. Never overwrite newer work by forcing a rollback.
