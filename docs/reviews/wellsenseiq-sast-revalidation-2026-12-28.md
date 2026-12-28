# WellSenseIQ security revalidation and remediation tracker

**28 December 2026** · Reviewed commit `65e8a7a` · Source workbook `WellSenseIQ-revalidation-65e8a7a.xlsx`

**14 of 27 findings were fixed in source.** Of 43 individual observations, only 15.1 was resolved. Keep the other 42 open until their evidence requirements are met. The checklist records the review baseline. Record implementation results separately so the original conclusions remain traceable.

[Finding index](#finding-index) · [Implementation checklist](#implementation-checklist) · [Verification](#verification) · [History](#history)

## Review scope

**Decision** — Keep 13 findings open. 14 of 27 remain fixed in the reviewed source. Both High findings retain their controls. Zero partial findings qualify for full closure.

**Gap accounting** — 43 workbook notes. 34 open, 1 limited guard, 4 inventory checks, 3 policy decisions and 1 resolved. Categories are mutually exclusive. Inventory and policy items still need action.

**Review order** — Suggested, separate from IT severity. First address recovery holds, restore compatibility, legacy archive ownership, AFE confidentiality and delegated approvals. Use the gap IDs to assign and verify work.

**Evidence** — 50 focused checks passed. Three local SQLite runs with no failures. There were 53 deprecation warnings and 2 audit tests outside the selected filter. No production access or live database migrations.

**Code baseline** — [`65e8a7a286fc4cd7605720db85da6a9f00cac129`](https://github.com/praveen-christuraj/WellSenseIQ/commit/65e8a7a286fc4cd7605720db85da6a9f00cac129). Remote main verified at review. All code hyperlinks use this immutable source version. The original workbook does not supply a Git SHA.

**Source index** — Current links. The 215 source references are grouped under the corresponding controls and notes below. Line numbers refer to the reviewed commit.

**Additional observation** — WSIQ-22 follow-up. Bulk timeline save counts existing items instead of all rows in the saved list. Verify audit accuracy for newly inserted items. This is outside the 43 notes.

## Finding index

| ID | Area | Severity | Current | Pending / notes | Review order |
| --- | --- | --- | --- | --- | --- |
| [WSIQ-01](#wsiq-01) | Deployment and migration chain | High | Fixed in source | 0 / 0 | Retain |
| [WSIQ-02](#wsiq-02) | Workspace restore integrity | High | Fixed in source | 0 / 0 | Retain |
| [WSIQ-03](#wsiq-03) | Report and database permissions | Medium | Fixed in source | 0 / 0 | Retain |
| [WSIQ-04](#wsiq-04) | File type and PDF limits | Medium | Fixed in source | 0 / 0 | Retain |
| [WSIQ-05](#wsiq-05) | Session termination | Medium | Fixed in source | 0 / 0 | Retain |
| [WSIQ-06](#wsiq-06) | Recovery and account holds | Medium | Partial | 3 / 3 | 1 • First |
| [WSIQ-07](#wsiq-07) | Recovery queue visibility | Medium | Fixed in source | 0 / 0 | Retain |
| [WSIQ-08](#wsiq-08) | Export audit completeness | Medium | Partial | 6 / 6 | 2 • Next |
| [WSIQ-09](#wsiq-09) | Restore across schema changes | Medium | Partial | 3 / 3 | 1 • First |
| [WSIQ-10](#wsiq-10) | Retention ordering | Medium | Partial | 2 / 2 | 2 • Next |
| [WSIQ-11](#wsiq-11) | Legacy archive ownership | Medium | Partial | 2 / 2 | 1 • First |
| [WSIQ-12](#wsiq-12) | Compression and stale jobs | Medium | Fixed in source | 0 / 0 | Retain |
| [WSIQ-13](#wsiq-13) | Chart tooltip encoding | Medium | Fixed in source | 0 / 0 | Retain |
| [WSIQ-14](#wsiq-14) | Live published reports | Medium | Partial | 4 / 4 | 2 • Next |
| [WSIQ-15](#wsiq-15) | Audit export and day boundaries | Low | Partial | 1 / 2 | 3 • Follow-up |
| [WSIQ-16](#wsiq-16) | Device and tab rotation | Low | Fixed in source | 0 / 0 | Retain |
| [WSIQ-17](#wsiq-17) | Atomic sign-in counters | Low | Fixed in source | 0 / 0 | Retain |
| [WSIQ-18](#wsiq-18) | Notification read history | Low | Partial | 2 / 2 | 3 • Follow-up |
| [WSIQ-19](#wsiq-19) | Sensitive import preview | Low | Fixed in source | 0 / 0 | Retain |
| [WSIQ-20](#wsiq-20) | Spreadsheet text handling | Low | Partial | 3 / 3 | 2 • Next |
| [WSIQ-21](#wsiq-21) | Attachment and preview budgets | Low | Partial | 2 / 2 | 3 • Follow-up |
| [WSIQ-22](#wsiq-22) | Timeline save and comparisons | Low | Fixed in source | 0 / 0 | Retain |
| [WSIQ-23](#wsiq-23) | Restricted cost information | Low | Partial | 4 / 4 | 1 • First |
| [WSIQ-24](#wsiq-24) | Approval independence and role limits | Low | Partial | 7 / 7 | 1 • First |
| [WSIQ-25](#wsiq-25) | Build and dependency controls | Low | Fixed in source | 0 / 0 | Retain |
| [WSIQ-26](#wsiq-26) | Guide route guards | Info | Fixed in source | 0 / 0 | Retain |
| [WSIQ-27](#wsiq-27) | Filesystem handling | Info | Partial | 3 / 3 | 3 • Follow-up |

## Implementation checklist

The suffix in each note ID follows the order in column H of the original IT report. Preserve the approved live editing workflow and draft filter for WSIQ-14. Treat inventory work as read-only until separately approved. Keep IT decisions separate from engineering test results.

### WSIQ-01

**Security Misconfiguration – Deployment Path Cannot Complete (Migrations, Entrypoint, Audit Grants)**

High · CWE-665 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — The merge revision, hosted entrypoint, separate migration credentials, audit schema grants and CI startup gates remain. Alembic reports one current head, f8c31b6a029e.

**Verification or decision** — Prove clean install and upgrade on an isolated PostgreSQL 18.6 copy using the actual runtime and migrator roles. Capture effective audit grants and startup logs.

[`backend/.dockerignore:4`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/.dockerignore#L4) · [`backend/Dockerfile:19`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/Dockerfile#L19) · [`backend/start-hosted.sh:10`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/start-hosted.sh#L10) · [`scripts/postgres-init-roles.sh:39`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/scripts/postgres-init-roles.sh#L39) · [`backend/alembic/versions/f2a6c8d41e07_append_only_audit_grants.py:36`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/alembic/versions/f2a6c8d41e07_append_only_audit_grants.py#L36) · [`.github/workflows/security.yml:64`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/.github/workflows/security.yml#L64)

### WSIQ-02

**Broken Access Control – Cross-Tenant Write and Unverified Archive on Restore**

High · CWE-639 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — Restore checks workspace row and foreign-key ownership, pins checksums through approval and validation, and reads a verified snapshot. Request, approval, validation and execution have separate permissions.

**Verification or decision** — Retain evidence for two-person approval, tenant checks and checksum consistency. This control does not establish that older schemas or legacy downloads are safe.

[`backend/app/services/backup.py:936`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L936) · [`backend/app/services/backup.py:1657`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1657) · [`backend/app/services/backup.py:1859`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1859) · [`backend/app/services/backup.py:2109`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L2109) · [`backend/app/api/backup.py:504`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/backup.py#L504)

### WSIQ-03

**Broken Access Control – Report and Database Browser Queries Bypass Read and Export Permissions**

Medium · CWE-863 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — Report source selection uses module permissions. Database Browser has a table policy and personal row scopes. Full result and download routes require the relevant export permission.

**Verification or decision** — Use a role matrix covering viewer, editor, export and personal records. Compare preview, saved run and download results.

[`backend/app/api/report_builder.py:57`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/report_builder.py#L57) · [`backend/app/services/report_engine.py:222`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/report_engine.py#L222) · [`backend/app/services/database_browser.py:54`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/database_browser.py#L54) · [`backend/app/services/database_browser.py:216`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/database_browser.py#L216) · [`backend/app/api/database_browser.py:168`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/database_browser.py#L168)

### WSIQ-04

**Unrestricted File Upload – Client-Declared Type and Unbounded Parser**

Medium · CWE-434 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — The reviewed upload paths use content signatures, reject macro-enabled workbooks and use bounded PDF parsing. The cited download paths use detected types.

**Verification or decision** — Retain acceptance evidence for supported formats, type mismatch handling and parser limits on each cited module. Track cache growth separately under 21.

[`backend/app/core/file_safety.py:20`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/core/file_safety.py#L20) · [`backend/app/core/pdf_safety.py:103`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/core/pdf_safety.py#L103) · [`backend/app/api/vendor_master.py:665`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/vendor_master.py#L665) · [`backend/app/services/invoice_processing.py:2467`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/invoice_processing.py#L2467) · [`backend/app/services/operations/documents.py:91`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/documents.py#L91)

### WSIQ-05

**Insufficient Session Expiration – Sessions Survive Sign-Out, Deactivation and Password Change**

Medium · CWE-613 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — Refresh replay markers survive rotation. Deactivation and password changes revoke sessions. The web client remembers incomplete logout. Single-device logout follows the refresh chain, while logout-all increments the account token version.

**Verification or decision** — Verify sign-out and reconnect in real browsers. Document the lifetime of already-issued access tokens for single-device sign-out separately from global revocation.

[`backend/app/api/auth.py:187`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/auth.py#L187) · [`backend/app/api/auth.py:226`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/auth.py#L226) · [`backend/app/api/auth.py:253`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/auth.py#L253) · [`backend/app/api/rbac.py:132`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/rbac.py#L132) · [`frontend/src/lib/api.ts:50`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/api.ts#L50)

### WSIQ-06

**Incorrect Authorization – Password Recovery Overrides Administrative State**

Medium · CWE-863 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Login and recovery check the dedicated administrative hold. Public recovery tasks no longer grant requester control.

**Verification or decision** — Protect existing holds and retire earlier recovery approvals during status changes.

[`backend/app/api/security.py:138`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L138) · [`backend/app/api/security.py:263`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L263) · [`backend/app/api/security.py:530`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L530) · [`backend/app/api/auth.py:120`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/auth.py#L120)

#### 06.1 — Inventory

**IT note** — migration adds admin_locked_at without backfilling existing long locked_until holds

**Current evidence** — Older administrative holds may exist only in locked_until. The new column is nullable with no historical conversion.

- [ ] Inventory old holds. Convert verified administrative cases in an audited forward migration. Review ambiguous records manually.

**Closure evidence** — Old administrative holds persist and ordinary timed failures still expire.

[`backend/alembic/versions/bb8d2a741f06_remediation_schema_additions.py:43`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/alembic/versions/bb8d2a741f06_remediation_schema_additions.py#L43) · [`backend/app/api/security.py:203`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L203)

#### 06.2 — Open

**IT note** — redemption unconditionally clears locked_until, so a pre-upgrade administrative lock is removed

**Current evidence** — Reset redemption checks the new hold but clears locked_until on success.

- [ ] Require a consistent hold classification before allowing password recovery. Only explicit unlock may release an administrative hold.

**Closure evidence** — A historical hold survives recovery while an ordinary lock follows policy.

[`backend/app/api/security.py:263`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L263) · [`backend/app/api/security.py:282`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L282)

#### 06.3 — Open

**IT note** — lock and bulk lock set the hold but leave an already-approved reset code redeemable after unlock

**Current evidence** — Single and bulk locks revoke sessions. Approved recovery codes can remain valid after unlock until expiry.

- [ ] Expire outstanding reset approvals and remove their token hashes in the lock transaction.

**Closure evidence** — Pre-lock approvals stay invalid after unlock in both flows. A fresh approval works.

[`backend/app/api/security.py:167`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L167) · [`backend/app/api/security.py:530`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L530) · [`backend/app/api/security.py:603`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L603)

### WSIQ-07

**Incorrect Authorization – Security Summary Discloses Recovery Queue to Unlock Role**

Medium · CWE-863 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — The overview checks queue permissions before returning request details. The client uses the same gate. Session counts exclude expired and revoked rows.

**Verification or decision** — Retain a role test showing an unlock-only user sees the intended aggregates and no individual recovery requests.

[`backend/app/api/security.py:304`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L304) · [`backend/app/api/security.py:336`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L336) · [`backend/app/api/security.py:176`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L176) · [`frontend/src/pages/SecurityCenter.tsx:117`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/SecurityCenter.tsx#L117)

### WSIQ-08

**Insufficient Logging and Monitoring – Export Records Can Misstate File Generation and Disappear on Workspace Deletion**

Medium · CWE-778 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Report Builder binds receipts to actor, report and format with server counts and conditional acknowledgement. Audit records restrict workspace deletion. The general audit service labels legacy reports as client-reported.

**Verification or decision** — Move outstanding exports to reliable receipts. Account for historical gaps explicitly where no trustworthy event source exists.

[`backend/app/api/report_builder.py:527`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/report_builder.py#L527) · [`backend/app/api/report_builder.py:545`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/report_builder.py#L545) · [`backend/app/services/audit.py:53`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/audit.py#L53) · [`backend/app/models/entities.py:111`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/models/entities.py#L111)

#### 08.1 — Open

**IT note** — InvoiceExportAudit Literal omits unified_register/vendor_statements, so those receipt posts fail validation

**Current evidence** — The invoice audit schema omits unified_register and vendor_statements.

- [ ] Use one canonical module list for the API and its clients.

**Closure evidence** — Both module values validate and unexpected values still fail.

[`backend/app/schemas/invoice_processing.py:861`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/schemas/invoice_processing.py#L861) · [`backend/app/api/invoice_processing.py:271`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/invoice_processing.py#L271)

#### 08.2 — Open

**IT note** — the resulting 422 is swallowed, leaving Unified Register exports with no audit row

**Current evidence** — Unified Register generates the file, then silently ignores the failed receipt.

- [ ] Show file and receipt states separately and retain a retryable event identifier.

**Closure evidence** — CSV and XLSX each produce one acknowledgement or a visible pending state.

[`frontend/src/pages/InvoiceUnifiedRegister.tsx:229`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/InvoiceUnifiedRegister.tsx#L229)

#### 08.3 — Open

**IT note** — same silent failure for Vendor Statements exports

**Current evidence** — Vendor Statements also discards the failed acknowledgement.

- [ ] Use the same receipt handling for statements. Avoid inferring download success from generation.

**Closure evidence** — Both formats have one correctly attributed receipt and a visible failure state.

[`frontend/src/pages/InvoiceVendorStatements.tsx:73`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/InvoiceVendorStatements.tsx#L73)

#### 08.4 — Open

**IT note** — legacy invoice receipt trusts the client count and has no export ID

**Current evidence** — Legacy invoice exports record a browser-supplied count without an event ID.

- [ ] Bind a server receipt to the actor, tenant, format and result. Label purely local counts as client-reported.

**Closure evidence** — The audit trail distinguishes verified counts from local claims.

[`backend/app/services/invoice_processing.py:2414`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/invoice_processing.py#L2414)

#### 08.5 — Open

**IT note** — Cost Intelligence receipt also trusts the client count and has no export ID

**Current evidence** — Cost Intelligence also accepts a client count and sections without a unique receipt.

- [ ] Use the same server receipt lifecycle and persist the authoritative selection where available.

**Closure evidence** — Reconcile the stored count and sections with the generated result.

[`backend/app/services/cost_intelligence.py:564`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/cost_intelligence.py#L564)

#### 08.6 — Open

**IT note** — retrying a failed legacy receipt can duplicate the audit row

**Current evidence** — Shared grid retries can create a second event after a lost response.

- [ ] Reuse the original ID and enforce one completion transition on the server.

**Closure evidence** — A repeated acknowledgement creates exactly one audit outcome.

[`frontend/src/components/DataTable.tsx:449`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/components/DataTable.tsx#L449) · [`backend/app/api/report_builder.py:545`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/report_builder.py#L545)

### WSIQ-09

**Incomplete Cleanup – Restore Erases Data Newer Than the Archive**

Medium · CWE-459 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Restore selects tables represented in the archive. Validation lists live-only tables. Additional guards protect legacy empty workflow-task sections and task references.

**Verification or decision** — Do not approve a cross-version restore until the dry run proves how newer rows and columns are handled.

[`backend/app/services/backup.py:1035`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1035) · [`backend/app/services/backup.py:1062`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1062) · [`backend/app/services/backup.py:1660`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1660) · [`backend/app/services/backup.py:1766`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1766)

#### 09.1 — Limited guard

**IT note** — deleting archive parent rows triggers ON DELETE CASCADE into newer live-only child tables

**Current evidence** — Covered parent rows are deleted before reinsert. The added reference guard is specific to workflow tasks. Other newer child records may be affected indirectly.

- [ ] Compare database relationships for all covered parents and protected dependents before writing. Refuse an unsafe restore.

**Closure evidence** — On a disposable upgraded copy, protected child rows survive or the entire restore stops before changes.

[`backend/app/services/backup.py:1035`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1035) · [`backend/app/services/backup.py:1069`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1069) · [`backend/app/services/backup.py:1080`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1080) · [`backend/alembic/versions/e7b290ca583d_mud_settlement.py:47`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/alembic/versions/e7b290ca583d_mud_settlement.py#L47)

#### 09.2 — Open

**IT note** — validation lists live-only tables but never detects the cascaded rows, so the confirmation still promises they are untouched

**Current evidence** — Validation lists new tables and asks the operator to confirm preservation without proving indirect effects.

- [ ] Report affected relations and verify protected rows during validation. Repeat the checks at execution.

**Closure evidence** — An unsafe case cannot receive a preservation confirmation. Preview and execution agree.

[`backend/app/services/backup.py:1660`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1660) · [`backend/app/services/backup.py:1677`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1677) · [`backend/app/services/backup.py:1766`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1766)

#### 09.3 — Open

**IT note** — schema validation compares table names only; a live column added after the archive is not listed, and the restore deletes and re-inserts the table's rows without that column

**Current evidence** — An archive column subset passes validation. Reinsert can lose values added later, including new completion measurement fields.

- [ ] Diff columns both ways. Preserve values by stable identity where approved or block incompatible restores.

**Closure evidence** — Restore an older fixture against populated progress_target, progress_unit and progress_reading. Verify values or a clean refusal.

[`backend/app/services/backup.py:909`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L909) · [`backend/app/services/backup.py:1100`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1100) · [`backend/alembic/versions/f8c31b6a029e_completion_progress.py:11`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/alembic/versions/f8c31b6a029e_completion_progress.py#L11)

### WSIQ-10

**Incomplete Cleanup – Retention Deletes or Orphans Required Archives**

Medium · CWE-459 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Retention checks archive hashes, holds and retryable requests. Failures removing files preserve job metadata.

**Verification or decision** — Make the minimum retained set match the documented recency rule, then compare preview with scheduled and manual runs.

[`backend/app/services/backup.py:107`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L107) · [`backend/app/services/backup.py:1401`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1401) · [`backend/app/services/backup.py:1429`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1429)

#### 10.1 — Open

**IT note** — the retention floor sorts manual verification ahead of recency, so an older verified archive outranks a newer usable one

**Current evidence** — Among usable archives, prior manual verification ranks ahead of creation time. This affects older archives eligible for cleanup.

- [ ] Protect the newest usable minimum by time first. Keep explicit holds and retry protections.

**Closure evidence** — An older verified job cannot displace a newer usable job under the agreed rule.

[`backend/app/services/backup.py:1414`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1414)

#### 10.2 — Open

**IT note** — the helper text still promises that the newest archives are never removed

**Current evidence** — The helper and preview say the newest archives are always kept.

- [ ] Derive explanations from the same selection as cleanup and the audit record.

**Closure evidence** — Manual preview, scheduler and cleanup receipt identify identical protected jobs.

[`frontend/src/pages/BackupRecovery.tsx:611`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/BackupRecovery.tsx#L611) · [`frontend/src/pages/BackupRecovery.tsx:682`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/BackupRecovery.tsx#L682)

### WSIQ-11

**Authorization Bypass Through User-Controlled Key – Archive Paths Not Workspace-Unique**

Medium · CWE-639 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — New archives use workspace UUID directories and job-specific names. Restore validates ownership. Existing job paths remain a separate issue.

**Verification or decision** — Inventory historical job paths and establish ownership of every downloadable file, including records predating the UUID layout.

[`backend/app/services/backup.py:142`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L142) · [`backend/app/services/backup.py:1247`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1247) · [`backend/app/services/backup.py:701`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L701) · [`backend/app/api/backup.py:393`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/backup.py#L393)

#### 11.1 — Inventory

**IT note** — pre-upgrade file_path rows stay in the old shared layout; nothing verifies that two organizations never resolved to the same file

**Current evidence** — New files are isolated. No evidence establishes that all historical shared paths are unique and correctly owned.

- [ ] Inventory resolved paths, owner, scope and digest. Isolate ambiguous records and migrate only verified copies.

**Closure evidence** — Provide a redacted inventory with every job accounted for, including missing or duplicate paths.

[`backend/app/services/backup.py:142`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L142) · [`backend/app/services/backup.py:1247`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1247)

#### 11.2 — Open

**IT note** — download opens the registered path without checking the archive manifest's organization, so a legacy collision still returns the other workspace's archive

**Current evidence** — Download checks the job tenant and opens its stored file. No manifest owner check binds the bytes to a legacy job.

- [ ] Verify scope, ownership and checksum on the exact file being returned. Handle full archives under their own policy.

**Closure evidence** — Valid files download and uncertain ownership is blocked before streaming.

[`backend/app/api/backup.py:393`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/backup.py#L393) · [`backend/app/services/backup.py:178`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L178)

### WSIQ-12

**Incorrect Provision of Specified Functionality – Unusable Archives and Stale Jobs**

Medium · CWE-684 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — Compression metadata, magic-byte checks and download MIME are aligned. Leases, heartbeats and expiry handling fence stale operations and distinguish failure stages.

**Verification or decision** — Retain compressed and uncompressed round trips and multi-worker expiry evidence on the deployed database engine.

[`backend/app/services/backup.py:653`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L653) · [`backend/app/services/backup.py:781`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L781) · [`backend/app/services/backup.py:1155`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1155) · [`backend/app/services/backup.py:349`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L349) · [`backend/app/services/backup.py:1572`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L1572) · [`backend/app/api/backup.py:416`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/backup.py#L416)

### WSIQ-13

**Stored Cross-Site Scripting (XSS) – Insufficient Output Encoding**

Medium · CWE-79 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — The reviewed dashboard, trajectory and Operations tooltips use richText. Both added completion visualizations use richText too.

**Verification or decision** — Exercise saved labels in the dashboard and both completion views. Confirm labels display as literal text.

[`frontend/src/pages/BusinessDashboard.tsx:442`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/BusinessDashboard.tsx#L442) · [`frontend/src/components/operations/WellTrajectory.tsx:84`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/components/operations/WellTrajectory.tsx#L84) · [`frontend/src/components/operations/TrajectoryComparison.tsx:187`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/components/operations/TrajectoryComparison.tsx#L187) · [`frontend/src/lib/operationsCharts.ts:98`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/operationsCharts.ts#L98) · [`frontend/src/lib/completionCharts.ts:68`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/completionCharts.ts#L68) · [`frontend/src/lib/completionCharts.ts:116`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/completionCharts.ts#L116)

### WSIQ-14

**Improper Enforcement of Behavioral Workflow – Saving a Draft Updates the Published Report**

Medium · CWE-841 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Initial publication has its own permission. Draft inclusion is filterable. You explicitly requested that edits to published reports stay live and retain their audience.

**Verification or decision** — Keep the approved live-edit workflow. Obtain documented IT acceptance and distinguish content edits from changes to who can see a live report.

[`backend/app/api/report_builder.py:326`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/report_builder.py#L326) · [`frontend/src/pages/ReportBuilder.tsx:46`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/ReportBuilder.tsx#L46) · [`backend/app/services/report_store.py:221`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/report_store.py#L221)

#### 14.1 — Policy

**IT note** — saving a published report still writes the live row and keeps it published

**Current evidence** — Published edits update the same live definition. This is the requested product behavior.

- [ ] Retain live edits and explicitly document when changes become visible.

**Closure evidence** — Product and IT sign off on effective timing, version history and audience.

[`backend/app/services/report_store.py:221`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/report_store.py#L221)

#### 14.2 — Open

**IT note** — the update route needs edit, not publish, so the editor can change visibility and grants on a live report

**Current evidence** — An authorized editor can change visibility and grants on a published definition through update.

- [ ] Compare old and proposed audiences server-side. Require publication or a separate sharing permission for access changes unless IT explicitly accepts delegation.

**Closure evidence** — An edit-only user can save within the agreed audience. A change of access follows the approved permission rule and is audited.

[`backend/app/api/report_builder.py:291`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/report_builder.py#L291) · [`backend/app/services/report_store.py:154`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/report_store.py#L154) · [`backend/app/services/report_store.py:328`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/report_store.py#L328)

#### 14.3 — Policy

**IT note** — viewers run the current row, not a published revision

**Current evidence** — Viewer runs and exports use the latest saved design.

- [ ] Record the version seen by viewers and confirm that a live version is the intended contract.

**Closure evidence** — Run and export show the same authorized saved version.

[`backend/app/api/report_builder.py:438`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/report_builder.py#L438) · [`backend/app/api/report_builder.py:473`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/report_builder.py#L473)

#### 14.4 — Policy

**IT note** — Save draft still targets the live row and the notice confirms it stays published

**Current evidence** — The designer preserves publication on save. The draft toggle controls listing, without isolating versions.

- [ ] Clarify the live effect before saving an already published report. Preserve the include/exclude drafts option.

**Closure evidence** — A user can distinguish a private draft from a live edit before confirming.

[`frontend/src/pages/ReportDesigner.tsx:107`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/ReportDesigner.tsx#L107) · [`frontend/src/pages/ReportBuilder.tsx:46`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/ReportBuilder.tsx#L46)

### WSIQ-15

**Incorrect Calculation – Audit Date Boundaries and Row Caps Produce Incomplete Exports**

Low · CWE-682 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Audit, password reset and report filters use West Africa Time (WAT). Capped audit CSV generation now consumes a single ordered result before recording the receipt. Report exports reject truncation.

**Verification or decision** — Keep the new snapshot tests. Align notification and task calendars with the same WAT convention.

[`backend/app/core/time.py:42`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/core/time.py#L42) · [`backend/app/api/audit.py:94`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/audit.py#L94) · [`backend/app/api/security.py:351`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L351) · [`backend/app/services/report_engine.py:877`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/report_engine.py#L877)

#### 15.1 — Resolved

**IT note** — the cap is counted before the export event is recorded; the event then matches the same filters and can displace the oldest matching row

**Current evidence** — The export now reads one bounded result and finishes preparing the file before recording its own event.

- [x] Retain the ordered cap-plus-one query, spool and receipt sequencing.

**Closure evidence** — Nine SQLite checks passed, including exact cap, over-cap and concurrent insert. Repeat on PostgreSQL for deployment evidence.

[`backend/app/api/audit.py:94`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/audit.py#L94) · [`backend/app/api/audit.py:120`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/audit.py#L120) · [`backend/tests/test_audit.py:165`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/tests/test_audit.py#L165)

#### 15.2 — Open

**IT note** — notification and task date filters still use UTC day boundaries, and task due presets use UTC today

**Current evidence** — Notification and task filters use UTC. Task due presets and summaries also use UTC today.

- [ ] Use Lagos calendar days and half-open UTC intervals consistently in list, summary and due calculations.

**Closure evidence** — Compare the WAT midnight boundary across audit, notifications, task counts, today and overdue.

[`backend/app/api/security.py:646`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L646) · [`backend/app/api/security.py:990`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L990) · [`backend/app/api/security.py:1012`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L1012) · [`backend/app/api/security.py:1029`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L1029)

### WSIQ-16

**Concurrent Execution – Session Rotation Evicts Devices and Revokes Across Tabs**

Low · CWE-362 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — Session trimming accounts for the new session. Logout follows successors. Browser tabs coordinate renewal using Web Locks, broadcast messages and a stored epoch.

**Verification or decision** — Record multi-tab rotation, simultaneous sign-out and second-device continuity on supported browsers.

[`backend/app/api/auth.py:73`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/auth.py#L73) · [`backend/app/api/auth.py:211`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/auth.py#L211) · [`backend/app/api/auth.py:226`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/auth.py#L226) · [`frontend/src/lib/api.ts:32`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/api.ts#L32) · [`frontend/src/lib/api.ts:94`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/api.ts#L94)

### WSIQ-17

**Concurrent Execution – Non-Atomic Account Lockout Counter**

Low · CWE-362 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — A single database update increments the failure count and evaluates the lock threshold. The throttle ledger serializes spending by database engine.

**Verification or decision** — Retain a PostgreSQL concurrency result for threshold handling and successful reset.

[`backend/app/api/auth.py:127`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/auth.py#L127) · [`backend/app/core/request_security.py:77`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/core/request_security.py#L77)

### WSIQ-18

**Insufficient Logging and Monitoring – Notification Read Receipts Destroyed and Misreported**

Low · CWE-778 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — First read is stored separately from the unread preference. Sender totals and recall use the permanent first-read value.

**Verification or decision** — Handle historical records and apply the same eligibility rule to all read actions.

[`backend/app/models/security.py:121`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/models/security.py#L121) · [`backend/app/api/security.py:777`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L777) · [`backend/app/api/security.py:811`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L811) · [`backend/app/api/security.py:897`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L897)

#### 18.1 — Inventory

**IT note** — first_read_at is added without copying existing read_at values, so pre-upgrade read receipts start empty

**Current evidence** — The migration leaves first_read_at unset on already read notifications.

- [ ] Backfill surviving trustworthy read_at values only when the first read is missing. Record historical uncertainty.

**Closure evidence** — Existing first reads remain unchanged. Repeating the migration changes no additional rows.

[`backend/alembic/versions/bb8d2a741f06_remediation_schema_additions.py:44`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/alembic/versions/bb8d2a741f06_remediation_schema_additions.py#L44) · [`backend/app/api/security.py:777`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L777)

#### 18.2 — Open

**IT note** — read-all and id-based read paths do not exclude dismissed notifications, so a recalled unread copy can still acquire first_read_at and inflate the sender's read count

**Current evidence** — Read-all, batch and single-item reads can mark dismissed or recalled rows as read.

- [ ] Apply an active-recipient filter to detail and read operations. Serialize recall against first read.

**Closure evidence** — Recall followed by any read action leaves the sender count unchanged. Marking unread preserves genuine history.

[`backend/app/api/security.py:834`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L834) · [`backend/app/api/security.py:849`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L849) · [`backend/app/api/security.py:864`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L864) · [`backend/app/api/security.py:874`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/security.py#L874)

### WSIQ-19

**Exposure of Sensitive Information – Temporary Passwords Rendered in Import Preview**

Low · CWE-200 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — The shared import preview masks sensitive headers and scrubs errors. The user template leaves the sample password blank. API validation omits rejected input.

**Verification or decision** — Retain a redacted preview and invalid-row result for the user and shared import dialogs.

[`frontend/src/components/ImportDialog.tsx:28`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/components/ImportDialog.tsx#L28) · [`frontend/src/pages/Users.tsx:48`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/Users.tsx#L48) · [`backend/app/main.py:280`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/main.py#L280)

### WSIQ-20

**Improper Neutralization of Formula Elements (CSV Injection) – Inconsistent Export Encoding**

Low · CWE-1236 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Shared export writers protect text while retaining numeric cells. Several custom-data writers still use separate implementations.

**Verification or decision** — Apply one text policy to labels, data and diagnostic files for CSV and XLSX.

[`frontend/src/lib/export.ts:57`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/export.ts#L57) · [`frontend/src/lib/invoiceExport.ts:171`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/invoiceExport.ts#L171) · [`frontend/src/lib/usageReports.ts:463`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/lib/usageReports.ts#L463)

#### 20.1 — Open

**IT note** — custom dataset CSV and XLSX writers pass raw text values, header labels included

**Current evidence** — Custom dataset CSV and XLSX output includes raw labels and text.

- [ ] Use shared safe text conversion for headers and values. Preserve numeric and date types.

**Closure evidence** — Both formats open with literal text and correct numeric calculations.

[`backend/app/services/custom_data.py:1413`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/custom_data.py#L1413) · [`backend/app/services/custom_data.py:1430`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/custom_data.py#L1430) · [`backend/app/services/custom_data.py:1456`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/custom_data.py#L1456)

#### 20.2 — Open

**IT note** — committed import-error CSV writes raw value/problem

**Current evidence** — The committed import error CSV writes raw field and problem text.

- [ ] Use the same safe writer for every diagnostic text field.

**Closure evidence** — Downloaded errors display as literal strings with correct row references.

[`backend/app/services/custom_data_import.py:563`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/custom_data_import.py#L563)

#### 20.3 — Open

**IT note** — preview problem CSV only quotes

**Current evidence** — Preview problem CSV applies quoting alone.

- [ ] Apply the shared spreadsheet text policy before CSV quoting.

**Closure evidence** — Preview and committed error files give equivalent safe results.

[`frontend/src/pages/CustomDataImportReview.tsx:114`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/src/pages/CustomDataImportReview.tsx#L114)

### WSIQ-21

**Allocation of Resources Without Limits – Attachment Storage and Bulk Reads Lack Byte Budgets**

Low · CWE-770 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Workspace storage has atomic reservation and reconciliation. Normal upload paths call the quota service. Browser and report projections restrict binary columns.

**Verification or decision** — Account for document duplication and budget cached page images independently.

[`backend/app/services/storage_quota.py:93`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/storage_quota.py#L93) · [`backend/app/api/vendor_master.py:694`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/vendor_master.py#L694) · [`backend/app/services/database_browser.py:140`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/database_browser.py#L140) · [`backend/app/services/report_catalog.py:173`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/report_catalog.py#L173)

#### 21.1 — Open

**IT note** — order amendment copies PO/SO documents into new rows without reserve_storage

**Current evidence** — PO/SO amendment copies duplicate binary data without the normal reservation.

- [ ] Reserve aggregate copied bytes in the transaction and release on rollback. Reconcile historical usage.

**Closure evidence** — At the workspace limit, failure leaves no partial amendment or counter change.

[`backend/app/api/vendor_master.py:1873`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/vendor_master.py#L1873) · [`backend/app/api/vendor_master.py:694`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/vendor_master.py#L694)

#### 21.2 — Open

**IT note** — page-image cache is outside quota and never capped, evicted or purged

**Current evidence** — Page images have a per-file read limit but no aggregate cache lifecycle was found.

- [ ] Set a total byte budget, expiry and eviction. Remove stale pages on deletion or purge.

**Closure evidence** — Repeated previews stay within budget and deletion clears applicable cache entries.

[`backend/app/services/operations/documents.py:342`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/documents.py#L342) · [`backend/app/services/operations/documents.py:367`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/documents.py#L367)

### WSIQ-22

**Use of Uninitialized Variable – Undefined Name Breaks Timeline Save**

Low · CWE-457 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — Single-item save passes the existing list to its writer and uses it in the audit summary. The comparison uses defined currencies. The reported undefined-name issue remains resolved.

**Verification or decision** — Related accuracy check outside the original defect — bulk replacement builds rows, yet its audit count uses len(existing). Verify totals when adding a new item. Use the final saved list for the count.

[`backend/app/services/operations/plans.py:153`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/plans.py#L153) · [`backend/app/services/operations/plans.py:346`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/plans.py#L346) · [`backend/app/services/ai_context.py:457`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/ai_context.py#L457) · [`backend/app/services/operations/plans.py:306`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/plans.py#L306)

### WSIQ-23

**Incorrect Authorization – AI and Analysis Paths Disclose AFE Figures Without afe:read**

Low · CWE-863 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Several dossier, comparison table and Cost Intelligence paths apply afe:read. Direct answers, model context and advice still need consistent enforcement.

**Verification or decision** — Apply permissions before composing any facts, narrative, model input or advice counts.

[`backend/app/services/ai_context.py:320`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/ai_context.py#L320) · [`backend/app/services/ai_context.py:496`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/ai_context.py#L496) · [`backend/app/services/cost_intelligence_ai.py:202`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/cost_intelligence_ai.py#L202)

#### 23.1 — Open

**IT note** — direct cost-position answer emits AFE planned, balance, Actual/AFE % and a forecast-vs-plan fact for daily-cost-only callers

**Current evidence** — Direct cost-position facts contain plan, utilization, remaining balance and forecast variance under daily-cost access.

- [ ] Build all facts, hints and prose from an authorized projection. Keep permitted actuals.

**Closure evidence** — With and without afe:read, compare each answer field against the respective permitted dataset.

[`backend/app/services/assistant.py:1269`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/assistant.py#L1269) · [`backend/app/services/assistant.py:2352`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/assistant.py#L2352)

#### 23.2 — Open

**IT note** — forecast answer emits planned final cost and over-budget variance without afe:read

**Current evidence** — The forecast helper produces planned final cost and over-budget variance without receiving AFE permissions.

- [ ] Pass explicit capabilities to forecast composition. Omit restricted comparison fields without authorization.

**Closure evidence** — Daily-cost readers see permitted information only. Authorized reviewers retain the plan comparison.

[`backend/app/services/assistant.py:1390`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/assistant.py#L1390) · [`backend/app/services/assistant.py:2346`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/assistant.py#L2346)

#### 23.3 — Open

**IT note** — two-well model context still includes Actual/AFE delta when AFE figures are withheld

**Current evidence** — The two-well table hides restricted figures but the model context still includes a calculated Actual/AFE delta.

- [ ] Gate both currency branches before model input is built.

**Closure evidence** — Inspect the generated context as well as the visible table for same and different currencies.

[`backend/app/services/ai_context.py:487`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/ai_context.py#L487) · [`backend/app/services/ai_context.py:612`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/ai_context.py#L612)

#### 23.4 — Open

**IT note** — advice audience_permission (default daily-cost:read) is used only to choose notification recipients; the list requires only assistant:read and never filters by it

**Current evidence** — Advice recipients use audience_permission. The list uses assistant:read and lacks the same audience predicate.

- [ ] Enforce the audience before pagination and counts, and reuse that scope wherever advice is retrieved.

**Closure evidence** — List items, totals and any detail view agree with the permitted audience.

[`backend/app/api/advisory.py:77`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/advisory.py#L77) · [`backend/app/services/advisory/service.py:164`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/advisory/service.py#L164) · [`backend/app/services/advisory/service.py:274`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/advisory/service.py#L274)

### WSIQ-24

**Incorrect Authorization – Missing Separation of Duties on Plan Approval**

Low · CWE-863 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — The original well plan approval route uses a separate permission and checks creator identity. The Owner exception excludes MH additions. Related approval and role changes remain open.

**Verification or decision** — Enforce independent decisions consistently and review actual grants in upgraded workspaces.

[`backend/app/api/sow_adjustment.py:144`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/sow_adjustment.py#L144) · [`backend/app/services/sow_adjustment.py:1026`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/sow_adjustment.py#L1026) · [`backend/app/services/sow_adjustment.py:1145`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/sow_adjustment.py#L1145) · [`backend/app/services/sow_adjustment.py:2160`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/sow_adjustment.py#L2160)

#### 24.1 — Open

**IT note** — delete_user checks only self and Owner, never assert_assignable(user, item.roles); the guard runs at :95, :126, :167-168, :201, :218, :233

**Current evidence** — User deletion checks self and Owner but lacks the existing target-role authority check.

- [ ] Apply the same authority check to the complete current role set before deletion.

**Closure evidence** — Delegated administrators manage only users within their authority.

[`backend/app/api/rbac.py:148`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/rbac.py#L148) · [`backend/app/api/rbac.py:126`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/rbac.py#L126)

#### 24.2 — Open

**IT note** — apply-template replace omits the guard on the current role, so a higher-privilege role can be stripped

**Current evidence** — Template replacement checks proposed permissions without validating authority over the current role.

- [ ] Check current and proposed privileges before changing a role.

**Closure evidence** — A delegated administrator cannot replace an out-of-scope role. Authorized changes remain audited.

[`backend/app/api/rbac.py:306`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/rbac.py#L306) · [`backend/app/api/rbac.py:335`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/rbac.py#L335)

#### 24.3 — Open

**IT note** — report approval sets approved_by without comparing submitted_by; role_templates.py:114-115 grants submit + approve together

**Current evidence** — Operations approval records the approver without comparing the submitter. Templates can grant both rights.

- [ ] Persist stable actor identities on each submitted revision. Require an independent approver under the agreed policy.

**Closure evidence** — Same-person approval is refused and a separate qualified approver succeeds, including resubmissions.

[`backend/app/services/operations/reports.py:3002`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/reports.py#L3002) · [`backend/app/services/operations/reports.py:3098`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/reports.py#L3098) · [`backend/app/services/role_templates.py:115`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/role_templates.py#L115)

#### 24.4 — Open

**IT note** — adjustment create and decide share adjustment-manage; decide_adjustment never compares approved_by with created_by

**Current evidence** — Invoice adjustment creation and decision share adjustment-manage. The service does not compare the creator and decision maker.

- [ ] Separate authority to decide and compare immutable actor IDs.

**Closure evidence** — Creator cannot decide the same adjustment. Independent decisions preserve both identities.

[`backend/app/api/invoice_management.py:491`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/invoice_management.py#L491) · [`backend/app/services/invoice_payments.py:881`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/invoice_payments.py#L881) · [`backend/app/services/invoice_payments.py:902`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/invoice_payments.py#L902)

#### 24.5 — Open

**IT note** — finalize_entry sets finalized_by without comparing the preparer; role_templates.py:83, 89 grant reconcile + reconcile-finalize together

**Current evidence** — Reconciliation supports immediate, update, standalone and bulk finalization. A dedicated permission alone does not ensure independence.

- [ ] Apply one preparer-versus-finalizer policy to every entry path, including mud settlements.

**Closure evidence** — All entry paths enforce independent review and retain the original preparer and finalizer.

[`backend/app/services/cost_reconciliation.py:3443`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/cost_reconciliation.py#L3443) · [`backend/app/services/cost_reconciliation.py:3686`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/cost_reconciliation.py#L3686) · [`backend/app/services/cost_reconciliation.py:3729`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/cost_reconciliation.py#L3729) · [`backend/app/services/cost_reconciliation.py:3899`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/cost_reconciliation.py#L3899) · [`backend/app/services/role_templates.py:83`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/role_templates.py#L83)

#### 24.6 — Open

**IT note** — skipping a plan activity re-codes or clears daily-report line codes under ops-plan:update alone, while the dedicated timeline-code routes require ops-report:update

**Current evidence** — A plan skip can move or clear draft report coding. New progress checks protect measured blocks but do not confer report authority.

- [ ] Require ops-report:update when a plan change also writes report lines. Preserve existing measurement guards.

**Closure evidence** — Plan-only edits still work when no report changes. Line mutations require both rights and are atomic.

[`backend/app/api/operations.py:1179`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/operations.py#L1179) · [`backend/app/services/operations/seq_codes.py:982`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/seq_codes.py#L982) · [`backend/app/services/operations/seq_codes.py:1011`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/seq_codes.py#L1011) · [`backend/app/services/operations/seq_codes.py:1026`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/seq_codes.py#L1026)

#### 24.7 — Inventory

**IT note** — backfill copies legacy verify/approve into the three new stages, so an upgraded invoice-preparer role holds all four

**Current evidence** — Migration maps legacy grants to several sign-off stages. Runtime still checks assignment and capability. Actual role combinations depend on local data.

- [ ] Compare upgraded assignments with approved role templates. Review excess grants before any targeted correction.

**Closure evidence** — Document expected versus actual grants and stage assignments for each upgraded role.

[`backend/alembic/versions/f8a1c6d2e940_invoice_digital_approvals.py:34`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/alembic/versions/f8a1c6d2e940_invoice_digital_approvals.py#L34) · [`backend/alembic/versions/f8a1c6d2e940_invoice_digital_approvals.py:104`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/alembic/versions/f8a1c6d2e940_invoice_digital_approvals.py#L104) · [`backend/app/services/invoice_processing.py:1634`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/invoice_processing.py#L1634) · [`backend/app/services/role_templates.py:129`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/role_templates.py#L129)

### WSIQ-25

**Use of Unmaintained Third-Party Components – Build and Dependency Assurance Gaps**

Low · CWE-1104 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — The web image installs as node. CI defines HTTP and HTTPS checks and audits three Python requirement sets. Dependabot covers Docker and Compose. Only the frontend npm lock remains.

**Verification or decision** — Obtain current CI and dependency reports. The later Flutter pilot requires separate assurance. This finding does not establish package freshness.

[`frontend/Dockerfile:2`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/frontend/Dockerfile#L2) · [`.github/workflows/security.yml:42`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/.github/workflows/security.yml#L42) · [`.github/workflows/security.yml:150`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/.github/workflows/security.yml#L150) · [`.github/dependabot.yml:18`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/.github/dependabot.yml#L18)

### WSIQ-26

**Incorrect Authorization – Guide Capability Not Enforced at the Route**

Info · CWE-863 · IT verdict **Fixed - verified** · Current **Fixed in source**

**Controls retained** — The four reviewed guide routes declare assistant:read. The service check remains. Business Dashboard export authorization is a route dependency.

**Verification or decision** — Retain route inventory and permission tests for the reviewed guide and dashboard endpoints.

[`backend/app/api/assistant.py:27`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/assistant.py#L27) · [`backend/app/api/assistant.py:43`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/assistant.py#L43) · [`backend/app/api/assistant.py:82`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/assistant.py#L82) · [`backend/app/api/assistant.py:150`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/assistant.py#L150) · [`backend/app/api/business_dashboard.py:116`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/business_dashboard.py#L116)

### WSIQ-27

**Time-of-Check Time-of-Use (TOCTOU) – Backup Path Containment Check-Then-Use**

Info · CWE-367 · IT verdict **Partially Fixed** · Current **Partial**

**Controls retained** — Archive read and unlink use descriptor-relative checks on supported systems. Restore hashes and parses a private snapshot. Other write paths still depend on filenames.

**Verification or decision** — Finish the same filesystem policy for creation, staging, import and preview storage.

[`backend/app/services/backup.py:178`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L178) · [`backend/app/services/backup.py:207`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L207) · [`backend/app/services/backup.py:239`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L239) · [`backend/app/api/backup.py:400`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/backup.py#L400)

#### 27.1 — Open

**IT note** — archive creation checks the .partial path then opens it by path; a swap can change the write target

**Current evidence** — Archive creation validates a partial filename and later opens it by path. Final publication already has safeguards.

- [ ] Use exclusive creation under a trusted directory handle with restrictive permissions and safe publication.

**Closure evidence** — Verify creation, cancellation and cleanup stay in the intended directory on the target OS.

[`backend/app/services/backup.py:650`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L650) · [`backend/app/services/backup.py:668`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L668) · [`backend/app/services/backup.py:702`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L702)

#### 27.2 — Open

**IT note** — shared page-image cache lacks 0700 and uses path-based reads/writes, not O_NOFOLLOW

**Current evidence** — The shared page cache uses a temporary directory with ordinary path reads and writes.

- [ ] Use a service-owned private cache and validated handles. Combine with the byte budget from 21.

**Closure evidence** — Verify directory ownership, modes, safe opening and cleanup.

[`backend/app/services/operations/documents.py:342`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/documents.py#L342) · [`backend/app/services/operations/documents.py:368`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/operations/documents.py#L368)

#### 27.3 — Open

**IT note** — settings write probe and restore/import temp directories use path-based filesystem calls

**Current evidence** — Settings probe and staging/import directories still rely on path operations. Restore already uses a private temporary file.

- [ ] Apply the same trusted directory and ownership checks to probes and temporary roots.

**Closure evidence** — Verify permission checks and cleanup after both successful and failed operations.

[`backend/app/api/backup.py:272`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/backup.py#L272) · [`backend/app/api/backup.py:433`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/api/backup.py#L433) · [`backend/app/services/backup.py:246`](https://github.com/praveen-christuraj/WellSenseIQ/blob/65e8a7a286fc4cd7605720db85da6a9f00cac129/backend/app/services/backup.py#L246)

## Verification

Historical test results from isolated SQLite runs. Repeat relevant checks against the implementation branch and record the tested commit.

| Area | Result | Command target in backend | What the check establishes |
| --- | --- | --- | --- |
| Audit CSV | 9 passed, 2 deselected, 9 warnings in 53.27s | tests/test_audit.py filtered to audit_csv or audit_export | Pre-event membership, exact cap, overflow, WAT and tenant selection, concurrent insert and resource cleanup. |
| Security workflows | 16 passed, 21 warnings in 81.20s (0:01:21) | tests/test_security_workflows.py | Recovery lifecycle, account transitions, notifications and task workflows. No proof of historical data conversion. |
| Backup and recovery | 25 passed, 23 warnings in 218.44s (0:03:38) | tests/test_backup.py | Existing backup, lease, task, retention, archive and restore cases. No general guarantee of preservation across schema upgrades. |
| Migration graph | f8c31b6a029e (head) | alembic heads | Single source head. Live migration state and effective database role grants remain unverified. |
| Warnings | 53 across the three runs | Starlette test client, Alembic config and SQLAlchemy noload | Deprecation warnings warrant maintenance review. No failing assertions. |

## History

**Basis of comparison** — The 28 Dec 2026 workbook revisits 27 findings from 5 Dec. It supplies source extracts without a commit ID. The comparison uses those extracts and current main. The last ten first-parent commits span 5ddc668 exclusive through 65e8a7a inclusive. Git commits cannot identify the exact package sent to IT or the number of pushes.

**Audit receipts  /  WSIQ-15** — The old count, receipt and second query appear in c58d1f3. Commit 03a49f8 changed membership to a single result. Commit bf06f68 added bounded spooling and cleanup. Both precede the last ten commits. The separate UTC date issue remains.

**Mud and completion data  /  WSIQ-09** — The mud settlement migration adds mud_settlement_sources with a cascading link to cost_reconciliations. The completion migration adds progress_target, progress_unit and progress_reading. Use both as cross-version restore fixtures. No production data loss was observed or tested.

**Permissions  /  WSIQ-23 and 24** — Recent changes include completion measurement guards and reconciliation logic. Those checks do not decide who may change a report or finalize a reconciliation. The AI context edit in the window updates workflow guidance and leaves the comparison delta logic in place.

**Scope boundary** — The Android pilot and new domain features entered after earlier reviews. This is a check of the supplied findings, not independent assurance for the mobile client, every package, the VM or deployed data. A fresh sign-off needs the build SHA, PostgreSQL evidence, role inventories and an IT review of exceptions.

**[`65e8a7a286fc4cd7605720db85da6a9f00cac129`](https://github.com/praveen-christuraj/WellSenseIQ/commit/65e8a7a286fc4cd7605720db85da6a9f00cac129)** — Track verified completion quantities and milestones with weighted progress and activity timelines

**[`80eff130cedba06e76875882cf1c7421de41cd38`](https://github.com/praveen-christuraj/WellSenseIQ/commit/80eff130cedba06e76875882cf1c7421de41cd38)** — Resolve completion progress from verified activity checkpoints and support audited late report links

**[`883b07a6bd494561ddfa785b9c8f46c5c6014881`](https://github.com/praveen-christuraj/WellSenseIQ/commit/883b07a6bd494561ddfa785b9c8f46c5c6014881)** — Apply Android pilot compilation and fixture harness fixes and lock Flutter dependencies

**[`30ed0a1b9b6284dc3d7b34d0c72921443626ba39`](https://github.com/praveen-christuraj/WellSenseIQ/commit/30ed0a1b9b6284dc3d7b34d0c72921443626ba39)** — Merge pull request #264 from praveen-christuraj/arena/c7e3e6f9-wellsenseiq

**[`157f9eaaeac10459663c6830837180aa5256ca30`](https://github.com/praveen-christuraj/WellSenseIQ/commit/157f9eaaeac10459663c6830837180aa5256ca30)** — Plan standalone Flutter mobile folder and Arena.ai read-only Android pilot

**[`f2cfb5289a170adf50a11aca12e5b0d364e60c4c`](https://github.com/praveen-christuraj/WellSenseIQ/commit/f2cfb5289a170adf50a11aca12e5b0d364e60c4c)** — Price new mud consumption by revision, settle section costs and fit Completion covers

**[`9f074ffb8ecfb49827624c7147e8e516c0770ed7`](https://github.com/praveen-christuraj/WellSenseIQ/commit/9f074ffb8ecfb49827624c7147e8e516c0770ed7)** — Reload committed Operations block timestamps in draft save responses

**[`d3f88da44e2ddedd2d025c2c738ba630c81be23a`](https://github.com/praveen-christuraj/WellSenseIQ/commit/d3f88da44e2ddedd2d025c2c738ba630c81be23a)** — Verify replacement AFE coverage and preserve signed worksheet history

**[`a740a4bf938a1908e4c697a5df25c91ff0d508ba`](https://github.com/praveen-christuraj/WellSenseIQ/commit/a740a4bf938a1908e4c697a5df25c91ff0d508ba)** — Verify supplementary AFE funding and signed Daily Cost worksheet history

**[`caa1f5c47128ede874f58223dae5ef18978c6603`](https://github.com/praveen-christuraj/WellSenseIQ/commit/caa1f5c47128ede874f58223dae5ef18978c6603)** — Keep Daily Cost worksheet timestamps consistent on submit and reopen

## Implementation handoff

For each note, record the assignee, implementation commit, retest result, supporting evidence and IT decision in the pull request. Mark missing evidence as pending. Include a separate row for the WSIQ-22 bulk audit count observation.
