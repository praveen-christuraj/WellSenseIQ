# Security follow-up implementation and release evidence

The local branch `work` starts from main `fb9643feae4f019bf6914cc2c036d80bc5cf5cd4`. Work resumed at clean checkpoint `62213441`. Review the whole branch against main. The original workbook and both plans remain unchanged. No live migration, quota adjustment, publication or deployment was performed. **IT closure remains pending.**

## Changes and evidence by control

References to tests use filenames in `backend/tests` unless specified otherwise. “Fixed and tested” describes the exercised change. The last column identifies limits on that evidence. “Pending external evidence” includes local gaps in scenario coverage.

| Control | Status | Prior behavior and action | Evidence and remaining exposure |
|---|---|---|---|
| WSIQ-01 | Fixed and tested | Retained single migration head and role bootstrap. Matched Compose PID limits across base and scale definitions to clear configuration conflict. | Fresh and populated database checks and local containers below. Repeat on target infrastructure. |
| WSIQ-02, B-05 | Pending external evidence | Retained archive ownership and checksum checks including verified_archive_snapshot. | test_backup.py passed foreign workspace rejection, invalid import, checksum mismatch and round trip. Need full indirect and deferred parent, identity mismatch and safety archive matrix. |
| WSIQ-03, B-08, D1, D2 | Fixed and tested | Creator capabilities could expand caller rights. Report Builder now uses caller _table_caps including related sources. Preserved personal scope and Database Browser restrictions. | test_report_builder.py passed restricted source, related module, full download and second workspace cases. Review recipient impact and personal-row combinations before release. |
| WSIQ-04, B-06, D3 | Fixed and tested | Closed secondary macro workbook paths in Operations, bounded imports, object enumeration and PDF rendering in pdf_safety. Retained authorized historical downloads. | test_security_followup.py passed sparse, wide and macro checks. Rehearse optional renderer and simultaneous timeouts on target worker. |
| WSIQ-05, WSIQ-16 | Fixed and tested | Logout could race refresh. api.ts and AuthContext coordinate pending logout, stale responses, tabs and retries. auth.logout handles rotated sessions. RBAC invalidates on both active transitions. | frontend/tests/security.mjs, Chromium and test_both_activation_transitions_revoke_once passed. Recheck with real cookies and device limits. Offline logout reaches server on reconnection. |
| WSIQ-06, B-03, D8 | Fixed and tested | Aligned reset locking and self-issue, approval and reissue restrictions in security.py with the audited owner exception. Kept shared IDVS signers. | test_security_workflows.py passed self-review refusal and one-time recovery. Stage concurrent administrative changes and owner exception. |
| WSIQ-07 | Already present and verified | Kept reset queue visibility separate from unlock access. | test_security_workflows.py passed queue and reviewer cases. Confirm deployed role assignments. |
| WSIQ-08, D4 | Fixed and tested | start_export_receipt returns authorized rows and stores their count. export_audit conditionally finalizes once for the same actor, workspace, report and format. Legacy pending IDs are refused. Restore retains events. | test_receipt_bound_to_filtered_rows_actor_format_and_expiry and test_pagination_and_csv_export_are_audited passed. Test simultaneous acknowledgements, offboarding and real browser downloads in staging. |
| WSIQ-09 | Pending external evidence | Kept restore preservation checks and protected live export and quota records. | test_backup.py round trip passed. Older schema consent, cancellation and injected mid-restore rollback still require rehearsal. |
| WSIQ-10, B-07, WSIQ-11 | Pending external evidence | Kept cleanup holds, workspace archive paths and exclusive writes. | test_cleanup_honours_the_minimum_keep_and_never_touches_a_live_request passed. Exercise unlink failures and simultaneous manual and scheduled cleanup. |
| WSIQ-12, D5 | Fixed and tested | WorkerLease renews in a separate session and fences stale attempts. Expiry sweep records failure without replaying restore. Preserved raw and gzip handling. | test_backup.py lease, expiry and uncompressed cases and PostgreSQL heartbeat passed. Stage worker loss during long restore and simultaneous sweepers. |
| WSIQ-13, B-04 | Pending external evidence | Retained BusinessDashboard and trajectory tooltip rendering. | Frontend compiles. Rich-text rendering needs browser assertions. Four business dashboard tests fail on both branches. |
| WSIQ-14, D6 | Product exception | Saving edits to a published report can immediately change values and audience. Include Drafts filters by status. No snapshot or approval change. | test_live_edits_preserve_status_but_never_lend_creator_rights passed. IT must accept live visibility. |
| WSIQ-15 | Pending external evidence | Retained audit filtering and WAT date handling. | test_audit.py passed. Verify complete high-volume CSV at midnight boundaries. |
| WSIQ-17 | Pending external evidence | Kept login counter and lockout policy. | test_security_hardening.py login budget passed. Parallel failed login count still needs proof. |
| WSIQ-18, B-09 | Pending external evidence | Retained notification read state and recall. | test_security_workflows.py notification filters and recall passed. Verify first-read totals after dismissal and unread. |
| WSIQ-19 | Pending external evidence | Retained credential masking. | test_security_hardening.py validation secrecy passed. Check import preview and error display separately. |
| WSIQ-20 | Fixed and tested | Cost Intelligence uses downloadCsv and csvCell with text protection and typed numbers. | frontend/tests/security.mjs passed actual writer, quoting, Unicode, negative number, date and XLSX checks. Recheck sibling exports and WAT labels. |
| WSIQ-21, D7 | Fixed and tested | storage_quota reserves atomically, preserves existing caps and reconciles attachment bytes. Permanent removals release charged bytes. Restore recounts usage. | test_quota_backfill_respects_explicit_limits_and_rollback and PostgreSQL limit contention passed. Stage full replacement, first-use and shared deletion matrix. |
| WSIQ-22, B-01 | Pending external evidence | Kept Operations timeline and ai_context reconciliation arithmetic unchanged. | Operations checks passed including bulk assignment. Verify both reconciliation currencies and AI input paths independently. |
| WSIQ-23 | Pending external evidence | Kept AFE permissions in analysis and assistant paths. | Route inventory passed. Two AFE tests fail on both branches. Inspect authorized and restricted model inputs in staging. |
| WSIQ-24, D8 | Pending external evidence | Kept plan approval and void separation and owner backfill. Reset changes above. | Reset tests passed. Existing rig/well and SOW failures prevent full approval sign-off. |
| WSIQ-25, B-10, D9 | Pending external evidence | Kept deleted root artifacts absent, version discovery and parameterized database name. Patched frontend lock entries for Vite and semver. | Local build and dependency checks below. Remote workflow and image scans outstanding. |
| WSIQ-26, B-02 | Pending external evidence | Retained Operations guide and assistant authorization. | Mounted route check passed. Verify memory, history and service decisions with isolated accounts. |
| WSIQ-27 | Already present and verified | Retained descriptor-based open_archive_read and unlink_archive on POSIX. | test_archive_reader_rejects_non_regular_entries and archive round trip passed. Require private single-writer storage where descriptor-relative operations are unavailable. Do not use shared writable fallback paths. |

## Verification record

All data was disposable. Commands below succeeded with exit 0 except the indicated pytest groups. Temporary harnesses exercised PostgreSQL concurrency and mocked authentication in headless Chromium. They were local checks and are outside hosted CI.

- From backend, `python -m pytest --collect-only -q` collected 591 cases. Across staged file groups and focused reruns, 496 passed and 95 failed, counting overlapping cases once. The initial broad run was interrupted and remaining files ran separately. This is not a single final full-suite run. The initial group had 155 passes and 50 failures before interruption. Three continuation groups had 51/9, 53/12 and 51/20 passes/failures. A backup and invoice group had 43/4. Groups with failures returned 1 except the interrupted run. A security, account, audit, role and report group had 133 passes. Follow-up runs included new tests. The final `python -m pytest -q tests/test_report_builder.py` passed 29/29, backup passed 19 plus the raw archive case, and test_security_followup.py passed 4. Warnings included ORM and test client deprecations.
- On a separate checkout of the main baseline all 95 failing node IDs failed again. No additional failing ID was identified. This comparison cannot exclude differences in failure cause. Counts by test module follow, omitting the test_ prefix.

| Cases | Module |
|---|---|
| 34 | daily_cost |
| 9 each | well_progress, usage_reports |
| 8 | entry_checks |
| 6 | well_lifecycle |
| 5 | ollama_ai |
| 4 each | business_dashboard, invoice_processing, lih_cost |
| 2 each | afe, rig_well, scoped_sub_activities_and_well_deletion, sow_adjustment |
| 1 each | cost_intelligence, service_master, depth_and_usd_standardization, master_data |

- From root, `PYTHONPATH=backend python -m unittest discover -s backend/checks -p '*unittest.py' -v` passed all 20 checks. `make graph` indexed 592 files and 2,560 imports. The regenerated graph includes previously stale entries. From backend, `python -m app.core.route_inventory` found 808 mounted routes and zero missing authentication dependencies. Object-level authorization still requires separate tests.
- From frontend, `npm ci`, `npm run test:security` and `npm run build` passed. Vite reported bundle size and browser externalization warnings. A two-tab Chromium session exercised sign-in, offline sign-out, reload, retry and new sign-in with mocked responses. Browser Report Builder end-to-end coverage is outstanding.
- `npm audit --json` after lock updates and `pip-audit --disable-pip --no-deps -r FILE` on requirements.txt, requirements-dev.txt and requirements-tools.txt reported no known vulnerabilities. The Python check covered explicitly pinned entries only. Hosted security.yml, image scans and digest updater results are pending.
- From backend, `alembic heads` returned only `f3a9c1e24b78`. No new schema change. Ran `alembic upgrade head` on fresh and populated SQLite and PostgreSQL. Populated fixtures at `bb8d2a741f06` retained their custom 123456-byte limit. SQLite foreign_key_check returned no rows. PostgreSQL 16 used the bootstrap grants from scripts/postgres-init-roles.sh with separate migrator and runtime roles. Audit schema owner was wellcosting_migrator. Runtime INSERT on public.audit_logs was allowed, UPDATE and DELETE were denied.
- PostgreSQL independent sessions observed a committed heartbeat while an unrelated workspace edit remained uncommitted and invisible. Two simultaneous 60-byte reservations against 100 bytes yielded one success, one HTTP 413 and a 60-byte balance.
- Compose checks used `docker compose -p iqverify` with an isolated env file and temporary build CA mount. Ran `config -q`, `build` and `up -d --no-build --wait` with fresh and existing storage. The web build installs as node. Runtime API and web UIDs were 999 and 101. Checked hosted entrypoint executability, `nginx -t` and `/api/health`. Local image IDs follow. These are not registry digests.

| Component | Local image ID |
|---|---|
| API | `sha256:800ecf57d5ef00cfb18d51e441441c31145c2a091dd06ea3acf7570c19f30060` |
| Web | `sha256:d2cc5187c3c0c733a2e59626ff072056ecfe8b409c62477e0cdc17d6bd9dc450` |

## Deployment conditions and rollback

1. Before rollout, verify a recoverable backup. For each shared report list the workspace, audience, base and joined modules including filter-only fields. Compare recipients' effective source and personal-row access with report read and export rights. Test with a restricted viewer and an authorized viewer. Record denials for business review. Do not automatically grant roles or copy creator privileges.
2. Run `python -m app.services.storage_quota WORKSPACE_ID` from backend for each workspace in read-only mode. Review measured bytes, remaining space and flagged limits. Existing caps are preserved even when exceeded. New and below-limit workspaces default to 5,120 MiB. A missing ledger at or above default gets measured usage plus one maximum permitted attachment, bounded by the multipart ceiling. WORKSPACE_LEGACY_HEADROOM_MB can override that increment within the ceiling. For 100 such workspaces at 25 MiB each this adds 2,500 MiB of potential capacity before replication and backups. Estimate actual capacity from dry runs. Pause writes and deletes before any separately authorized `--apply`. No live totals were collected.
3. Drain active restores and coordinate workers, API 0.43.0 and frontend cache refresh. Use the current migration head before starting dependent services. BACKUP_LEASE_SECONDS defaults to 1,800 with periodic renewal. Legacy missing leases use a 24-hour fallback. Monitor missed heartbeats and investigate interrupted restores manually. Check PDF processing limits against expected files and worker capacity. The isolated preview uses 25 MiB input, 16 million pixels, 20 seconds and a 512 MiB address-space ceiling where supported.
4. Report Builder XLSX/PDF exports require the current query and use the returned result. Old pending UUIDs and expired pending receipts require a new export. New pending receipts expire after one hour. A completed receipt describes generation only. Identical completion retries are idempotent. CSV is generated server-side. Other grid callbacks still report client counts. Retry before leaving the page. Legacy endpoints can duplicate a receipt after a lost response.
5. Canary sessions, permissions, uploads, exports, backup and restore. Monitor unexpected denials, missing audit rows, receipt conflicts, quota rejections and job expiry. On discrepancies pause the affected operation, preserve evidence and reconcile pending work. Roll compatible components back together only where restrictive authorization remains enforced. Otherwise keep the operation disabled. Retain ledgers, receipts and audit history. Do not replay restores or downgrade data.

## Export inventory

The generated inventory lists each handler, dependency and source line. The following client endpoints are relative to /api/v1. Only the Report Builder pair binds the count to a server result in this delivery.

- `/afe/export-audit` → `app.api.afe.export_audit`
- `/cost-intelligence/exports` → `app.api.cost_intelligence.export_audit`
- `/cost-reconciliation/export-audit` → `app.api.cost_reconciliation.export_audit`
- `/costing-sets/export-audit` → `app.api.costing_sets.audit_export`
- `/daily-cost/export-audit` → `app.api.daily_cost.export_audit`
- `/dashboard/business/export-audit` → `app.api.business_dashboard.export_audit`
- `/database-browser/export-audit` → `app.api.database_browser.audit_export`
- `/fuel-cost/export-audit` → `app.api.fuel_cost.export_audit`
- `/invoice-processing/export-audit` → `app.api.invoice_processing.export_audit`
- `/lih-cost/export-audit` → `app.api.lih_cost.export_audit`
- `/master-data/export-audit` → `app.api.master_data.audit_export`
- `/mud-cost/export-audit` → `app.api.mud_cost.export_audit`
- `/ndt-inspections/export-audit` → `app.api.ndt_inspection.export_audit`
- `/operations/analytics/export-audit` → `app.api.operations.audit`
- `/operations/documents/export-audit` → `app.api.operations.audit`
- `/operations/elapsed-days/export-audit` → `app.api.operations.elapsed_days_export_audit`
- `/operations/library/export-audit` → `app.api.operations.audit`
- `/operations/plans/export-audit` → `app.api.operations.audit`
- `/operations/reports/export-audit` → `app.api.operations.audit`
- `/operations/summary/export-audit` → `app.api.operations.summary_export_audit`
- `/record-templates/export-audit` → `app.api.record_templates.export_audit`
- `/report-builder/export-audit` → `app.api.report_builder.export_audit`
- `/report-builder/export-receipts` → `app.api.report_builder.start_export_receipt`
- `/reports/casing-policy-comparison/export-audit` → `app.api.casing_policy_reports.casing_policy_export_audit`
- `/rig-well/export-audit` → `app.api.rig_well.audit_export`
- `/usage-reports/export-audit` → `app.api.usage_reports.export_audit`
