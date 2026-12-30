/**
 * Services & Consumables Cost Reconciliation API client, DTOs and helpers.
 *
 * Non-destructive overlay over immutable submitted daily cost sheets.
 * Mud settlements use section-level technical costs.
 */

import { api } from './api'

export type CostGroup = 'Services' | 'Consumables'
export type TargetKind = 'service' | 'consumable_item' | 'consumable_category'
export type NonMudConsumableCategory = 'Cement Additives' | 'Fuel' | 'Drill Bits'
export type NonMudItemKind = 'cement_additive' | 'fuel' | 'drill_bit'
export type ReconciliationMode = 'lump_sum' | 'date_wise'
export type AllocationMethod = 'proportional' | 'planned_only'
export type ReconciliationStatus = 'draft' | 'finalized'
export type InvoiceStage =
  | 'proforma'
  | 'actual_invoice'
  | 'rate_adjustment'
  | 'credit_debit_note'
  | 'lump_sum_settlement'
  | 'other'

export const NON_MUD_CATEGORIES: NonMudConsumableCategory[] = [
  'Cement Additives',
  'Fuel',
  'Drill Bits',
]

export const INVOICE_STAGE_LABELS: Record<string, string> = {
  proforma: 'Proforma invoice',
  actual_invoice: 'Actual invoice',
  rate_adjustment: 'Rate adjustment',
  credit_debit_note: 'Credit / debit note',
  lump_sum_settlement: 'Lump-sum settlement',
  other: 'Other',
}

export const MODE_LABELS: Record<string, string> = {
  lump_sum: 'Lump-sum',
  date_wise: 'Date-wise',
  mixed: 'Mixed',
}

export const ALLOCATION_LABELS: Record<string, string> = {
  proportional: 'Proportional (default)',
  planned_only: 'Planned bucket only',
}

export type ReconReferenceRig = {
  id: string
  rig_code: string
  rig_name: string
}

export type ReconReferenceWell = {
  id: string
  rig_id: string | null
  well_code: string
  well_name: string
  drilling_status: string
  completion_status: string
  drilling_progress_completed_at: string | null
  completion_progress_completed_at: string | null
  default_currency: string
  has_daily_entries: boolean
  reconciliation_count: number
}

export type ReconReferenceAfe = {
  id: string
  well_id: string
  rig_id: string | null
  afe_code: string
  afe_name: string
  configuration_scope: string
  status: string
  standard_currency: string
  latest_usd_exchange_rate: string
  baseline_exchange_rates: Record<string, string>
  entry_count: number
  latest_cost_date: string | null
}

export type ReconReferenceCurrency = {
  code: string
  name: string
  symbol: string
  is_default: boolean
}

export type ReconReferenceService = {
  id: string
  service_code: string
  service_name: string
  service_group: string
}

export type ReconReferenceConsumable = {
  id: string
  item_kind: string
  category: string
  item_code: string
  item_name: string
  uom: string
}

export type ReconReferenceVendor = {
  id: string
  vendor_code: string
  vendor_name: string
}

export type ReconReferenceOption = {
  value: string
  label: string
  description: string
}

export type CostReconciliationReference = {
  default_currency: string
  rigs: ReconReferenceRig[]
  wells: ReconReferenceWell[]
  afes: ReconReferenceAfe[]
  currencies: ReconReferenceCurrency[]
  services: ReconReferenceService[]
  consumables: ReconReferenceConsumable[]
  vendors: ReconReferenceVendor[]
  invoice_stages: ReconReferenceOption[]
  allocation_methods: ReconReferenceOption[]
  consumable_categories: string[]
  can_link_invoices: boolean
  deleted_count: number
}

export type ReconInvoiceOption = {
  id: string
  invoice_number: string
  invoice_date: string
  vendor_id: string
  vendor_code: string
  vendor_name: string
  currency_code: string
  service_description: string
  invoice_subtotal: string
  verified_subtotal: string
  workflow_status: string
}

export type CostReconciliationDateLineOut = {
  id: string
  reconciliation_id: string
  entry_id: string | null
  cost_date: string
  source_line_id: string | null
  source_rate_item_id: string | null
  source_line_key: string
  source_line_label: string
  hole_section_id: string | null
  phase_id: string | null
  activity_id: string | null
  classification: string
  charge_category: string
  recorded_standard_snapshot: string
  live_recorded_standard: string
  recorded_changed: boolean
  recorded_drift: string
  input_currency: string
  exchange_rate: string
  reconciled_native_amount: string
  reconciled_standard_amount: string
  usd_exchange_rate: string
  reconciled_usd_amount: string
  adjustment_standard: string
  invoice_stage: string
  invoice_number: string
  invoice_date: string | null
  remarks: string
  sort_order: number
}

export type CostReconciliationEventOut = {
  id: string
  revision: number
  action: string
  reconciliation_mode: string
  previous_standard_total: string | null
  new_standard_total: string
  delta_standard: string
  standard_currency: string
  invoice_stage: string
  invoice_number: string
  remarks: string
  actor_name: string
  actor_email: string
  acted_at: string
}

export type CostReconciliationOut = {
  id: string
  reconciliation_code: string
  rig_id: string
  rig_code: string
  rig_name: string
  well_id: string
  well_code: string
  well_name: string
  afe_id: string
  afe_code: string
  afe_name: string
  scope: string
  cost_group: CostGroup
  target_kind: TargetKind
  target_signature: string
  service_id: string | null
  consumable_category: string
  item_kind: string
  item_id: string | null
  is_unplanned_section: boolean
  unplanned_section_id: string | null
  hole_section_id: string | null
  charge_category: string
  target_budget_key: string
  is_afe_planned: boolean
  is_invoice_only: boolean
  item_code: string
  item_name: string
  service_group: string
  section_code: string
  section_name: string
  section_label: string
  uom: string
  vendor_id: string | null
  vendor_code: string
  vendor_name: string
  reconciliation_mode: ReconciliationMode
  allocation_method: AllocationMethod
  effective_date: string
  status: ReconciliationStatus
  standard_currency: string
  input_currency: string
  exchange_rate: string
  usd_exchange_rate: string
  recorded_standard_snapshot: string
  live_recorded_standard: string
  recorded_changed: boolean
  recorded_drift: string
  lump_sum_native_amount: string | null
  lump_sum_standard_amount: string | null
  reconciled_standard_total: string
  adjustment_standard: string
  reconciled_usd_total: string
  adjustment_usd: string
  date_line_count: number
  invoice_stage: InvoiceStage
  proforma_reference: string
  proforma_amount: string | null
  invoice_number: string
  invoice_date: string | null
  linked_invoice_id: string | null
  linked_invoice_number: string
  remarks: string
  status_remarks: string
  revision: number
  finalized_at: string | null
  finalized_by: string
  review_blocker: string
  is_deleted: boolean
  deleted_at: string | null
  created_by: string
  updated_by: string
  created_at: string
  updated_at: string
  date_lines: CostReconciliationDateLineOut[]
  events: CostReconciliationEventOut[]
}

export type CostReconciliationLedgerRow = {
  id: string
  reconciliation_id: string
  reconciliation_code: string
  status: ReconciliationStatus
  well_id: string
  well_code: string
  well_name: string
  afe_id: string
  afe_code: string
  scope: string
  cost_group: CostGroup
  item_code: string
  item_name: string
  consumable_category: string
  section_label: string
  is_unplanned_section: boolean
  cost_date: string
  source_line_label: string
  classification: string
  charge_category: string
  standard_currency: string
  recorded_standard: string
  reconciled_standard: string
  adjustment_standard: string
  input_currency: string
  exchange_rate: string
  reconciled_native: string
  invoice_stage: string
  invoice_number: string
  invoice_date: string | null
  remarks: string
}

export type WorkspaceSectionOption = {
  id: string
  code: string
  name: string
  is_unplanned: boolean
}

export type WorkspaceItemOut = {
  target_signature: string
  afe_id: string
  afe_code: string
  scope: string
  cost_group: CostGroup
  target_kind: TargetKind
  service_id: string | null
  consumable_category: string
  item_kind: string
  item_id: string | null
  is_unplanned_section: boolean
  unplanned_section_id: string | null
  hole_section_id: string | null
  charge_category: string
  target_budget_key: string
  is_afe_planned: boolean
  is_invoice_only: boolean
  raw_mud_amount?: string | null
  mud_managed: boolean
  item_code: string
  item_name: string
  service_group: string
  section_code: string
  section_name: string
  section_label: string
  uom: string
  vendor_id: string | null
  vendor_code: string
  vendor_name: string
  standard_currency: string
  planned_amount: string
  recorded_amount: string
  recorded_usd: string
  recorded_days_count: number
  first_cost_date: string | null
  last_cost_date: string | null
  effective_amount: string
  adjustment_amount: string
  variance_vs_afe: string
  reconciliation: CostReconciliationOut | NoneNull
  blocked_by_code: string
  blocked_by_reason: string
}
type NoneNull = null

export type WorkspaceKpisOut = {
  standard_currency: string
  mixed_currencies: boolean
  effective_afe_total: string
  recorded_services: string
  recorded_consumables_non_mud: string
  recorded_mud_total: string
  recorded_tangibles: string
  recorded_other_expenses: string
  recorded_total: string
  mud_reconciliation_adjustment: string
  has_mud_reconciliation: boolean
  service_reconciliation_adjustment: string
  consumable_reconciliation_adjustment: string
  cost_reconciliation_adjustment: string
  total_reconciliation_adjustment: string
  final_reconciled_total: string
  afe_balance_reconciled: string
  total_items: number
  reconciled_items: number
  draft_items: number
  finalized_items: number
  proforma_pending_items: number
  drift_items: number
}

export type CostReconciliationWorkspaceOut = {
  well_id: string
  well_code: string
  well_name: string
  rig_id: string | null
  rig_code: string
  rig_name: string
  afe_id: string | null
  afe_code: string
  afe_name: string
  scope: string
  scope_status: string
  is_frozen: boolean
  blocker_message: string
  progress_completed_at: string | null
  standard_currency: string
  latest_usd_exchange_rate: string
  baseline_exchange_rates: Record<string, string>
  include_draft: boolean
  afes: ReconReferenceAfe[]
  sections: WorkspaceSectionOption[]
  kpis: WorkspaceKpisOut
  items: WorkspaceItemOut[]
  warnings: string[]
}

export type ItemRecordedLineOut = {
  line_id: string
  rate_item_id: string
  source_line_key: string
  activity_label: string
  sub_activity_label: string
  section_label: string
  phase_label: string
  classification: string
  charge_category: string
  charging_basis: string
  quantity: string
  quantity_unit: string
  unit_rate: string
  native_currency: string
  native_amount: string
  standard_amount: string
  usd_amount: string
  vendor_name: string
  remarks: string
  existing_date_line: CostReconciliationDateLineOut | null
}

export type ItemDateGroupOut = {
  entry_id: string | null
  daily_cost_code: string
  cost_date: string
  entry_status: string
  section_summary: string
  recorded_day_total: string
  recorded_day_usd: string
  effective_day_total: string
  adjustment_day_total: string
  is_overridden: boolean
  override_kind: 'none' | 'date_total' | 'line_level'
  existing_date_line: CostReconciliationDateLineOut | null
  lines: ItemRecordedLineOut[]
}

export type CostReconciliationItemDatesOut = {
  well_id: string
  afe_id: string
  standard_currency: string
  latest_usd_exchange_rate: string
  target_signature: string
  recorded_total: string
  recorded_usd: string
  effective_total: string
  adjustment_total: string
  existing_reconciliation_id: string | null
  existing_mode: string | null
  dates: ItemDateGroupOut[]
}

export type AllocationPreviewRow = {
  cost_date: string
  section_label: string
  phase_label: string
  activity_label: string
  classification: string
  vendor_name: string
  budget_key: string
  delta_standard: string
  delta_usd: string
}

export type CostReconciliationPreviewOut = {
  valid: boolean
  conflict_error: string
  standard_currency: string
  exchange_rate: string
  usd_exchange_rate: string
  effective_date: string
  recorded_standard_total: string
  recorded_usd_total: string
  reconciled_standard_total: string
  reconciled_usd_total: string
  adjustment_standard: string
  adjustment_usd: string
  is_invoice_only: boolean
  allocations: AllocationPreviewRow[]
  warnings: string[]
}

export type CostReconciliationDateLineIn = {
  cost_date: string
  source_line_id?: string | null
  source_rate_item_id?: string | null
  input_currency?: string | null
  exchange_rate?: number | string | null
  usd_exchange_rate?: number | string | null
  reconciled_native_amount: number | string
  invoice_stage?: InvoiceStage | ''
  invoice_number?: string
  invoice_date?: string | null
  remarks?: string
}

export type CostReconciliationCreatePayload = {
  unplanned_mud_type?: string
  expected_technical?: string
  mud_invoice_total?: string
  additional_mud_sections?: Array<{ item_id: string; amount: string; expected_technical: string }>
  well_id: string
  afe_id: string
  cost_group: CostGroup
  target_kind: TargetKind
  service_id?: string | null
  consumable_category?: string
  item_kind?: string
  item_id?: string | null
  unplanned_section_id?: string | null
  hole_section_id?: string | null
  charge_category?: string
  target_budget_key?: string
  reconciliation_mode: ReconciliationMode
  allocation_method: AllocationMethod
  effective_date?: string | null
  input_currency: string
  exchange_rate?: number | string | null
  usd_exchange_rate?: number | string | null
  lump_sum_native_amount?: number | string | null
  date_lines: CostReconciliationDateLineIn[]
  invoice_stage: InvoiceStage
  proforma_reference?: string
  proforma_amount?: number | string | null
  invoice_number?: string
  invoice_date?: string | null
  linked_invoice_id?: string | null
  vendor_id?: string | null
  remarks: string
  finalize?: boolean
}

export type CostReconciliationUpdatePayload = {
  expected_revision: number
  confirm_mode_switch?: boolean
  reconciliation_mode: ReconciliationMode
  allocation_method: AllocationMethod
  effective_date?: string | null
  input_currency: string
  exchange_rate?: number | string | null
  usd_exchange_rate?: number | string | null
  lump_sum_native_amount?: number | string | null
  date_lines: CostReconciliationDateLineIn[]
  invoice_stage: InvoiceStage
  proforma_reference?: string
  proforma_amount?: number | string | null
  invoice_number?: string
  invoice_date?: string | null
  linked_invoice_id?: string | null
  vendor_id?: string | null
  remarks: string
  finalize?: boolean
}

export type CostReconciliationOverviewWellOut = {
  well_id: string
  scope: string
  currency: string
  services_adjustment: string
  consumables_adjustment: string
  total_adjustment: string
  unplanned_section_adjustment: string
  total_adjustment_usd: string
  reconciled_items_count: number
  draft_items_count: number
  finalized_items_count: number
  proforma_pending_count: number
  has_reconciliation: boolean
}

export type CostReconciliationOverviewOut = {
  wells: CostReconciliationOverviewWellOut[]
}

export type CostReconciliationBulkResult = {
  processed: number
  ids: string[]
}

export type CostReconciliationImportResponse = {
  imported: number
  created_records: number
  updated_records: number
  date_lines_imported: number
  errors: { row: number; field: string; message: string }[]
}

// ── Formatting helpers ──────────────────────────────────────────────────────

export function num(value: string | number | null | undefined): number {
  if (value === null || value === undefined || value === '') return 0
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

export function fmtMoney(value: string | number | null | undefined, currency = '', decimals = 3): string {
  const n = num(value)
  const formatted = n.toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
  return currency ? `${currency} ${formatted}` : formatted
}

export function fmtSignedMoney(value: string | number | null | undefined, currency = '', decimals = 3): string {
  const n = num(value)
  const prefix = n > 0 ? '+' : n < 0 ? '−' : ''
  const abs = Math.abs(n).toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
  return currency ? `${prefix}${currency} ${abs}` : `${prefix}${abs}`
}

export function deltaTone(value: string | number | null | undefined): 'neutral' | 'warning' | 'success' {
  const n = num(value)
  if (Math.abs(n) < 0.0005) return 'neutral'
  return n > 0 ? 'warning' : 'success'
}

function qs(params: Record<string, string | boolean | undefined | null>): string {
  const sp = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    sp.set(key, String(value))
  }
  const text = sp.toString()
  return text ? `?${text}` : ''
}

// ── REST API wrappers ───────────────────────────────────────────────────────

export const costReconciliationApi = {
  reference: () =>
    api<CostReconciliationReference>('/cost-reconciliation/reference', {
      action: 'load cost reconciliation reference data',
    }),

  workspace: (params: {
    well_id: string
    afe_id?: string | null
    scope?: string | null
    include_draft?: boolean
    include_mud_notice?: boolean
  }) =>
    api<CostReconciliationWorkspaceOut>(
      `/cost-reconciliation/workspace${qs({
        well_id: params.well_id,
        afe_id: params.afe_id || undefined,
        scope: params.scope || undefined,
        include_draft: params.include_draft ?? true,
        include_mud_notice: params.include_mud_notice ?? true,
      })}`,
      { action: 'load cost reconciliation workspace' },
    ),

  itemDates: (params: {
    well_id: string
    afe_id: string
    cost_group: CostGroup
    target_kind: TargetKind
    service_id?: string | null
    consumable_category?: string
    item_kind?: string
    item_id?: string | null
    unplanned_section_id?: string | null
    hole_section_id?: string | null
    charge_category?: string
    include_draft?: boolean
  }) =>
    api<CostReconciliationItemDatesOut>(
      `/cost-reconciliation/item-dates${qs({
        well_id: params.well_id,
        afe_id: params.afe_id,
        cost_group: params.cost_group,
        target_kind: params.target_kind,
        service_id: params.service_id || undefined,
        consumable_category: params.consumable_category || undefined,
        item_kind: params.item_kind || undefined,
        item_id: params.item_id || undefined,
        unplanned_section_id: params.unplanned_section_id || undefined,
        hole_section_id: params.hole_section_id || undefined,
        charge_category: params.charge_category || undefined,
        include_draft: params.include_draft ?? true,
      })}`,
      { action: 'load recorded daily dates for item' },
    ),

  invoices: (params: { well_id?: string; vendor_id?: string; search?: string } = {}) =>
    api<ReconInvoiceOption[]>(
      `/cost-reconciliation/invoices${qs(params)}`,
      { action: 'search verified invoices', silent: true },
    ),

  overview: (params: {
    scope?: string
    date_from?: string
    date_to?: string
    include_draft?: boolean
  } = {}) =>
    api<CostReconciliationOverviewOut>(
      `/cost-reconciliation/overview${qs(params)}`,
      { action: 'load cost reconciliation overview', silent: true },
    ),

  listEntries: (params: {
    well_id?: string
    afe_id?: string
    scope?: string
    cost_group?: string
    status?: string
    mode?: string
    invoice_stage?: string
    proforma_only?: boolean
    drift_only?: boolean
    date_from?: string
    date_to?: string
  } = {}) =>
    api<CostReconciliationOut[]>(
      `/cost-reconciliation/entries${qs(params)}`,
      { action: 'list cost reconciliations' },
    ),

  listDeleted: (well_id?: string) =>
    api<CostReconciliationOut[]>(
      `/cost-reconciliation/entries/deleted${qs({ well_id })}`,
      { action: 'list deleted cost reconciliations' },
    ),

  ledger: (params: {
    well_id?: string
    afe_id?: string
    status?: string
    date_from?: string
    date_to?: string
  } = {}) =>
    api<CostReconciliationLedgerRow[]>(
      `/cost-reconciliation/ledger${qs(params)}`,
      { action: 'load date-wise reconciliation ledger' },
    ),

  getEntry: (id: string) =>
    api<CostReconciliationOut>(`/cost-reconciliation/entries/${id}`, {
      action: 'load reconciliation details',
    }),

  preview: (payload: CostReconciliationCreatePayload & {
    exclude_reconciliation_id?: string | null
    include_draft?: boolean
  }) =>
    api<CostReconciliationPreviewOut>('/cost-reconciliation/entries/preview', {
      method: 'POST',
      body: JSON.stringify(payload),
      action: 'preview reconciliation calculation',
      silent: true,
    }),

  create: (payload: CostReconciliationCreatePayload) =>
    api<CostReconciliationOut>('/cost-reconciliation/entries', {
      method: 'POST',
      body: JSON.stringify(payload),
      action: 'save cost reconciliation',
    }),

  update: (id: string, payload: CostReconciliationUpdatePayload) =>
    api<CostReconciliationOut>(`/cost-reconciliation/entries/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
      action: 'update cost reconciliation',
    }),

  finalize: (id: string, remarks = '', expected_revision?: number) =>
    api<CostReconciliationOut>(`/cost-reconciliation/entries/${id}/finalize`, {
      method: 'POST',
      body: JSON.stringify({ remarks, expected_revision }),
      action: 'finalize cost reconciliation',
    }),

  reopen: (id: string, remarks: string, expected_revision?: number) =>
    api<CostReconciliationOut>(`/cost-reconciliation/entries/${id}/reopen`, {
      method: 'POST',
      body: JSON.stringify({ remarks, expected_revision }),
      action: 'reopen cost reconciliation',
    }),

  softDelete: (id: string) =>
    api<CostReconciliationOut>(`/cost-reconciliation/entries/${id}`, {
      method: 'DELETE',
      action: 'delete cost reconciliation',
    }),

  restore: (id: string) =>
    api<CostReconciliationOut>(`/cost-reconciliation/entries/${id}/restore`, {
      method: 'POST',
      action: 'restore cost reconciliation',
    }),

  permanentDelete: (id: string) =>
    api<void>(`/cost-reconciliation/entries/${id}/permanent`, {
      method: 'DELETE',
      action: 'permanently delete cost reconciliation',
    }),

  bulkFinalize: (ids: string[], remarks = '') =>
    api<CostReconciliationBulkResult>('/cost-reconciliation/entries/bulk-finalize', {
      method: 'POST',
      body: JSON.stringify({ ids, remarks }),
      action: 'finalize selected reconciliations',
    }),

  bulkDelete: (ids: string[], remarks = '') =>
    api<CostReconciliationBulkResult>('/cost-reconciliation/entries/bulk-delete', {
      method: 'POST',
      body: JSON.stringify({ ids, remarks }),
      action: 'delete selected reconciliations',
    }),

  bulkRestore: (ids: string[]) =>
    api<CostReconciliationBulkResult>('/cost-reconciliation/entries/bulk-restore', {
      method: 'POST',
      body: JSON.stringify({ ids }),
      action: 'restore selected reconciliations',
    }),

  bulkPermanentDelete: (ids: string[]) =>
    api<CostReconciliationBulkResult>('/cost-reconciliation/entries/bulk-permanent-delete', {
      method: 'POST',
      body: JSON.stringify({ ids }),
      action: 'permanently delete selected reconciliations',
    }),

  importRows: (rows: Record<string, unknown>[], finalize = false) =>
    api<CostReconciliationImportResponse>('/cost-reconciliation/import', {
      method: 'POST',
      body: JSON.stringify({ rows, finalize }),
      action: 'import cost reconciliations',
    }),

  exportAudit: (payload: {
    format: 'csv' | 'xlsx' | 'pdf' | 'print'
    view: string
    row_count: number
    well_id?: string | null
    afe_id?: string | null
    summary?: string
  }) =>
    api<void>('/cost-reconciliation/export-audit', {
      method: 'POST',
      body: JSON.stringify(payload),
      silent: true,
    }),
}

// ── Bulk Import Template metadata ───────────────────────────────────────────

export const COST_RECON_IMPORT_HEADERS = [
  'well_code',
  'afe_code',
  'cost_group',
  'reconciliation_mode',
  'reconciled_amount',
  'remarks',
]

export const COST_RECON_IMPORT_OPTIONAL_HEADERS = [
  'target_kind',
  'consumable_category',
  'item_code',
  'unplanned_section_code',
  'hole_section_code',
  'charge_category',
  'allocation_method',
  'effective_date',
  'cost_date',
  'input_currency',
  'exchange_rate',
  'usd_exchange_rate',
  'invoice_stage',
  'proforma_reference',
  'proforma_amount',
  'invoice_number',
  'invoice_date',
]

export const COST_RECON_IMPORT_SAMPLE: Record<string, string> = {
  well_code: 'WELL-001',
  afe_code: 'AFE-DRL-001',
  cost_group: 'Services',
  target_kind: 'service',
  consumable_category: '',
  item_code: 'SRV-001',
  unplanned_section_code: '',
  hole_section_code: '',
  charge_category: '',
  reconciliation_mode: 'lump_sum',
  allocation_method: 'proportional',
  effective_date: '2026-12-01',
  cost_date: '',
  input_currency: 'USD',
  exchange_rate: '1.000',
  usd_exchange_rate: '1.000',
  reconciled_amount: '50155.000',
  invoice_stage: 'actual_invoice',
  proforma_reference: 'PF-2026-014',
  proforma_amount: '50000.000',
  invoice_number: 'INV-2026-0881',
  invoice_date: '2026-12-01',
  remarks: 'Final verified vendor invoice true-up (note: Mud Chemicals belong in Mud Cost Analysis)',
}
