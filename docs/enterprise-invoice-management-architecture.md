# Enterprise Invoice Management — Architecture & Implementation Reference

- **API Contract:** `0.41.0` (`backend/app/core/version.py`, `frontend/src/lib/api.ts`)
- **Alembic Schema Head:** `c9e4b2a17f83` (`backend/alembic/versions/c9e4b2a17f83_enterprise_invoice_management.py`, down revision `f1a7c3d95b29`)
- **Scope:** Full-module implementation of Phases 0–9 (Invoice Inbox, Unified Register, Canonical Workspace, IDVS Handover, Accounts & Epicor Tracking, CSV/XLSX Reconciliation, Payment & Allocation Ledger, Vendor Statements, 5-Basis Ageing, Exceptions/Disputes/Holds, Follow-ups & Configurable SLAs, Reports & Analytics, RBAC, Audit & Migration).
- **Note on Epicor & Payments:** WellSenseIQ is a departmental invoice lifecycle & tracking platform. It does **not** execute bank transfers and does **not** connect to a live Epicor API (`backend/app/integrations/epicor_connector.py` defines a read-only connector boundary stub returning unconfigured).

---

## 1. Entity-Relationship Diagram (19 New Tables + Existing Links)

All monetary and percentage columns use `NUMERIC(28, 3)` (`DECIMAL_PLACES = 3`). Zero `JSON`/`JSONB` columns are used anywhere in the schema. No foreign keys cross into or out of `ops_*` tables.

```mermaid
erDiagram
    organizations ||--o{ invoice_records : scopes
    vendors ||--o{ invoice_records : supplier
    po_so_orders ||--o{ invoice_records : references
    invoice_records ||--o{ invoice_idvs : "0..1 active (partial unique)"
    invoice_records ||--o{ invoice_attachments : "shared bytes (no copy)"
    invoice_idvs ||--o{ invoice_attachments : "optional link"
    invoice_records ||--o{ invoice_operational_allocations : "splits (sum=100%)"
    invoice_records ||--o{ invoice_document_checklist : tracks
    invoice_records ||--o{ invoice_lifecycle_events : audit_timeline
    invoice_records ||--o{ invoice_accounts_events : append_only_handovers
    invoice_records ||--o{ invoice_epicor_events : append_only_erp_events
    invoice_records ||--o{ invoice_settlement_obligations : "per currency"
    invoice_records ||--o{ invoice_payment_allocations : receives
    invoice_records ||--o{ invoice_adjustments : signed_adjustments
    invoice_records ||--o{ invoice_exceptions : disputes_and_holds
    invoice_records ||--o{ invoice_followups : tasks_and_sla
    workflow_tasks ||--o| invoice_followups : mirrors
    vendors ||--o{ invoice_payments : paid_to
    invoice_payments ||--o{ invoice_payment_allocations : allocates
    invoice_settlement_obligations ||--o{ invoice_payment_allocations : settles
    invoice_reconciliation_mappings ||--o{ invoice_reconciliation_batches : configures
    invoice_reconciliation_batches ||--o{ invoice_reconciliation_rows : stages
    invoice_reconciliation_batches ||--o{ invoice_epicor_events : commits
    invoice_reconciliation_batches ||--o{ invoice_payments : creates_optional
    organizations ||--o| invoice_workspace_settings : policy
    organizations ||--o{ invoice_sla_rules : per_stage
    organizations ||--o{ invoice_holidays : calendar
    organizations ||--o{ invoice_saved_views : register_views
```

---

## 2. Independent Status Dimensions & Handover Rule

Every canonical invoice (`invoice_records`) tracks **8 independent status dimensions** plus a deterministic derived `lifecycle_stage`:

| Dimension | Allowed Values | Transition / Derivation Authority |
|---|---|---|
| `intake_status` | `received`, `screening_pending`, `missing_information`, `missing_documents`, `under_clarification`, `validated`, `ready_for_idvs`, `handed_over`, `rejected`, `cancelled` | `invoice_inbox.transition_intake`; moves to `handed_over` when linked IDVS enters approval/milestone submission or on authorized `idvs_exempt` handover |
| `idvs_status` | `not_created`, `draft`, `under_checking`, `under_verification`, `under_approval`, `returned`, `approved`, `cancelled`, `idvs_exempt` | Synced from active `invoice_idvs.approval_status` / `status` (or `idvs_exempt`) |
| `accounts_status` | `not_submitted`, `submitted`, `acknowledged`, `returned`, `resubmitted`, `processing_completed` | Derived from append-only `invoice_accounts_events` (and mirrored from legacy IDVS milestone `send_to_accounts`) |
| `epicor_status` | `not_registered`, `registered`, `pending_approval`, `approved`, `rejected`, `cancelled` | Updated by manual `record_epicor_update` (`reported` provenance) or committed reconciliation batch (`verified_erp` provenance) or legacy IDVS milestones |
| `payment_status` | `unpaid`, `unverified_only`, `partially_settled`, `fully_settled`, `over_allocated`, `unknown_unreconciled` | **Strictly backend-derived** from `invoice_settlement_obligations`, approved `invoice_adjustments`, and active verified `invoice_payment_allocations`. Legacy `paid_date` without verified allocations produces `unknown_unreconciled` |
| `exception_status` | `none`, `open`, `blocking`, `resolved` | Derived from `invoice_exceptions` (`open` / `under_investigation`) |
| `reconciliation_status` | `not_reconciled`, `matched`, `mismatch`, `requires_review` | Updated on Epicor reconciliation batch commit / conflict detection |
| `due_status` | `due_date_unknown`, `not_due`, `due_soon`, `overdue`, `settled`, `not_applicable` | Computed from `due_date` **only when `due_date_confirmed = true`**; unconfirmed dates stay `due_date_unknown` (never silently treated as `not_due`) |

**Active Inbox rule (`is_active_inbox`):** `is_deleted == False` and `intake_status NOT IN ('handed_over', 'rejected', 'cancelled')`.

**Multi-currency settlement formula (per native currency, never summed across currencies):**
```text
outstanding = obligation_amount + SUM(approved signed_adjustments) - SUM(active verified allocated_amount)
```
A multi-currency invoice reaches `fully_settled` **only** when every confirmed settlement obligation reaches `outstanding == 0`.

---

## 3. Field-Mapping Matrix

| Canonical (`invoice_records`) | Linked IDVS (`invoice_idvs`) | Epicor CSV/XLSX Mapping Field | Notes |
|---|---|---|---|
| `tracking_number` (`INV-YYYY-NNNNN`) | — (referenced via `canonical_invoice_id`) | — | Authoritative immutable canonical ID |
| `invoice_number` / `invoice_number_normalized` | `invoice_number` | `col_invoice_number` | Normalized (upper, stripped separators) for duplicate checks |
| `invoice_date` | `invoice_date` | `col_invoice_date` | Optional at partial intake; required before IDVS |
| `receipt_date` | `invoice_received_date` | — | Never fabricated during historical backfill if absent |
| `vendor_id` + snapshots | `vendor_id` + snapshots | `col_vendor_code` / `col_vendor_name` | Authoritative in `vendors` master data |
| `order_id` + snapshot | `order_id` + snapshot | — | Optional PO/SO reference |
| `block_id` / `rig_id` / `well_id` | `block_id` / `rig_id` / `well_id` | — | Multi-asset splits live in `invoice_operational_allocations` (100%) |
| `currency_code` / `original_amount` | `currency_code` / `invoice_total` | `col_currency` / `col_invoice_amount` | Verified & net-payable stay separate from original |
| `payment_term_id` / `due_date` | `payment_term_id` / `due_date` | — | IDVS `due_date` sets `due_date_confirmed = true` |
| `accounts_first_submitted_date` | `sent_to_accounts_date` | — | Non-destructive mirror (first submitted date preserved) |
| `epicor_ap_ref` | — | `col_ap_ref` | Primary match key in reconciliation |
| `epicor_registered_date` / `epicor_approved_date` | `epicor_received_date` / `epicor_approved_date` | `col_registered_date` / `col_approved_date` | Mirrored only when valid; never erases prior dates |
| `legacy_paid_date` / `legacy_paid_unreconciled` | `paid_date` / `payment_reference` | `col_payment_date` / `col_payment_ref` / `col_paid_amount` | Legacy `paid_date` never fabricates a payment amount |

---

## 4. Requirement Traceability Matrix (Phases 0–9)

| Phase | Capability / Deliverable | Primary Implementation Paths |
|---|---|---|
| 0 | Repo audit, version bump, architecture & docs | `backend/app/core/version.py`, `docs/enterprise-invoice-management-architecture.md`, `docs/invoice-processing.md` |
| 1 | 19 normalized tables, partial unique indexes, additive `Invoice`/`InvoiceAttachment` columns, idempotent backfill & downgrade | `backend/app/models/invoice_management.py`, `backend/alembic/versions/c9e4b2a17f83_enterprise_invoice_management.py` |
| 2 | Invoice Inbox (partial intake, 14 queues, configurable exact/potential duplicate detection + override, bulk assign, saved views) | `backend/app/services/invoice_inbox.py`, `frontend/src/pages/InvoiceInbox.tsx` |
| 3 | Atomic/idempotent `Create IDVS`, draft cancel, IDVS exemption, direct-IDVS & import canonical wrapper, shared zero-copy attachments | `backend/app/services/invoice_inbox.py`, `backend/app/services/invoice_shared.py`, `backend/app/services/invoice_processing.py` |
| 4 | Unified Register (server-side pagination/filter/sort, 8 dimensions, saved views, audited CSV/XLSX) & Canonical Workspace | `frontend/src/pages/InvoiceUnifiedRegister.tsx`, `frontend/src/pages/InvoiceWorkspace.tsx` |
| 5 | Append-only Accounts events, manual Epicor tracking (`reported` vs `verified_erp`), CSV/XLSX reconciliation (mappings, preview, review, idempotent commit, CSV export), read-only connector stub | `backend/app/services/invoice_tracking.py`, `backend/app/integrations/epicor_connector.py`, `frontend/src/pages/InvoiceEpicorReconciliation.tsx` |
| 6 | Settlement obligations, payment transactions, concurrency-safe allocations, verification, reversals, signed adjustments, native-currency Vendor Statements | `backend/app/services/invoice_payments.py`, `frontend/src/pages/InvoicePaymentRegister.tsx`, `frontend/src/pages/InvoiceVendorStatements.tsx` |
| 7 | Exceptions/disputes/holds (SLA pause), follow-ups synced with `workflow.create_task`, configurable SLA rules & holidays, idempotent SLA sweep | `backend/app/services/invoice_governance.py`, `frontend/src/pages/InvoiceExceptions.tsx`, `frontend/src/pages/InvoiceWorkflowTracker.tsx` |
| 8 | Control Centre dashboard band, 5-basis Ageing Analysis, Reports & Analytics (O&G splits without double-counting), Configuration governance tabs, 13-item nav | `frontend/src/components/invoice/InvoiceControlCentreBand.tsx`, `InvoiceAgeingAnalysis.tsx`, `InvoiceReportsAnalytics.tsx`, `InvoiceGovernanceConfigTabs.tsx`, `Layout.tsx`, `App.tsx` |
| 9 | 15 RBAC capabilities, 4 role templates, 19 dependency guards, route inventory, automated test suite | `provisioning.py`, `role_templates.py`, `dependencies.py`, `docs/SECURITY_ROUTE_INVENTORY.json`, `backend/tests/test_invoice_management.py` |

---

## 5. §39 Key Architectural Decisions (12-Decision Classification)

| # | Decision Topic | Classification | Implemented Behavior |
|---|---|---|---|
| D1 | Canonical entity vs extending `invoice_idvs` | Architectural / Locked | Separate parent `invoice_records` with 1:0..1 active `invoice_idvs` partial unique index; zero mutation of legacy IDVS math/prints |
| D2 | Active Inbox handover boundary | Configurable-aligned / Locked | Handed over on IDVS submission to approval/milestone or authorized `idvs_exempt` handover |
| D3 | Direct IDVS creation & spreadsheet import | Backward-compatible wrap | Automatically creates & links canonical parent via `ensure_canonical_for_direct_idvs` — zero orphan IDVS records |
| D4 | Duplicate detection & override | Workspace-configurable | 4 toggles (`invoice_number` exact; `amount+date`, `po+amount`, `file_hash` potential); exact override requires `duplicate-override` + audited reason |
| D5 | Default settlement obligation basis | Workspace-configurable | `net_payable` (default) or `adjusted_verified`; multi-currency IDVS splits generate one obligation per currency |
| D6 | Payment authority & manual mark-paid | Locked (Accounting integrity) | Only `verified` allocations reduce outstanding; legacy `paid_date` sets `unknown_unreconciled` without fabricating amounts |
| D7 | Signed adjustment convention | Locked | Negative reduces payable (credit notes/retentions), positive increases payable (debit notes); approved only |
| D8 | Multi-currency aggregation | Locked | Strictly per native currency; distinct currencies are never summed directly |
| D9 | Due-date ageing when unconfirmed | Locked | `due_date_unknown` bucket kept strictly separate from `not_due` |
| D10 | SLA durations | Workspace-configurable | Zero hardcoded durations; every stage rule starts inactive/blank until an admin sets target days |
| D11 | Epicor integration boundary | Locked (Read-only stub) | CSV/XLSX reconciliation + manual `reported` tracking; `EpicorConnector` ABC returns `is_configured = False` |
| D12 | JSON columns & decimal precision | Repo-invariant / Locked | Zero `JSON`/`JSONB` columns; every `Numeric` is `NUMERIC(28, 3)` with plain-string `PlainDecimal` serialization |

---

## 6. New RBAC Capabilities (15) & Role Templates (4)

Added alongside the 21 existing `invoice-processing:*` capabilities (all granted to `Owner` roles during provisioning and migration `c9e4b2a17f83`):
`inbox-register`, `inbox-screen`, `duplicate-override`, `idvs-cancel`, `accounts-track`, `epicor-track`, `reconcile`, `reconcile-commit`, `payment-record`, `payment-verify`, `payment-reverse`, `adjustment-manage`, `exception-manage`, `followup-manage`, `close`.

Role templates added in `backend/app/services/role_templates.py`: **Invoice Intake Clerk**, **Invoice Coordinator / Screener**, **Invoice Payment & Reconciliation Analyst**, and **Invoice Governance & Close Manager**.
