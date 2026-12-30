/** TypeScript contracts and metadata for the Enterprise Invoice Management module. */

export type ReceiptMethod = 'email' | 'portal' | 'hard_copy' | 'courier' | 'hand_delivered' | 'direct_idvs' | 'import' | 'other'
export type Priority = 'low' | 'normal' | 'high' | 'critical'
export type IntakeStatus = 'received' | 'screening_pending' | 'missing_information' | 'missing_documents' | 'under_clarification' | 'validated' | 'ready_for_idvs' | 'handed_over' | 'rejected' | 'cancelled'
export type DocumentType = 'original_invoice' | 'po_so' | 'service_completion' | 'delivery_note' | 'timesheet' | 'job_ticket' | 'accounts_ack' | 'epicor_evidence' | 'payment_advice' | 'credit_note' | 'correspondence' | 'other'
export type ChecklistStatus = 'pending' | 'received' | 'missing' | 'not_applicable' | 'verified'
export type AccountsEventType = 'submitted' | 'acknowledged' | 'returned' | 'resubmitted' | 'completed'
export type EpicorStatus = 'not_registered' | 'registered' | 'pending_approval' | 'approved' | 'rejected' | 'cancelled'
export type EpicorProvenance = 'reported' | 'verified_erp'
export type ObligationBasis = 'net_payable' | 'adjusted_verified' | 'payment_split' | 'original_invoice' | 'manual_confirmed'
export type PaymentSource = 'manual' | 'epicor_import' | 'bank_advice' | 'vendor_advice' | 'legacy_migration'
export type AdjustmentType = 'credit_note' | 'debit_note' | 'retention' | 'retention_release' | 'advance_recovery' | 'withholding_adjustment' | 'penalty' | 'write_off' | 'other'
export type ExceptionCategory = 'missing_documents' | 'duplicate_review' | 'incorrect_vendor' | 'po_mismatch' | 'contract_mismatch' | 'amount_discrepancy' | 'rate_discrepancy' | 'service_period_discrepancy' | 'commercial_dispute' | 'accounts_return' | 'epicor_rejection' | 'payment_discrepancy' | 'payment_reversal' | 'hold' | 'other'
export type ExceptionSeverity = 'low' | 'medium' | 'high' | 'critical'
export type ExceptionStatus = 'open' | 'under_investigation' | 'resolved' | 'cancelled'
export type FollowupType = 'screening' | 'missing_docs' | 'idvs' | 'accounts' | 'epicor' | 'payment' | 'dispute' | 'sla_reminder' | 'general'
export type FollowupStatus = 'open' | 'in_progress' | 'completed' | 'cancelled'
export type AgeingBasis = 'due_date' | 'receipt_date' | 'stage_entry' | 'submission_date' | 'last_update'

export type CurrencyBalance = {
  currency_code: string
  obligation_amount: string
  obligation_status: string
  obligation_basis: string
  verified_paid_amount: string
  unverified_paid_amount: string
  approved_adjustments: string
  outstanding_amount: string
}

export type DuplicateMatch = {
  invoice_id: string
  tracking_number: string
  invoice_number: string
  vendor_name: string
  invoice_date: string | null
  currency_code: string
  original_amount: string | null
  intake_status: string
  match_type: 'exact' | 'potential'
  reasons: string[]
}

export type DuplicateCheckResult = {
  has_exact: boolean
  has_potential: boolean
  matches: DuplicateMatch[]
}

export type OperationalAllocation = {
  id: string
  block_id: string | null; block_name: string
  rig_id: string | null; rig_name: string
  well_id: string | null; well_name: string
  afe_id: string | null; afe_code: string
  cost_centre: string; project: string
  allocation_percent: string; allocated_amount: string | null; currency_code: string
  notes: string; sort_order: number
}

export type OperationalAllocationInput = {
  block_id: string | null; rig_id: string | null; well_id: string | null; afe_id: string | null
  cost_centre: string; project: string
  allocation_percent: string; allocated_amount: string | null; currency_code: string; notes: string
}

export type DocumentChecklistItem = {
  id: string
  document_type: string
  is_required: boolean
  status: string
  attachment_id: string | null
  remarks: string
  updated_by: string
  updated_at: string
}

export type LinkedIdvs = {
  id: string; idvs_number: string; idvs_date: string; is_active_idvs: boolean
  status: string; approval_status: string; currency_code: string
  invoice_total: string; verified_total: string; adjusted_verified_amount: string; net_payable_amount: string
  paid_date: string | null; payment_reference: string
  cancelled_at: string | null; cancelled_by: string; cancellation_reason: string
  created_at: string; editor_route: string; view_route: string
}

export type LifecycleEvent = {
  id: string; category: string; event_type: string; from_state: string; to_state: string
  summary: string; details: string; reference_code: string; idvs_id: string | null
  actor_name: string; created_at: string
}

export type CanonicalAttachment = {
  id: string; invoice_id: string | null; canonical_invoice_id: string | null
  file_name: string; content_type: string; size_bytes: number; checksum_sha256: string
  document_type: string; version_number: number; supersedes_attachment_id: string | null
  is_locked_evidence: boolean; label: string; notes: string; uploaded_by_name: string
  is_pdf: boolean; can_inline: boolean; created_at: string
}

export type AccountsEvent = {
  id: string; canonical_invoice_id: string; event_type: string; event_date: string
  submitted_by: string; submitted_to: string; submission_reference: string; submission_method: string
  return_reason: string; current_responsibility: string; next_follow_up_date: string | null
  attachment_id: string | null; remarks: string; actor_name: string; created_at: string
}

export type EpicorEvent = {
  id: string; canonical_invoice_id: string; reconciliation_batch_id: string | null
  event_type: string; provenance: string; epicor_company: string; epicor_supplier_code: string
  epicor_ap_ref: string; external_status: string; external_amount: string | null; external_currency: string
  external_paid_amount: string | null; event_date: string | null; source_description: string
  attachment_id: string | null; remarks: string; actor_name: string; created_at: string
}

export type Obligation = {
  id: string; canonical_invoice_id: string; tracking_number: string; invoice_number: string; vendor_name: string
  currency_code: string; obligation_amount: string; obligation_basis: string; source_idvs_id: string | null
  status: string; confirmed_by_name: string; confirmed_at: string | null; fx_rate_to_invoice: string | null
  verified_paid_amount: string; approved_adjustments: string; outstanding_amount: string
  remarks: string; updated_at: string
}

export type PaymentAllocation = {
  id: string; payment_id: string; payment_number: string; payment_reference: string
  payment_date: string | null; payment_verification_status: string
  canonical_invoice_id: string; tracking_number: string; invoice_number: string
  obligation_id: string | null; currency_code: string; allocated_amount: string
  fx_rate_applied: string | null; obligation_equivalent_amount: string | null
  status: string; reversed_at: string | null; reversed_by: string; reversal_reason: string
  is_overallocation_override: boolean; remarks: string; created_by: string; created_at: string
}

export type Payment = {
  id: string; payment_number: string; vendor_id: string; vendor_code: string; vendor_name: string
  company_name: string; payment_reference: string; epicor_payment_reference: string
  payment_date: string; currency_code: string; gross_amount: string; allocated_amount: string
  unallocated_amount: string; exchange_rate_to_base: string | null; source: string
  verification_status: string; verified_by_name: string; verified_at: string | null
  is_reversed: boolean; reversed_at: string | null; reversed_by: string; reversal_reason: string
  attachment_id: string | null; reconciliation_batch_id: string | null; remarks: string
  created_by: string; created_at: string; allocations: PaymentAllocation[]
}

export type Adjustment = {
  id: string; adjustment_number: string; canonical_invoice_id: string; tracking_number: string; invoice_number: string
  obligation_id: string | null; adjustment_type: string; currency_code: string; signed_amount: string
  adjustment_date: string; reference_number: string; status: string
  can_decide: boolean
  approved_by_name: string; approved_at: string | null; reversed_at: string | null
  reversed_by: string; reversal_reason: string; reason: string; created_by: string; created_at: string
}

export type InvoiceException = {
  id: string; exception_number: string; canonical_invoice_id: string; tracking_number: string
  invoice_number: string; vendor_name: string; category: string; severity: string
  is_blocking: boolean; blocks_idvs_create: boolean; blocks_accounts_submit: boolean
  blocks_payment: boolean; blocks_closure: boolean; pauses_sla: boolean; status: string
  title: string; description: string; raised_by_name: string; raised_at: string
  assigned_user_id: string | null; assigned_user_name: string; target_resolution_date: string | null
  resolution_remarks: string; resolved_by_name: string; resolved_at: string | null
}

export type InvoiceFollowup = {
  id: string; followup_number: string; canonical_invoice_id: string; tracking_number: string
  invoice_number: string; vendor_name: string; followup_type: string; title: string; notes: string
  priority: string; assigned_user_id: string | null; assigned_user_name: string; assigned_team: string
  due_date: string | null; status: string; completion_evidence: string
  completed_at: string | null; created_at: string
}

export type CanonicalInvoiceSummary = {
  id: string; tracking_number: string; invoice_number: string; invoice_date: string | null
  receipt_date: string | null; receipt_method: string; vendor_id: string | null; vendor_code: string; vendor_name: string
  order_id: string | null; order_number: string; contract_reference: string; company_name: string
  department: string; project: string; cost_centre: string; service_category: string
  block_id: string | null; block_name: string; rig_id: string | null; rig_name: string
  well_id: string | null; well_name: string; location_id: string | null; service_description: string
  currency_code: string; original_amount: string | null; estimated_tax_amount: string | null
  due_date: string | null; due_date_confirmed: boolean; due_status: string; days_overdue: number | null
  days_since_receipt: number | null; days_in_stage: number; days_since_update: number
  priority: string; assigned_user_id: string | null; assigned_user_name: string; assigned_team: string
  coordinator_name: string; next_follow_up_date: string | null; pending_action: string
  lifecycle_stage: string; is_in_active_inbox: boolean; intake_status: string; idvs_status: string
  accounts_status: string; epicor_status: string; payment_status: string; exception_status: string
  reconciliation_status: string; duplicate_status: string; is_on_hold: boolean; idvs_exempt: boolean
  is_closed: boolean; legacy_paid_date: string | null; legacy_paid_unreconciled: boolean; backfilled_from_idvs: boolean
  active_idvs_id: string | null; active_idvs_number: string; active_idvs_approval_status: string
  active_idvs_milestone_status: string; idvs_created_at: string | null; idvs_approved_at: string | null
  verified_amount: string | null; net_payable_amount: string | null
  accounts_first_submitted_date: string | null; epicor_ap_ref: string; epicor_registered_date: string | null
  epicor_approved_date: string | null; epicor_provenance: string; balances: CurrencyBalance[]
  last_payment_date: string | null; attachment_count: number; open_exception_count: number
  blocking_exception_count: number; open_followup_count: number; sla_state: string
  sla_stage_key: string | null; sla_elapsed_days: number; sla_target_days: number | null
  sla_days_remaining: number | null; revision: number; is_deleted: boolean
  last_activity_at: string; created_at: string; updated_at: string
}

export type CanonicalInvoiceDetail = CanonicalInvoiceSummary & {
  receipt_time: string; received_by: string; afe_id: string | null; afe_code: string
  description_category_id: string | null; service_from: string | null; service_to: string | null
  payment_term_id: string | null; payment_tenure_days: number | null; due_date_source: string
  coordinator_user_id: string | null; source_reference: string; missing_doc_notes: string; remarks: string
  hold_reason: string; hold_since: string | null; hold_by: string
  idvs_exempt_reason: string; idvs_exempt_by: string; idvs_exempt_at: string | null
  closed_at: string | null; closed_by: string; closure_remarks: string
  duplicate_of_id: string | null; duplicate_override_reason: string; duplicate_override_by: string
  duplicate_override_at: string | null; epicor_company: string; epicor_supplier_code: string
  epicor_payment_scheduled_date: string | null; epicor_payment_ref: string; epicor_source: string
  epicor_last_verified_at: string | null; epicor_last_verified_by: string
  legacy_payment_reference: string; escalation_state: string; sla_paused_seconds: number
  created_by: string; updated_by: string
  can_create_idvs: boolean; create_idvs_blockers: string[]
  linked_idvs: LinkedIdvs[]
  operational_allocations: OperationalAllocation[]
  checklist: DocumentChecklistItem[]
  attachments: CanonicalAttachment[]
  accounts_events: AccountsEvent[]
  epicor_events: EpicorEvent[]
  obligations: Obligation[]
  allocations: PaymentAllocation[]
  adjustments: Adjustment[]
  exceptions: InvoiceException[]
  followups: InvoiceFollowup[]
  events: LifecycleEvent[]
}

export type PaginatedInvoices = {
  items: CanonicalInvoiceSummary[]
  total: number; page: number; page_size: number; total_pages: number
}

export type InboxQueueCounts = {
  all_incoming: number; newly_received: number; awaiting_screening: number; missing_documents: number
  awaiting_clarification: number; duplicate_review: number; ready_for_idvs: number
  idvs_draft_created: number; returned_for_correction: number; on_hold: number
  rejected_or_cancelled: number; transferred_to_processing: number; my_assigned: number; inbox_history: number
}

export type CreateIdvsResult = {
  canonical_invoice_id: string; idvs_id: string; idvs_number: string; editor_route: string; already_existed: boolean
}

export type SavedView = {
  id: string; scope: 'register' | 'inbox'; name: string; is_shared: boolean; user_id: string | null
  filter_search: string; filter_lifecycle_stage: string; filter_intake_status: string
  filter_idvs_status: string; filter_accounts_status: string; filter_epicor_status: string
  filter_payment_status: string; filter_exception_status: string; filter_reconciliation_status: string
  filter_due_status: string; filter_vendor_id: string; filter_currency: string
  filter_block_id: string; filter_rig_id: string; filter_well_id: string; filter_assigned_user_id: string
  filter_date_field: string; filter_date_from: string | null; filter_date_to: string | null
  filter_on_hold: boolean | null; filter_overdue: boolean | null
  sort_by: string; sort_dir: 'asc' | 'desc'; hidden_columns: string; pinned_columns: string
  is_default: boolean; created_at: string; updated_at: string
}

export type ConnectorStatus = {
  connector_name: string; is_configured: boolean; mode: string; note: string
}

export type ReconciliationMapping = {
  id: string; name: string; description: string; is_default: boolean; epicor_company_default: string
  col_ap_ref: string; col_invoice_number: string; col_vendor_code: string; col_vendor_name: string
  col_invoice_date: string; col_currency: string; col_invoice_amount: string; col_status: string
  col_registered_date: string; col_approved_date: string; col_payment_ref: string; col_payment_date: string
  col_paid_amount: string; col_payment_currency: string; col_scheduled_date: string; col_company: string; col_remarks: string
  created_at: string; updated_at: string
}

export type ReconciliationRow = {
  id: string; row_number: number; raw_ap_ref: string; raw_invoice_number: string
  raw_vendor_code: string; raw_vendor_name: string; raw_currency: string; raw_invoice_amount: string
  raw_status: string; raw_payment_ref: string; raw_paid_amount: string; raw_payment_date: string
  parsed_currency: string; parsed_invoice_amount: string | null; parsed_paid_amount: string | null
  parsed_payment_date: string | null; normalized_status: string; validation_error: string
  match_status: string; matched_invoice_id: string | null; matched_tracking_number: string
  matched_invoice_number: string; match_method: string; candidate_invoice_ids: string[]
  conflict_codes: string[]; conflict_detail: string; review_decision: string; reviewed_by: string
  applied_action: string; applied_payment_id: string | null
}

export type ReconciliationBatch = {
  id: string; batch_number: string; file_name: string; file_sha256: string; file_size_bytes: number
  file_format: string; mapping_id: string | null; mapping_name_snapshot: string; detected_headers: string[]
  status: string; total_rows: number; valid_rows: number; invalid_rows: number
  matched_rows: number; unmatched_rows: number; ambiguous_rows: number; conflict_rows: number
  duplicate_rows: number; committed_rows: number; skipped_rows: number; is_duplicate_file: boolean
  committed_by_name: string; committed_at: string | null; remarks: string; created_by: string; created_at: string
}

export type ReconciliationBatchDetail = ReconciliationBatch & {
  rows: ReconciliationRow[]; absent_invoice_count: number
}

export type CurrencyExposureRow = {
  currency_code: string; invoice_count: number; total_obligation: string; total_paid: string
  total_adjustments: string; total_outstanding: string; total_overdue: string; overdue_count: number
}

export type StageCount = { stage: string; label: string; count: number; avg_days_in_stage: string }

export type ControlCentre = {
  as_of: string; total_received: number; active_inbox: number; awaiting_screening: number
  missing_documents: number; ready_for_idvs: number; idvs_drafts: number; idvs_awaiting_approval: number
  invoices_approved: number; with_accounts: number; pending_epicor_registration: number
  pending_epicor_approval: number; awaiting_payment: number; partially_settled: number
  fully_settled: number; closed_invoices: number; on_hold: number; open_disputes: number
  reconciliation_mismatches: number; requiring_followup: number; stale_without_update: number
  legacy_paid_unreconciled: number; currency_exposure: CurrencyExposureRow[]; by_stage: StageCount[]
  stale_update_days: number; due_soon_days: number; reporting_currency: string; fx_policy_note: string
}

export type VendorStatementLine = {
  canonical_invoice_id: string; tracking_number: string; invoice_date: string | null
  receipt_date: string | null; invoice_number: string; idvs_number: string; epicor_ap_ref: string
  currency_code: string; obligation_amount: string; verified_paid_amount: string
  approved_adjustments: string; outstanding_amount: string; due_date: string | null
  due_date_confirmed: boolean; due_status: string; days_overdue: number | null
  lifecycle_stage: string; is_on_hold: boolean; has_open_dispute: boolean; legacy_paid_unreconciled: boolean
}

export type VendorStatement = {
  disclaimer: string; vendor_id: string; vendor_code: string; vendor_name: string; currency_code: string
  date_from: string | null; date_to: string | null; opening_balance_supported: boolean
  opening_balance_note: string; opening_balance: string | null
  period_obligations: string; period_payments: string; period_adjustments: string; closing_outstanding: string
  lines: VendorStatementLine[]; available_currencies: string[]
}

export type AgeingBucket = { bucket: string; invoice_count: number; outstanding_amount: string; original_amount: string }
export type AgeingItem = {
  canonical_invoice_id: string; tracking_number: string; invoice_number: string; vendor_name: string
  currency_code: string; reference_date: string | null; age_days: number | null; bucket: string
  lifecycle_stage: string; due_status: string; is_on_hold: boolean
  outstanding_amount: string; original_amount: string | null
}
export type AgeingAnalysis = {
  as_of: string; basis: AgeingBasis; currency_code: string; available_currencies: string[]
  buckets: AgeingBucket[]; items: AgeingItem[]
}

export type TrendPoint = { period: string; received_count: number; idvs_created_count: number; approved_count: number; settled_count: number }
export type TurnaroundMetric = { metric: string; label: string; sample_count: number; avg_days: string | null; min_days: number | null; max_days: number | null }
export type ExposureRow = {
  dimension_id: string; dimension_code: string; dimension_name: string; category: string
  currency_code: string; invoice_count: number; original_amount: string; verified_amount: string
  obligation_amount: string; verified_paid_amount: string; outstanding_amount: string
}
export type AnalyticsData = {
  currency_code: string; available_currencies: string[]; metric_note: string
  trends: TrendPoint[]; turnarounds: TurnaroundMetric[]; bottlenecks: StageCount[]
  by_vendor: ExposureRow[]; by_well: ExposureRow[]; by_rig: ExposureRow[]
  by_block: ExposureRow[]; by_order: ExposureRow[]; by_service_category: ExposureRow[]
}

export type WorkspaceSettings = {
  default_obligation_basis: 'net_payable' | 'adjusted_verified'
  due_soon_days: number; stale_update_days: number
  require_screening_before_idvs: boolean; require_required_docs_before_idvs: boolean
  dup_check_invoice_number: boolean; dup_check_amount_date: boolean
  dup_check_po_amount: boolean; dup_check_file_hash: boolean; dup_date_window_days: number
  reporting_currency: string; fx_policy_note: string; weekend_days: string
  updated_by: string; updated_at: string | null
}

export type SlaRule = {
  id: string; stage_key: string; label: string
  target_days: number | null; warning_days: number | null; escalation_days: number | null
  day_basis: 'calendar' | 'working'; pause_on_hold: boolean; reminder_cooldown_hours: number
  escalate_to_permission: string; is_active: boolean; description: string; updated_at: string
}

export type InvoiceHoliday = { id: string; holiday_date: string; name: string; is_active: boolean }

export type SlaSweepResult = {
  evaluated_invoices: number; warnings: number; breaches: number; escalations: number
  reminders_created: number; reminders_skipped_dedupe: number
}

export type MyPendingActions = {
  assigned_invoices: CanonicalInvoiceSummary[]
  open_followups: InvoiceFollowup[]
  assigned_exceptions: InvoiceException[]
}

export const RECEIPT_METHOD_OPTIONS: { value: ReceiptMethod; label: string }[] = [
  { value: 'email', label: 'Email' },
  { value: 'portal', label: 'Vendor Portal' },
  { value: 'hard_copy', label: 'Hard Copy' },
  { value: 'courier', label: 'Courier' },
  { value: 'hand_delivered', label: 'Hand Delivered' },
  { value: 'other', label: 'Other' },
]

export const DOCUMENT_TYPE_OPTIONS: { value: DocumentType; label: string }[] = [
  { value: 'original_invoice', label: 'Original Invoice' },
  { value: 'po_so', label: 'PO / SO Copy' },
  { value: 'service_completion', label: 'Service Completion Certificate' },
  { value: 'delivery_note', label: 'Delivery Note' },
  { value: 'timesheet', label: 'Timesheet' },
  { value: 'job_ticket', label: 'Job Ticket' },
  { value: 'accounts_ack', label: 'Accounts Acknowledgement' },
  { value: 'epicor_evidence', label: 'Epicor Evidence' },
  { value: 'payment_advice', label: 'Payment Advice' },
  { value: 'credit_note', label: 'Credit / Debit Note' },
  { value: 'correspondence', label: 'Correspondence' },
  { value: 'other', label: 'Other Supporting Document' },
]

export const INTAKE_TRANSITION_OPTIONS: { value: Exclude<IntakeStatus, 'received' | 'handed_over'>; label: string }[] = [
  { value: 'screening_pending', label: 'Screening Pending' },
  { value: 'missing_information', label: 'Missing Information' },
  { value: 'missing_documents', label: 'Missing Documents' },
  { value: 'under_clarification', label: 'Under Clarification' },
  { value: 'validated', label: 'Validated' },
  { value: 'ready_for_idvs', label: 'Ready for IDVS' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'cancelled', label: 'Cancelled' },
]

export const EXCEPTION_CATEGORY_OPTIONS: { value: ExceptionCategory; label: string }[] = [
  { value: 'missing_documents', label: 'Missing Documents' },
  { value: 'duplicate_review', label: 'Duplicate Review' },
  { value: 'incorrect_vendor', label: 'Incorrect Vendor' },
  { value: 'po_mismatch', label: 'PO / SO Mismatch' },
  { value: 'contract_mismatch', label: 'Contract Mismatch' },
  { value: 'amount_discrepancy', label: 'Amount Discrepancy' },
  { value: 'rate_discrepancy', label: 'Rate Discrepancy' },
  { value: 'service_period_discrepancy', label: 'Service Period Discrepancy' },
  { value: 'commercial_dispute', label: 'Commercial Dispute' },
  { value: 'accounts_return', label: 'Accounts Return' },
  { value: 'epicor_rejection', label: 'Epicor Rejection' },
  { value: 'payment_discrepancy', label: 'Payment Discrepancy' },
  { value: 'payment_reversal', label: 'Payment Reversal' },
  { value: 'hold', label: 'Administrative / Commercial Hold' },
  { value: 'other', label: 'Other' },
]

export const ADJUSTMENT_TYPE_OPTIONS: { value: AdjustmentType; label: string; hint: string }[] = [
  { value: 'credit_note', label: 'Credit Note', hint: 'Negative amount reduces payable' },
  { value: 'debit_note', label: 'Debit Note', hint: 'Positive amount increases payable' },
  { value: 'retention', label: 'Retention Held', hint: 'Negative amount reduces payable' },
  { value: 'retention_release', label: 'Retention Release', hint: 'Positive amount increases payable' },
  { value: 'advance_recovery', label: 'Advance Recovery', hint: 'Negative amount reduces payable' },
  { value: 'withholding_adjustment', label: 'Withholding Adjustment', hint: 'Signed adjustment' },
  { value: 'penalty', label: 'Penalty / LD', hint: 'Negative amount reduces payable' },
  { value: 'write_off', label: 'Write-off', hint: 'Negative reduces payable' },
  { value: 'other', label: 'Other Adjustment', hint: 'Signed adjustment' },
]

export const AGEING_BASIS_OPTIONS: { value: AgeingBasis; label: string; description: string }[] = [
  { value: 'due_date', label: 'Contractual Due Date', description: 'Days past confirmed contractual due date (unconfirmed due dates kept separate).' },
  { value: 'receipt_date', label: 'Receipt Date', description: 'Days elapsed since invoice receipt in the Invoice Inbox.' },
  { value: 'stage_entry', label: 'Current Stage Entry', description: 'Days elapsed inside the current lifecycle stage.' },
  { value: 'submission_date', label: 'Accounts Submission Date', description: 'Days elapsed since first submission to Accounts.' },
  { value: 'last_update', label: 'Last Activity / Update', description: 'Days since last recorded workflow, tracking or payment update.' },
]

export const STAGE_LABELS: Record<string, string> = {
  received: 'Received',
  screening: 'Screening',
  missing_info: 'Missing Info / Docs',
  ready_for_idvs: 'Ready for IDVS',
  idvs_draft: 'IDVS Draft',
  idvs_approval: 'IDVS Approval',
  idvs_returned: 'IDVS Returned',
  idvs_approved: 'IDVS Approved',
  accounts_review: 'With Accounts',
  accounts_returned: 'Accounts Returned',
  epicor_processing: 'Epicor Processing',
  epicor_approved: 'Epicor Approved',
  epicor_rejected: 'Epicor Rejected',
  partially_settled: 'Partially Settled',
  settled: 'Fully Settled',
  closed: 'Closed',
  rejected: 'Rejected',
  cancelled: 'Cancelled',
}

export const humanize = (value: string | null | undefined): string => {
  if (!value) return '—'
  if (STAGE_LABELS[value]) return STAGE_LABELS[value]
  if (value === 'due_date_unknown') return 'Due Date Unknown'
  if (value === 'unknown_unreconciled') return 'Unreconciled (Legacy)'
  if (value === 'verified_erp') return 'Verified ERP'
  if (value === 'not_created') return 'Not Created'
  if (value === 'not_submitted') return 'Not Submitted'
  if (value === 'not_registered') return 'Not Registered'
  if (value === 'not_reconciled') return 'Not Reconciled'
  if (value === 'idvs_exempt') return 'IDVS Exempt'
  if (value === 'not_applicable') return 'N/A'
  if (value === 'po_so') return 'PO / SO Copy'
  return value.replace(/_/g, ' ').replace(/\b\w/g, ch => ch.toUpperCase())
}

export function buildQuery(params: Record<string, string | number | boolean | null | undefined>): string {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === '') continue
    qs.set(k, String(v))
  }
  const s = qs.toString()
  return s ? `?${s}` : ''
}

/** Generate a safe client-side idempotency token even in non-secure HTTP contexts. */
export function makeIdempotencyKey(prefix: string): string {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return `${prefix}-${crypto.randomUUID()}`.slice(0, 120)
    }
  } catch {
    // Fall through to timestamp + random fallback
  }
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`.slice(0, 120)
}
