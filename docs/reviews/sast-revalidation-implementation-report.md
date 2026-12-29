# SAST revalidation implementation report

## Stage 1 — Account recovery, archive ownership and read history

This stage covers seven notes from the [review baseline](wellsenseiq-sast-revalidation-2026-12-28.md). The remaining stages are pending. Source implementation and deployment evidence are tracked separately.

| Note | Implementation | Evidence still needed on the target environment |
|---|---|---|
| 06.1 | Revision `a0e9d447fa21` reconstructs a 36,500-day hold only when the implied start falls within the account lifetime. Each conversion adds an audit entry. Original deadlines remain until explicit unlock. | Compare the historical lock inventory with migration counts. Review unclassified holds manually. |
| 06.2 | Approval and redemption check explicit holds and active deadlines exceeding one day or lacking login failures. Normal failed-login lockouts retain the recovery path. | Confirm the historical account classifications on an isolated upgrade copy. |
| 06.3 | Single and bulk locks retire approved codes in the same transaction. Unlock also retires approvals on older holds. The migration expires approvals on held accounts. | Verify on PostgreSQL that concurrent approval and locking serialize on the same account. |
| 11.1 | The read-only inventory reports job and workspace IDs, file identity, path fingerprints and duplicate registrations. It leaves files in place. | Reconcile each legacy path and quarantine uncertain records for operator review. No automatic file moves or deletions. |
| 11.2 | Download checks tenant, job status, path, digest, scope and manifest owner before streaming a private snapshot. Full archives require one workspace. | Confirm historical file ownership, available staging space and approved full archive scope. |
| 18.1 | The migration copies surviving read times into missing first-read fields when consistent with delivery, dismissal and migration time. Unknown reads stay unknown. | Compare old announcement counts with recovered evidence. Review inconsistent historical times separately. |
| 18.2 | Inbox reads and recall use conditional updates. Dismissed copies cannot acquire new receipts. Marking unread retains prior first-read evidence. | Verify concurrent reads and recalls in a PostgreSQL staging environment. |

### Before rollout

1. Use a disposable PostgreSQL 18.6 copy first. Retain an independently verified pre-upgrade backup. Pause scheduled cleanup while reviewing legacy file collisions. Existing retention behavior is outside Stage 1.
2. On the pre-upgrade database with the prior security schema, capture the following read-only counts. Review ambiguous holds with the security administrator. Keep identifiers and detailed evidence out of Git.

```sql
SELECT organization_id,
       count(*) FILTER (WHERE locked_until > now() + interval '1 day') AS long_deadlines,
       count(*) FILTER (WHERE failed_logins = 0 AND locked_until > now()) AS active_without_failures
FROM users WHERE admin_locked_at IS NULL GROUP BY organization_id;

SELECT organization_id, count(*) AS missing_first_read
FROM user_notifications
WHERE first_read_at IS NULL AND read_at IS NOT NULL
GROUP BY organization_id;
```

3. From the backend directory, use the deployment's backup mount and a read-only database account to run `python -m app.backup_inventory`. Review all records flagged `review_required`. Check inventory during a quiet period because the command reads and hashes registered archives. Do not commit the output. Reconcile duplicates before cleanup. A verified identity does not prove restore compatibility.
4. Apply the normal migration process in a maintenance window with old writers stopped. Compare before and after counts, audit entries and remaining ambiguous records. Confirm that the migration chain ends at `a0e9d447fa21`. Allow temporary free space under the backup root for each concurrent download, up to one copy of that archive.
5. If application rollback is needed, retain the recovered facts and expired codes. This data-only revision deliberately leaves them intact on downgrade. Do not restart account recovery or legacy downloads under older code without accounting for the missing safeguards.

### Local verification

Seven new targeted regression cases passed on disposable SQLite databases. Five cover recovery and lock transitions, one covers withdrawn notifications and one covers archive identity and inventory. A separate migration fixture ran the upgrade twice and verified the audit count, hold classification, approval expiry and preserved read timestamps. Alembic reported one head. No production data, full test suite or GitHub checks were used.

## Stage 2 — Restore safety, retention and file handling

This stage covers eight notes. It adds no database migration and leaves PostgreSQL, Compose, ports and scheduled backup creation unchanged.

| Note | Source change | Release verification |
|---|---|---|
| 09.1 | Before deletion, inspect foreign keys from surviving records, including other workspaces and excluded tables. Block replacement if a protected record references an affected parent. | Use a clone with newer mud settlement sources referencing archived reconciliations. Dry run and execution must both refuse and retain those sources. |
| 09.2 | Recompute the tables absent from the archive and compare with the stored validation details. Both validation and execution read private, checksum-verified snapshots. The UI requires acknowledgement for omitted tables. | Add a table or protected dependent after validation. The restore must stop. Revalidate before retrying. |
| 09.3 | Compare column names in both directions for each archived table. Reject incompatible schemas before replacement, even if a new column is nullable. | Exercise old archives against completion targets, units and readings. Keep the original archive and use a compatible isolated database for historical recovery. |
| 10.1 | The retention minimum uses creation time with a deterministic backup number tie-breaker. Prior manual verification gives no ranking advantage. Holds, outstanding requests and shared legacy locations remain protected. | Compare an older manually verified backup with newer usable jobs. Confirm protection against a live restore request. |
| 10.2 | Preview and apply share the same selection. The UI sends the previewed removal list. A changed list triggers a conflict before deletion. Audit entries record protected jobs. | Compare preview, result and audit job numbers. The scheduler creates backups only. No scheduled deletion was added. |
| 27.1 | Use private exclusive creation, pinned directory handles and no-overwrite publication. Failed jobs cannot claim a conflicting destination. | Verify normal and interrupted publication on the deployment volume. Existing files must survive a naming conflict. |
| 27.2 | Operations page previews now use worker memory with workspace, document, content and page keys. No shared page cache files are read or created. | Allow at most 16 MiB of cached PNG payloads and 64 entries per worker. Entries expire after five minutes on lookup. Larger valid pages render without caching. |
| 27.3 | Settings and readiness probes, upload, download and restore staging use exclusive temporary handles unlinked before writing. | Check that temporary folders are empty after success, cancellation and errors. Verify both plain and compressed downloads and restores. |

### Deployment considerations

- Check the configured backup mount before deploying. Use a POSIX filesystem with real directories, owned by the API service account or root, with no group or public write access. The service needs write access for staging. Review mount permissions first. Avoid recursive permission changes on shared volumes.
- Allow staging space for each concurrent archive operation and for the automatic pre-restore backup. Preserve any historical archives that cannot be verified. Keep legacy path cleanup under operator review.
- Test PostgreSQL 18.6 on a disposable copy during a quiet window. Restore uses nonwaiting write locks on covered tables and their direct dependents. Busy tables can cause a safe refusal. Confirm runtime role privileges, heartbeat behavior and successful rollback before authorizing a live restore.
- Document deletion and purge invalidate local page entries. Each worker independently checks the active document before cache access. Restarted workers start empty. Existing temporary files from older releases are left in place for operator review.
- No production archive has been altered by this implementation. The PostgreSQL staging and deployment checks above remain pending.

### Local verification

Eleven selected backup integration cases passed using temporary SQLite databases and archives. These covered creation and import, restore round trips, workflow task scope and legacy empty sections, compressed and plain files, readiness, legacy downloads, and retention including stale preview rejection. Three isolated restore tests, three filesystem checks and one local preview cache check also passed. The frontend TypeScript and Vite production build succeeded with warnings about large chunks and the existing browser externalization of node:fs/promises in matrixWorkbook.ts. No full suite or GitHub checks were run.
