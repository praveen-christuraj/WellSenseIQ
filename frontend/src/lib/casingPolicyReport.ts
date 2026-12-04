// Casing & completion policy comparison (Phase D). The API computes every figure
// with Decimal and returns it as a string. A null figure means the caller cannot
// read that source (AFE or daily cost), never zero.
import { api, body } from './api'

export type CasingPolicyScope = 'drilling' | 'completion'

export type CurrencyAmount = { currency: string; amount: string }

export type CasingPolicySummary = {
  policy_id: string | null
  policy_code: string
  policy_name: string
  well_count: number
  rig_count: number
  planned_days: string
  actual_days: string | null
  days_variance: string | null
  average_actual_days: string | null
  planned_amounts: CurrencyAmount[] | null
  actual_amounts: CurrencyAmount[] | null
  raw_actual_amounts?: CurrencyAmount[] | null
  reconciled_amounts?: CurrencyAmount[] | null
  reconciliation_adjustment_amounts?: CurrencyAmount[] | null
  // Of which: LIH and unplanned-section cost. Both are already inside actual_amounts.
  lih_amounts: CurrencyAmount[] | null
  unplanned_amounts: CurrencyAmount[] | null
  variance_amounts: CurrencyAmount[] | null
  utilisation_pct: string | null
  cost_pending: boolean
}

export type CasingPolicyWell = {
  well_id: string
  well_code: string
  well_name: string
  rig_id: string
  rig_name: string
  block_name: string
  well_status: string
  policy_id: string | null
  policy_code: string
  policy_name: string
  planned_days: string
  configured_planned_days: string
  adjusted_planned_days: string | null
  actual_days: string | null
  days_variance: string | null
  planned_amounts: CurrencyAmount[] | null
  actual_amounts: CurrencyAmount[] | null
  raw_actual_amounts?: CurrencyAmount[] | null
  reconciled_amounts?: CurrencyAmount[] | null
  reconciliation_adjustment_amounts?: CurrencyAmount[] | null
  // Of which: LIH and unplanned-section cost. Both are already inside actual_amounts.
  lih_amounts: CurrencyAmount[] | null
  unplanned_amounts: CurrencyAmount[] | null
  variance_amounts: CurrencyAmount[] | null
  utilisation_pct: string | null
  cost_pending: boolean
  first_cost_date: string | null
  last_cost_date: string | null
}

export type CasingPolicyComparison = {
  scope: CasingPolicyScope
  date_from: string | null
  date_to: string | null
  include_draft: boolean
  policies: CasingPolicySummary[]
  wells: CasingPolicyWell[]
}

export function getCasingPolicyComparison(params: {
  scope: CasingPolicyScope
  from?: string
  to?: string
  include_draft?: boolean
}) {
  const q = new URLSearchParams({ scope: params.scope })
  if (params.from) q.set('from', params.from)
  if (params.to) q.set('to', params.to)
  q.set('include_draft', String(params.include_draft ?? true))
  return api<CasingPolicyComparison>(`/reports/casing-policy-comparison?${q.toString()}`)
}

export function auditCasingPolicyExport(
  scope: CasingPolicyScope,
  format: 'csv' | 'xlsx' | 'pdf',
  record_count: number,
  include_draft: boolean,
) {
  return api<void>('/reports/casing-policy-comparison/export-audit', {
    method: 'POST',
    body: body({ scope, format, record_count, include_draft }),
    action: 'Audit casing policy comparison export',
  })
}
