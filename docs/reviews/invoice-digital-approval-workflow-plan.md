# Invoice Processing — Digital Verification & Approval Workflow Plan

Status: **approved and implemented — static/build verification in progress**
Branch: `arena/38a8d9d2-wellsenseiq`
Scope: replace manual IDVS sign-off signatories with user-based digital approvals, keep the existing milestone workflow unchanged after approval, and expose both approval and milestone status on the dashboard.

Approved flexibility: one person may hold multiple stages on the same IDVS, and the assigned preparer may reassign any unsigned pending or future stage without resetting completed stages. In particular, a pending approver can be replaced after checking and verification while the workflow remains at Approved By.

---

## 1. Goals

1. Retire the manually maintained **Sign-off signatories** list. The four sign-off categories become **Prepared By, Checked By, Verified By, Approved By**, and each category contains real workspace users.
2. While creating an IDVS, the creator assigns the checker, verifier and approver (and the preparer defaults to the creator when eligible). The IDVS then moves through a **stage-by-stage digital approval**:
   `Prepared → Checked → Verified → Approved`.
3. A user may hold only checking, only verification, or only approval access. Such a user must **not** be able to create or edit an IDVS, but must be able to:
   - open the IDVS records assigned to them;
   - view and download the supporting documents;
   - approve or return their stage with remarks.
4. After the digital approval is complete, the existing milestone workflow (`Submit → Verified & sent to Accounts → Received for EPICOR approval → Approved in EPICOR → Paid`) continues exactly as it works today.
5. The dashboard, register and IDVS detail must show **digital approval status, current approval stage and milestone status**.

### Non-goals

- No change to IDVS calculations, taxes, payment splits, day counts, imports, attachment storage, due dates, or milestone date chronology.
- No change to the meaning of existing milestone statuses/actions.
- No pytest or GitHub checks will be run in this session. Test code may be updated for the new contract, but verification will use static/build checks only.

---

## 2. Current state (what changes)

| Area | Today | After this change |
|---|---|---|
| Sign-off people | `invoice_signatories` rows typed manually (name + designation) in Invoice Configuration | Removed from the UI/API. Users are assigned to the four categories. |
| IDVS sign-off | `invoice_idvs_signatures` snapshots selected signatory names | New per-IDVS approval assignments store the user, snapshot name/designation, status, remarks and signed timestamp. |
| Approval flow | None — signatures are only printed names | Enforced digital state machine with permissions and assignment checks. |
| Editing | Allowed while milestone status is `draft` | Allowed only while digital approval is `draft`/`returned` **and** milestone status is `draft`. Locked during and after approval. |
| Milestones | `draft → submitted → sent_to_accounts → epicor_pending → approved → paid` | Unchanged, but the first milestone submit is unlocked only after digital approval (legacy invoices excepted). |
| Attachments | `document-download` permission only | `document-download` still works; an assigned approver with their stage permission also gets assignment-scoped view/download. Upload/delete remain separately permissioned. |
| Dashboard | Milestone pipeline, currency totals, ageing, recent milestone activity | Adds digital approval pipeline, stage queues, per-invoice approval + milestone status, and “awaiting my action”. |

Legacy tables are **not dropped**. Existing IDVS records keep their printed signature snapshots and continue through the milestone workflow without being forced through the new approval chain.

---

## 3. Target workflow

### 3.1 Digital approval state machine

Stored separately from the milestone `status`, in `invoice_idvs.approval_status`:

```text
draft ──submit──> pending_check ──check approve──> pending_verification
  ^                   │                                  │
  │                   │ return                           │ verify approve
  │                   v                                  v
  │                returned <──return── pending_approval ──approve──> approved
  │                   │                                  │
  └────── edit ───────┘                                  └──> milestone workflow unlocked
```

- **Prepared** is a sign-off stage, but it does not need a separate “pending” status: the prepared assignment is signed when the preparer submits the IDVS for approval.
- `pending_check`, `pending_verification`, `pending_approval` identify the current stage and therefore the only user who may act.
- `returned` means any stage sent the IDVS back. The preparer/creator may correct and resubmit. Resubmission starts again at `pending_check`; all previous stage signatures for the new cycle are reset, while the immutable approval event history retains the earlier cycle.
- `approved` is the final digital state. It does **not** replace the milestone `approved` (EPICOR) status.
- `not_required` is used only for invoices that existed before this feature (grandfathered).

### 3.2 Stage actions

| Action | From | To | Who may perform it |
|---|---|---|---|
| Submit for approval | `draft`, `returned` | `pending_check` | The assigned **Prepared By** user, holding `invoice-processing:prepare` |
| Approve check | `pending_check` | `pending_verification` | The assigned **Checked By** user, holding `invoice-processing:check` |
| Approve verification | `pending_verification` | `pending_approval` | The assigned **Verified By** user, holding `invoice-processing:verify-approval` |
| Final approve | `pending_approval` | `approved` | The assigned **Approved By** user, holding `invoice-processing:approve-approval` |
| Return for correction | any `pending_*` | `returned` | The user assigned to the **current** stage, with the matching stage permission; remarks required |
| Reassign a pending/future stage | any `pending_*` | unchanged | Assigned **Prepared By** user with `invoice-processing:prepare`, or `invoice-processing:configure`; audited; the new user must be an active category member with the stage permission; earlier signed stages are never reset |
| Reopen a completed approval | `approved` | `returned` | `invoice-processing:configure`; only while the milestone status is still `draft`; audited |

Additional rules:

- The API, not button visibility, is the authority. Every action re-checks tenant, assignment, stage, permission and invoice state.
- The owner bypasses permission checks through the existing `owner()` helper, but still must be the assigned user to sign a stage. This prevents an unassigned administrator silently approving on somebody’s behalf.
- The same user **may hold more than one stage** on an IDVS (for example Prepared + Verified, Prepared + Checked, or Checked + Verified). Every assigned stage is still signed separately and sequentially; there is no automatic signing. A user acts on whichever stage is currently pending when they hold that assignment and its permission.
- An unsigned stage can be reassigned. The assigned **Prepared By** user with `invoice-processing:prepare` (and a configurator/owner) may reassign any pending or future stage to another eligible user, including the currently pending approver. Reassigning a current or future stage **does not reset earlier completed stages**. If the replacement is for the current stage, the workflow simply continues from that same stage with the new assignee.
- Approvers can add remarks on approve/return. Remarks are stored against the assignment and in the immutable approval event history. They never alter IDVS commercial fields.
- A user removed from a category after assignment keeps that existing assignment (so history is not broken). New assignments require current active category membership. An administrator can reassign an in-flight stage.

### 3.3 Editing lock

`update_invoice` will require all of:

- milestone `status == "draft"`;
- `approval_status in ("draft", "returned", "not_required")`;
- existing `invoice-processing:update` permission (or create path for a new IDVS).

Therefore an IDVS is read-only while any approval is pending and after it is digitally approved. If a correction is needed after final approval but before milestone submission, an authorised configurator uses **Reopen approval**, which returns it to `returned` with an audit event.

### 3.4 Relationship to the existing milestone workflow

`WORKFLOW`, milestone dates, `InvoiceWorkflowHistory`, payment logic and date chronology stay as they are. One gate is added:

- `transition_invoice` action `submit` (the first milestone) is allowed only when `approval_status in ("approved", "not_required")`.
- Existing invoices migrated as `not_required` continue exactly as before.
- New/imported invoices must complete the digital chain before milestone submission. Imported drafts can still be created without approvers, but cannot be submitted for approval until assignments are completed.

---

## 4. Permissions and access model

### 4.1 New capabilities

Four capabilities are added under the existing `invoice-processing` resource so digital sign-off is not confused with the existing milestone `verify` and `approve` capabilities:

| Capability | Purpose |
|---|---|
| `invoice-processing:prepare` | Submit/resubmit an assigned IDVS for digital approval |
| `invoice-processing:check` | Perform the Checked By stage |
| `invoice-processing:verify-approval` | Perform the Verified By stage |
| `invoice-processing:approve-approval` | Perform the Approved By stage |

Existing capabilities keep their current meaning:

- `read`, `create`, `update`, `delete`, `restore`, `permanent-delete`, `import`, `export`, `configure`;
- milestone `submit`, `verify`, `epicor`, `approve`, `payment`;
- attachment `document-upload`, `document-download`, `document-delete`.

Category membership alone never grants access. The user must also hold the matching capability through a role.

### 4.2 Assignment-scoped read/download

A user with only a stage capability must still be able to do their job:

- `GET /invoice-processing/invoices/{id}` and the attachment download endpoint accept either:
  - the normal `invoice-processing:read` / `document-download` capability; **or**
  - an approval assignment on that invoice for the caller, together with the matching stage capability (`prepare`, `check`, `verify-approval`, `approve-approval`).
- This access is tenant-scoped, assignment-scoped and audited. It does not grant register-wide read, edit, upload, delete, export or milestone rights.
- A new **My Approvals** queue is available to any of the four digital capabilities and lists only invoices assigned to the caller.
- The IDVS detail response will expose computed flags such as `can_edit`, `can_submit_approval`, `can_act_on_approval`, `can_download_documents`, so the UI does not guess from role names.

### 4.3 Suggested role templates

Add optional seeded templates to make setup straightforward:

- **Invoice Preparer** — read, create, update, prepare, export, document-upload, document-download, plus milestone `submit`, `verify`, `epicor`, `approve` and `payment` (the usual milestone owner; each capability remains independently assignable).
- **Invoice Checker** — read (optional), check, document-download (optional); assignment-scoped access covers the queue.
- **Invoice Verifier** — read (optional), verify-approval, document-download (optional).
- **Invoice Approver** — read (optional), approve-approval, document-download (optional).

The stage capabilities are the important part; register-wide `read` and general `document-download` remain separately grantable.

### 4.4 Migration of existing role grants

To avoid surprising existing workspaces, the migration grants the new capabilities to owner roles and maps existing roles as follows:

| New capability | Granted to roles that currently hold |
|---|---|
| `prepare` | `invoice-processing:create` or `invoice-processing:update` |
| `check` | `invoice-processing:verify` |
| `verify-approval` | `invoice-processing:verify` |
| `approve-approval` | `invoice-processing:approve` |

Category membership is not backfilled automatically — an administrator must place users into the four categories before new IDVS records can be submitted for approval. Existing invoices are unaffected (`not_required`).

---

## 5. Data model

All tables remain column-wise; no JSON columns.

### 5.1 `invoice_idvs` — new columns

| Column | Type | Notes |
|---|---|---|
| `approval_status` | `String(30)`, indexed, default `draft` | `draft`, `pending_check`, `pending_verification`, `pending_approval`, `approved`, `returned`, `not_required`; check constraint |
| `approval_cycle` | `Integer`, default `0` | Increments on each resubmission after a return; groups history events |
| `approval_submitted_at` | `DateTime(timezone=True)`, nullable | First/latest submission timestamp |
| `approval_completed_at` | `DateTime(timezone=True)`, nullable | Set when the final approver signs |

Existing rows are migrated to `not_required`. New rows use `draft`.

### 5.2 `invoice_signoff_members` — user category assignment

| Column | Notes |
|---|---|
| `id`, `organization_id` | Tenant-scoped |
| `user_id` | FK `users.id`, `ON DELETE CASCADE` |
| `signoff_role` | `prepared`, `checked`, `verified`, `approved`; check constraint |
| `designation` | Optional per-category designation used for the IDVS snapshot |
| `is_active` | Inactive members cannot be newly assigned |
| `created_by`, `updated_by`, `created_at`, `updated_at` | Audit metadata |

Constraints/indexes:

- unique `(organization_id, user_id, signoff_role)`;
- index `(organization_id, signoff_role, is_active)`.

### 5.3 `invoice_idvs_approvals` — per-IDVS assignment and digital signature

| Column | Notes |
|---|---|
| `id`, `organization_id`, `invoice_id` | FK `invoice_idvs.id`, `ON DELETE CASCADE` |
| `signoff_role` | `prepared`, `checked`, `verified`, `approved` |
| `user_id` | Nullable FK `users.id`, `ON DELETE SET NULL`; snapshot survives user deletion |
| `user_name`, `user_email`, `designation` | Snapshots at assignment time |
| `status` | `pending` or `signed` |
| `remarks` | Latest remarks for this stage/cycle |
| `acted_at` | Nullable timestamp; when the user signed/submitted |
| `sort_order` | Prepared=0, Checked=1, Verified=2, Approved=3 |
| `created_at`, `updated_at` | Audit metadata |

Constraints/indexes:

- unique `(invoice_id, signoff_role)`;
- index `(organization_id, user_id, status)` for the approval queue;
- index `(invoice_id, sort_order)`.

### 5.4 `invoice_approval_events` — immutable digital trail

`id`, `organization_id`, `invoice_id`, `cycle`, `action` (`submitted`, `checked`, `verified`, `approved`, `returned`, `reassigned`, `reopened`), `signoff_role` (nullable), `from_status`, `to_status`, `actor_user_id` (nullable FK, `SET NULL`), `actor_name`, `remarks`, `created_at`.

Indexes: `(invoice_id, created_at)` and `(organization_id, created_at)`.

### 5.5 Legacy tables

- `invoice_signatories` remains in the schema for historical data but is no longer exposed in configuration or used for new IDVS records.
- `invoice_idvs_signatures` remains unchanged and is still used to render old IDVS records.
- New IDVS records render their signature block from `invoice_idvs_approvals`, not from `invoice_idvs_signatures`.

---

## 6. Backend implementation

### 6.1 Schemas (`app/schemas/invoice_processing.py`)

- Replace `InvoiceSignatoryIn/Out/Option` and `InvoiceSignatureIn` with:
  - `InvoiceApprovalUserOption` — id, full name, email, designation, category, active;
  - `InvoiceApprovalCategoryOut` — role + members;
  - `InvoiceApprovalAssignmentIn` — role + user_id (+ optional designation override);
  - `InvoiceApprovalAssignmentOut` — role, user, snapshots, status, remarks, acted_at;
  - `InvoiceApprovalEventOut`;
  - `InvoiceApprovalActionIn` — action, remarks, optional role/user for reassignment, optional expected revision.
- `InvoiceSave.signatures` becomes `InvoiceSave.approvals` (nullable list; `None` preserves existing assignments on imports/updates).
- Extend `InvoiceSignatureOut` with `user_id`, `status`, `signed_at`, `remarks` for the IDVS sheet.
- Extend `InvoiceSummaryOut`/`InvoiceDetailOut` with:
  - `approval_status`, `approval_cycle`, `approval_submitted_at`, `approval_completed_at`;
  - `approval_assignments`;
  - `approval_events` (detail only);
  - `can_edit`, `can_submit_approval`, `can_act_on_approval`, `can_download_documents`, `can_upload_documents`, `can_delete_documents` (detail only, computed for the caller).
- Extend dashboard DTOs with approval counts, stage rows and the caller’s queue.

### 6.2 Services (`app/services/invoice_processing.py`)

New helpers:

- category membership lookup and validation;
- `_validate_approval_assignments()` — unique roles, active users, active category membership, correct role, and (at submit time) the required permission; the same user may hold multiple stages;
- `_can_access_invoice(db, user, invoice)` — normal read permission or assignment-scoped access;
- `_current_stage_role(invoice)` and `_stage_permission(role)`;
- `_record_approval_event()`;
- `submit_for_approval()`, `act_on_approval()`, `reassign_approval()`, `reopen_approval()`, `approval_queue()`.

Changes to existing functions:

- `reference_data()` returns category users for the editor; manual `signatories` is removed.
- `configuration_data()` returns the four categories, their members and an active-user list for assignment; manual signatories and signatory bulk import are removed.
- `_write_invoice()`:
  - accepts and replaces approval assignments only while the IDVS is editable;
  - validates them;
  - auto-creates a Prepared assignment when none is supplied;
  - leaves assignments untouched when `approvals is None` (spreadsheet refresh);
  - no longer writes `invoice_idvs_signatures`.
- `_summary_out()` / `_detail_out()` include approval status, assignments and caller-specific action/document flags. `_detail_out()` builds the signature block from approval assignments for new records and from legacy signature rows for old records.
- `get_invoice()` and `download_attachment()` enforce assignment-scoped access.
- `transition_invoice()` gates the first milestone submit on `approval_status in ("approved", "not_required")`.
- `dashboard_data()` takes the caller and adds approval counts, stage rows, recent approval events and the caller’s pending queue.
- All category changes, submissions, approvals, returns, reassignments and reopens call `audit.record()`.

### 6.3 API routes (`app/api/invoice_processing.py`)

| Method/path | Change |
|---|---|
| `GET /invoice-processing/reference` | Returns `approval_categories` instead of `signatories` |
| `GET /invoice-processing/configuration` | Returns `approval_categories` + assignable users; signatories removed |
| `PUT /invoice-processing/config/approval-categories/{role}` | Replace the users in one category (`invoice-processing:configure`) |
| `GET /invoice-processing/approvals?scope=pending\|completed\|all` | Caller’s assignment queue (any digital capability) |
| `POST /invoice-processing/invoices/{id}/approval` | `submit`, `approve`, `return`, `reassign`, `reopen`; exact permission enforced in the service |
| `GET /invoice-processing/invoices/{id}` | Broadened to assignment-scoped digital users |
| `GET /invoice-processing/attachments/{id}/content` | Broadened to assignment-scoped digital users |
| `POST /invoice-processing/config/signatories`, `PATCH ...`, signatory bulk import | Removed |
| `POST/PUT /invoice-processing/invoices` | Accept `approvals` instead of `signatures` |

Route dependencies use `require_any(...)` where assignment-scoped access is allowed; the service performs the object-level check. This keeps `route_inventory` explicit and auditable.

### 6.4 Provisioning, templates and supporting registries

- `app/services/provisioning.py`: add the four capabilities.
- `app/services/role_templates.py`: add the optional role templates in §4.3.
- `app/services/database_browser.py`: add the `invoice_` prefix to the Invoice Processing module group so the new tables are grouped correctly.
- `app/models/__init__.py`: export the new models.
- `app/main.py` and `frontend/src/lib/api.ts`: bump API version to `0.35.0` together.

---

## 7. Frontend implementation

### 7.1 Invoice Configuration

- Replace the **Sign-off signatories** tab with **Approval categories**.
- Four sections (Prepared By, Checked By, Verified By, Approved By), each with a multi-user selector and optional designation per user.
- Show a short note: category membership does not grant permission; the user also needs the matching role capability.
- Removing a user from a category does not change existing IDVS assignments.
- Delete the manual signatory add/edit/import UI and its CSV/XLSX template.

### 7.2 IDVS editor

- Replace the four signatory dropdowns with user selectors backed by `reference.approval_categories`:
  - Prepared By defaults to the current user when they are an active member of the Prepared category; otherwise it must be selected.
  - Checked By, Verified By and Approved By are selected from their categories.
- A draft may be saved with incomplete assignments. **Submit for approval** is disabled until all four are assigned and validates on the server.
- Add **Save & submit for approval** beside **Save draft**.
- The signing-space control remains unchanged.
- `InvoiceSaveInput.approvals` replaces `signatures`.

### 7.3 IDVS detail

- Header shows two badges: **Digital approval** and **Milestone**.
- New **Digital approval** tab/stepper:
  - Prepared → Checked → Verified → Approved;
  - assigned user, status, signed timestamp and remarks per stage;
  - full approval event history, including returns and reassignments.
- Action button for the current assignee: **Approve** or **Return for correction**, with a remarks dialog (`FormDialog`).
- **Submit for approval** for the assigned preparer on `draft`/`returned`.
- Milestone action buttons remain, but the first milestone submit is disabled until digital approval is complete; the tooltip explains why.
- Supporting-document actions use the server-provided `can_download_documents`, `can_upload_documents`, `can_delete_documents` flags. Assigned approvers can view/download but see no edit/upload/delete controls unless separately granted.

### 7.4 My Approvals page

New route `/invoice-processing/approvals`:

- Tabs: **Awaiting me**, **My completed**, **All assigned**.
- Columns: IDVS, vendor, invoice amount/currency, current stage, assigned role, waiting days, due date, milestone status.
- Row action opens the IDVS detail; the current assignee can act from there.
- Uses `DataTable` pagination and the standard light/dark theme.

### 7.5 Register

- Add **Digital approval** and **Current stage/assignee** columns beside the existing milestone **Status**.
- Add filters: approval status, “awaiting my action”, and assigned user.
- Keep all existing milestone bulk actions and exports. Export columns include both statuses.

### 7.6 Dashboard

Add, without removing existing content:

- KPI cards: **Awaiting check**, **Awaiting verification**, **Awaiting approval**, **Awaiting my action**, **Digitally approved**, **Returned for correction**.
- A **Digital approval pipeline** chart (counts per stage) beside the existing milestone pipeline.
- An **Awaiting my action** table.
- An **Invoice stage register** table: IDVS, vendor, digital approval status, current assignee, milestone status, due date, amount/currency.
- Recent activity includes both approval events and milestone events, clearly labelled.
- Dashboard PDF export includes the approval summary and stage table.

### 7.7 IDVS sheet (screen, PDF, XLSX)

- For new records, signature blocks are driven by `invoice_idvs_approvals`:
  - a stage shows the user’s name/designation only after that user has signed;
  - an unsigned stage shows **Pending** (or the prepared name before submission) rather than implying somebody has approved;
  - the signed date and remarks live in the digital approval tab/history, preserving the existing print layout.
- Legacy IDVS records keep rendering their stored `invoice_idvs_signatures` snapshots exactly as today.
- The configurable signing space remains for printed fallback signatures.

### 7.8 Navigation and guards

- Add **My Approvals** to the Invoices menu, visible with any of the four digital capabilities.
- IDVS detail route accepts `read` or any digital capability; the API enforces assignment scope.
- Editor routes remain `create`/`update` only.
- Dashboard/register remain `read` only.

---

## 8. Migration and compatibility

New Alembic revision, `down_revision = "e5f2a9c3d814"` (current head):

1. Add the four `invoice_idvs` columns. Backfill existing rows to `not_required`; then set the server default for new rows to `draft`.
2. Create `invoice_signoff_members`, `invoice_idvs_approvals`, `invoice_approval_events` with constraints and indexes.
3. Add the four permissions to every organization and apply the role mapping in §4.4. Owner roles receive all four.
4. Leave `invoice_signatories`, `invoice_idvs_signatures` and all existing data untouched.

Compatibility notes:

- Existing IDVS records continue through milestones without digital approval.
- Existing signatories are not converted into users (they may not be users). They remain historical data only.
- New IDVS records no longer write `invoice_idvs_signatures`.
- Spreadsheet import keeps working; imported drafts must have approvers assigned before submission. `approvals = None` preserves existing assignments on a draft refresh.
- Backup/restore picks up the new tables automatically through reflection. Snapshot columns preserve names even if a user is later deleted.

---

## 9. File-level checklist

### Backend
- `app/models/invoice_processing.py` — constants, new columns/models/relationships.
- `app/models/__init__.py` — exports.
- `app/schemas/invoice_processing.py` — DTOs and fields above.
- `app/services/invoice_processing.py` — categories, assignments, state machine, access, dashboard.
- `app/api/invoice_processing.py` — routes and dependencies.
- `app/services/provisioning.py` — four capabilities.
- `app/services/role_templates.py` — optional templates.
- `app/services/database_browser.py` — `invoice_` module group.
- `app/main.py` — API `0.35.0`.
- `alembic/versions/<new>_invoice_digital_approvals.py`.
- `tests/test_invoice_processing.py` and migration tests — updated contract (not executed).

### Frontend
- `src/lib/invoiceProcessing.ts` — new types, approval statuses/actions, remove signatory types.
- `src/lib/idvsSheet.ts` — status-aware digital signature rendering.
- `src/lib/invoiceExport.ts` — approval columns in register/dashboard exports.
- `src/pages/InvoiceConfiguration.tsx` — approval categories; remove signatories.
- `src/pages/InvoiceEditor.tsx` — user assignment selectors and submit action.
- `src/pages/InvoiceDetail.tsx` — approval stepper, actions, remarks, access flags.
- `src/pages/InvoiceApprovals.tsx` — new queue page.
- `src/pages/InvoiceRegister.tsx` — approval columns/filters.
- `src/pages/InvoiceProcessingDashboard.tsx` — approval KPIs, pipeline, queue, stage table.
- `src/App.tsx`, `src/components/Layout.tsx` — routes and navigation.
- `src/lib/api.ts` — required API `0.35.0`.
- `.agent/tools/invoice-config-deleted-check.jsx` — update fixture to the new configuration shape.

### Docs/artefacts
- `docs/invoice-processing.md` — setup, workflow, permissions, dashboard, migration notes.
- `docs/SECURITY_ROUTE_INVENTORY.json` — regenerate.
- `.agent/memory/project.md` — durable decisions.
- `make graph` after structural changes.

---

## 10. Verification approach (no pytest, no gh checks)

- Backend: `python -m compileall app` and Alembic migration upgrade/downgrade on a scratch SQLite database; `alembic check` for model/migration drift if the environment permits.
- Frontend: `tsc -b --noEmit` and `npm run build`.
- Route inventory generation and review of the new route capabilities.
- Manual smoke path in the browser if the app can be started: configure categories → create IDVS → assign four users → submit → check → verify → approve → milestone submit; confirm an approver-only user cannot edit but can view/download attachments.
- Test files will be updated for the new contract but **not run**, per the instruction.

---

## 11. Approved decisions

1. **Digital approval precedes milestones.** The existing milestone ladder and its dates remain unchanged and unlock only after final digital approval. Existing invoices are grandfathered.
2. **Return behaviour.** A return from any stage sends the IDVS back to the preparer; resubmission restarts at Checked By and preserves all history.
3. **Dedicated permissions.** `prepare`, `check`, `verify-approval`, `approve-approval` are separate from milestone `submit`/`verify`/`approve`, so a digital approver does not automatically gain milestone rights.
4. **Shared stages and reassignment.** The same user may hold two or more sign-off stages on one IDVS; four distinct users are not required. The preparer may reassign any unsigned pending or future stage, including replacing a pending approver after checking and verification, without resetting or repeating completed stages.
5. **Prepared By.** Defaults to the creator only when the creator belongs to the Prepared By category; otherwise the creator selects a prepared user. The prepared user is the person who submits the IDVS.
6. **Printed signature block.** New IDVS records show a name only after that stage has signed; unsigned stages show Pending. Legacy snapshots are untouched.
7. **Assignment-scoped access.** A user with only a stage capability can open assigned IDVS records and view/download their attachments, but cannot edit, upload, delete, export or use the general register.

Implementation order followed: schema/migration → backend services/API → editor/configuration → approval queue/detail → register/dashboard → IDVS output/docs. No pytest or GitHub checks are run for this work.