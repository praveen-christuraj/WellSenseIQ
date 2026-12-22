// Wellbore path register: typed API helpers for the enhanced drilling-path
// screens (Add Main Hole, Initiate Sidetrack, Record Advance, rig handovers
// and per-path casing-policy history).
//
// Every write runs server-side behind workspace rollout switches. The typed
// helpers preserve stable server error codes for the local register coordinator;
// reads are only launched after the settings-first decision succeeds.

import { api, body } from './api'

export type DepthUnit = 'm' | 'ft'
export type WorkKind = 'new_hole' | 'reaming' | 'enlargement' | 'trip' | 'repeat_pass' | 'other'

// --------------------------------------------------------------------------- #
// Types mirroring backend/app/schemas/drilling_paths.py and the path_tree out
// --------------------------------------------------------------------------- #

export type PathType = 'PH' | 'MH' | 'ST'
export type PathStatus = 'planned' | 'field_decision' | 'active' | 'suspended' | 'completed' | 'abandoned' | 'cancelled'
export type ExecutionState = 'planned' | 'started' | 'completed' | 'abandoned' | 'cancelled'
export type EvidenceState = 'pending' | 'verified' | 'rejected'

export type WellPath = {
  id: string
  well_id: string
  path_type: PathType
  path_number: number
  path_code: string
  programme_order: number
  origin: string
  parent_path_id: string | null
  decision_at: string | null
  decision_reason: string
  status: PathStatus
  revision: number
  planned_td_m: string | null
  planned_td_input: string | null
  planned_td_unit: string
  actual_td_m: string | null
  plan_adjustment_id: string | null
  remarks: string
  section_instance_count: number
}

export type SectionInstance = {
  id: string
  well_id: string
  path_id: string
  wb_number: number
  wb_code: string
  hole_section_id: string
  origin: string
  execution_state: ExecutionState
  verified_start_at: string | null
  verified_finish_at: string | null
  actual_md_from_m: string | null
  actual_md_to_m: string | null
  evidence_state: EvidenceState
  original_planned_from_m: string | null
  original_planned_to_m: string | null
  revision: number
  remarks: string
}

export type PathTree = {
  well_id: string
  well_code: string
  enhanced_writes: boolean
  paths: WellPath[]
  sections: SectionInstance[]
}

export type PathCreateInput = {
  path_type: 'PH' | 'MH'
  origin?: 'original' | 'added_by_revision'
  plan_adjustment_id?: string | null
  planned_td?: number | string | null
  planned_td_unit?: 'm' | 'ft'
  remarks?: string
  programme_order?: number | null
}

export type SidetrackCreateInput = {
  decision_at: string
  reason: string
  evidence: string
  kickoff_md: number | string
  kickoff_unit?: 'm' | 'ft'
  kickoff_tvd?: number | string | null
  depth_reference?: string
  incident_depth?: number | string | null
  incident_description?: string
  survey_tie_in_ref?: string
  parent_section_instance_id?: string | null
  proposed_td?: number | string | null
  proposed_td_unit?: 'm' | 'ft'
  programme_order?: number | null
  remarks?: string
}

export type IntervalCreateInput = {
  path_id: string
  section_instance_id?: string | null
  from_md: number | string
  to_md: number | string
  input_unit?: 'm' | 'ft'
  from_unit?: 'm' | 'ft' | null
  to_unit?: 'm' | 'ft' | null
  datum?: string
  work_kind?: WorkKind
  effective_from?: string | null
  effective_to?: string | null
  wat_report_date?: string | null
  evidence?: string
  source?: string
}

export type DrilledInterval = {
  id: string
  path_id: string | null
  section_instance_id: string | null
  from_md_m: string
  to_md_m: string
  from_md_input: string | null
  to_md_input: string | null
  input_unit: string
  from_input_unit: string | null
  to_input_unit: string | null
  superseded_at: string | null
  withdrawn_at: string | null
  effective: boolean
  datum: string
  work_kind: string
  verification_state: string
  wat_report_date: string | null
  effective_from: string
  effective_to?: string | null
  verified_at?: string | null
  evidence: string
  source: string
  supersedes_id: string | null
}

type MeterageMeasures = {
  original_planned_new_m: string
  revised_planned_new_m: string
  first_authorized_target_m: string | null
  actual_new_m: string
  enlargement_m: string
  other_work_m: string
  variance_vs_revised_m: string
  remaining_m: string
  out_of_plan_m: string
}

export type PathMeterage = MeterageMeasures & {
  path_id: string
  path_code: string
  planned_td_m: string | null
  actual_td_m: string | null
  work_in_period_new_m: string | null
  missing_boundary_split: boolean
  unresolved_datum_intervals?: number
  unresolved_kickoff?: boolean
}

export type MeterageRollup = MeterageMeasures & {
  well_id: string
  well_code: string
  first_authorized_unknown_paths: number
  pending_evidence_count: number
  as_of?: string | null
  period_from: string | null
  period_to: string | null
  paths: PathMeterage[]
}

export type IntervalDecision = 'verify' | 'reject' | 'correct' | 'withdraw'
export type IntervalWriteResult = { id: string; verification_state: string; supersedes_id?: string | null }

export function intervalDecisions(interval: DrilledInterval, intervals: DrilledInterval[], correctionPathOpen: boolean): IntervalDecision[] {
  if (interval.withdrawn_at || interval.superseded_at) return []
  if (interval.verification_state === 'pending') {
    const predecessor = intervals.find(row => row.id === interval.supersedes_id)
    const canVerify = !interval.supersedes_id || (predecessor?.effective && !predecessor.withdrawn_at)
    return [...(canVerify ? ['verify' as const] : []), 'reject', 'withdraw']
  }
  if (correctionPathOpen && interval.effective && interval.verification_state === 'verified'
    && !intervals.some(row => row.supersedes_id === interval.id && row.verification_state === 'pending' && !row.withdrawn_at)) return ['correct']
  return []
}

export function depthCorrection(value: string, unit: DepthUnit, previousValue: string) {
  // If the operator only changes the unit, omit the bound. The server keeps its exact raw value and unit.
  return value.trim() === previousValue.trim() ? undefined : { value: value.trim(), unit }
}

/** The configuration API takes a single unit with depth inputs at three places. */
export function convertPlanDepthUnit(value: string, from: DepthUnit, to: DepthUnit): string | null {
  const raw = value.trim()
  if (!raw || from === to) return value
  const match = /^(\d*)(?:\.(\d{0,3}))?$/.exec(raw)
  if (!match || (!match[1] && !match[2])) return null
  const thousandths = BigInt(match[1] || '0') * 1000n + BigInt((match[2] ?? '').padEnd(3, '0'))
  // Exact international foot, 0.3048 = 381 / 1250. Never round to fit.
  const [numerator, denominator] = from === 'ft' ? [381n, 1250n] : [1250n, 381n]
  const scaled = thousandths * numerator
  if (scaled % denominator !== 0n) return null
  const units = scaled / denominator
  return `${units / 1000n}.${String(units % 1000n).padStart(3, '0')}`
}

export type RigAssignment = {
  id: string
  well_id: string
  rig_id: string
  rig_code: string
  rig_name: string
  scope: string
  path_id: string | null
  effective_from: string
  effective_to: string | null
  source: string
  verification: string
  reason: string
  actor: string
  revision: number
  created_at: string | null
}

export type PathPolicyRow = {
  id: string
  path_id: string
  policy_id: string
  inherited: boolean
  effective_from: string
  effective_to: string | null
  approval: string
  reason: string
  policy_code_snapshot: string
  policy_name_snapshot: string
  revision: number
}

export type RolloutSetting = {
  organization_id: string
  enhanced_writes: boolean
  enhanced_reporting: boolean
  can_manage_rollout: boolean
  updated_by: string
  updated_at: string | null
}

export type WellboreMode = 'disabled' | 'read-only' | 'management-enabled' | 'review-settings'
export function wellboreMode(setting: RolloutSetting): WellboreMode {
  if (!setting.enhanced_reporting && setting.enhanced_writes) return 'review-settings'
  if (!setting.enhanced_reporting) return 'disabled'
  return setting.enhanced_writes ? 'management-enabled' : 'read-only'
}


export type AnnualWbCounts = {
  year: number
  wells_spudded: number
  wells_worked: number
  wells_drilling_completed: number
  occurrences_started: number
  occurrences_finished: number
  wb_outcomes: { completed: number; abandoned: number; cancelled: number; other: number }
  path_starts_by_type: { PH: number; MH: number; ST: number }
  st_decisions: number
  wells_with_st_decisions?: number
  completion_spuds?: number
  completion_finishes?: number
  unresolved_milestone_wells?: number
  distinct_wells_in_scope: number | null
}

// --------------------------------------------------------------------------- #
// Reads (gated by enhanced_reporting server-side)
// --------------------------------------------------------------------------- #

export const WELLBORE_REPORTING_OFF = 'Wellbore reporting is off for this workspace. A workspace owner can enable it under Rig & Well Management → Wellbore Settings.'
export const WELLBORE_READ_ONLY = 'You can view wellbore records. Management is off for this workspace.'
export const WELLBORE_MODE_CHANGED = 'wellbore-mode-changed'
export const rolloutSessionKey = (user: { id: string; organization_slug: string } | null) =>
  user ? JSON.stringify([user.organization_slug, user.id]) : ''
export const wellboreManagementEnabled = (setting: RolloutSetting | null) =>
  Boolean(setting?.enhanced_reporting && setting.enhanced_writes)
export const canProposeMainHole = (tree: PathTree | null) => Boolean(tree?.enhanced_writes
  && tree.paths.some(path => path.path_type === 'PH' && path.status === 'active')
  && !tree.paths.some(path => path.path_type === 'MH'))

/** Resource keys are valid only inside this generation. Rejected reads can be retried explicitly. */
export class WellboreReads {
  private generation = 0
  private requests = new Map<string, Promise<unknown>>()

  reset() { this.generation += 1; this.requests.clear(); return this.generation }
  get current() { return this.generation }
  isCurrent(generation: number) { return generation === this.generation }

  read<T>(key: string, fetch: () => Promise<T>): Promise<T> {
    const existing = this.requests.get(key) as Promise<T> | undefined
    if (existing) return existing
    const request = fetch().catch(error => {
      if (this.requests.get(key) === request) this.requests.delete(key)
      throw error
    })
    this.requests.set(key, request)
    return request
  }
}

const rolloutInFlight = new Map<string, Promise<RolloutSetting>>()
export function getRollout(sessionKey = 'current', fresh = false): Promise<RolloutSetting> {
  const existing = rolloutInFlight.get(sessionKey)
  if (existing && !fresh) return existing
  const request = api<RolloutSetting>('/rig-well/rollout', { silent: true })
    .finally(() => { if (rolloutInFlight.get(sessionKey) === request) rolloutInFlight.delete(sessionKey) })
  rolloutInFlight.set(sessionKey, request)
  return request
}

export async function setRollout(
  data: { enhanced_writes: boolean; enhanced_reporting: boolean; expected_updated_at: string | null },
  sessionKey = 'current',
): Promise<RolloutSetting> {
  const saved = await api<RolloutSetting>('/rig-well/rollout', { method: 'PUT', body: body(data), silent: true })
  rolloutInFlight.delete(sessionKey)
  window.dispatchEvent(new CustomEvent(WELLBORE_MODE_CHANGED, { detail: sessionKey }))
  return saved
}

export function getPathTree(wellId: string): Promise<PathTree> {
  return api<PathTree>(`/rig-well/wells/${wellId}/paths`, { silent: true })
}

export function getMeterage(wellId: string, params?: { period_from?: string; period_to?: string; as_of?: string }): Promise<MeterageRollup> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params ?? {})) if (value) query.set(key, value)
  return api<MeterageRollup>(`/rig-well/wells/${wellId}/meterage${query.size ? `?${query}` : ''}`, { silent: true })
}

export function listIntervals(wellId: string): Promise<DrilledInterval[]> {
  return api<DrilledInterval[]>(`/rig-well/wells/${wellId}/intervals`, { silent: true })
}

export function getAnnualWbCounts(year: number): Promise<AnnualWbCounts> {
  return api<AnnualWbCounts>(`/rig-well/wellbore-annual?year=${year}`, { silent: true })
}

// --------------------------------------------------------------------------- #
// Writes (gated by enhanced_writes server-side)
// --------------------------------------------------------------------------- #

export function createPath(wellId: string, data: PathCreateInput): Promise<WellPath> {
  return api<WellPath>(`/rig-well/wells/${wellId}/paths`, { method: 'POST', body: body(data), silent: true })
}

export function initiateSidetrack(wellId: string, parentId: string, data: SidetrackCreateInput): Promise<WellPath> {
  return api<WellPath>(`/rig-well/wells/${wellId}/paths/${parentId}/sidetracks`, { method: 'POST', body: body(data), silent: true })
}

export function transitionPath(
  wellId: string,
  pathId: string,
  data: { status: string; reason?: string; effective_at?: string | null; expected_revision?: number | null },
): Promise<WellPath> {
  return api<WellPath>(`/rig-well/wells/${wellId}/paths/${pathId}/transition`, { method: 'POST', body: body(data), silent: true })
}

export function recordAdvance(wellId: string, data: IntervalCreateInput): Promise<IntervalWriteResult> {
  return api<IntervalWriteResult>(`/rig-well/wells/${wellId}/intervals`, { method: 'POST', body: body(data), silent: true })
}

export function verifyInterval(
  wellId: string,
  intervalId: string,
  data: { state: 'verified' | 'rejected'; reason: string },
): Promise<IntervalWriteResult> {
  return api<IntervalWriteResult>(`/rig-well/wells/${wellId}/intervals/${intervalId}/verify`, { method: 'POST', body: body(data), silent: true })
}

export function correctInterval(
  wellId: string,
  intervalId: string,
  data: { reason: string; evidence?: string; from_md?: string; to_md?: string; from_unit?: DepthUnit; to_unit?: DepthUnit },
): Promise<IntervalWriteResult> {
  return api<IntervalWriteResult>(`/rig-well/wells/${wellId}/intervals/${intervalId}/correct`, { method: 'POST', body: body(data), silent: true })
}

export function withdrawInterval(wellId: string, intervalId: string, reason: string): Promise<IntervalWriteResult> {
  return api<IntervalWriteResult>(`/rig-well/wells/${wellId}/intervals/${intervalId}/withdraw`, { method: 'POST', body: body({ reason }), silent: true })
}

// --------------------------------------------------------------------------- #
// Rig handovers and per-path casing-policy history (F23 / section 03)
// --------------------------------------------------------------------------- #

export function listRigAssignments(wellId: string, at?: string): Promise<{ assignments: RigAssignment[]; resolved_at: string | null }> {
  const query = at ? `?at=${encodeURIComponent(at)}` : ''
  return api<{ assignments: RigAssignment[]; resolved_at: string | null }>(`/rig-well/wells/${wellId}/rig-assignments${query}`, { silent: true })
}

export function createRigAssignment(
  wellId: string,
  data: { rig_id: string; scope?: string; path_id?: string | null; effective_from: string; reason: string },
): Promise<RigAssignment> {
  return api<RigAssignment>(`/rig-well/wells/${wellId}/rig-assignments`, { method: 'POST', body: body(data), silent: true })
}

export function closeRigAssignment(
  wellId: string,
  assignmentId: string,
  data: { effective_to: string; reason: string; confirm_dependencies?: boolean },
): Promise<RigAssignment> {
  return api<RigAssignment>(`/rig-well/wells/${wellId}/rig-assignments/${assignmentId}/close`, { method: 'POST', body: body(data), silent: true })
}

export function listPolicyHistory(
  wellId: string,
  params?: { path_id?: string; at?: string },
): Promise<{ policy_history: PathPolicyRow[]; well_policy_id: string | null; resolved_at: string | null }> {
  const query = params
    ? '?' + Object.entries(params).filter(([, value]) => value).map(([key, value]) => `${key}=${encodeURIComponent(String(value))}`).join('&')
    : ''
  return api<{ policy_history: PathPolicyRow[]; well_policy_id: string | null; resolved_at: string | null }>(
    `/rig-well/wells/${wellId}/policy-history${query}`, { silent: true },
  )
}

export function setPathPolicy(
  wellId: string,
  pathId: string,
  data: { policy_id: string; effective_from: string; reason?: string; expected_revision?: number | null },
): Promise<PathPolicyRow> {
  return api<PathPolicyRow>(`/rig-well/wells/${wellId}/paths/${pathId}/policy`, { method: 'POST', body: body(data), silent: true })
}

export function resolvePolicyAt(wellId: string, pathId: string, at: string): Promise<PathPolicyRow & { source?: string }> {
  return api<PathPolicyRow & { source?: string }>(
    `/rig-well/wells/${wellId}/paths/${pathId}/policy-at?at=${encodeURIComponent(at)}`, { silent: true },
  )
}

/** Stable API categories drive behavior; legacy text is deliberately not inspected. */
export function isReportingDisabled(error: unknown): boolean {
  return (error as { code?: string } | null)?.code === 'WELLBORE_REPORTING_DISABLED'
}

export function isRolloutGate(error: unknown): boolean {
  return isReportingDisabled(error) || (error as { code?: string } | null)?.code === 'WELLBORE_WRITES_DISABLED'
}
