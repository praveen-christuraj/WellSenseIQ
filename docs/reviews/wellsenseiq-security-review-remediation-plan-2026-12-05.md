# WellSenseIQ — 1st-Level IT Security Review Correlation Report & Remediation Plan

- **Source review file:** `docs/reviews/WellSenseIQ_review.xlsx` (last modified `2026-12-05T13:25:23Z` by Sumit Bharat Kalaria)
- **Assessment type:** Static Application Security Assessment (SAST, read-only)
- **Reviewed by:** Sumit Kalaria (CyberSecurity Team) | **Review window:** 24 November 2026 – 05 December 2026
- **Standards referenced:** OWASP Top 10 (2021) | CWE (Common Weakness Enumeration)
- **Correlation date:** 2026-12-05
- **Correlated repository state:** Branch `arena/9ad762ee-wellsenseiq` at commit `e70ef90c93ddda4e01d92161a21e8822778bc3af`
- **Live baseline vs. reviewed snapshot:**
  - API contract version: **`0.36.0`** (`backend/app/main.py:30`, `frontend/src/lib/api.ts:12`)
  - Alembic revisions: **83 files, single head `a3b7d9e1f402`** (`a3b7d9e1f402_add_cost_reconciliations.py`) — *reviewed snapshot had 72 files and 2 heads*
  - Route inventory: **707 routes, 0 violations** (`docs/SECURITY_ROUTE_INVENTORY.json`) — *reviewed snapshot had 570 routes*
  - Reflected ORM tables: **166 `__tablename__` models**
- **Report status:** **Awaiting owner review and approval — NO application code has been modified.** Per user directive, no `pytest` or `gh` checks were executed.
- **Classification:** Internal (contains security weakness details; handle accordingly).

---

## 1. Executive Summary

The 1st-level IT Security SAST review recorded **27 findings** (`WSIQ-01` through `WSIQ-27`): **0 Critical, 2 High, 12 Medium, 11 Low, and 2 Info** across **10 Vulnerabilities, 3 Defects, 12 Hardening items, and 2 Observations**.

Because the review examined an earlier repository snapshot (72 migrations / 570 routes, predating the late-November/early-December 2026 PO/SO line items, Well Operations daily-report rework, Digital IDVS approval workflow, and Services & Consumables Cost Reconciliation releases), every finding and its *"Applies to:"* sibling scope was correlated line-by-line against commit `e70ef90c`.

### High-Level Disposition

| Status | Count | Finding IDs |
|---|---:|---|
| **Fully Resolved** | **0** | — |
| **Partially Resolved** | **1** | `WSIQ-01` (1 of 3 sub-issues resolved: dual Alembic heads merged by `c8e4a2f91b30`; `.dockerignore` and `audit` schema migration defects remain **OPEN**) |
| **Open (Confirmed)** | **25** | `WSIQ-02` – `WSIQ-25`, `WSIQ-27` (line numbers shifted on several files due to newer releases) |
| **Open — Severity Upgrade Recommended** | **1** | `WSIQ-26` (Excel rated **Info / Observation** assuming service-layer enforcement; in fact `/assistant/memory` and `/assistant/history` have **no** `assistant:read` check at all, and `/assistant/overview` is only partially gated → recommend **Low / Vulnerability**) |
| **Total Excel Findings** | **27** | |
| **Additional Findings / Variants Found** | **10** | `B-01` – `B-10` (see Section 3 — notably a newly introduced `NameError` in `ai_context.py:471,473`, a second unescaped HTML tooltip in `BusinessDashboard.tsx:399`, missing `is_active` check on `/auth/reset-password`, and empty-string workspace bypass in `restore_archive`) |

### Severity & Category Distribution

| Severity | Excel Count | Post-Correlation Active Count | Recommended Re-Rating |
|---|---:|---:|---|
| Critical | 0 | 0 | — |
| High | 2 | 2 | `WSIQ-01` (still release-blocking), `WSIQ-02` |
| Medium | 12 | 12 | `WSIQ-03` – `WSIQ-14` |
| Low | 11 | **12** | `WSIQ-15` – `WSIQ-25` **+ `WSIQ-26` (upgraded from Info)** |
| Info | 2 | **1** | `WSIQ-27` |
| **Total** | **27** | **27** | *(plus `B-01`–`B-10` folded into the corresponding waves)* |

*(Excel Category counts: Vulnerability 10, Defect 3, Hardening 12, Observation 2, Process 0. Upgrading `WSIQ-26` changes Vulnerability to 11 and Observation to 1.)*

### IT Security Control Effectiveness Snapshot (from `Summary` sheet)

| Domain | Review Rating | Correlation Note (2026-12-05) |
|---|---|---|
| Authentication and session management | Strong | Confirmed; fix `WSIQ-05`, `WSIQ-16`, `WSIQ-17` to harden tombstones, logout, rotation, and lockout counter. |
| Authorization and RBAC | Adequate | Route inventory grew 570 → 707 routes (0 violations); fix `WSIQ-03`, `WSIQ-06`, `WSIQ-07`, `WSIQ-23`, `WSIQ-24`, `WSIQ-26`. |
| Multi-tenant isolation | Strong | Core app scoping strong; **exception:** Backup restore (`WSIQ-02` + `B-05`) and archive paths (`WSIQ-11`) require immediate fix. |
| Injection resistance | Strong | Confirmed (no raw SQL interpolation, no `eval`/`exec`/`pickle`/`subprocess`). |
| Secrets and configuration management | Strong | Confirmed (`_SECRET_FIELDS` masking, production fail-closed checks). |
| Upload custody and file handling | Adequate | All 3 attachment tables are DB-backed (`LargeBinary`); unify magic-byte sniffing (`WSIQ-04`) and add workspace quotas (`WSIQ-21`). |
| Parser and resource-limit hardening | Needs improvement | Workbook reader (`workbooks.py`) is bounded; PDF parsing (`openwells.py` + 3 sibling `PdfReader` sites) still lacks expansion cap and timeout (`WSIQ-04`). |
| Browser-side rendering safety | Adequate | Strict CSP holds; **two** unescaped ECharts HTML tooltips found in `BusinessDashboard.tsx` (`WSIQ-13` + `B-04`). |
| Export and spreadsheet safety | Adequate | `export.ts` (`exportXlsx`) and `matrixWorkbook.ts` already use `spreadsheetText`; 3 client paths + 1 backend header still bypass (`WSIQ-20`). |
| Dependency and supply-chain posture | Strong | Hash-verified installs & digest pins remain; extend `pip-audit` & Dependabot (`WSIQ-25`). |
| CI/CD security gates | Adequate | All Actions SHA-pinned; HSTS assertion still contradicts default HTTP web build (`WSIQ-25`). |
| Deployment hardening (runtime) | Strong | Internal network, non-root read-only containers, dropped caps, distinct DB roles confirmed. |
| Deployment correctness (packaging) | **Broken** | Alembic dual heads resolved, **but** `backend/.dockerignore` still drops `start-hosted.sh` and `f2a6c8d41e07` audit grants still break under `wellcosting_migrator` (`WSIQ-01`). |
| Auditability and logging | Adequate | 21+ client-side `/export-audit` routes accept caller-supplied counts/labels; `audit_logs` FK still uses `CASCADE` (`WSIQ-08`). |

---

## 2. Master Correlation Matrix (`WSIQ-01` – `WSIQ-27`)

| ID | Title | Cat. | Excel Sev. | Rec. Sev. | CWE / OWASP | Status (2026-12-05) | Verified Current Location(s) | Fix Wave |
|---|---|---|---:|---:|---|---|---|---|
| **WSIQ-01** | Deployment Path Cannot Complete (Migrations, Entrypoint, Audit Grants) | Defect | High | High | CWE-665 / A05 | **Partially Resolved** (1/3 fixed; 2/3 OPEN) | Heads merged in `c8e4a2f91b30` (head `a3b7d9e1f402`). Open: `backend/.dockerignore:1-8`, `backend/Dockerfile:19,26`, `backend/alembic/versions/f2a6c8d41e07_append_only_audit_grants.py:29-45`, `scripts/postgres-init-roles.sh:29-44` | Wave 1 |
| **WSIQ-02** | Cross-Tenant Write & Unverified Archive on Restore | Vuln | High | High | CWE-639 / A01 | **Open** (+ `B-05`) | `backend/app/services/backup.py:700-756, 787, 1181-1260, 1460-1467`; `models/backup.py:140-185` | Wave 3 |
| **WSIQ-03** | Report & Database Browser Bypass Read/Export Permissions | Vuln | Medium | Medium | CWE-863 / A01 | **Open** (+ `B-08`) | `api/report_builder.py:180-188, 356, 400, 414`; `schemas/report_builder.py:141`; `services/report_catalog.py:136-182`; `services/report_engine.py:807-859, 1106-1110`; `api/database_browser.py:156`; `services/database_browser.py:42, 136-168` | Wave 5 |
| **WSIQ-04** | Unrestricted File Upload – Client-Declared Type & Unbounded Parser | Vuln | Medium | Medium | CWE-434 / A04 | **Open** (shifted + `B-06`) | `services/invoice_processing.py:1033-1038, 2248-2295`; `api/invoice_processing.py:294-302`; `services/operations/documents.py:86-90, 316-318`; `services/operations/openwells.py:365-380`; `services/operations/ops_ai.py:1261`; `services/operations/survey_import.py:290`; `api/vendor_master.py:648-662, 3543, 3682` | Wave 4 |
| **WSIQ-05** | Sessions Survive Sign-Out, Deactivation & Password Change | Vuln | Medium | Medium | CWE-613 / A07 | **Open** | `api/auth.py:73-91, 165-226, 255-282`; `api/rbac.py:121-136`; `frontend/src/context/AuthContext.tsx:22, 38` | Wave 2 |
| **WSIQ-06** | Password Recovery Overrides Administrative State | Vuln | Medium | Medium | CWE-863 / A01 | **Open** (+ `B-03`) | `api/security.py:129-149, 195-265, 353-401, 498-523, 572, 895-910`; `services/workflow.py:117-128` | Wave 2 |
| **WSIQ-07** | Security Summary Discloses Recovery Queue to Unlock Role | Vuln | Medium | Medium | CWE-863 / A01 | **Open** | `api/security.py:160-171, 282-312` | Wave 2 |
| **WSIQ-08** | Export Records Misstate Generation & Disappear on Workspace Deletion | Vuln | Medium | Medium | CWE-778 / A09 | **Open** (shifted) | `models/entities.py:104`; `api/report_builder.py:447-482`; `frontend/src/components/DataTable.tsx:318-326`; `frontend/src/pages/CustomReportViewer.tsx:122-135`; + 20 sibling `/export-audit` routes | Wave 5 |
| **WSIQ-09** | Restore Erases Data Newer Than the Archive | Hard. | Medium | Medium | CWE-459 / A01 | **Open** | `services/backup.py:664-677, 700-768, 791-803, 1138-1166, 1228-1251` | Wave 3 |
| **WSIQ-10** | Retention Deletes or Orphans Required Archives | Hard. | Medium | Medium | CWE-459 / A02 | **Open** (+ `B-07`) | `services/backup.py:98, 970-1034, 1318-1371, 1537-1557` | Wave 3 |
| **WSIQ-11** | Archive Paths Not Workspace-Unique | Hard. | Medium | Medium | CWE-639 / A01 | **Open** | `services/backup.py:126-143, 491, 855-866, 1329, 1487`; `api/backup.py:382-396` | Wave 3 |
| **WSIQ-12** | Unusable Archives (Uncompressed `.gz`) & Stale Running Jobs | Hard. | Medium | Medium | CWE-684 / A05 | **Open** | `services/backup.py:99, 207-214, 459, 557, 839`; `models/backup.py:104` | Wave 3 |
| **WSIQ-13** | Stored XSS – Unescaped ECharts HTML Tooltip | Vuln | Medium | Medium | CWE-79 / A03 | **Open** (shifted + `B-04`) | `frontend/src/pages/BusinessDashboard.tsx:391-403, 446-460` (`classificationOption` at `:422` uses `richText`); `WellTrajectory.tsx:83-96, 193-205` | Wave 1 |
| **WSIQ-14** | Saving a Draft Updates the Published Report | Defect | Medium | Medium | CWE-841 / A04 | **Open** | `frontend/src/pages/ReportDesigner.tsx:98-125, 311-313`; `api/report_builder.py:265-277, 300-314, 400-406`; `services/report_store.py:154, 221-235` | Wave 5 |
| **WSIQ-15** | Audit Date Boundaries & Row Caps Produce Incomplete Exports | Hard. | Low | Low | CWE-682 / A09 | **Open** | `api/audit.py:37-40`; `frontend/src/pages/AuditLog.tsx:29, 36, 81-83`; `services/report_engine.py:50-51, 875-883, 984-995, 1106`; `api/report_builder.py:447`; `CustomReportViewer.tsx:120`; `api/security.py:326-328` | Wave 5 |
| **WSIQ-16** | Session Rotation Evicts Devices & Revokes Across Tabs | Hard. | Low | Low | CWE-362 / A07 | **Open** | `api/auth.py:73-91, 199-205`; `frontend/src/lib/api.ts:14, 24-29` | Wave 2 |
| **WSIQ-17** | Non-Atomic Account Lockout Counter | Hard. | Low | Low | CWE-362 / A07 | **Open** | `api/auth.py:122-125` *(note: `core/request_security.py` `throttle()` IS already atomic)* | Wave 2 |
| **WSIQ-18** | Notification Read Receipts Destroyed & Misreported | Hard. | Low | Low | CWE-778 / A09 | **Open** (+ `B-09`) | `api/security.py:744-751, 777-791, 846-870` | Wave 2 |
| **WSIQ-19** | Temporary Passwords Rendered in Import Preview | Hard. | Low | Low | CWE-200 / A02 | **Open** | `frontend/src/pages/Users.tsx:14, 48-50, 64`; `frontend/src/components/ImportDialog.tsx:76` | Wave 2 |
| **WSIQ-20** | CSV Injection – Inconsistent Export Encoding & Header Param | Hard. | Low | Low | CWE-1236 / A03 | **Open** (4 sub-items; `export.ts` OK) | `frontend/src/lib/usageReports.ts:462, 474`; `frontend/src/lib/invoiceExport.ts:171, 175-182`; `frontend/src/pages/CostIntelligence.tsx:354`; `api/record_templates.py:42-60`; `frontend/src/lib/databaseBrowser.ts:87-93` | Wave 5 |
| **WSIQ-21** | Attachment Storage & Bulk Reads Lack Byte Budgets | Hard. | Low | Low | CWE-770 / A04 | **Open** (shifted) | `api/vendor_master.py:701, 846-850`; `models/vendor_master.py:158`; `models/invoice_processing.py:678`; `models/operations.py:452`; `services/database_browser.py:107-109, 233-242`; `services/report_catalog.py:178`; `services/report_engine.py:841, 904` | Wave 4 |
| **WSIQ-22** | Undefined Name `rows` Breaks Timeline Save (`NameError`) | Defect | Low | Low | CWE-457 / A05 | **Open** (+ `B-01`) | `backend/app/services/operations/plans.py:133, 273-306` *(plus `ai_context.py:471, 473`)* | Wave 1 |
| **WSIQ-23** | AI & Analysis Paths Disclose AFE Figures Without `afe:read` | Vuln | Low | Low | CWE-863 / A01 | **Open** (shifted) | `services/ai_context.py:320-367, 370-665, 1081-1122`; `services/assistant.py:2161, 2197, 2222`; `services/cost_intelligence_ai.py:218-219` | Wave 4 |
| **WSIQ-24** | Missing Separation of Duties on Well Plan Approval | Vuln | Low | Low | CWE-863 / A01 | **Open** | `api/sow_adjustment.py:121-163`; `services/sow_adjustment.py:675-714`; `models/sow_adjustment.py:468` | Wave 4 |
| **WSIQ-25** | Build & Dependency Assurance Gaps (5 CI/Docker/Lock items) | Hard. | Low | Low | CWE-1104 / A06 | **Open** (+ `B-10`) | `frontend/Dockerfile:5-8, 29-37`; `.github/workflows/security.yml:42, 128`; `.github/dependabot.yml`; `backend/requirements-dev.txt`; `backend/requirements-tools.txt`; `package-lock.json` (root) | Wave 1 |
| **WSIQ-26** | Guide Capability Not Enforced at Route (and Missing in Service!) | Obs. → **Vuln** | Info | **Low** | CWE-863 / A01 | **Open — Worse Than Rated** (`B-02`) | `api/assistant.py:27, 43, 72, 141`; `services/assistant.py:668, 2542, 2593` | Wave 1 |
| **WSIQ-27** | Backup Path Containment Check-Then-Use (TOCTOU) | Obs. | Info | Info | CWE-367 / A01 | **Open** | `services/backup.py:146-162, 165-170, 557, 899-900`; `api/backup.py:390-396` | Wave 3 |

---

## 3. Additional Issues & Variants Discovered During Correlation (`B-01` – `B-10`)

These items were **not** reported in `WellSenseIQ_review.xlsx` (either newly introduced after the reviewed snapshot or uncovered by repo-wide variant hunting). Including them avoids partial fixes and prevents shipping known bugs.

| Ref | Related Finding | Severity / Cat. | Location | What Was Found |
|---|---|---|---|---|
| **B-01** | `WSIQ-22` | **Low–Med / Defect** | `backend/app/services/ai_context.py:449, 471, 473` | Repo-wide Python `symtable`/AST scan found **two additional undefined variables**: inside `build_well_comparison()` (2-well branch), line 449 binds `ca, cb = ta.currency, tb.currency`, while lines 471 and 473 (added 2026-12-04 for Cost Reconciliation) call `_signed_money(cur_a, ...)` and `_signed_money(cur_b, ...)`. Comparing any two wells with mud or S&C cost reconciliations raises `NameError` (HTTP 500). |
| **B-02** | `WSIQ-26` | **Low / Vulnerability** | `backend/app/api/assistant.py:27, 72, 141`; `services/assistant.py:668, 2542, 2593` | Unlike `POST /assistant/ask`, `GET /assistant/memory` (`list_memory(db, org)`) and `GET /assistant/history` (`conversation_history`) perform **no** `assistant:read` check even inside the service. Any authenticated user without `assistant:read` can read all workspace memory rules (and trigger `seed_memory` writes) and their old transcript. `GET /assistant/overview` only gates `data_checks`, still returning memory counts and recent questions. |
| **B-03** | `WSIQ-06` | **Medium / Vulnerability** | `backend/app/api/security.py:240-262` | `POST /auth/reset-password` does **not** check `user.is_active`. If an admin deactivates an account *after* approving a reset code, the user can still redeem the code and change the password. |
| **B-04** | `WSIQ-13` | **Medium / Vulnerability** | `frontend/src/pages/BusinessDashboard.tsx:391-403`; `WellTrajectory.tsx:83-96, 193-205` | `mixOption` (`BusinessDashboard.tsx:399`) interpolates `item.name` into `<b>${item.name ?? ''}</b><br/>` without `renderMode: 'richText'` or HTML escaping. `WellTrajectory.tsx` also returns `<b>...</b><br/>` tooltips (currently numeric `fmtDepth` outputs, still safer to unify under `richText` or escaping). |
| **B-05** | `WSIQ-02` | **High / Vulnerability** | `backend/app/services/backup.py:752-756, 787, 1184` | Three extra restore gaps: (1) `restore_archive:787` checks `if scope == "workspace" and archive_org and archive_org != organization_id:` — an empty string `""` in `manifest["organization"]["id"]` is falsy and bypasses the workspace check; (2) `pending_self_references` (`:752-756`) updates by PK with no `organization_id` predicate; (3) `execute_restore_request:1184` does not re-check `job.organization_id == request.organization_id`; (4) child tables without a direct `organization_id` column can insert rows pointing at another tenant's parent FK if validation checks only `row.get("organization_id")`. |
| **B-06** | `WSIQ-04` | **Medium / Hardening** | `services/operations/documents.py:87, 316-318, 338`; `services/operations/ops_ai.py:1261` | Additional unbounded `PdfReader` call sites beyond `openwells.py` (`documents.py:318` + optional `fitz` rasterization, `ops_ai.py:1261`, `ai_knowledge.py:78`). Also `operations/documents.py:87` permits `.xlsm` (macro-enabled Excel) contrary to the repo's design rule in `.agent/memory/project.md` (*"macro content rejected"*). |
| **B-07** | `WSIQ-10` | **Medium / Hardening** | `backend/app/services/backup.py:1537-1557` | `delete_job()` checks `_protected_job_ids()` but **ignores `job.retention_hold`**, allowing manual deletion of a legal/retention-held archive. |
| **B-08** | `WSIQ-03` | **Low / Hardening** | `services/database_browser.py:42-46`; `models/backup.py:99` | `backup_jobs.file_path` is explicitly documented as *"server-side only; the API never returns it"*, yet Database Browser and Report Builder expose `backup_jobs.file_path` (plus `password_reset_requests`, `assistant_conversations`, `user_notifications`, `workflow_tasks`, `record_templates`, `report_definitions`, `report_definition_versions.design_snapshot`, `announcements`). |
| **B-09** | `WSIQ-18` | **Low / Hardening** | `backend/app/api/security.py:860-870` | `DELETE /notifications/{id}` hard-deletes the `UserNotification` row, so a recipient dismissing a read notice erases their read receipt from the sender's `read_count`. |
| **B-10** | `WSIQ-25`, `12`, `15`, `26` | **Info / Hygiene** | Multiple | (a) Committed 128 KB patch file `01a1af5e-ba20-750c-9ef0-c89acbe06e47.patch` sits at repo root; (b) `backup.py:839` hardcodes `app_version="0.2.0"` instead of `API_VERSION`; (c) `scripts/postgres-init-roles.sh:29` hardcodes database `wellcosting` instead of `:"POSTGRES_DB"`; (d) `api/security.py:326-328` (`list_reset_requests`) uses UTC `< time.max` instead of WAT; (e) `AuditLog.tsx:45` has stray backslash `height="100%\"`; (f) `api/business_dashboard.py:116` checks `_dashboard_user(user)` inside the function body instead of route `Depends`. |

---

## 4. Errata / Corrections to Illustrative Snippets in `WellSenseIQ_review.xlsx`

Several illustrative patches in Column M of the Excel file do not match exact repository identifiers or runtime semantics. **Do not apply Column M verbatim:**

1. **`WSIQ-01` (`scripts/postgres-init-roles.sh`):** The Excel description claimed `postgres-init-roles.sh` only granted privileges on `public`. In reality, lines `40-44` **already** create `audit` and grant privileges on fresh clusters — *without* `AUTHORIZATION wellcosting_migrator`, so `wellcosting_migrator` still fails inside `f2a6c8d41e07` because `CREATE SCHEMA IF NOT EXISTS audit` requires database-level `CREATE` privilege on PostgreSQL (even when `audit` already exists) and `GRANT ... ON SCHEMA audit` requires ownership or `GRANT OPTION`.
2. **`WSIQ-20` (`backend/app/api/record_templates.py`):** Column M listed `KINDS = {"template", "blank", "example"}`. The actual template kinds in WellSenseIQ are **`{"", "afe", "well", "daily-cost"}`** (defined in `services/record_template.py`). Using the Excel list would break template exports!
3. **`WSIQ-20` (`frontend/src/lib/export.ts`):** `exportXlsx` at line `71` and `matrixWorkbook.ts` **already** call `spreadsheetText()`. Only `usageReports.ts`, `invoiceExport.ts`, and the local CSV neutraliser in `CostIntelligence.tsx:354` bypass it.
4. **`WSIQ-24` (`WellPlanAdjustment.created_by`):** Column M compared `row.created_by == _actor_name(user)`. Because `created_by` is a mutable display name (`String(255)`), comparing display names can be bypassed by editing `full_name` or collide for namesakes. Use a new nullable `created_by_user_id` FK for authoritative checking (falling back to `created_by` for legacy rows).
5. **`WSIQ-25` (`frontend/Dockerfile`):** Column M used `--mount=type=secret,id=build_ca`. The actual repository secret ID is **`id=proxy_ca`**.
6. **`WSIQ-25` (`.github/workflows/security.yml`):** Column M ran `docker run --rm -e NGINX_HTTPS_ENABLED=true api:ci ...`. `NGINX_HTTPS_ENABLED` is a **build-time `ARG`** on **`wellcostiq-web`**, not a runtime `-e` env var on `api:ci`.
7. **`WSIQ-26` (`backend/app/api/assistant.py`):** Column M named the 4th route `/recall`. The actual 4th route is **`/history`** (`GET /api/v1/assistant/history`).

---

## 5. Detailed Finding-by-Finding Analysis & Fix Specification

> **Cross-cutting architectural constraints** (from `AGENTS.md` & `.agent/memory/project.md`):
> - **UAT data preservation is mandatory:** never delete, rewrite, move, or reseed existing users, password hashes/history, sessions, organizations, audit entries, or business rows.
> - **Column-wise storage only:** no new JSON/JSONB columns.
> - **PostgreSQL 18.6 + SQLite parity:** every migration and query must pass on both engines cleanly.
> - **Reversible additive migrations:** preserve upgrade → downgrade → upgrade round-trip safety; avoid destructive `DROP` on downgrade where data could live.

---

### High Severity Findings (2)

#### WSIQ-01 — Security Misconfiguration: Deployment Path Cannot Complete (Migrations, Entrypoint, Audit Grants)
- **Category:** Defect | **Severity:** High | **CWE:** CWE-665 | **OWASP:** A05:2021
- **Current Status:** **Partially Resolved (1 of 3 sub-issues fixed; 2 of 3 OPEN — Release-Blocking)**
- **Sub-issue breakdown:**
  1. **Dual Alembic heads (`b4f8c2d91a07` & `f4c8a1d92e70`) → RESOLVED.** Now 83 migration files. Merge revision `c8e4a2f91b30_po_so_line_items_and_idvs_link.py` unified both branches; current graph has a single head: **`a3b7d9e1f402`** (`a3b7d9e1f402_add_cost_reconciliations.py`). *Gap:* no CI check prevents dual heads from re-entering.
  2. **Missing `start-hosted.sh` in build context → OPEN (Release-blocking).** `backend/Dockerfile:26` specifies `ENTRYPOINT ["/app/start-hosted.sh"]` (`render.yaml:13` relies on it to migrate and `unset MIGRATION_DATABASE_URL` before `exec uvicorn`). `backend/.dockerignore:2-8` excludes `*` and re-includes only `requirements.txt`, `alembic.ini`, `alembic/`, and `app/` — **`!start-hosted.sh` is omitted**. Compose overrides `entrypoint:` on both `migrate` (`docker-compose.yml:63`) and `api` (`:152`), so CI never noticed the missing script. (`backend/start-hosted.sh` itself is valid and `0755`.)
  3. **`audit` schema creation & grants under `wellcosting_migrator` → OPEN (Nuanced).** `scripts/postgres-init-roles.sh:40-44` creates `audit` on fresh clusters without `AUTHORIZATION wellcosting_migrator`. When `wellcosting_migrator` runs `f2a6c8d41e07_append_only_audit_grants.py:36-43`, `CREATE SCHEMA IF NOT EXISTS audit` requires database-level `CREATE` privilege in PostgreSQL (failing even when `audit` exists on fresh clusters, and failing on pre-existing DBs that predate the init script). Also `GRANT ... ON SCHEMA audit` fails/warns without ownership, and `postgres-init-roles.sh:29` hardcodes DB name `wellcosting`.
- **Resolution plan:**
  1. Add `!start-hosted.sh` to `backend/.dockerignore`. (Optionally change `COPY --chmod=0755 . ./` in `backend/Dockerfile:19` to copy code `0644`/dirs `0755` and `COPY --chmod=0755 start-hosted.sh ./` so `.py` source files aren't executable.)
  2. In `scripts/postgres-init-roles.sh`, use `\getenv db_name POSTGRES_DB` (or `current_database()`) instead of hardcoded `wellcosting`, and create `audit` with `CREATE SCHEMA IF NOT EXISTS audit AUTHORIZATION wellcosting_migrator;`.
  3. In `backend/alembic/versions/f2a6c8d41e07_append_only_audit_grants.py`, guard the `audit` schema block defensively for least-privilege migrators (preserving `REVOKE UPDATE, DELETE ON TABLE public.audit_logs FROM wellcosting_app;` unconditionally when owned):
     - Only execute `CREATE SCHEMA audit` when `to_regnamespace('audit') IS NULL AND has_database_privilege(current_user, current_database(), 'CREATE')`.
     - Only execute `GRANT ... ON SCHEMA audit` when `to_regnamespace('audit') IS NOT NULL` and `pg_has_role(current_user, (SELECT nspowner FROM pg_namespace WHERE nspname = 'audit'), 'USAGE')` (or owner check), plus emit `RAISE NOTICE` if an existing DB still needs the one-time DBA bootstrap step (documented in `docs/deployment.md` / `docs/SECURITY_MANUAL.md`).
     - *(Note: never alter revision ID or `down_revision`; keep UAT data and `public.audit_logs` rows untouched.)*
  4. Add 3 CI gates in `.github/workflows/security.yml`:
     - Single Alembic head: `python -c ...` / `alembic heads` count `== 1`.
     - Entrypoint present & executable in built API image: `docker run --rm --entrypoint sh wellcostiq-api:ci-$GITHUB_SHA -c 'test -x /app/start-hosted.sh && head -n 1 /app/start-hosted.sh'`.
     - Fresh Compose migration run already runs as `wellcosting_migrator` via `migrate` service — also verify `public.audit_logs` has no `UPDATE`/`DELETE` privilege for `wellcosting_app` via `psql` `has_table_privilege`.

#### WSIQ-02 — Broken Access Control: Cross-Tenant Write and Unverified Archive on Restore
- **Category:** Vulnerability | **Severity:** High | **CWE:** CWE-639 | **OWASP:** A01:2021
- **Current Status:** **Open** *(+ extra gaps `B-05`)*
- **Verified evidence:**
  - `backup.py:700-750` (`_replace_workspace_rows`): deletes are scoped (`plan_table.scope(organization_id)`), but inserts copy every raw archive field verbatim with zero ownership check.
  - `backup.py:752-756`: deferred self-referencing `UPDATE` matches primary key only without scoping to `organization_id`.
  - `backup.py:787` (`restore_archive`): `if scope == "workspace" and archive_org and archive_org != organization_id:` — empty string `""` passes `_validate_manifest` (`isinstance(..., str)`) and skips the tenant check (`B-05`).
  - `backup.py:1181-1260` (`execute_restore_request`): does not verify `job.organization_id == request.organization_id`, and **never** re-hashes the archive file against `job.checksum_sha256` or a validation/approval-time digest.
  - `backup.py:1460-1467` (`import_archive`): validates manifest header only, never validates row-level ownership.
  - `models/backup.py:140-185` (`BackupRestoreRequest`): no `archive_sha256` column pinning the approved/validated archive digest.
- **Resolution plan:**
  1. Reject empty `manifest["organization"]["id"]` in `_validate_manifest()` and remove the truthiness guard `and archive_org` in `restore_archive()`.
  2. Build a reusable **`_assert_archive_ownership(scanned_stream, plan, organization_id, scope, db)`** validator executed during **`import_archive`**, **`validate_restore_request` (dry run)**, AND **`_replace_workspace_rows` (before the first `DELETE`)**:
     - For `scope == "workspace"`:
       - Every table with an `organization_id` column: reject (`422`) if any row is missing `organization_id` or `row["organization_id"] != organization_id`.
       - Every table scoped via FK chain (no direct `organization_id`, e.g., line/child tables): track allowed parent PK sets per table (populated from validated archive rows in topological parent-first order, plus preserved-table PKs belonging to `organization_id` such as `users.id` where `users.organization_id == organization_id`, and `organizations.id == organization_id`); reject (`422`) if any non-null FK references a key outside that workspace's set.
       - Also check `organization_id` in the live insert loop as defence in depth, and include `plan_table.scope(organization_id)` in `pending_self_references` `UPDATE` statements.
       - Reject any PK value on insert if that PK already exists in another workspace (pre-check or rely on PK conflict surfaced cleanly as `422` without modifying the foreign row).
  3. Add `archive_sha256: Mapped[str]` (`String(64)`) to `BackupRestoreRequest` (and `verified_sha256` to `BackupValidation`) via additive migration:
     - Capture `job.checksum_sha256` at `create_restore_request` (after verifying non-empty) and re-confirm it at `review_restore_request` (approve), `validate_restore_request`, and at the start of `execute_restore_request` **immediately before** deleting rows (using `hmac.compare_digest` against a freshly streamed SHA-256 of the open file descriptor — see `WSIQ-27`). Fail with HTTP `409` on mismatch (*"This archive changed after approval; re-approve and re-validate before restoring."*).
  4. Verify `job.organization_id == request.organization_id` in `execute_restore_request()`.

---

### Medium Severity Findings (12)

#### WSIQ-03 — Broken Access Control: Report and Database Browser Queries Bypass Read and Export Permissions
- **Category:** Vulnerability | **Severity:** Medium | **CWE:** CWE-863 | **OWASP:** A01:2021
- **Current Status:** **Open** *(+ `B-08`)*
- **Verified evidence:**
  - `api/report_builder.py:180-188` (`preview`): sets `page=1` and caps `page_size` to `25`, **omitting `"all_rows": False`**. Sending `{"params": {"all_rows": true}}` overrides pagination and dumps up to 50,000 rows.
  - `api/report_builder.py:356` (`run_definition`) & `:400` (`run_my_report`): accept `all_rows=True` on read capability alone (`custom-reports:read` / designer cap) without requiring `custom-reports:export`.
  - `api/report_builder.py:414` (`export.csv`) requires only `custom-reports:export` (missing `custom-reports:read`).
  - `api/database_browser.py:156` (`download.csv`) requires only `database-browser:export` (missing `database-browser:read`).
  - `services/report_catalog.py:136-182` & `services/report_engine.py:807-859`: never check whether the caller holds the owning module's `:read` capability for the base table or any joined `RELATED` table (in columns, conditions, filters, or runtime filters).
  - `services/database_browser.py:42`: `HIDDEN_TABLES` excludes only `{"alembic_version", "refresh_sessions", "cost_intelligence_read_states"}`. All other personal/security/internal tables are exposed workspace-wide across all 166 tables: `assistant_conversations`, `user_notifications`, `workflow_tasks`, `workflow_task_events`, `record_templates` (+ 5 child tables), `report_definitions` (+ child/version tables incl. `design_snapshot`), `password_history`, `password_reset_requests`, `password_reset_attempts`, `announcements`, and `backup_jobs.file_path` (`B-08`). Also `cost_reconciliations*` (added 2026-12-04) has no `MODULE_GROUPS` entry.
- **Resolution plan:**
  1. Create a centralized, **fail-closed** `TABLE_ACCESS_POLICY` registry (shared by `database_browser` and `report_catalog` / `report_engine`) mapping every exposed table/prefix to `(required_read_capability, optional_row_scope_fn(table, user))`. Any new unmapped table defaults to **owner-only or hidden** (never open by default!) — add a static/unit invariant asserting every ORM table in `Base.metadata.tables` is either in `HIDDEN_TABLES` or explicitly mapped.
  2. Expand `HIDDEN_TABLES` for pure security/internal tables (`password_history`, `password_reset_attempts`, `password_reset_requests`, plus `report_definition_versions` or hide `design_snapshot` column), and add `file_path` (on `backup_jobs`) and `admin_locked_at` to `HIDDEN_COLUMNS` (`B-08`).
  3. Apply per-user row-level scope functions to personal tables (`assistant_conversations` → `user_id == user.id`; `user_notifications` → `recipient_user_id == user.id`; `record_templates` → own or shared visibility; `workflow_tasks` → matching `task_visibility(user)` rule; `report_definitions` → own or granted; `invoices` → respect `invoice-processing:read` vs assigned-stage IDVS scope!). *(Decision D1: hide personal tables outright from generic browser/report builder vs. apply per-user row scoping.)*
  4. In `report_catalog` / `report_engine`: filter catalog listing by caller's permitted tables, and re-verify every referenced base and `RELATED` table at `validate`, `preview`, `create`, `update`, `run`, and `export.csv` (see **Decision D2** regarding published reports run by readers who lack a source table's `:read` permission).
  5. Force `params["all_rows"] = False` in `preview()`.
  6. On `run_my_report` and `run_definition`: when `payload.all_rows` is `True`, require `custom-reports:export` (return `403` otherwise) and audit as `report_export` rather than `report_run`.
  7. Require **both** read and export capabilities on `GET /report-builder/my-reports/{id}/export.csv` (`custom-reports:read` + `custom-reports:export`) and `GET /database-browser/tables/{table}/download.csv` (`database-browser:read` + `database-browser:export`).

#### WSIQ-04 — Unrestricted File Upload: Client-Declared Type and Unbounded Parser
- **Category:** Vulnerability | **Severity:** Medium | **CWE:** CWE-434 | **OWASP:** A04:2021
- **Current Status:** **Open** *(line numbers shifted; additional variants `B-06` found)*
- **Verified evidence:**
  - **Invoice attachments:** `services/invoice_processing.py:2277` sets `content_type = (upload.content_type or mimetypes.guess_type(file_name)[0] or "application/octet-stream")[:120]`. `_attachment_out` (`:1037-1038`) and `api/invoice_processing.py:296-300` use that caller-supplied value to serve `inline` with `media_type=row.content_type`.
  - **Operations document vault:** `services/operations/documents.py:86-90` checks filename extension only, stores client `content_type`, and accepts **`.xlsm`** (macro-enabled workbooks).
  - **Vendor Master PO/SO uploads:** `api/vendor_master.py:3543` (`bulk_upload_documents`) and `:3682` (`upload_documents`) are declared `async def` yet execute blocking `upload.file.read()` (`_read_upload:610`), SHA-256 hashing, and sync SQLAlchemy calls directly on the asyncio event loop. Also `_sniff_document_type` (`:648`) falls back to `application/octet-stream` instead of rejecting files whose magic bytes contradict their extension.
  - **Unbounded PDF parsing:** `services/operations/openwells.py:365-380` (`parse_pdf`) opens `PdfReader(BytesIO(content))` without pre-checking compressed input cap, PDF stream/object expansion ratio, or wall-clock timeout (the 80-page and 500k-char checks run *after* decompression/extraction). **Additional unbounded `PdfReader` sites (`B-06`):** `operations/documents.py:318` (+ optional `fitz` rasterizer), `operations/ops_ai.py:1261`, `operations/survey_import.py:290` (calls `parse_pdf`), `ai_knowledge.py:78` (operator CLI batch).
- **Resolution plan:**
  1. Introduce one shared module **`backend/app/core/file_safety.py`** used by all upload routes (Invoices, Operations vault, PO/SO documents, survey previews):
     - Magic-byte signature verification matching extension → canonical MIME: PDF (`%PDF-`), PNG, JPEG, GIF, legacy OLE (`.xls`/`.doc` `\xd0\xcf\x11\xe0`), OOXML ZIP (`PK\x03\x04` verified via `ZipFile` checking `[Content_Types].xml` and internal marker `word/` for `.docx`, `xl/` for `.xlsx`, **rejecting** `xl/vbaProject.bin` / macro content — also reject `.xlsm` per Decision D3!), and plain-text UTF-8/BOM validation for `.csv`/`.txt` (rejecting NUL bytes and HTML/script signatures).
     - Return HTTP `415` / `422` when content signature does not match declared extension; store and serve **only** the detected canonical MIME; allow `inline` disposition strictly for signature-verified `application/pdf` (and verified PNG/JPEG/GIF where appropriate), always setting `X-Content-Type-Options: nosniff` (and `Content-Security-Policy: sandbox` on inline file responses).
  2. Introduce one shared bounded PDF reader helper **`backend/app/core/pdf_safety.py`** (mirroring `operations/workbooks.py:42-60` ZIP limits):
     - Enforce raw byte cap (`MAX_PDF_BYTES`, e.g., 25 MiB), raw PDF indirect-object / stream count cap, total decompressed stream-bytes ceiling & expansion ratio cap before full layout text extraction, page limit (≤ 80), per-page & aggregate text cap, and a **hard wall-clock timeout** (e.g., 20s) running the parse in an isolated **subprocess** (using `multiprocessing` `spawn` with memory/time ceiling, because Python threads cannot kill a CPU-stuck C/zlib loop inside `pypdf` or `fitz`!).
     - Route `openwells.py:parse_pdf`, `operations/documents.py` (page count + `fitz` render), `operations/ops_ai.py`, `operations/survey_import.py`, and `ai_knowledge.py` through this bounded helper.
  3. Convert `vendor_master.py` `bulk_upload_documents` and `upload_documents` (and check `invoice_processing.py` `upload_attachments` & `operations.py` `upload_document`) from `async def` to sync `def` (so FastAPI executes them in its bounded worker threadpool) or offload blocking reads/hashing via `anyio.to_thread.run_sync`.

#### WSIQ-05 — Insufficient Session Expiration: Sessions Survive Sign-Out, Deactivation and Password Change
- **Category:** Vulnerability | **Severity:** Medium | **CWE:** CWE-613 | **OWASP:** A07:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `api/auth.py:84-85` (`_trim_sessions`): immediately `db.delete(session)` for any row where `session.revoked_at is not None`, erasing the replay-detection tombstone on the very next login or refresh.
  - `frontend/src/context/AuthContext.tsx:38`: `logout()` ignores API errors (`try { await api('/auth/logout', ...) } finally { setAccessToken(null); setUser(null) }`); if the logout request fails (network drop/5xx), the `HttpOnly` refresh cookie stays valid and `restoreSession()` on line 22 silently signs the user back in on reload.
  - `api/rbac.py:121-136` (`update_user`): flips `item.is_active` without incrementing `item.token_version` or revoking `RefreshSession` rows, so reactivating revives old tokens/sessions.
  - `api/auth.py:255-282` (`change_password`): bumps `token_version` and deletes `user.sessions`, but leaves previously approved `PasswordResetRequest` rows valid.
  - *Extra nuance:* `api/auth.py:216-226` (`logout`) calls `db.delete(session)` instead of tombstoning (`revoked_at = utcnow()`) and does not bump `token_version` (leaving the 15-min access token active if stolen — though note bumping `token_version` on single-device logout would sign out *other* active devices; using a short-lived tombstone for the refresh token avoids breaking multi-device while preserving reuse detection).
- **Resolution plan:**
  1. Introduce `REFRESH_REPLAY_WINDOW_HOURS` (default `24`) in `config.py`. In `_trim_sessions()`, retain rows with `revoked_at is not None` until `revoked_at < now - timedelta(hours=window)` (or `expires_at <= now` and older than window); only purge truly aged tombstones. In `logout()`, mark `session.revoked_at = utcnow()` instead of deleting so a replayed post-logout refresh cookie triggers reuse detection.
  2. In `api/rbac.py` `update_user()`, whenever `is_active` changes (especially `True → False`, and defensively on any change), increment `item.token_version += 1`, revoke/delete all `RefreshSession` rows for `item.id`, **and** expire any open `approved` `PasswordResetRequest` rows for `item.id`.
  3. In `api/auth.py` `change_password()` (and `api/security.py` `reset_password()` for other requests + `force-password-change`), retire all `approved` (and optionally `pending`? keep pending or expire — expire all `approved` codes with `reset_token_hash = None`) inside the same transaction.
  4. In `frontend/src/context/AuthContext.tsx`: persist a `sessionStorage` flag `wcp.signout-pending = '1'` when `POST /auth/logout` fails (clear it on explicit `login()` or once a background retry of `POST /auth/logout` succeeds); skip `restoreSession()` while `signout-pending` is set, retry `/auth/logout` on boot, and show a clear non-dismissible sign-out status notice on the login screen (*"Could not confirm sign-out with the server; close the browser on shared devices or retry."*).

#### WSIQ-06 — Incorrect Authorization: Password Recovery Overrides Administrative State
- **Category:** Vulnerability | **Severity:** Medium | **CWE:** CWE-863 | **OWASP:** A01:2021
- **Current Status:** **Open** *(+ `B-03`)*
- **Verified evidence:**
  - `api/security.py:504` (`lock_user`) & `:572` (`bulk_account_action` `lock`): set `target.locked_until = utcnow() + timedelta(days=365 * LOCK_YEARS)`, sharing the exact column used by automatic failed-login lockouts.
  - `api/security.py:258-260` (`reset_password`): unconditionally sets `user.locked_until = None`, allowing an approved reset code to lift an intentional administrative lock.
  - `api/security.py:240-262` (`reset_password`): **never checks `user.is_active`** (`B-03`), allowing a deactivated user with a previously approved code to redeem it.
  - `api/security.py:219, 233` (`forgot_password`): passes the resolved target `actor=user` into `audit.record()` and `workflow.create_task()`, setting `WorkflowTask.created_by_user_id = user.id`. Consequently `can_manage_task()` (`:897`) and `task_visibility()` (`:905`) grant the account holder full read and status-update rights on their own recovery review task without holding `security:password-reset`!
  - `api/security.py:129-149` (`issue_code`): called from `approve_reset` (`:353`) and `reissue_reset_code` (`:375`) which lock only the `PasswordResetRequest` row (`scoped_reset(..., lock=True)`), not the parent `User` row — overlapping approvals/admin-resets can emit two concurrent live codes.
- **Resolution plan:**
  1. Add nullable `admin_locked_at: Mapped[datetime | None]` (and optional `admin_locked_reason` / `admin_locked_by_user_id`) to `User` (`models/entities.py`) via additive migration. Backfill existing accounts whose `locked_until > now() + 365 days` into `admin_locked_at` so existing admin holds are preserved on UAT!
  2. Update `lock_user` / `bulk_account_action(lock)` to set `admin_locked_at = utcnow()` (plus revoke sessions & expire approved reset codes), and `unlock_user` / `bulk_account_action(unlock)` to clear both `admin_locked_at` and `locked_until`/`failed_logins`. Update `is_locked(user)` and `SecurityUserOut` to expose both.
  3. Update `POST /auth/login` (`api/auth.py`) to block when `user.admin_locked_at is not None` (keeping generic public auth wording `429`/`403` consistent with anti-enumeration rules — log explicit `admin_locked` reason in `audit_logs`).
  4. Update `POST /auth/reset-password` (`api/security.py`): lock `User` row with `with_for_update()`, refuse (`400`/`409`) if `not user.is_active` or `user.admin_locked_at is not None` (also check `admin_locked_at` on `approve_reset`, `reissue_reset_code`, and `admin_reset_code`!). Clear only automatic `locked_until` and `failed_logins`, never `admin_locked_at`.
  5. Lock the target `User` row with `.with_for_update()` inside `issue_code()` (before retiring earlier `approved` rows) in `approve_reset`, `reissue_reset_code`, and `admin_reset_code`, ensuring strict single-live-code serialization per account.
  6. In `forgot_password()`: pass `actor=None` to `audit.record()` (with `entity_label=row.request_number`, summary naming unauthenticated recovery request for `user.email`) and `actor=None` to `workflow.create_task()` so `created_by_user_id` is `NULL` (system-created) and the requester cannot view or alter the review task. (Note: add a clean non-owner check in migration or comment explaining historic open `password_reset` tasks should also have `created_by_user_id` cleared only if `task_type == 'password_reset'` and created before this fix? Per UAT data-safety rule, better to also harden `can_manage_task` & `task_visibility` so `task_type == "password_reset"` *always* requires `security:password-reset` or `tasks:manage` or `owner`, immediately protecting existing open tasks without mutating rows!)

#### WSIQ-07 — Incorrect Authorization: Security Summary Discloses Recovery Queue to Unlock Role
- **Category:** Vulnerability | **Severity:** Medium | **CWE:** CWE-863 | **OWASP:** A01:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `api/security.py:282`: `GET /security/overview` permits `require_any("security:read", "security:password-reset", "security:unlock")`.
  - `api/security.py:307`: unconditionally queries and returns `recent_requests` (containing requester email, IP address, reason, reviewer notes) to `security:unlock`-only callers, even though `GET /security/password-reset-requests` (`:313`) restricts the queue to `security:read` | `security:password-reset`.
  - `api/security.py:290-291`: `awaiting` counts `status == "approved"` without checking `reset_token_expires_at > utcnow()`.
  - `api/security.py:160-171`: `active_session_count()` counts all `RefreshSession` rows without `revoked_at.is_(None)` or `expires_at > utcnow()`.
- **Resolution plan:**
  1. In `security_overview()`, compute `can_queue = owner(user) or bool(granted(user) & {"security:read", "security:password-reset"})`. Return `recent_requests=[]` (and skip the DB query) when `not can_queue`. (Also zero/omit `pending_requests`, `awaiting_use`, `completed_30d` if desired, or keep aggregate counts visible — recommend gating `recent_requests` strictly to `can_queue` and keeping non-PII numeric KPI counters filtered to live state.)
  2. Filter `awaiting` by `PasswordResetRequest.reset_token_expires_at > now`.
  3. Filter `active_session_count()` by `RefreshSession.revoked_at.is_(None)` and `RefreshSession.expires_at > now` (especially critical once `WSIQ-05` retains revoked tombstones for 24h!). Also confirm `revoke_sessions()` reports only *live* sessions revoked, not retained tombstones.
  4. Verify `frontend/src/pages/SecurityCenter.tsx` renders gracefully when `recent_requests` is empty for an unlock-only user.

#### WSIQ-08 — Insufficient Logging and Monitoring: Export Records Misstate Generation & Disappear on Workspace Deletion
- **Category:** Vulnerability | **Severity:** Medium | **CWE:** CWE-778 | **OWASP:** A09:2021
- **Current Status:** **Open** *(line shift in `DataTable.tsx`)*
- **Verified evidence:**
  - `models/entities.py:104`: `AuditLog.organization_id` declares `ForeignKey("organizations.id", ondelete="CASCADE")`. While no HTTP route currently deletes an `Organization`, a direct DB/ORM offboarding delete cascades and erases all audit rows — and in PostgreSQL, FK `ON DELETE CASCADE` executes under table-owner privileges, bypassing `REVOKE DELETE ON public.audit_logs FROM wellcosting_app`.
  - `api/report_builder.py:468-482` (`POST /report-builder/export-audit`): accepts `report_name` and `row_count` directly from the client request body and writes them into `audit_logs`.
  - `frontend/src/components/DataTable.tsx:321-324` (shifted from `:203-209`): awaits `onExport(kind, output.length)` *before* running `exportCsv`/`exportXlsx`/`exportPdf`, logging a completed export even if file writing throws.
  - `frontend/src/pages/CustomReportViewer.tsx:126-132`: runs `exportXlsx`/`exportPdf` *before* calling `POST /report-builder/export-audit` with `silent: true`, so a failed receipt drops the audit trail without error.
  - **Repo-wide variant inventory:** 21+ `/export-audit` routes across the codebase follow the caller-supplied receipt pattern (`afe`, `business_dashboard`, `casing_policy_reports`, `cost_intelligence`, `cost_reconciliation`, `costing_sets`, `daily_cost`, `database_browser`, `fuel_cost`, `invoice_processing`, `lih_cost`, `master_data`, `mud_cost`, `ndt_inspection`, `operations` × 3, `record_templates`, `report_builder`, `rig_well`, `usage_reports`).
- **Resolution plan:**
  1. **Retain audit history on offboarding:** Change `AuditLog.organization_id` FK from `ondelete="CASCADE"` to `ondelete="RESTRICT"` in `models/entities.py` and in an additive/constraint-only Alembic migration (preserving all existing rows; batch table op on SQLite, `DROP CONSTRAINT` + `ADD CONSTRAINT ... ON DELETE RESTRICT` on PostgreSQL).
  2. **Two-stage idempotent export receipts for Report Builder (pilot + reusable helper):**
     - Add column-wise `export_events` table (`id`, `organization_id`, `actor_user_id`, `entity_type`, `entity_id`, `entity_label`, `format`, `row_count`, `stage` ∈ `{requested, client_generated, client_failed}`, `created_at`, `completed_at`).
     - When `run_my_report` (or a new `POST /report-builder/my-reports/{id}/export-prepare` / `all_rows=True` run) succeeds on the server, allocate `export_id` bound to `(organization_id, user.id, record.id, record.name, result["total_rows"])` and write the `audit_logs` `"export_requested"` entry using **server-derived** label and row count.
     - In `CustomReportViewer.tsx`, run `exportXlsx`/`exportPdf`, then submit `export_id` to `POST /report-builder/export-audit` (`stage: "client_generated"` or `"client_failed"` on catch), idempotently recording completion once (safe to retry; remove `silent: true` failure swallowing or surface a warning banner if confirmation fails).
  3. **Shared `DataTable.tsx` & sibling `/export-audit` routes:**
     - Decide via **Decision D4** whether to keep server-derived receipts scoped to Report Builder in Wave 5 and fix client ordering (`stage: requested` before write / `completed` or `failed` after write, or only mark label as client-generated) across `DataTable.tsx` and the other 20 modules without breaking all 20 module contracts at once, then standardize remaining modules incrementally. At minimum, `DataTable.tsx` should clearly surface failed writes and never log a failed file write as completed, and `report_builder.py` must ignore client-supplied `report_name` whenever `report_id` is supplied (loading `record.name` from DB).

#### WSIQ-09 — Incomplete Cleanup: Restore Erases Data Newer Than the Archive
- **Category:** Hardening | **Severity:** Medium | **CWE:** CWE-459 | **OWASP:** A01:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `backup.py:664-667` (`_validate_archive_plan`): only checks `scanned["tables"] ⊆ plan`, never `plan - scanned["tables"]`.
  - `backup.py:702-714` (`_replace_workspace_rows`): builds `replaceable` from all non-preserved tables in live `plan`, so tables created by newer migrations (absent from an older archive) are **emptied and never repopulated**.
  - `backup.py:802-803` + `:1228-1251`: `restore_archive(..., dry_run=False)` commits data **before** `execute_restore_request()` updates `request.status = "restored"` and inserts the `restore_complete` audit row.
  - `backup.py:1143` (`validate_restore_request`): writes `request.status = "validated"` (or `"validation_failed"` at `:1161`) without locking the row and confirming it is still `"validation_running"` — overwriting a concurrent `cancel_restore_request()`.
  - `backup.py:674-677, 791-798`: on SQLite dry runs, `PRAGMA defer_foreign_keys = ON` defers FK enforcement until outer COMMIT, so `savepoint.rollback()` discards uncommitted rows **without ever running `PRAGMA foreign_key_check`**.
- **Resolution plan:**
  1. Compute two-way schema diff in `validate_restore_request()` and `_validate_archive_plan()`: `archive_only = set(scanned["tables"]) - set(plan)` and `live_only = set(plan) - set(scanned["tables"])`. Record `live_only` tables explicitly in `BackupValidationTable` (`status="live_only"`) and in a new column (or summary) on `BackupValidation`. Reject older archives with non-empty `live_only` (`409` naming the exact tables) unless an explicit opt-in preserve mode is selected and no FK conflict prevents deleting replaced parents.
  2. Restrict `replaceable` deletes to `name in scanned["tables"]` (only delete what the archive repopulates!).
  3. Remove the premature `db.commit()` inside `restore_archive(..., dry_run=False)` — commit restored rows, `BackupRestoreRequest` status/metadata, and `audit.record(..., action="restore_complete")` in **one atomic database transaction**.
  4. In `validate_restore_request()` (both success and failure branches) and `execute_restore_request()` (after safety backup), reload `BackupRestoreRequest` with `.with_for_update()` and abort (`409`) if its status is no longer `validation_running` (e.g., cancelled while validation ran).
  5. On SQLite dry runs, execute `PRAGMA foreign_key_check` right after `db.flush()` (before `savepoint.rollback()`) and fail validation with `422` if any FK violation rows are returned.

#### WSIQ-10 — Incomplete Cleanup: Retention Deletes or Orphans Required Archives
- **Category:** Hardening | **Severity:** Medium | **CWE:** CWE-459 | **OWASP:** A02:2021
- **Current Status:** **Open** *(+ `B-07`)*
- **Verified evidence:**
  - `backup.py:986-995` (`cleanup`): queries `completed`, `failed`, and `checksum_mismatch` together, then computes `keep_always = set(job.id for job in completed[:max(1, keep_minimum)])` over the mixed list — broken backups consume the retention floor slots.
  - `backup.py:1010-1014` (`cleanup`) and `:1541-1546` (`delete_job`): catch `(BackupError, OSError)` on `unlink()`, log a warning, and still `db.delete(job)` and write a success audit log, silently orphaning encrypted/sensitive archives on disk.
  - `backup.py:98` (`PENDING_REQUEST_STATUSES`): omits retryable states `"validation_failed"` and `"restore_failed"` (which are allowed to retry at lines `1097` and `1186`).
  - `backup.py:1318-1371` (`readiness`): loads `.limit(200)` and computes `backup_count`, `completed_count`, `total_size_bytes`, and `latest` solely from that 200-row window.
  - `backup.py:1537` (`delete_job`): does **not** check `job.retention_hold` (`B-07`).
- **Resolution plan:**
  1. Compute `keep_always` exclusively from usable backups: `status == "completed"` (preferring verified ones, and never counting `failed` or `checksum_mismatch` toward `keep_minimum` — note: if a workspace has never manually run verify yet, keep the newest `keep_minimum` `completed` non-mismatch backups so fresh workspaces aren't purged unexpectedly, and prioritize `checksum_verified_at IS NOT NULL` first!).
  2. Define `PROTECTED_REQUEST_STATUSES = PENDING_REQUEST_STATUSES + ("validation_failed", "restore_failed")` and reuse it across `cleanup()` and `delete_job()`.
  3. On `unlink()` failure (other than `FileNotFoundError`), **do not delete the `BackupJob` row**: in `delete_job()`, raise `BackupError(409, ...)`; in `cleanup()`, skip that row, increment a `failed_deletions` counter/list reported in the audit log and response so admins know the file remains on disk.
  4. Enforce `if job.retention_hold: raise BackupError(409, "Remove the retention hold before deleting this archive.")` in `delete_job()` (`B-07`).
  5. Rewrite `readiness()` to use SQL aggregates (`COUNT`, `SUM(file_size_bytes)`, filtered `ORDER BY created_at DESC LIMIT 1` for latest completed, and recent-10 failure count) with zero `.limit(200)` cap.

#### WSIQ-11 — Authorization Bypass Through User-Controlled Key: Archive Paths Not Workspace-Unique
- **Category:** Hardening | **Severity:** Medium | **CWE:** CWE-639 | **OWASP:** A01:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `backup.py:126-143`: `folder_name()` derives the folder from mutable/user-configurable `settings.backup_directory` or `slug` rather than immutable `organization_id`. Two workspaces configuring the same folder name share one directory.
  - `backup.py:859` & `:1487`: `file_name = f"{job.backup_number}_{timestamp}{ARCHIVE_SUFFIX}"` has no tenant ID or job UUID (and `backup_number` resets per workspace per day: `BKP-YYYYMMDD-0001`).
  - `backup.py:491`: `partial_path.replace(final_path)` overwrites any colliding file. (Contrast `import_archive:1494`, which uses exclusive `open("xb")`.)
  - `backup.py:1329`: readiness probe uses shared filename `.write-probe`.
  - *(Verified safe scope: PO/SO documents, invoice attachments, and Operations vault files are stored in PostgreSQL `LargeBinary` columns, not on the filesystem.)*
- **Resolution plan:**
  1. Root every new workspace archive under `backup_root() / "workspaces" / str(UUID(organization_id))` (plus optional sanitized sub-label beneath that UUID folder if operators still want a display folder). Keep existing `job.file_path` records readable after verifying no two organizations share the same resolved path (provide a read-only reconciliation check script for operators before rollout — **never** delete/move UAT files silently!).
  2. Include `job.id` in the stored filename: `f"{job.backup_number}_{timestamp}_{job.id[:8]}{ARCHIVE_SUFFIX}"` (and `job.id` full UUID in collision fallback).
  3. Publish archives using exclusive atomic link (`os.link(partial_path, final_path)` then `partial_path.unlink()`, catching `FileExistsError` → `409`; fallback on filesystems lacking hardlinks via exclusive temp check).
  4. Use a unique probe name in `readiness()` (`tempfile.NamedTemporaryFile(dir=directory, prefix=".probe-", delete=True)`).

#### WSIQ-12 — Incorrect Provision of Specified Functionality: Unusable Archives and Stale Jobs
- **Category:** Hardening | **Severity:** Medium | **CWE:** CWE-684 | **OWASP:** A05:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `backup.py:459`: writes uncompressed JSONL when `settings.compression_enabled` is `False`, still saving with `.jsonl.gz` suffix (`ARCHIVE_SUFFIX`).
  - `models/backup.py:104`: `BackupJob.compression` defaults to `"gzip"` and is never set to `"none"`.
  - `backup.py:557`: `_archive_records()` unconditionally reads with `gzip.open(path, "rb")`, failing with `422` on every uncompressed archive.
  - `backup.py:99, 207-214`: `RUNNING_JOB_STATUSES = ("pending", "running")` has no lease expiry; a killed worker leaves a permanently stuck job blocking all future manual and scheduled backups. Same applies to `validation_running` and `restore_running`.
  - `backup.py:839`: `app_version="0.2.0"` is hardcoded (`B-10`).
- **Resolution plan:**
  1. **Compression:** Record `job.compression = "gzip" if compress else "none"`, choose file suffix `.jsonl.gz` vs `.jsonl` (and set matching `media_type` on download: `application/gzip` vs `application/x-ndjson`), and in `_archive_records(path, compression=...)` open with `gzip.open` when gzip magic (`\x1f\x8b`) / `compression == "gzip"` or raw binary file when `"none"` (rejecting mismatches between declared `job.compression` and file magic bytes!). *(Alternative in Decision D5: disallow `compression_enabled=False` entirely.)*
  2. **Job & request leases:** Add nullable `lease_expires_at: Mapped[datetime | None]` (and `heartbeat_at`) to `BackupJob` and `BackupRestoreRequest` via additive migration (default lease: e.g. 30 min, refreshed every N chunks during archive write/restore). In `ensure_no_job_running()` (and scheduler sweep), automatically mark any `pending`/`running` job whose `lease_expires_at < utcnow()` (or `lease_expires_at IS NULL` and `started_at/created_at < utcnow() - 30m` for legacy rows) as `failed` with `"Marked failed after worker lease expired"` + audit entry, unblocking subsequent backups. Apply the same lease check to `validation_running` → `validation_failed` and `restore_running` → `restore_failed` (note: a stale `restore_running` warns operator to inspect pre-restore safety backup).
  3. Replace hardcoded `app_version="0.2.0"` with `API_VERSION`.

#### WSIQ-13 — Stored Cross-Site Scripting (XSS): Insufficient Output Encoding
- **Category:** Vulnerability | **Severity:** Medium | **CWE:** CWE-79 | **OWASP:** A03:2021
- **Current Status:** **Open** *(line shift + additional sibling `B-04` found)*
- **Verified evidence:**
  - `frontend/src/pages/BusinessDashboard.tsx:446-460` (`depthOption`, shifted from `:359-372`): returns `` `${row.well_code}<br/>...` `` without `renderMode: 'richText'` or escaping. (Sibling `classificationOption` at `:422` uses `renderMode: 'richText'`.)
  - **Additional variant (`B-04`):** `frontend/src/pages/BusinessDashboard.tsx:391-403` (`mixOption`): returns `` `${item.marker ?? ''}<b>${item.name ?? ''}</b><br/>...` `` without `renderMode: 'richText'` or escaping.
  - **Defensive variant (`B-04`):** `frontend/src/components/operations/WellTrajectory.tsx:83-96` and `:193-205` return HTML `<b>...</b><br/>` strings (currently only numeric `fmtDepth(...)`, no stored strings, yet rely on ECharts HTML mode).
  - *(Verified safe: `TrajectoryComparison.tsx:111` and `operationsCharts.ts:42` already set `renderMode: 'richText'`.)*
- **Resolution plan:**
  1. Switch `BusinessDashboard.tsx` `depthOption` (`:446`) and `mixOption` (`:391`) — and `WellTrajectory.tsx` (`:83, :193`) — to `renderMode: 'richText'` with plain newline `\n` formatting (matching `classificationOption` and `operationsCharts.ts`).
  2. Export a shared `escapeHtml()` helper (and consider defaulting `renderMode: tooltip.renderMode ?? 'richText'` inside `frontend/src/components/ui/InteractiveChart.tsx:66` `preciseTooltip()`, testing all 21+ chart options so no default HTML tooltip breaks markers/formatting!).
  3. Add a lightweight regex guard in `frontend/npm run test:security` failing if any ECharts tooltip `formatter` returns `<br` / `<b>` / HTML tags without `escapeHtml()`.

#### WSIQ-14 — Improper Enforcement of Behavioral Workflow: Saving a Draft Updates the Published Report
- **Category:** Defect | **Severity:** Medium | **CWE:** CWE-841 | **OWASP:** A04:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `frontend/src/pages/ReportDesigner.tsx:108-115, 311-313`: both **"Save draft"** (`save(false)`) and **"Save & keep published"** (`save(true)`) issue `PUT /report-builder/definitions/{id}`. Moreover, line 111 computes `const shouldPublish = publish || record?.status === 'published'`.
  - `backend/app/services/report_store.py:154, 221-235`: `update_definition()` overwrites the live `ReportDefinition` columns, child tables, `visibility`, and `grants`, leaving `status = "published"`.
  - `backend/app/api/report_builder.py:388-406` (`my-reports`, `run`, `export.csv`): readers immediately run the newly saved draft design and newly saved visibility/grants — even if the editor lacks `report-builder:publish`!
- **Resolution plan:**
  - **Design choice (see Decision D6):** Respecting WellSenseIQ's standing column-wise convention (no new JSON columns):
    - **Recommended Option A (normalized column-wise revision model):** Add `has_unpublished_draft: bool` and `published_version: int | None` on `report_definitions`, plus a sibling column-wise `is_published_snapshot` discriminator (or `revision_id` FK referencing `report_definition_revisions` holding header fields `name`, `description`, `report_type`, `source_table`, `date_basis`, `date_column`, `filter_logic`, `show_totals`, `page_size`, `empty_text`, `matrix_*`, `visibility`) on the 7 existing child tables (`columns`, `conditions`, `filters`, `runtime_filters`, `groupings`, `sorts`, `grants`). Backfill every existing `published` report so `published_revision_id == draft_revision_id` (zero UAT data loss!).
      - `PUT /definitions/{id}` (`report-builder:update`) writes **only** to the draft revision (leaving the published revision untouched for viewers!).
      - `POST /definitions/{id}/publish` (`report-builder:publish`) atomically clones/promotes the draft revision (design **and** visibility + grants together!) into `published_revision_id` and sets `has_unpublished_draft = False`.
      - `GET /my-reports`, `GET /my-reports/{id}`, `POST /my-reports/{id}/run`, `GET /my-reports/{id}/export.csv` read **only** from `published_revision_id` and evaluate `visibility` & `grants` strictly on that published revision.
      - Update `ReportDesigner.tsx`: fix `shouldPublish = publish` (not `|| record?.status === 'published'`), show a clear `"Unpublished draft changes"` badge when `has_unpublished_draft` is true, and show `"Save & publish changes"` only when `can_publish` is true (plus optional `"Discard draft"` button).
    - **Alternative Option B (minimal schema change):** Reuse the existing `ReportDefinitionVersion.design_snapshot` column (storing a `published_version_id` FK on `report_definitions` referencing `report_definition_versions.id`), though note `design_snapshot` is serialized JSON inside a `Text` column (pre-existing in migration `e8c3a1f75d24`).

---

### Low Severity Findings (11 in Excel → 12 Recommended with `WSIQ-26`)

#### WSIQ-15 — Incorrect Calculation: Audit Date Boundaries and Row Caps Produce Incomplete Exports
- **Category:** Hardening | **Severity:** Low | **CWE:** CWE-682 | **OWASP:** A09:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `api/audit.py:37-40`: `datetime.combine(date_from, time.min, tzinfo=timezone.utc)` and `< datetime.combine(date_to, time.max, tzinfo=timezone.utc)` — off by 1 hour vs WAT (`Africa/Lagos`, UTC+1) **and** drops the final microsecond `23:59:59.999999`.
  - `api/security.py:326-328` (`list_reset_requests`): identical UTC `< time.max` pattern (`B-10`).
  - `frontend/src/pages/AuditLog.tsx:29, 36, 81-83`: loads only `page=1, page_size=100`; the `DataTable` export button exports only those 100 rows (with no audit entry for the audit-log export itself, and no server-side pagination controls to inspect page 2+).
  - `services/report_engine.py:50-51, 984-995, 1106`: cuts input at `SCAN_CAP = 50_000` before post-filtering/grouping; `total_rows` is `len(output_rows)` (post-grouping!). Also `:875-883` builds naive `datetime.combine` for pushed-down `SADateTime` filters (convert WAT midnight → UTC!).
  - `api/report_builder.py:447`: tests `result["total_rows"] > engine.EXPORT_CAP` (never `result["stats"]["truncated"]`).
  - `frontend/src/pages/CustomReportViewer.tsx:120`: always shows *"Downloaded every matching row of “...” as CSV."* and XLSX/PDF export doesn't block or warn on `all.stats.truncated`.
- **Resolution plan:**
  1. Add a shared helper `wat_day_bounds_utc(date_from, date_to)` in `backend/app/core/time.py` using `ZoneInfo("Africa/Lagos")`, `[start_wat.astimezone(utc), (date_to + 1 day) 00:00 WAT.astimezone(utc))`. Apply in `api/audit.py`, `api/security.py:list_reset_requests`, and `services/report_engine.py` datetime pushdown.
  2. Add **`GET /api/v1/audit/export.csv`** (`audit:read` — or `audit:export` if defined; check existing permission keys!) that streams all authorized matching rows (with `safe_csv_cell`, WAT timestamps, capped safely e.g. 250,000 rows, returning `422` if truncated, and recording an `audit` export event!). Wire `AuditLog.tsx` pagination (20/50/100 server-side) and an explicit "Export all matching (CSV)" button alongside the current-page warning.
  3. In `api/report_builder.py`: check `if result["stats"]["truncated"]:` on `export.csv` **and** on `all_rows=True` runs, raising HTTP `422` (*"This report exceeds the 50,000-row scan limit and would produce an incomplete export. Narrow the date range or filters before exporting."*) — and check `all.stats?.truncated` in `CustomReportViewer.tsx` before writing XLSX/PDF, adding a footnote with exact scan count & WAT timestamp when exporting.

#### WSIQ-16 — Concurrent Execution: Session Rotation Evicts Devices and Revokes Across Tabs
- **Category:** Hardening | **Severity:** Low | **CWE:** CWE-362 | **OWASP:** A07:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `api/auth.py:200-204` (`refresh`): calls `_trim_sessions(db, user, keep=1)` **before** marking `session.revoked_at = utcnow()`. Because `session` is still counted as `live`, at `len(live) == limit` it deletes the oldest live session — evicting another device (or deleting `session` itself if it is the oldest!).
  - `frontend/src/lib/api.ts:14, 24-29`: `refreshing` is a per-tab module variable, so two browser tabs expiring together both POST `/auth/refresh` with the same cookie; the second triggers `refresh_reuse` and revokes every session for the user!
- **Resolution plan:**
  1. In `api/auth.py` `refresh()`: mark `session.revoked_at = now` and `session.replaced_by_hash = new_session.token_hash` **first** (or pass `exclude_id=session.id` to `_trim_sessions`), so `session` is excluded from the `live` count and `keep=1` preserves all other `limit - 1` devices intact (total live stays `limit`).
  2. In `frontend/src/lib/api.ts`: coordinate refresh across same-origin tabs using `navigator.locks.request('wcp-auth-refresh', ...)` (with graceful fallback when Web Locks unavailable) paired with a `BroadcastChannel('wcp-auth')` so the winning tab broadcasts the fresh access token (in-memory only — **never** persisted to `localStorage`!) or notifies sibling tabs to skip a redundant rotation. *(Note: avoid a long server-side grace window unless needed; keep single-use strict rotation + cross-tab lock.)*

#### WSIQ-17 — Concurrent Execution: Non-Atomic Account Lockout Counter
- **Category:** Hardening | **Severity:** Low | **CWE:** CWE-362 | **OWASP:** A07:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `api/auth.py:122-125`: `user.failed_logins += 1` is read-modify-write in Python without row lock or atomic SQL update.
  - *(Verified positive control: `backend/app/core/request_security.py` `throttle()` IS already serialized with `pg_advisory_xact_lock` on PostgreSQL and `BEGIN IMMEDIATE` on SQLite.)*
- **Resolution plan:**
  - Replace lines 122-125 with a single atomic SQL `UPDATE users SET failed_logins = failed_logins + 1 WHERE id = :id RETURNING failed_logins` (supported on both PostgreSQL 18 and SQLite 3.35+); when `failed >= settings.max_failed_logins`, atomically set `locked_until = utcnow() + timedelta(minutes=settings.lockout_minutes)` and `failed_logins = 0` inside the same statement (`case(...)`) or under `SELECT ... FOR UPDATE`.

#### WSIQ-18 — Insufficient Logging and Monitoring: Notification Read Receipts Destroyed and Misreported
- **Category:** Hardening | **Severity:** Low | **CWE:** CWE-778 | **OWASP:** A09:2021
- **Current Status:** **Open** *(+ `B-09`)*
- **Verified evidence:**
  - `api/security.py:855` (`unread_notification`): clears `row.read_at = None`.
  - `api/security.py:748-749`: `list_announcements` counts `read_at.is_not(None)`.
  - `api/security.py:778-780`: `recall_announcement` deletes copies where `read_at.is_(None)` (allowing a recipient to make a read copy disappear on recall by marking it unread).
  - `api/security.py:791`: `recall_announcement` returns hardcoded `created_by_name=user.full_name` and `read_count=0`.
  - `api/security.py:860-870` (`dismiss_notification`): hard-deletes the row (`db.delete(row)`), also erasing read receipts (`B-09`).
- **Resolution plan:**
  1. Additive migration on `user_notifications`: add `first_read_at: DateTime(timezone=True)` (backfilled from existing `read_at` so historical receipts are preserved!), `is_unread: Boolean` (or keep `read_at` as mutable preference while `first_read_at` is strictly immutable write-once!), and `dismissed_at: DateTime(timezone=True)` (nullable).
  2. When a user marks a notice read: set `first_read_at = first_read_at or stamp` and `read_at = stamp`. When marking unread: clear `read_at = None`, **never** clear `first_read_at`.
  3. On `DELETE /notifications/{id}` (dismiss): set `dismissed_at = utcnow()` (filter inbox queries on `dismissed_at.is_(None)`) rather than deleting the row, preserving `first_read_at` evidence (`B-09`).
  4. Use `UserNotification.first_read_at.is_not(None)` for sender `read_count` and `first_read_at.is_(None)` for `recall_announcement` withdrawal.
  5. In `recall_announcement()`, look up the original sender (`db.get(User, item.created_by_user_id)`) and query the true `read_count` (`first_read_at.is_not(None)`) for the returned `AnnouncementOut`.

#### WSIQ-19 — Exposure of Sensitive Information: Temporary Passwords Rendered in Import Preview
- **Category:** Hardening | **Severity:** Low | **CWE:** CWE-200 | **OWASP:** A02:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `frontend/src/pages/Users.tsx:14`: `IMPORT_HEADERS = ['full_name', 'email', 'password', 'roles']`. (Single-user modal at `:64` already uses `type="password"`.)
  - `frontend/src/components/ImportDialog.tsx:76`: renders `{row[h] || '—'}` verbatim in plain text for up to 50 rows.
  - `frontend/src/pages/Users.tsx:64`: sample template contains literal `'temporary-pass-123'`.
- **Resolution plan:**
  1. In `ImportDialog.tsx`, mask cells whose column header matches a case-insensitive sensitive set/prop (`maskedHeaders`, defaulting to `password`, `temporary_password`, `temp_password`, `secret`, `api_key`, `token`): display `'••••••••'` (or `'— (empty)'` when blank) while preserving the underlying value in memory for submission; wipe `rows` state immediately on close/success.
  2. In `Users.tsx`, replace sample password literal with `''` or clearly non-usable placeholder note, ensure per-row error strings never echo the password value (and verify backend `UserCreate` Pydantic 422 handlers never reflect input values for `password` fields).

#### WSIQ-20 — CSV Injection (Formula Neutralization): Inconsistent Export Encoding & Filename Param
- **Category:** Hardening | **Severity:** Low | **CWE:** CWE-1236 | **OWASP:** A03:2021
- **Current Status:** **Open** *(4 sub-issues open; note `export.ts:71` `exportXlsx` and `matrixWorkbook.ts` already use `spreadsheetText`)*
- **Verified evidence:**
  - `frontend/src/lib/usageReports.ts:462, 474`: `type: String` headers/cells omit `spreadsheetText()`.
  - `frontend/src/lib/invoiceExport.ts:171, 175, 178, 179, 182`: `type: String` cells/titles/headers omit `spreadsheetText()`.
  - `frontend/src/pages/CostIntelligence.tsx:354`: custom local regex `/^[=+\-@]/` misses leading whitespace/control characters (`\s\u0000-\u001f`) and leading `\t`/`\r`/`\n`.
  - `backend/app/api/record_templates.py:42-60`: `kind` query param (`max_length=20`, no allow-list pattern) is interpolated raw into `Content-Disposition: attachment; filename="record-templates-{kind}-..."`. `services/record_template.py:878` also does not validate `kind`.
  - `frontend/src/lib/databaseBrowser.ts:87-93`: `formatDateValue()` calls `date.toLocaleString()` / `date.toLocaleDateString()` (browser-local timezone instead of WAT).
- **Resolution plan:**
  1. Wrap all `type: String` cell values in `usageReports.ts` and `invoiceExport.ts` with `spreadsheetText()`.
  2. Replace the ad-hoc CSV writer in `CostIntelligence.tsx:350-364` with `exportCsv()` (or `spreadsheetText()`) from `lib/export.ts`, keeping numeric cells typed safely so negative numbers aren't corrupted if numeric comparison is expected.
  3. Allow-list `kind: Literal["", "afe", "well", "daily-cost"] = Query(default="")` in `backend/app/api/record_templates.py` (both `list_templates` and `export_templates`) and derive the filename strictly from that validated literal (reusing a shared `_content_disposition` helper across all 9 `Content-Disposition` call sites in `backend/app/api/`).
  4. Replace `toLocaleString()`/`toLocaleDateString()` in `frontend/src/lib/databaseBrowser.ts:92` with `formatWatDateTime(text)` / `formatWatDate(text)` from `lib/time.ts`, noting `(WAT)` on timestamp labels or export notes.

#### WSIQ-21 — Allocation of Resources Without Limits: Attachment Storage and Bulk Reads Lack Byte Budgets
- **Category:** Hardening | **Severity:** Low | **CWE:** CWE-770 | **OWASP:** A04:2021
- **Current Status:** **Open** *(line numbers shifted)*
- **Verified evidence:**
  - All 3 attachment tables store `LargeBinary` `content` in PostgreSQL: `vendor_master.py:158` (`order_documents.content`), `invoice_processing.py:678` (`invoice_attachments.content`), `operations.py:452` (`ops_documents.content`). None enforces a per-workspace total byte quota (`vendor_master.py:846-850` sums `size_bytes` for display only).
  - `services/database_browser.py:107-109` (`visible_columns`) does **not** exclude `LargeBinary`/`BYTEA` columns, so `preview_rows` (`:233-242`) and `export_csv` explicitly `SELECT` full binary blobs into worker memory only to format them as `"<binary N bytes>"`.
  - `services/report_catalog.py:178` & `services/report_engine.py:841, 904` inherit `visible_columns`, allowing a Report Builder report to pull raw attachment bytes into Python memory across up to 50,000 rows despite ORM `deferred=True`.
- **Resolution plan:**
  1. **Exclude binary columns from reflected projections:** In `BrowsableTable.visible_columns` (`services/database_browser.py`), exclude any column whose SQLAlchemy type is `LargeBinary` / `BINARY` / `VARBINARY` / PostgreSQL `BYTEA` (metadata columns `file_name`, `content_type`, `size_bytes`, `checksum_sha256` remain visible; file bytes remain behind authorized download endpoints). Add `content` guard in `report_catalog.py` as defence in depth.
  2. **Per-workspace storage quota (see Decision D7):** Add a `workspace_storage_quotas` table (or `storage_limit_bytes` + `storage_used_bytes` columns on a dedicated `workspace_storage_usage` table, avoiding modifying hot `organizations` row lightly), initialized in migration by summing existing non-deleted `order_documents` + `invoice_attachments` + `ops_documents` `size_bytes` per org, with configurable default `WORKSPACE_STORAGE_LIMIT_MB` (e.g., `2048` MB or `5120` MB in `config.py`). Atomically reserve bytes inside the upload transaction (`UPDATE ... SET used_bytes = used_bytes + :incoming WHERE organization_id = :org AND used_bytes + :incoming <= limit_bytes`) returning `413` on breach, and decrement atomically on permanent delete (and/or soft-delete if policy dictates — better on permanent delete since soft-deleted rows still occupy DB storage!).

#### WSIQ-22 — Use of Uninitialized Variable: Undefined Name Breaks Timeline Save
- **Category:** Defect | **Severity:** Low | **CWE:** CWE-457 | **OWASP:** A05:2021
- **Current Status:** **Open** *(+ 2 newly discovered sibling `NameError`s `B-01`!)*
- **Verified evidence:**
  - `backend/app/services/operations/plans.py:273-306`: `_write_items(..., existing, ...)` appends to `existing`, called by single-item add (`:133`), then line `306` formats `summary=f"Saved {len(rows)} timeline items ({hours} planned hours)"` → **`NameError: name 'rows' is not defined`** (HTTP 500).
  - **Sibling `B-01`:** `backend/app/services/ai_context.py:471, 473`: inside `build_well_comparison()` (2-well branch), line `449` defines `ca, cb`, then lines `471` and `473` call `_signed_money(cur_a, ...)` and `_signed_money(cur_b, ...)` → **`NameError: name 'cur_a' is not defined`** (HTTP 500 whenever comparing two wells with mud or S&C reconciliations).
- **Resolution plan:**
  1. Change `len(rows)` → `len(existing)` in `backend/app/services/operations/plans.py:306`.
  2. Change `cur_a`/`cur_b` → `ca`/`cb` in `backend/app/services/ai_context.py:471, 473`.
  3. Add a zero-dependency AST/`symtable` undefined-name check script (or `ruff check --select F821` if added to hash-locked `requirements-tools.txt`) to CI and `Makefile` so no undefined name can ever be merged again.

#### WSIQ-23 — Incorrect Authorization: AI and Analysis Paths Disclose AFE Figures Without `afe:read`
- **Category:** Vulnerability | **Severity:** Low | **CWE:** CWE-863 | **OWASP:** A01:2021
- **Current Status:** **Open** *(line numbers shifted)*
- **Verified evidence:**
  - **Path 1 — AI dossier register:** `services/ai_context.py:1081-1122` (shifted from `:1059-1095`) enters on `daily-cost:read` alone and interpolates per-well `AFE=`, `balance=`, `used=` plus `Portfolio total: AFE=...` (while line `1134` correctly gates the AFE register on `afe:read`).
  - **Path 2 — Well comparison builder:** `services/ai_context.py:370-665` (`build_well_comparison`) takes no `capabilities` parameter and exposes AFE budget, balance, and `% used` across:
    - 1-well branch (`:402` prose, `:407-408` `AssistantFact` items — note line `407` tags `permission="afe:read"` while still putting the real dollar value in `value`!)
    - 2-well branch (`:463, :480-481` table rows, `:533-536, :544-547` prose, `:571-583` facts, `:611` delta prompt)
    - 3+-well branch (`:641-652` matrix columns)
    - `_single_well_block()` (`:320-367`: AFE budget, SOW adjusted, balance, `% used`, per-AFE `planned_total`, and `unbudgeted` lines)
    - Both call sites in `services/assistant.py:2197` and `:2222` only verify `daily-cost:read`.
  - **Path 3 — Cost Intelligence AI review:** `services/cost_intelligence_ai.py:218-219` appends `SOW_revised_AFE=... (orig ...)` gated only on `daily-cost:read` (`capabilities` is already passed into `_ledger_reconciliation_lines` at `:186`). Also inspect `:220-230` (`unbudgeted` & `summary.warnings`) to ensure no AFE figure leaks there.
- **Resolution plan:**
  1. Thread `capabilities: set[str] | frozenset[str]` (default `frozenset()`, fail-closed!) into `_single_well_block()` and `build_well_comparison()`, computing `can_afe = _has_cap(capabilities, "afe:read")`.
  2. When `not can_afe`:
     - In dossier register (`ai_context.py:1081-1122`): omit `AFE=`, `balance=`, `used=`, and portfolio `AFE=` (note explicitly `"AFE withheld (missing afe:read)"`).
     - In `_single_well_block()`: omit Effective AFE, SOW revision, remaining balance, `Actual / AFE %`, `AFEs:` list, and budget-derived `unbudgeted` breakdown.
     - In `build_well_comparison()` (1-, 2-, and 3+-well branches): omit/mask AFE prose, replace AFE/balance/`% used` table cells with `"—"` (matching deterministic screens), and omit AFE-carrying `AssistantFact` entries entirely (never serialize secret amounts into JSON even with a `permission` label).
     - Pass `capabilities=permissions` from both call sites in `services/assistant.py` (`:2197, :2222`).
  3. In `services/cost_intelligence_ai.py:218-225`: gate `SOW_revised_AFE` (and `unbudgeted`/AFE-referencing warnings) behind `_has_cap(capabilities, "afe:read")`.

#### WSIQ-24 — Incorrect Authorization: Missing Separation of Duties on Plan Approval
- **Category:** Vulnerability | **Severity:** Low | **CWE:** CWE-863 | **OWASP:** A01:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `api/sow_adjustment.py:121-163`: create, update, **approve**, and **void** of well-plan adjustments all require `rig-well:plan-adjust`. By contrast, AFE SOW adjustments (`:81-95`) split `afe:sow-adjust` from `afe:sow-approve`.
  - `services/sow_adjustment.py:675-714`: `_set_well_plan_status()` checks status and well lifecycle only, with no self-approval check.
  - `models/sow_adjustment.py:468` (and `:109` for `AfeSowAdjustment`): `created_by` is a mutable display name string (`String(255)`), not a `user_id` FK.
  - **Sibling approval workflow audit ("Applies to:"):**
    - `backup` restore approval (`services/backup.py:1069`): **already** has separate `backup:restore-approve` AND blocks `requested_by_user_id == user.id`.
    - `afe` SOW adjustment (`services/sow_adjustment.py:1654`): has separate `afe:sow-approve`, no self-approval check yet.
    - `cost_reconciliation` finalize (`api/cost_reconciliation.py:303`): has separate `daily-cost:reconcile-finalize`, no self-approval check yet.
    - `operations` daily report approve (`api/operations.py:968`): has separate `ops-report:approve`, no self-approval check yet.
    - `invoice_processing` digital IDVS approvals: separate capabilities (`prepare`, `check`, `verify-approval`, `approve-approval`), and **explicitly allows** one user holding multiple stages to sign sequentially per approved business policy (2026-12-03, `.agent/memory/project.md`) — **do not break** without owner override!
    - `security` password-reset approval (`api/security.py:353, 420`): has `security:password-reset`, verify reviewer cannot approve/issue a reset code for their own account (`target.id == user.id`!).
- **Resolution plan:**
  1. Register new capability **`rig-well:plan-approve`** in `services/provisioning.py` (`rig-well` namespace) and additive migration (backfilling Owners — and per **Decision D8**, whether to backfill roles that currently hold `rig-well:plan-adjust` or Owner-only to enforce strict SoD immediately).
  2. Update `POST /rig-well/plan-adjustments/{id}/approve` and `/void` in `api/sow_adjustment.py` to `Depends(require("rig-well:plan-approve"))`, and update frontend button guards (`can('rig-well:plan-approve')`).
  3. Add nullable `created_by_user_id` FK (`users.id`, `ondelete="SET NULL"`) to `well_plan_adjustments` (and `afe_sow_adjustments`). Populate on create; in approval, refuse self-approval (`row.created_by_user_id == user.id`, or legacy fallback `row.created_by == _actor_name(user)` when `created_by_user_id is None`) with HTTP `403`, allowing explicit Owner exception (confirm in **Decision D8**, including whether to add self-approval refusal on AFE SOW, Operations report approve, Cost Reconciliation finalize, and Security self-reset).

#### WSIQ-25 — Use of Unmaintained Third-Party Components: Build and Dependency Assurance Gaps
- **Category:** Hardening | **Severity:** Low | **CWE:** CWE-1104 | **OWASP:** A06:2021
- **Current Status:** **Open** *(+ `B-10`)*
- **Verified evidence (all 5 sub-issues open):**
  1. `frontend/Dockerfile:5-8`: `RUN --mount=type=secret,id=proxy_ca ... npm ci && chown -R node:node /app` executes as `root` before `USER node`.
  2. `.github/workflows/security.yml:128`: asserts `Strict-Transport-Security: max-age=31536000; includeSubDomains` against the default Compose HTTP `web` image (`ARG NGINX_HTTPS_ENABLED="false"` strips that header at `frontend/Dockerfile:36`).
  3. `.github/dependabot.yml`: covers `github-actions`, `pip`, `npm` — **no `docker` or `docker-compose` entries** for the 4 digest-pinned base images (`python:3.12.16-slim-bookworm`, `node:22.23.4-alpine3.24`, `nginx:1.30.6-alpine3.24`, `postgres:18.6-alpine3.24`).
  4. `.github/workflows/security.yml:42`: `pip-audit` audits only `backend/requirements.txt`, skipping `backend/requirements-dev.txt` (95 KB) and `backend/requirements-tools.txt` (42 KB).
  5. Root `package-lock.json` (90 bytes, empty `"packages": {}`) sits unused alongside `frontend/package-lock.json` (128 KB). *(Plus stray 128 KB root file `01a1af5e-ba20-750c-9ef0-c89acbe06e47.patch` — `B-10`.)*
- **Resolution plan:**
  1. In `frontend/Dockerfile`, pre-create/chown `/app` to `node:node`, switch to **`USER node` BEFORE `npm ci`**, mount `secret,id=proxy_ca,uid=1000,gid=1000,mode=0400`, and run `npm ci --ignore-scripts` (checking whether esbuild/vite requires explicit `npm rebuild esbuild` — note `esbuild` ships optional platform binaries in lockfile; verify during `npm run build`!).
  2. In `.github/workflows/security.yml`:
     - On the default plain-HTTP Compose stack (`NGINX_HTTPS_ENABLED=false`), assert `Strict-Transport-Security` is **absent** (matching the security design in `frontend/Dockerfile:42-46`).
     - Add a dedicated build verification step building `frontend` with `--build-arg NGINX_HTTPS_ENABLED=true` and asserting `nginx -T` emits `Strict-Transport-Security: max-age=31536000; includeSubDomains` and `upgrade-insecure-requests`.
  3. Update `.github/dependabot.yml` to add `package-ecosystem: docker` for `/backend` and `/frontend`, and `package-ecosystem: docker-compose` for `/` (weekly schedule).
  4. Extend `pip-audit` in `.github/workflows/security.yml` to audit `requirements.txt`, `requirements-dev.txt`, and `requirements-tools.txt` (emitting separate JSON artifacts so nothing is missed; resolve any flagged dev/tool package pins if found when CI runs).
  5. Remove the orphan root `package-lock.json` (and confirm removing `01a1af5e-ba20-750c-9ef0-c89acbe06e47.patch` with owner approval).

---

### Info / Observation Findings (2 in Excel → 1 Info + 1 Recommended Upgrade to Low)

#### WSIQ-26 — Incorrect Authorization: Guide Capability Not Enforced at the Route *(Recommend Upgrade: Info → Low / Vulnerability)*
- **Category:** Observation → **Vulnerability** | **Severity:** Info → **Low** | **CWE:** CWE-863 | **OWASP:** A01:2021
- **Current Status:** **Open — Worse Than Rated (`B-02`)**
- **Verified evidence:**
  - `api/assistant.py:34` (`GET /ai-status`) already declares `dependencies=[Depends(require("assistant:read"))]`.
  - Four routes lack the route dependency: `GET /overview` (`:27`), `POST /ask` (`:43`), `GET /memory` (`:72`), and `GET /history` (`:141`).
  - **Actual enforcement gap (`B-02`):** `POST /ask` checks `assistant:read` in the service, **but** `GET /memory` (`services/assistant.py:668`) and `GET /history` (`:2593`) perform **zero** capability check, and `GET /overview` (`:2542`) only gates `data_checks` while still returning memory counts and recent questions.
  - **Sibling check:** `api/business_dashboard.py:116` (`POST /business-dashboard/export-audit`) enforces `_dashboard_user(user)` inside the function body instead of via route `Depends(...)` (`B-10`).
- **Resolution plan:**
  1. Add `dependencies=[Depends(require("assistant:read"))]` to `/overview`, `/ask`, `/memory`, and `/history` in `api/assistant.py` (keeping the in-service check on `ask` as defence in depth, and adding `assistant:read` check to `list_memory` / `conversation_history` or enforcing caller capability cleanly).
  2. Move `_dashboard_user` on `api/business_dashboard.py` to a router/route `Depends(...)` so the route inventory captures it cleanly.
  3. Regenerate `docs/SECURITY_ROUTE_INVENTORY.json` after route updates.

#### WSIQ-27 — Time-of-Check Time-of-Use (TOCTOU): Backup Path Containment Check-Then-Use
- **Category:** Observation | **Severity:** Info | **CWE:** CWE-367 | **OWASP:** A01:2021
- **Current Status:** **Open**
- **Verified evidence:**
  - `services/backup.py:146-162`: `ensure_within_root()` calls `is_symlink()` and `resolve()` and returns a `Path`; callers (`sha256_file`, `_archive_records`, `api/backup.py:396` `FileResponse`, `cleanup`, `delete_job`) reopen or unlink by path later.
  - `services/backup.py:899-900`: failure cleanup in `execute_job()` calls `Path(job.file_path).unlink(missing_ok=True)` without even passing through `ensure_within_root()`.
- **Resolution plan:**
  1. Introduce descriptor-based helpers in `services/backup.py`: `open_archive_read(path: Path)` using component-wise `dir_fd` traversal with `os.O_DIRECTORY | os.O_NOFOLLOW` from `backup_root()` and final `os.O_RDONLY | os.O_NOFOLLOW` + `stat.S_ISREG(os.fstat(fd).st_mode)` + device/inode verification (keeping `os.fdopen(fd, "rb")` open for SHA-256 hashing and streaming read — eliminating the race between digest verification in `WSIQ-02` and restore parsing!).
  2. On download (`api/backup.py:396`), stream from that validated open descriptor (`StreamingResponse`) instead of `FileResponse(path)`.
  3. For deletions (`cleanup`, `delete_job`, and `execute_job:899-900`), unlink via `os.unlink(filename, dir_fd=parent_dir_fd)` after opening the workspace directory with `O_NOFOLLOW` (graceful fallback on non-POSIX if ever run on Windows).
  4. Apply `O_NOFOLLOW` + `0o700` directory creation on the temp page-image cache in `operations/documents.py:338-347` as defence in depth.

---

## 6. Phased Remediation & Fixation Plan

Implementing in **5 focused, reviewable waves** balances speed-to-mitigation, small blast radius, reversible migrations, and clean verification after every wave.

| Wave | Theme & Findings Included | Schema Migration? | API Contract Bump | Est. Complexity |
|---|---|---|---|---|
| **Wave 1** | **Release Blockers, Stored XSS, `NameError`s & CI/Route Integrity**<br>`WSIQ-01`, `WSIQ-13` (+`B-04`), `WSIQ-22` (+`B-01`), `WSIQ-25` (+`B-10`), `WSIQ-26` (+`B-02`) | None *(defensive edit to `f2a6c8d41e07` only)* | None | Small / Low risk |
| **Wave 2** | **Auth, Session Lifecycle, Recovery & Notifications**<br>`WSIQ-05`, `WSIQ-06` (+`B-03`), `WSIQ-07`, `WSIQ-16`, `WSIQ-17`, `WSIQ-18` (+`B-09`), `WSIQ-19` | **Mig 1** (`users.admin_locked_at`, `user_notifications.first_read_at` / `dismissed_at`) | `0.36.0 → 0.37.0` *(or batch bump)* | Medium |
| **Wave 3** | **Backup & Restore Security & Reliability**<br>`WSIQ-02` (+`B-05`), `WSIQ-09`, `WSIQ-10` (+`B-07`), `WSIQ-11`, `WSIQ-12`, `WSIQ-27` | **Mig 2** (`backup_restore_requests.archive_sha256`, `lease_expires_at`; `backup_jobs.lease_expires_at`; `backup_validations.verified_sha256` / `live_only_tables`) | Additive | Medium–High |
| **Wave 4** | **Uploads, Bounded PDF Parsing, Quotas & AI / Approval RBAC**<br>`WSIQ-04` (+`B-06`), `WSIQ-21`, `WSIQ-23`, `WSIQ-24` | **Mig 3** (`workspace_storage_usage` table, `rig-well:plan-approve` permission backfill, `created_by_user_id` on `well_plan_adjustments` & `afe_sow_adjustments`) | Additive | Medium–High |
| **Wave 5** | **Report Builder, Database Browser, Audit Trail & Exports**<br>`WSIQ-03` (+`B-08`), `WSIQ-08`, `WSIQ-14`, `WSIQ-15`, `WSIQ-20` | **Mig 4** (`audit_logs` FK `CASCADE → RESTRICT`, `export_events` table, Report Builder draft/published revision columns/tables) | `0.37.0 → 0.38.0` | High (largest UI/schema footprint) |

*(If you prefer a single release bump, we can keep one additive Alembic migration chain `a3b7d9e1f402 → M1 → M2 → M3 → M4` and bump `API_VERSION` / `REQUIRED_API_VERSION` once to `0.37.0` at completion.)*

### Verification Strategy per Wave (Honoring "No `pytest` and No `gh` Checks")

After each wave, we will validate without running `pytest` or `gh`:
1. **Python syntax & static checks:** `python3 -m py_compile` on all touched files + our repo-wide `symtable`/AST undefined-name checker (asserting **0** undefined names across `backend/app/`).
2. **Database migration checks:** Alembic single-head assertion (`heads == 1`) + `upgrade head → downgrade -<N> → upgrade head` round-trip on a **throwaway SQLite database** (preserving every seeded row), plus DDL syntax inspection for PostgreSQL 18.6 compatibility.
3. **Standalone real-DB service smoke scripts** (executed directly with `python3`, not `pytest`) against throwaway SQLite databases covering every security invariant:
   - Wave 1: single-item timeline save (`_write_items`), 2-well comparison with reconciliations (`cur_a`/`cur_b`), `/assistant/memory` & `/assistant/history` `403` without `assistant:read`, `backend/.dockerignore` inclusion check.
   - Wave 2: tombstone retention + replay detection, logout tombstone, deactivation `token_version` bump & session clear, password change retiring approved reset codes, admin lock surviving password reset, deactivated user blocked at redemption, public forgot-password task not readable by requester, concurrent `issue_code` single live code, unlock-only caller getting `recent_requests=[]`, live session/code counters, rotation preserving sibling devices, atomic failed-login increment, immutable `first_read_at` across mark-unread / dismiss / recall + accurate recall response.
   - Wave 3: cross-tenant direct `organization_id` rejection, indirect child-FK cross-tenant rejection, empty `""` manifest org rejection, tampered post-approval archive `409`, two-way schema diff preserving newer tables, single-transaction restore + audit, cancelled-during-validation `409`, SQLite `PRAGMA foreign_key_check` on dry run, retention floor counting usable backups only, failed `unlink` keeping DB row, `retention_hold` blocking manual `delete_job`, retryable request protection, workspace-UUID archive path + exclusive `os.link`, uncompressed backup round-trip, expired lease reclaim, `O_NOFOLLOW` symlink rejection.
   - Wave 4: mismatched magic-byte upload `415`/`422`, PDF inline verification, `.xlsm`/macro rejection, PDF size/page/expansion/timeout enforcement in subprocess, workspace storage quota atomic reservation + `413` + permanent-delete release, `LargeBinary` excluded from Database Browser & Report Builder projections, AI dossier / 1-, 2-, 3+-well comparison / Cost Intelligence AI prompt containing zero AFE values without `afe:read`, `rig-well:plan-approve` split & self-approval `403`.
   - Wave 5: Report Builder base & related table module permission enforcement, `preview` forcing `all_rows=False`, `all_rows=True` requiring `custom-reports:export`, CSV downloads requiring read + export, personal table isolation + `backup_jobs.file_path` hidden, `audit_logs` `ON DELETE RESTRICT` blocking workspace deletion, two-stage server-derived export receipt idempotency, draft save not altering published report or grants until publish, WAT day boundaries in `/audit` & `/security/password-reset-requests`, streaming `/audit/export.csv`, truncated report export refused with `422`, `record-templates` `kind` allow-list rejecting invalid values.
4. **Route inventory:** Regenerate `docs/SECURITY_ROUTE_INVENTORY.json` (`0` violations) and update `.agent/memory/project.md`.
5. **Frontend checks:** `npx tsc -b --noEmit`, `npm run build`, `npm run test:security`, plus existing `make` jsdom checks relevant to touched pages (`ui-check`, `export-report-check`, `cost-intelligence-check`, `assistant-check`, `usage-reports-check`, `templates-check`, `chart-drill-check`).
6. **Container/PostgreSQL runtime note:** Docker daemon / live PostgreSQL 18.6 tests (`start-hosted.sh` boot, `f2a6c8d41e07` under `wellcosting_migrator`, Trivy, Gitleaks, HTTPS `web` build check) will be verified by the Security workflow once pushed to GitHub by you (we will not trigger/poll `gh` checks here).

---

## 7. Design & Policy Decisions for Your Approval (`D1` – `D9`)

Please review the recommended defaults below. If all defaults look good, reply **"Approve all as recommended"** (or note specific overrides like *"D1: Option B, skip Wave 5 for now"*).

| ID | Finding | Decision Question | Recommended Default | Alternative(s) |
|---|---|---|---|---|
| **D1** | `WSIQ-03` | How should personal tables (`assistant_conversations`, `user_notifications`, `workflow_tasks`, `record_templates`, `report_definitions`) behave in Database Browser & Report Builder? | **Option A:** Hide pure security/internal tables (`password_history`, `password_reset_*`, `report_definition_versions`) and apply per-user row scoping (`user_id`/`recipient_user_id`/visibility rules) on personal tables so users only see their own rows. | **Option B:** Hide personal tables from Database Browser & Report Builder entirely (access only via dedicated screens). |
| **D2** | `WSIQ-03` | When a viewer runs a **published** custom report shared with them, must the viewer *also* hold the owning module's `:read` permission for every source/related table? | **Option A (strictest — matches IT Security):** Yes — enforce source-module `:read` on **every** run (preview, draft run, published run, and CSV export). | **Option B:** Enforce source-module `:read` on designer preview/save, and allow published reports explicitly blessed by a publisher to run for granted viewers *(note: IT Security may keep WSIQ-03 partially open under Option B)*. |
| **D3** | `WSIQ-04` | Should Operations document vault reject `.xlsm` (macro-enabled Excel) uploads immediately? | **Option A:** Reject `.xlsm` and any OOXML ZIP containing `vbaProject.bin` (matching `.agent/memory/project.md` policy; existing stored `.xlsm` rows remain downloadable as attachments). | **Option B:** Keep `.xlsm` downloadable as archive-only attachment with magic-byte check, never parse it. |
| **D4** | `WSIQ-08` | Scope of two-stage server-derived `export_events` receipts in Wave 5? | **Option A:** Implement full two-stage server-derived `export_events` for **Report Builder** (plus server-side label lookup when `report_id` is present), fix **`DataTable.tsx`** write-then-audit ordering (reporting failures clearly, never logging failed writes as completed), and record explicit `stage="client_generated"` wording across the other 20 `/export-audit` routes without breaking their existing payloads. | **Option B:** Retrofit all 21 `/export-audit` endpoints to two-stage server tokens in one PR (significantly larger cross-module refactor). |
| **D5** | `WSIQ-12` | Uncompressed backup option (`BackupSettings.compression_enabled = False`): support properly or disallow? | **Option A:** Support both properly — record `compression="gzip"|"none"`, write `.jsonl.gz` vs `.jsonl`, validate magic bytes match `job.compression`, and set matching `media_type` on download. | **Option B:** Refuse `compression_enabled=False` (`422`) and always gzip-compress archives. |
| **D6** | `WSIQ-14` | Draft vs. published report revision persistence format? | **Option A (column-wise, honors `AGENTS.md`):** Normalized revision header + revision-scoped child tables (`columns`, `conditions`, `filters`, `runtime_filters`, `groupings`, `sorts`, `grants`). Backfill existing reports 1:1. | **Option B (minimal migration):** Point `published_revision_id` to existing `report_definition_versions.id` (uses existing `Text` JSON snapshot `design_snapshot`). |
| **D7** | `WSIQ-21` | Default per-workspace attachment storage quota (`WORKSPACE_STORAGE_LIMIT_MB`)? | **Option A:** `5120` MB (5 GB) default per workspace (configurable via env var & per-workspace DB override; auto-raised above current usage during migration if any existing UAT workspace already exceeds 5 GB so no active workspace is suddenly blocked). | Specify another default (e.g., `1024` MB / `2048` MB / `10240` MB). |
| **D8** | `WSIQ-24` | `rig-well:plan-approve` backfill & self-approval scope across sibling modules? | **Option A:** Backfill `rig-well:plan-approve` to **Owner roles only** (strict SoD; admins grant to designated approvers). Block self-approval on Well Plan adjustments & AFE SOW adjustments (and self-reset on Security Centre password resets), with **Owner exception**. Leave **IDVS digital approval** untouched (preserves approved 2026-12-03 shared-signer rule). | Also block self-approval on Operations report approve and Cost Reconciliation finalize; and/or backfill `rig-well:plan-approve` to existing `rig-well:plan-adjust` holders. |
| **D9** | `B-10` | Remove the stray committed patch file `01a1af5e-ba20-750c-9ef0-c89acbe06e47.patch` (128 KB) at repo root alongside orphan `package-lock.json`? | **Yes — remove both** in Wave 1. | Keep the `.patch` file, remove only `package-lock.json`. |

---

## 8. Approval & Rollout Order

Once you review and approve (either all 5 waves or specific waves to start with, e.g., *"Start with Wave 1 + Wave 2"*):
- [ ] **Wave 1** — `WSIQ-01`, `WSIQ-13` (+`B-04`), `WSIQ-22` (+`B-01`), `WSIQ-25` (+`B-10`), `WSIQ-26` (+`B-02`)
- [ ] **Wave 2** — `WSIQ-05`, `WSIQ-06` (+`B-03`), `WSIQ-07`, `WSIQ-16`, `WSIQ-17`, `WSIQ-18` (+`B-09`), `WSIQ-19`
- [ ] **Wave 3** — `WSIQ-02` (+`B-05`), `WSIQ-09`, `WSIQ-10` (+`B-07`), `WSIQ-11`, `WSIQ-12`, `WSIQ-27`
- [ ] **Wave 4** — `WSIQ-04` (+`B-06`), `WSIQ-21`, `WSIQ-23`, `WSIQ-24`
- [ ] **Wave 5** — `WSIQ-03` (+`B-08`), `WSIQ-08`, `WSIQ-14`, `WSIQ-15`, `WSIQ-20`
- [ ] **Post-implementation IT Security Closure Package** — Update correlation matrix with exact fix commits/file:line evidence and produce an updated remediation response ready to return to the CyberSecurity team.
