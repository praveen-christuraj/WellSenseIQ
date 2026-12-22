import type { Afe, CurrencyTotal } from './afe'
import { ApiError, api, body } from './api'
import type { PathTree } from './drillingPaths'
import { formatBusinessDecimal } from './precision'

export type FundingKind = 'original' | 'supplementary' | 'replacement'
export type FundingApproval = 'pending' | 'approved' | 'revoked' | 'stale'
export type FundingMode = 'legacy_unassigned' | 'separate' | 'shared'
export type FundingAssignment = {
  path_id: string
  path_code: string
  hole_section_ids: string[]
  section_instance_ids: string[]
  scope_id: string | null
  source: string
  created_at: string | null
  updated_at: string | null
  created_by: string | null
  funding_kind: FundingKind
  approval: FundingApproval
  approved_at: string | null
  approved_by: string
  coverage_from: string | null
  coverage_to: string | null
  assignments: { id: string; section_instance_id: string | null; predecessor_assignment_id: string | null }[]
}
export type FundingInput = Pick<FundingAssignment, 'path_id' | 'funding_kind' | 'coverage_from' | 'coverage_to'> & {
  section_instance_ids: string[] | null
  predecessor_assignment_id: string | null
}
export type FundingAward = {
  afe_id: string
  afe_code: string
  funding_kind: FundingKind
  coverage_mode: FundingMode
  approval_revision: string | null
  estimate_saved_at: string | null
  sow_revision: number | null
  currency: string
  amount: string
  assignments: FundingAssignment[]
}
export type FundingSnapshot = {
  well_id: string
  configuration_scope: Afe['configuration_scope']
  cost_date: string
  awards: FundingAward[]
  totals_by_currency: CurrencyTotal[]
  unresolved_afe_ids: string[]
}

export const FUNDING_KIND_LABEL: Record<FundingKind, string> = {
  original: 'Original', supplementary: 'Supplementary', replacement: 'Replacement',
}
export const FUNDING_MODE_LABEL: Record<FundingMode, string> = {
  legacy_unassigned: 'Legacy · no path assigned', separate: 'Separate · one path', shared: 'Shared · multiple paths',
}
export const FUNDING_KIND_HELP: Record<FundingKind, string> = {
  original: 'Original funding has no predecessor. Approved original awards may not overlap on the same coverage.',
  supplementary: 'Adds funding alongside the prior award, rather than replacing it.',
  replacement: 'Takes the place of the prior award while effective. Stage every path with exactly the predecessor’s coverage before approval.',
}

export function canEditFunding(afe: Afe, canEstimate: boolean) {
  return canEstimate && !afe.is_deleted && afe.status === 'draft' && afe.configuration_scope === 'drilling'
}

export function fundingAmountText(amount: string, currency: string) {
  return `${currency} ${formatBusinessDecimal(amount)}`
}

export function isFundingDate(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith('0000-')) return false
  const parsed = new Date(`${value}T00:00:00Z`)
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value
}

export const listFundingAssignments = (afeId: string, signal?: AbortSignal, silent = false) =>
  api<FundingAssignment[]>(`/afe/afes/${encodeURIComponent(afeId)}/path-assignments`, { signal, silent, action: 'Load AFE funding coverage' })

export const stageFundingAssignment = (afeId: string, input: FundingInput) =>
  api<FundingAssignment[]>(`/afe/afes/${encodeURIComponent(afeId)}/path-assignments`, {
    method: 'POST', body: body(input), action: 'Stage AFE funding coverage',
  })

export const removeFundingAssignment = (afeId: string, pathId: string) =>
  api<FundingAssignment[]>(`/afe/afes/${encodeURIComponent(afeId)}/path-assignments/${encodeURIComponent(pathId)}`, {
    method: 'DELETE', action: 'Remove AFE funding coverage',
  })

export const readDatedFunding = (afe: Pick<Afe, 'well_id' | 'configuration_scope'>, date: string, signal?: AbortSignal) => {
  const params = new URLSearchParams({ well_id: afe.well_id, configuration_scope: afe.configuration_scope, cost_date: date })
  return api<FundingSnapshot>(`/afe/funding?${params}`, { signal, action: 'Load dated AFE funding' })
}

// AFE coverage writes are not engineering writes. Only the read-only path lookup
// depends on Wellbore reporting and rig-well:read; never require the writes switch.
export async function readFundingPathTree(wellId: string, signal: AbortSignal) {
  const { enhanced_reporting } = await api<{ enhanced_reporting: boolean }>('/rig-well/rollout', { signal, silent: true, action: 'Check path lookup availability' })
  if (!enhanced_reporting || signal.aborted) return null
  try {
    return await api<PathTree>(`/rig-well/wells/${encodeURIComponent(wellId)}/paths`, { signal, silent: true, action: 'Load funding path choices' })
  } catch (error) {
    if (error instanceof ApiError && error.code === 'WELLBORE_REPORTING_DISABLED') return null
    throw error
  }
}

export type FundingPredecessor = { afe: Afe; coverage: FundingAssignment[]; referenceId: string }
export async function readFundingPredecessors(afe: Afe, rows: readonly Afe[], signal: AbortSignal): Promise<FundingPredecessor[]> {
  // A single dated snapshot omits valid scheduled, expired and superseded awards.
  // Read coverage for signed candidates within this scope; the server still validates the chain and dates.
  const candidates = rows.filter(row => row.id !== afe.id && !row.is_deleted && row.status === 'approval'
    && row.well_id === afe.well_id && row.configuration_scope === afe.configuration_scope)
  const groups = await Promise.all(candidates.map(async predecessor => {
    try {
      const coverage = await listFundingAssignments(predecessor.id, signal, true)
      const referenceId = coverage[0]?.assignments[0]?.id
      return referenceId && coverage.every(row => row.approval === 'approved') ? { afe: predecessor, coverage, referenceId } : null
    } catch (error) {
      // A candidate may disappear between loading the register and opening the form.
      if (error instanceof ApiError && error.status === 404) return null
      throw error
    }
  }))
  return groups.filter(group => group !== null).sort((a, b) => a.afe.afe_code.localeCompare(b.afe.afe_code))
}
