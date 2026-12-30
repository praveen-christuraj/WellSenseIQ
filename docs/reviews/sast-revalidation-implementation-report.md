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

## Stage 3 — AFE confidentiality and independent decisions

The following controls apply to new decisions, including decisions by Owners. They do not reopen or reprice completed work. A workspace needs at least two appropriately authorized accounts to prepare and approve work.

| Note | Implementation | Verification |
|---|---|---|
| 23.1 | Cost-position facts, narrative, group balances and hints use the caller's AFE permission. Daily-cost readers retain permitted actuals. | Restricted and authorized assistant fixtures |
| 23.2 | Forecast composition receives permissions. Plan figures and budget differences require `afe:read`. The model tools also restrict their inputs. | Forecast and tool cases |
| 23.3 | Two-well context suppresses the restricted utilization delta in both currency branches. | Comparison fixtures |
| 23.4 | Apply the advice audience before pagination, totals, detail, explanation and dismissal. Refresh additionally requires `daily-cost:read`. | Audience and workspace selection cases |
| 24.1 | Apply the existing delegation limit to the target account's full role set before deletion. | Lower administrator denied and authorized deletion retained |
| 24.2 | Check authority over the existing role before template replacement or extension. Continue to check proposed grants. | Higher role replacement denied |
| 24.3 | Store stable submitter and approver IDs in the report and revision snapshots. Require another authorized approver. Unresolved submissions need reopening and resubmission. | Operations approval, reopen and identity cases |
| 24.4 | Keep `invoice-processing:adjustment-manage` for creation. Require `invoice-processing:adjustment-decide` and invoice read access for decisions. Reject the creator and unresolved creators. Both invoice views use server eligibility. | Invoice lifecycle including creator, reader and independent reviewer |
| 24.5 | Save or import as drafts. A separate authorized reviewer finalizes via individual or bulk actions. Creators, preparers and earlier editors cannot finalize their own work. Missing preparer evidence blocks finalization. | Individual and split mud invoice cases, bulk review and import checks |
| 24.6 | Plan-only skips remain possible. Moving or clearing report codes also requires `ops-report:update` and editable reports. | Both recoding dispositions and plan-only skip |
| 24.7 | Added a read-only grant and assignment inventory. Existing IDVS stage grants are unchanged. | Synthetic mixed-role fixture passed. Production grant review remains open. |

### Deployment and evidence

1. Apply revision `b53a78f42e1d` after `a0e9d447fa21` on a disposable PostgreSQL 18.6 copy first. It adds nullable actor IDs, recovers historical identities from tenant-scoped audit evidence and provisions the new adjustment decision right for Owner roles only. No existing non-owner gets it automatically. Deploy the backend and web client together. Earlier backup schemas require compatibility review under Stage 2.
2. Assign invoice read and adjustment decision permissions to designated independent reviewers. Confirm report submitters have another account with report approval rights, and reconciliation preparers have another account with daily-cost read and reconciliation finalization rights. Review any pending records with unknown identities against retained evidence. Never substitute a current account based on its display name.
3. From the backend directory with a read-only database account, run `python -m app.invoice_grant_inventory`. Keep the output private. Compare role and effective account grants, active sign-off categories and individual invoice assignments against the authorized matrix. Review combinations across multiple roles. Each IDVS stage normally belongs to its corresponding preparer, checker, verifier or approver. Obtain IT authorization before changing historical grants. A current mismatch on a signed invoice does not establish an improper historical decision.
4. Validate concurrent decisions and migration duration on PostgreSQL. Keep the additive schema on rollback. The migration refuses a destructive downgrade that would erase identity history. Older code lacks these controls, so suspend affected actions if rolling back.

### Local checks

Five assistant checks, two Operations cases, two mud reconciliation cases, an invoice lifecycle and a delegated administrator case passed. Separate checks covered the historical migration and inventory, prior preparers and immediate import refusal. The isolated SQLite migration chain reached one head. Local API route inventory reported no dependency violations. The production frontend build passed with existing chunk-size and browser externalization warnings. No full suite, GitHub checks, production migration or live grant changes were performed.

## Stage 4 — Export receipts, spreadsheet safety and storage budgets

| IT notes | Implementation | Verification boundary |
| --- | --- | --- |
| 08.1–08.3 | Invoice pages share a typed receipt helper. The API accepts Unified Register and Vendor Statements. File generation precedes submission. A failed receipt stays visible with a retry action while the page remains mounted. | Each module accepted CSV and XLSX. An unknown module failed validation. Generation does not establish that the recipient saved a file. |
| 08.4–08.6 | The browser creates a fresh key for each export and replays the original request on retry. The API derives a receipt ID, binds it to the actor, workspace, route, format, selection fingerprint and count, and writes the event and audit row in one transaction. A unique insert elects one writer. Cost Intelligence reports the generated sheets or PDF sections and counts data rows. | Counts remain explicitly client-reported for browser files. Report Builder retains its own server-counted workflow. Replaying a committed key returned success once per request with one stored outcome. Reuse across workspaces or with changed count or sections returned conflict. |
| 20.1–20.3 | Custom dataset headers and text values use spreadsheet-safe output. Import-error downloads apply the same protection in the backend and browser. | Checked formula-like text, Unicode, quoting, multiline fields, negative numeric values, dates and error row references. |
| 21.1 | PO/SO amendments lock active source documents, measure payload bytes in the database, reserve the aggregate and copy inside the amendment transaction. | Insufficient quota rolled back the amendment and usage change. Exact capacity and copying disabled were checked. |
| 21.2 | The Stage 2 implementation already bounds the preview cache per worker, expires entries on lookup and invalidates them locally on deletion or purge. | Rechecked the preview case. Allow 16 MiB of cached PNG data per worker, up to 64 entries and five minutes of reuse. |

### Deployment and historical records

1. Deploy the API first, then refresh the web client. Earlier clients without a key get a separate receipt per submission. Only keyed requests provide replay protection. A page reload clears unsent browser retries. Do not infer or backfill missing historical export events from current rows.
2. Pause attachment writes, including amendments, uploads and deletes. From the backend directory run `python -m app.services.storage_quota <workspace_id>` for each workspace. Review any differences, then run the same command with `--apply` for affected workspaces. Repeat the dry run to verify equality before resuming writes.
3. Before rollout, verify simultaneous receipt submissions and competing amendment reservations on a disposable PostgreSQL 18 copy. No schema, database version, Compose or port changes are needed for this stage.

### Local checks

Focused SQLite API, amendment and preview cases, spreadsheet writer checks and browser-side security checks covered the changes. No production data, historical ledgers or deployment settings were changed.

Six focused backend cases passed. The frontend production build and security checks passed. Vite retained the existing large chunk and browser externalization warnings. PostgreSQL concurrency checks and IT revalidation remain pending.

## Stage 5 — Live reports, Lagos calendar days and timeline totals

| IT note | Implementation and expected behavior |
| --- | --- |
| 14.1 | Saving a published design adds a version and immediately updates the live definition. Publication and audience remain in place during a content edit. The approved live-edit workflow still needs formal IT acceptance. |
| 14.2 | A published report editor needs publication authority as well as edit access to change visibility, recipients or their access levels. The API compares validated user and role grants regardless of ordering. The designer locks access controls for other editors. Authorized changes add a sharing audit entry linked to the saved version and its grant history. |
| 14.3 | The viewer sends the design version it opened when running and exporting. A changed design requires a reload. The API checks current access on each operation. Run results, audit entries and export filenames identify the version. A late PDF or XLSX acknowledgement retains the version used to prepare its rows. Live source data can change between queries. |
| 14.4 | Published reports show a live-save confirmation, including when leaving with unsaved edits. New and unpublished reports retain the draft action. The include-drafts listing option is unchanged. |
| 15.1 | Retained the existing bounded audit CSV snapshot and post-generation receipt sequencing. No new audit CSV retest claimed. |
| 15.2 | Notification and task dates use Lagos midnight through the following midnight, excluding the upper boundary. Due today and overdue use WAT calendar days. An active task due earlier today becomes overdue tomorrow. Next seven days includes today and six following days. Completed in seven days includes today and six preceding days. The management audit card uses Lagos dates too. |
| 22 follow-up | Bulk timeline replacement now audits the final number of saved items, including inserted rows. This additional observation is separate from the original IT notes. |

### Deployment and acceptance

Deploy the backend before refreshing the browser client. Version checks apply when clients supply the expected version. Older clients still receive server-side sharing enforcement but can run the latest design without detecting a stale view. Each query reads live business data under the checked design version. Previous audit entries remain unchanged.

Confirm the live-save wording and audience controls with an editor and a publisher. Have IT record its decision for 14.1, 14.3 and 14.4. Verify concurrent publication, editing and exports on a disposable PostgreSQL 18 copy. Follow the earlier stage instructions for migration, archive inventory, historical grants, storage accounting and restore rehearsal before production rollout. The original workbook findings remain the historical baseline.

### Local checks

Seven focused backend cases passed on isolated SQLite databases. Four covered report access, live editing, stale versions, CSV, pagination and export acknowledgements. Two covered notification and task dates, including WAT midnight across year-end. One covered the timeline count before and after insertion. Task label checks agreed across Lagos, Tokyo and Los Angeles. No production database, historical data or deployment configuration was changed.

The production frontend build passed. Vite retained its existing large bundle and browser externalization warnings.
