// Wellbore path register: typed API helpers for the enhanced drilling-path
// screens (Add Main Hole, Initiate Sidetrack, Record Advance, rig handovers
// and per-path casing-policy history).
//
// Every write runs server-side behind workspace rollout switches. The typed
// helpers preserve stable server error codes for the local register coordinator;
// reads are only launched after the settings-first decision succeeds.

import { api, body } from './api'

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
  work_kind?: 'new_hole' | 'reaming' | 'enlargement' | 'trip' | 'repeat_pass' | 'other'
  effective_from?: string | null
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
  evidence: string
  source: string
  supersedes_id: string | null
}

export type MeterageRollup = {
  well_id: string
  well_code?: string
  total_verified_new_hole_m?: string
  by_path?: Array<{ path_id: string; path_code?: string; verified_new_hole_m: string }>
  [key: string]: unknown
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
  distinct_wells_in_scope: number | null
}

// --------------------------------------------------------------------------- #
// Reads (gated by enhanced_reporting server-side)
// --------------------------------------------------------------------------- #

const rolloutInFlight = new Map<string, Promise<RolloutSetting>>()
export function getRollout(workspaceKey = 'current'): Promise<RolloutSetting> {
  const existing = rolloutInFlight.get(workspaceKey)
  if (existing) return existing
  const request = api<RolloutSetting>('/rig-well/rollout', { silent: true })
    .finally(() => { if (rolloutInFlight.get(workspaceKey) === request) rolloutInFlight.delete(workspaceKey) })
  rolloutInFlight.set(workspaceKey, request)
  return request
}

export async function setRollout(
  data: { enhanced_writes: boolean; enhanced_reporting: boolean; expected_updated_at: string | null },
  workspaceKey = 'current',
): Promise<RolloutSetting> {
  const request = api<RolloutSetting>('/rig-well/rollout', { method: 'PUT', body: body(data), silent: true })
  rolloutInFlight.set(workspaceKey, request)
  try {
    return await request
  } finally {
    if (rolloutInFlight.get(workspaceKey) === request) rolloutInFlight.delete(workspaceKey)
  }
}

export function getPathTree(wellId: string): Promise<PathTree> {
  return api<PathTree>(`/rig-well/wells/${wellId}/paths`, { silent: true })
}

export function getMeterage(wellId: string, params?: { period_from?: string; period_to?: string; as_of?: string }): Promise<MeterageRollup> {
  const query = params
    ? '?' + Object.entries(params).filter(([, value]) => value).map(([key, value]) => `${key}=${encodeURIComponent(String(value))}`).join('&')
    : ''
  return api<MeterageRollup>(`/rig-well/wells/${wellId}/meterage${query}`, { silent: true })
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

export function recordAdvance(wellId: string, data: IntervalCreateInput): Promise<DrilledInterval> {
  return api<DrilledInterval>(`/rig-well/wells/${wellId}/intervals`, { method: 'POST', body: body(data), silent: true })
}

export function verifyInterval(
  wellId: string,
  intervalId: string,
  data: { state: 'verified' | 'rejected'; reason: string },
): Promise<DrilledInterval> {
  return api<DrilledInterval>(`/rig-well/wells/${wellId}/intervals/${intervalId}/verify`, { method: 'POST', body: body(data), silent: true })
}

export function withdrawInterval(wellId: string, intervalId: string, reason: string): Promise<DrilledInterval> {
  return api<DrilledInterval>(`/rig-well/wells/${wellId}/intervals/${intervalId}/withdraw`, { method: 'POST', body: body({ reason }), silent: true })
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
export function isRolloutGate(error: unknown): boolean {
  return error instanceof Error && 'code' in error
    && ((error as { code?: string }).code === 'WELLBORE_WRITES_DISABLED'
      || (error as { code?: string }).code === 'WELLBORE_REPORTING_DISABLED')
}
