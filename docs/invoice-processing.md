# Invoice Processing / IDVS

Invoice Processing records an invoice and its verified commercial value, generates an Invoice Data Verification Sheet (IDVS), and tracks the dated hand-offs through Accounts and EPICOR. EPICOR approval and payment remain external events; WellSenseIQ records their dates, references, actors, and remarks but does not claim to perform them inside EPICOR.

## Setup order

1. In **Master Data**, maintain the workspace currencies, vendors, and current PO/SO orders. Set the workspace default currency used to preload new IDVS records.
2. In **Rig & Well Management**, maintain blocks, rigs, and wells when invoices have operational scope. Block/rig/well are optional for common-material invoices.
3. In **Invoice Processing → Invoice Configuration**, maintain:
   - invoice locations and description categories;
   - reusable payment terms, including payment days and currency percentages;
   - vendor-linked payment terms and common or vendor-linked taxes, each with its
     **IDVS report** and **Net payable** switches (see [Report and register taxes](#report-and-register-taxes));
   - explicit base/quote exchange rates;
   - workspace users in the **Prepared By**, **Checked By**, **Verified By** and **Approved By** digital approval categories (with an optional designation per category); and
   - **Own Block** or **JV Block** classification for each applicable Rig & Well block.
4. Assign the required `invoice-processing:*` capabilities through User Management. Digital stage capabilities are separate from milestone capabilities. Owner roles receive the baseline capabilities during provisioning and migration.

Selecting a vendor in the editor limits PO/SO choices to that vendor and applies its linked payment term. Selecting a well resolves its rig and block. The four digital sign-off roles on an IDVS are chosen from active users in the matching category; one user may hold more than one role. Prepared By defaults to the creator only when the creator is an active Prepared By category member with `invoice-processing:prepare`. The invoice, vendor, order, operational scope, location, tax, payment-term, exchange-rate and assigned-user details needed by the output are snapshotted when the IDVS is saved, so later configuration changes do not silently rewrite an existing sheet.

### Digital verification and approval

Digital approval is a separate state machine from the dated commercial milestone ladder:

```text
Draft → Awaiting check → Awaiting verification → Awaiting approval → Digitally approved
          ↑                   ↑                    ↑
          └──────── returned to Prepared By ───────┘
```

- The assigned **Prepared By** user submits the IDVS. **Checked By**, **Verified By** and **Approved By** then sign sequentially; a shared user still signs each assigned stage separately.
- A return from any pending stage sends the IDVS to the preparer with required remarks. Resubmission starts again at Checked By. Earlier signatures remain in the immutable digital approval history and are reset for the new cycle.
- The preparer or a configurator may reassign any unsigned pending or future stage. Replacing the pending approver after checking and verification keeps those completed stages signed and continues at Approved By.
- Category membership does not grant access by itself: each assigned user also needs the matching `invoice-processing:prepare`, `invoice-processing:check`, `invoice-processing:verify-approval` or `invoice-processing:approve-approval` capability.
- Stage-only users can open their assigned IDVS records and view/download supporting documents without general register read access. They cannot create or edit IDVS records, upload/delete documents, export the register or perform milestone actions merely because they participate in digital approval.
- New IDVS records print a stage name only after that stage is signed; unsigned stages print **Pending**. Existing IDVS records keep their legacy printed signature snapshots.

## Calculations

All authoritative calculations use Python `Decimal` and the application's `NUMERIC(28,10)` persistence contract. Browser calculations are immediate previews only.

For each line:

```text
Invoice total  = invoice quantity × invoice days × invoice unit price
Verified total = verified quantity × verified days × verified unit price
Difference     = invoice total − verified total
```

Days apply only when the IDVS **day count** is on. When it is off, every line's days are stored as 1, so the totals are quantity × unit price. With the day count on, a blank invoice day count is 1 and a blank verified day count follows the invoice days. Invoice days must be above zero, and verified days cannot be negative.

For the sheet:

```text
Invoice subtotal  = sum(line invoice totals)
Verified subtotal = sum(line verified totals)
Tax amount        = applicable subtotal × tax rate ÷ 100
Invoice total     = invoice subtotal + signed invoice tax amounts
Verified total    = verified subtotal + signed verified tax amounts
Adjusted payable  = verified total − disallowed amount − advance amount
Difference        = invoice total − verified total
Payment split     = adjusted payable × split percentage ÷ 100 × exchange rate
Due date          = invoice date + payment tenure days
```

The sheet's **Sub Total - Services** row shows `invoice subtotal − verified subtotal`; the commercial summary's **Difference** is the separate after-tax value shown above. A tax configured as an **addition** increases its total; a **deduction** decreases it. Split percentages must total exactly 100%. A missing cross-currency rate is an error, never an implicit rate of 1. Split amounts remain in their stated payment currencies and are not added to the invoice-currency total. Dashboard totals and charts likewise remain separated by currency.

### Report and register taxes

Every tax has two independent switches, set while the tax is added or edited in **Invoice Configuration → Taxes** and snapshotted onto each saved IDVS tax row:

| IDVS report | Net payable | Behaviour |
| --- | --- | --- |
| on | on | Printed on the IDVS and applied to the IDVS total; also applied to the register's Net payable. This is the default and the behaviour of every existing tax. |
| off | on | **Register-only tax.** Its amount is calculated and stored against the IDVS but it is not printed and does not change the IDVS report total. It does change the register's **Net payable** amount. |
| on | off | Printed on the IDVS and included in its total, but not applied to the register's Net payable. |
| off | off | Recorded for reference only; no amount changes anywhere. |

So an IDVS may carry three taxes while its printed report shows only one. The IDVS keeps two amounts:

```text
IDVS amount  = adjusted verified amount = verified total − disallowed − advance
Net payable  = verified subtotal + Σ(signed net-payable taxes) − disallowed − advance
```

`IDVS amount` is exactly the figure the printed sheet supports. `Net payable` starts from the verified total and applies every net-payable tax, including the register-only ones the report deliberately omits, so the two figures differ only when register-only taxes exist. Payment splits, due-date tracking and ageing continue to follow the IDVS amount, which is what the verification sheet states. The register, the IDVS view, exports and the dashboard all show both amounts side by side, and register-only taxes are labelled **Register only** with their amount and whether they move Net payable.

## Entry, import, and output

The full-page IDVS editor supports up to 500 worksheet lines, direct AG Grid cell editing, keyboard/paste entry, common and vendor-linked taxes, manual invoice-specific taxes, disallowed/advance adjustments, digital sign-off assignments, and payment-currency splits. Save creates a Draft; editing is locked while digital approval is pending and after final digital approval. A returned IDVS is editable by the preparer, and an authorised configurator may reopen a digitally approved IDVS before the first milestone. Optimistic revision checks reject overwriting a draft changed in another session.

**Saved IDVS & Tracking → Import XLSX / CSV** uses the shared spreadsheet preview and row-error flow. Repeat the invoice header on every line of a multi-line IDVS. Required columns are:

- Vendor Code, Invoice Number, Invoice Date, Invoice Received Date, IDVS Date;
- Location, Service Description, Currency Code;
- Line Description, Invoice Quantity, Invoice Unit Price.

Invoice Days and Verified Days are optional. They apply only when the IDVS day count is on: a repeated invoice header turns the day count on for the whole IDVS when any of its rows enables it.

Optional columns cover IDVS Number, PO/SO Number, operational scope, description details, service dates/person, payment term/tenure, adjustments, verified values, and remarks. Dates accept ISO `YYYY-MM-DD`, `DD/MM/YYYY`, and Excel date serials. Imports are atomic: any header/reference/calculation error rejects the batch. A repeated vendor + invoice number refreshes an existing Draft with the same IDVS number; submitted and deleted records cannot be replaced through import.

The saved record provides generated IDVS **PDF, XLSX, and CSV** output. The PDF and XLSX follow the RIG-11 reference layout: header block, Services table with invoice and as-per-contract columns (days columns appear only with the day count on), Difference and Remarks, subtotal, tax, total, payment-split and sign-off rows.

Two print rules belong to the shared sheet model (`frontend/src/lib/idvsSheet.ts`), so the screen, PDF and XLSX cannot disagree:

- **Signing space.** A blank row is printed between the `Prepared By / Checked By / Verified By / Approved By` row and the names row, giving each signatory room to sign the printed copy. Its height is the IDVS **signing space**, in millimetres (0–60, default 15), set on the IDVS editor and stored per record, so a reprint keeps the same layout. `0` prints the names directly under the roles.
- **Common scope.** When the IDVS has no Block, Rig or Well, the sheet prints `Common for All Blocks` for each empty one instead of a dash; a filled one still prints its own code. The on-screen IDVS tab renders the same model. The register and dashboard also provide audited exports. Supporting documents can be uploaded in batches of up to 20 files, with a **25 MB per-file** limit. Content is stored in the tenant-scoped database with size, MIME type, SHA-256 checksum, uploader, label, and notes. PDFs can open inline; other formats download explicitly. Document upload, download, and delete have separate capabilities and audit events.

## Tracking and lifecycle

The only valid workflow sequence is:

```text
Draft
  → Submitted for verification
  → Verified & sent to Accounts
  → Received for EPICOR approval
  → Approved in EPICOR
  → Paid date recorded
```

Each transition records an action date, actor, optional remarks, and immutable workflow-history row. Dates cannot move backwards relative to the previous tracking milestone. Payment has its own capability and may be recorded only after EPICOR approval; its date cannot precede that approval.

The first milestone submit is unlocked only when digital approval is `approved`. Invoices that existed before the digital workflow was introduced are marked `not_required` and continue through the unchanged milestone ladder without being forced through a new approval chain. Digital approval permissions and milestone permissions remain independent; the preparer usually holds the milestone grants.

Normal deletion moves the IDVS to **Deleted Entries**. Restore returns it to the active register. Permanent deletion is available only there, behind `invoice-processing:permanent-delete` and an explicit confirmation. Deleted records remain readable for output/history but do not offer workflow or document mutations in the UI.

## Dashboard and permissions

The dashboard includes the commercial milestone pipeline, digital approval counts and pipeline, the caller's awaiting-action queue, an invoice stage register showing digital approval plus current stage/assignee plus milestone status, currency-separated financial totals, vendor exposure, own/JV/common block position, five due-date ageing buckets, overdue counts, attachment counts, and recent tracking/digital approval activity. Paid is derived from the recorded paid date rather than replacing the underlying `approved` workflow status. The register exposes the same separate digital and milestone states and supports approval-status, assigned-user and awaiting-my-action filters; exports include both states.

Capabilities cover `read`, `create`, `update`, `delete`, `restore`, `permanent-delete`, `import`, `export`, `configure`, milestone `submit`, `verify`, `epicor`, `approve`, `payment`, digital `prepare`, `check`, `verify-approval`, `approve-approval`, `document-upload`, `document-download`, and `document-delete`. The API enforces each capability, assignment and organization boundary independently; hiding a button is not the authorization control. General register `read` does not imply document download, and a digital stage assignment does not imply register-wide read.

## Database and verification

Migration `a1b2c3d4e5f6` adds the column-wise Invoice Processing tables and backfills all module permissions to existing owner roles without altering existing business records. Migration `b3c4d5e6f7a8` adds the day-count flag, line days, and legacy sign-off signatory tables. Existing IDVS records keep the day count off, so their totals are unchanged. Migration `c1d2e3f4a5b6` adds the tax report/net-payable switches (configuration and per-IDVS snapshot), the `invoice_idvs.net_payable_amount` column, and `invoice_idvs.signature_space_mm` (default 15 mm). Every new switch defaults to on and `net_payable_amount` is backfilled from the stored adjusted verified amount, so existing IDVS records print and total exactly as before; the downgrade removes only those columns.

Migration `f8a1c6d2e940` adds the digital approval state columns, `invoice_signoff_members`, `invoice_idvs_approvals` and `invoice_approval_events`, plus the four digital capabilities and their role mappings. Existing invoices are backfilled to `not_required`; new invoices default to `draft`. Legacy signatory/signature tables and rows are retained for history. API contract version is `0.35.0`.

Each digital IDVS stores assigned-user ID, name, email and designation snapshots. Changing a user's category membership or designation does not alter an existing assignment; an authorised reassignment creates a new snapshot and an immutable approval event. Legacy IDVS records continue to render their stored manual signature snapshots.

Focused regression coverage is in `backend/tests/test_invoice_processing.py`. It verifies workbook-equivalent calculations, term/due-date and FX splits, ordered transitions, payment chronology, import grouping and atomic errors, generated-document contracts, attachment size/disposition behavior, deleted-record safeguards, tenant isolation, independent RBAC capabilities, register-only versus report taxes (report total, IDVS amount and Net payable), and the validated signing space. The shared sheet model is rendered for real by `make ui-check`, which asserts the printed report omits register-only taxes, prints the common-scope text for an empty Block/Rig/Well, and keeps the blank signing row between the roles and the names. Run:

```bash
cd backend
../.venv/bin/python -m pytest tests/test_invoice_processing.py -q

cd ../frontend
npm run build

cd ..
make graph
```


## Configuration uploads and saved block classification

Locations, description categories and reusable descriptions support CSV/XLSX bulk upload from their configuration tabs. Download a template, fill the rows, review the preview and import. `Name` is required; `Description` and `Active` are optional, with Active defaulting to true. Reusable descriptions use the full Description text, falling back to Name when blank. Duplicate names reject the whole batch, including duplicates within the file. Existing entries are preserved; failed batches retain no rows or audit entries. Digital approval categories are managed as workspace-user memberships rather than name-based spreadsheet rows. All configuration imports require `invoice-processing:configure` and are workspace-scoped.

IDVS entry has a Block classification selector for Own or JV. Selecting a block/well preloads its configured classification; the invoice can override it and retain its saved value. Active and deleted registers filter by Own, JV, Common/no block or Unclassified blocks, combined with other filters. Invoice import accepts optional `Block Category` (`own` or `jv`). Dashboard block totals group by block and saved classification. Digital approval assignments and the signing-space/report behavior remain authoritative for new records; legacy signature snapshots remain unchanged.

API contract `0.35.0` and migration `f8a1c6d2e940` are the current digital-approval contract; the earlier `b2c3d4e5f6a7` migration added only `invoice_descriptions` and preserved existing rows and signatories. Deploy the migration and API before the matching frontend. The Daily Cost footer no longer prints the “Prepared from saved Daily Cost Management records · all figures in …” sentence; its print timestamp remains.


## PO/SO schedule line items, IDVS report USD splits, and register additions/deductions

- **PO/SO Schedule Line Items (Master Data):** Each PO/SO order revision can maintain contracted schedule line items (`line_item_code`, optional `vendor_code`, `description`, `unit_rate`, `currency`, `effective_date`) alongside scanned attachments. Every rate or schedule change appends to `po_so_line_item_revisions`. Single-PO and cross-PO XLSX/CSV/PDF export, spreadsheet import, and atomic all-or-nothing bulk rate revisions (`bulk-revise`) are supported. Order amendments optionally carry active schedule line items forward (`copy_line_items`, default `true`).
- **Optional PO Schedule Selection on IDVS:** Selecting a PO/SO order during IDVS preparation exposes optional per-row PO schedule item selection and batch `Add from PO` insertion to populate `description` and `unit_price` directly, while keeping manual entry and post-selection edits unrestricted. Selected PO line items store immutable snapshots on `invoice_idvs_lines` and block permanent purge of referenced Master Data items.
- **USD Payment Splits on IDVS Report:** Configured payment splits retain their selected currencies and FX rates in the editor and tracking register (for example `60% USD` and `40% NGN`), while the generated IDVS report (screen, PDF, and Excel via `buildIdvsSheet`) presents all split portions in **USD** as a reference breakdown for Accounts.
- **Register Additions & Deductions Columns:** The IDVS register and its CSV/XLSX/PDF exports include dedicated `Additions` and `Deductions` columns (with hover breakdown tooltips) reconciling `Verified Subtotal + Additions − Deductions = Net Payable`.


## Enterprise Invoice Inbox, Lifecycle, Payments & Epicor Reconciliation (API `0.41.0`, schema `c9e4b2a17f83`)

The Invoices module now provides a full end-to-end canonical invoice lifecycle layered non-destructively around the existing IDVS workflow (see [docs/enterprise-invoice-management-architecture.md](enterprise-invoice-management-architecture.md) for the ER diagram, state matrices, traceability matrix, and §39 decisions):

- **Canonical Invoice & Inbox (`/invoice-processing/inbox`, `/invoice-processing/canonical/:id`):** Incoming invoices receive a single immutable tracking ID (`INV-YYYY-NNNNN`) supporting partial intake, 14 live work queues, configurable exact/potential duplicate detection (with audited `duplicate-override`), document completeness checklist, shared zero-copy DB attachments (`invoice_attachments`), and multi-asset 100% operational allocations (`invoice_operational_allocations`).
- **One-Click IDVS Handover:** **Create IDVS** atomically and idempotently creates one active draft `invoice_idvs` prepopulated from the canonical invoice (enforced by a partial unique index `uq_invoice_idvs_one_active_per_canonical`) and opens the existing IDVS editor. Direct IDVS creation and spreadsheet imports automatically wrap into a canonical parent so no orphan IDVS records exist.
- **Unified Register (`/invoice-processing/all-invoices`):** Server-side paginated/filtered/sorted register displaying one row per canonical invoice across all 8 independent status dimensions (`intake`, `idvs`, `accounts`, `epicor`, `payment`, `due`, `exception`, `reconciliation`), plus personal/shared saved views and audited CSV/XLSX exports.
- **Accounts & Epicor Tracking (`/invoice-processing/reconciliation`):** Append-only Accounts handover events (submit/acknowledge/return/resubmit/complete), manual Epicor tracking with explicit `reported` vs `verified_erp` provenance, configurable CSV/XLSX column mappings, upload/validate/match/preview/review, idempotent authorized commit (with optional deduplicated payment creation), and downloadable full/errors CSV reports. Live Epicor connectivity stays behind a read-only connector boundary stub.
- **Payment Register & Vendor Statements (`/invoice-processing/payments`, `/invoice-processing/statements`):** Per-currency settlement obligations, payment transactions, multi-invoice allocations, verification/rejection, auditable reversals, and signed adjustments (`outstanding = obligation + approved adjustments − verified allocations`). Distinct currencies are never summed directly. Legacy `paid_date` rows without verified allocations display as `unknown_unreconciled`.
- **Governance, Ageing & Analytics (`/invoice-processing/workflow-tracker`, `/exceptions`, `/ageing`, `/reports`):** Multiple blocking/non-blocking exceptions and holds (with optional SLA pause), follow-ups synced with `workflow_tasks`, configurable stage SLA rules and working-day holiday calendar (under **Configuration** — no hardcoded durations), idempotent SLA sweep with duplicate-reminder prevention, 5-basis ageing analysis (`due_date_unknown` kept separate from `not_due`), and allocation-weighted O&G exposure analytics without double-counting.

