import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import type { ColDef } from 'ag-grid-community'
import {
  AddRounded, AltRouteRounded, HistoryRounded, PlayArrowRounded, SwapHorizRounded, TuneRounded,
} from '@mui/icons-material'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, FormControl,
  IconButton, InputLabel, MenuItem, Select, Tab, Tabs, TextField, Typography,
} from '@mui/material'
import { ErrorMessage, FormDialog, PanelDialog, Tag } from './Common'
import { DataTable } from './DataTable'
import { useAuth } from '../context/AuthContext'
import { api, reportApiError } from '../lib/api'
import {
  canProposeMainHole, correctInterval, createRigAssignment, closeRigAssignment, depthCorrection,
  getMeterage, getRollout, getPathTree, initiateSidetrack, intervalDecisions, isReportingDisabled,
  isRolloutGate, listIntervals, listPolicyHistory, listRigAssignments, recordAdvance, rolloutSessionKey,
  setPathPolicy, transitionPath, verifyInterval, withdrawInterval, wellboreManagementEnabled,
  WELLBORE_MODE_CHANGED, WELLBORE_READ_ONLY, WELLBORE_REPORTING_OFF, WellboreReads,
  type DepthUnit, type DrilledInterval, type IntervalDecision, type MeterageRollup, type PathPolicyRow,
  type PathTree, type RigAssignment, type RolloutSetting, type SectionInstance, type WellPath,
} from '../lib/drillingPaths'
import type { MasterDataRecord } from '../lib/masterData'
import type { Rig } from '../lib/rigWell'
import { formatWatDateTime } from '../lib/time'

type Props = {
  open: boolean
  well: { id: string; code: string; name: string; scopeEligible: boolean; engineeringReady: boolean; conventionalPlanTdM?: string | number | null } | null
  onClose: () => void
  onChanged?: () => void
  onOpenSettings?: (tab: number) => void
  onAddMainHoleRevision?: () => void
  onConfigureInitialPaths?: () => void
  initialTab?: number
}

type Action =
  | { kind: 'sidetrack'; parent: WellPath }
  | { kind: 'advance'; path: WellPath }
  | { kind: 'interval'; interval: DrilledInterval; decision: IntervalDecision }
  | { kind: 'transition'; path: WellPath }
  | { kind: 'rig-open' }
  | { kind: 'rig-close'; assignment: RigAssignment }
  | { kind: 'policy-set'; path: WellPath }
  | null

const PATH_TONE: Record<string, 'info' | 'success' | 'warning' | 'neutral'> = {
  planned: 'neutral', field_decision: 'warning', active: 'success', suspended: 'warning',
  completed: 'info', abandoned: 'warning', cancelled: 'neutral',
}

const TRANSITIONS: Record<string, string[]> = {
  planned: ['active', 'cancelled'], field_decision: ['active', 'cancelled'],
  active: ['suspended', 'completed', 'abandoned'], suspended: ['active', 'completed', 'abandoned'],
}
const TRANSITION_TARGETS = ['active', 'suspended', 'completed', 'abandoned', 'cancelled'] as const

function num(value: string): number | null {
  const parsed = Number(value)
  return value.trim() !== '' && Number.isFinite(parsed) ? parsed : null
}

const watInput = (value: string) => value ? `${value}${value.length === 16 ? ':00' : ''}+01:00` : null

/** One wellbore register dialog: paths, advances, rig handovers, policy history. */
export default function WellPathsDialog({ open, well, onClose, onChanged, onOpenSettings, onAddMainHoleRevision, onConfigureInitialPaths, initialTab = 0 }: Props) {
  const { can, user } = useAuth()
  const canPaths = can('rig-well:paths')
  const canUpdateWell = can('rig-well:update')
  const canVerify = can('rig-well:verify')
  const canPlanAdjust = can('rig-well:plan-adjust')
  const canRead = can('rig-well:read')
  const sessionKey = rolloutSessionKey(user)
  const wellId = well?.id
  const tabId = useId()
  const [tab, setTab] = useState(initialTab)
  const visibleTab = useRef(initialTab)
  const [tree, setTree] = useState<PathTree | null>(null)
  const [intervals, setIntervals] = useState<DrilledInterval[]>([])
  const [assignments, setAssignments] = useState<RigAssignment[]>([])
  const [policies, setPolicies] = useState<PathPolicyRow[]>([])
  const [rigs, setRigs] = useState<Rig[]>([])
  const [policyOptions, setPolicyOptions] = useState<MasterDataRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [treeError, setTreeError] = useState('')
  const [rollout, setRollout] = useState<RolloutSetting | null>(null)
  const [settingsSyncBlocked, setSettingsSyncBlocked] = useState(false)
  const currentTree = Boolean(canRead && tree && tree.well_id === wellId && rollout?.enhanced_reporting && !settingsSyncBlocked)
  const managementAvailable = !loading && currentTree && wellboreManagementEnabled(rollout) && Boolean(tree?.enhanced_writes) && well?.scopeEligible === true
  const canManage = managementAvailable && canPaths
  const canVerifyAdvances = managementAvailable && canVerify
  const canRecordAdvances = canVerifyAdvances && Boolean(well?.engineeringReady)
  const canChangePaths = managementAvailable && canUpdateWell
  const activeTree = currentTree ? tree : null
  const [action, setAction] = useState<Action>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const [selectedIntervalId, setSelectedIntervalId] = useState('')
  const evidenceDetail = useRef<HTMLDivElement>(null)
  const [evidencePath, setEvidencePath] = useState('')
  const [meterage, setMeterage] = useState<MeterageRollup | null>(null)
  const [periodFrom, setPeriodFrom] = useState('')
  const [periodTo, setPeriodTo] = useState('')
  const [meterageCutoff, setMeterageCutoff] = useState('')
  const period = useRef({ from: '', to: '', asOf: '' })
  const reads = useRef(new WellboreReads()).current
  const viewRequest = useRef(0)
  const readActionOwner = useRef(0)
  const writing = useRef(false)
  const [outcomeNeedsReview, setOutcomeNeedsReview] = useState(false)
  const [outcomeReviewed, setOutcomeReviewed] = useState(false)
  const [reconcileReady, setReconcileReady] = useState(false)

  // Add Main Hole / Add Pilot Hole form
  // Sidetrack form
  const [stAt, setStAt] = useState('')
  const [stReason, setStReason] = useState('')
  const [stEvidence, setStEvidence] = useState('')
  const [stKickoff, setStKickoff] = useState('')
  const [stKickoffUnit, setStKickoffUnit] = useState<'m' | 'ft'>('m')
  const [stParentInstance, setStParentInstance] = useState('')
  const [stProposedTd, setStProposedTd] = useState('')
  const [stIncident, setStIncident] = useState('')
  const [stIncidentDepth, setStIncidentDepth] = useState('')
  // Record advance form
  const [advFrom, setAdvFrom] = useState('')
  const [advTo, setAdvTo] = useState('')
  const [advUnit, setAdvUnit] = useState<'m' | 'ft'>('m')
  const [advKind, setAdvKind] = useState<'new_hole' | 'reaming' | 'enlargement' | 'trip' | 'repeat_pass' | 'other'>('new_hole')
  const [advEvidence, setAdvEvidence] = useState('')
  const [advSection, setAdvSection] = useState('')
  const [advEffective, setAdvEffective] = useState('')
  const [advEnd, setAdvEnd] = useState('')
  const [advReportDate, setAdvReportDate] = useState('')
  const [intervalReason, setIntervalReason] = useState('')
  const [correction, setCorrection] = useState({ from: '', to: '', fromUnit: 'm' as DepthUnit, toUnit: 'm' as DepthUnit, evidence: '' })
  // Transition form
  const [trStatus, setTrStatus] = useState<string>('active')
  const [trReason, setTrReason] = useState('')
  // Rig handover forms
  const [rigId, setRigId] = useState('')
  const [rigScope, setRigScope] = useState('drilling')
  const [rigFrom, setRigFrom] = useState('')
  const [rigReason, setRigReason] = useState('')
  const [rigCloseAt, setRigCloseAt] = useState('')
  const [rigCloseReason, setRigCloseReason] = useState('')
  const [rigConfirmDeps, setRigConfirmDeps] = useState(false)
  // Policy form
  const [polId, setPolId] = useState('')
  const [polFrom, setPolFrom] = useState('')
  const [polReason, setPolReason] = useState('')

  const resetForms = () => {
    setStAt(''); setStReason(''); setStEvidence(''); setStKickoff(''); setStKickoffUnit('m')
    setStParentInstance(''); setStProposedTd(''); setStIncident(''); setStIncidentDepth('')
    setAdvFrom(''); setAdvTo(''); setAdvUnit('m'); setAdvKind('new_hole'); setAdvEvidence('')
    setAdvSection(''); setAdvEffective(''); setAdvEnd(''); setAdvReportDate(''); setIntervalReason('')
    setCorrection({ from: '', to: '', fromUnit: 'm', toUnit: 'm', evidence: '' })
    setTrStatus('active'); setTrReason('')
    setRigId(''); setRigScope('drilling'); setRigFrom(''); setRigReason('')
    setRigCloseAt(''); setRigCloseReason(''); setRigConfirmDeps(false)
    setPolId(''); setPolFrom(''); setPolReason('')
    setActionError('')
  }

  const clearData = useCallback(() => {
    setTree(null); setIntervals([]); setAssignments([]); setPolicies([]); setMeterage(null)
    setRollout(null); setTreeError('')
  }, [])

  const load = useCallback(async (requestedTab: number, refreshSettings = false) => {
    if (!wellId || !canRead || !sessionKey) return false
    const generation = refreshSettings ? reads.reset() : reads.current
    const request = ++viewRequest.current
    const currentView = () => reads.isCurrent(generation) && request === viewRequest.current
    setLoading(true)
    setError('')
    if (refreshSettings) { clearData(); setSettingsSyncBlocked(false) }
    let inaccessibleWell = false
    try {
      const settings = await reads.read('settings', () => getRollout(sessionKey))
      if (!currentView()) return false
      setRollout(settings)
      if (!settings.enhanced_reporting) return false

      let treeReady = false
      try {
        const value = await reads.read('tree', () => getPathTree(wellId))
        if (!currentView()) return false
        treeReady = value.well_id === wellId
        if (!treeReady) throw new Error('The returned path tree does not belong to this well.')
        setTree(value); setTreeError('')
      } catch (caught) {
        const status = (caught as { status?: number })?.status
        inaccessibleWell = status === 403 || status === 404
        if (isReportingDisabled(caught) || inaccessibleWell) throw caught
        if (!currentView()) return false
        setTree(null)
        const message = caught instanceof Error ? caught.message : 'The well path tree could not be loaded.'
        setTreeError(message)
        reportApiError(message, status)
      }

      // History can still be viewed on a non-rollout tree failure; edits always require a usable tree.
      if (requestedTab === 0 && treeReady) {
        const value = await reads.read('intervals', () => listIntervals(wellId))
        if (currentView()) setIntervals(value)
      } else if (requestedTab === 1) {
        const value = await reads.read('rig-history', () => listRigAssignments(wellId))
        if (currentView()) setAssignments(value.assignments)
      } else if (requestedTab === 2) {
        const value = await reads.read('policy-history', () => listPolicyHistory(wellId))
        if (currentView()) setPolicies(value.policy_history)
      } else if (requestedTab === 3 && treeReady) {
        const { from, to, asOf } = period.current
        const value = await reads.read(`meterage:${from}:${to}:${asOf}`, () => getMeterage(wellId, {
          period_from: from, period_to: to, as_of: watInput(asOf) ?? undefined,
        }))
        if (currentView()) setMeterage(value)
      }
      return currentView() && treeReady
    } catch (caught) {
      if (!reads.isCurrent(generation)) return false
      if (isReportingDisabled(caught)) {
        // Invalidate every outstanding panel first. Do not restart restricted reads,
        // even if the fresh mode still contradicts the endpoint's response.
        const recovery = reads.reset()
        clearData()
        setSettingsSyncBlocked(true)
        setLoading(true)
        try {
          const latest = await reads.read('settings', () => getRollout(sessionKey, true))
          if (!reads.isCurrent(recovery)) return false
          setRollout(latest)
          if (latest.enhanced_reporting) setError('The wellbore service and the saved mode disagree. Retry after checking the workspace settings.')
        } catch (settingsError) {
          if (reads.isCurrent(recovery)) {
            const message = settingsError instanceof Error ? settingsError.message : 'Wellbore settings could not be refreshed.'
            setError(message)
            reportApiError(message, (settingsError as { status?: number })?.status)
          }
        } finally {
          if (reads.isCurrent(recovery)) setLoading(false)
        }
      } else if (currentView()) {
        const status = (caught as { status?: number })?.status
        if (inaccessibleWell) { clearData(); setAction(null) }
        const message = caught instanceof Error ? caught.message : 'Wellbore information could not be loaded. Try again.'
        setError(message)
        reportApiError(message, status)
      }
      return false
    } finally {
      if (currentView()) setLoading(false)
    }
  }, [wellId, canRead, sessionKey, reads, clearData])

  useEffect(() => {
    clearData()
    setSettingsSyncBlocked(false); setError(''); setLoading(false)
    setAction(null); setOutcomeNeedsReview(false); setOutcomeReviewed(false); setReconcileReady(false)
    setSelectedIntervalId(''); setEvidencePath(''); setPeriodFrom(''); setPeriodTo(''); setMeterageCutoff(''); period.current = { from: '', to: '', asOf: '' }
    writing.current = false; readActionOwner.current += 1; setBusy(false)
    if (open && wellId) {
      visibleTab.current = initialTab
      setTab(initialTab)
      void load(initialTab, true)
    }
    return () => { reads.reset(); readActionOwner.current += 1 }
  }, [open, wellId, initialTab, load, reads, clearData])

  useEffect(() => {
    if (!open) return
    const modeChanged = (event: Event) => {
      if ((event as CustomEvent).detail === sessionKey) void load(visibleTab.current, true)
    }
    window.addEventListener(WELLBORE_MODE_CHANGED, modeChanged)
    return () => window.removeEventListener(WELLBORE_MODE_CHANGED, modeChanged)
  }, [open, sessionKey, load])

  useEffect(() => {
    if (!open || !well || !canManage || !action) return
    const currentGeneration = reads.current
    let current = true
    setRigs([]); setPolicyOptions([])
    if (action.kind === 'rig-open') {
      void api<Rig[]>('/rig-well/rigs', { silent: true })
        .then(rows => { if (current && reads.isCurrent(currentGeneration)) setRigs(rows) })
        .catch(caught => {
          if (current && reads.isCurrent(currentGeneration)) {
            setRigs([])
            setActionError(caught instanceof Error ? caught.message : 'Rig choices could not be loaded.')
          }
        })
    }
    if (action.kind === 'policy-set') {
      void api<MasterDataRecord[]>('/master-data/casing-policies', { silent: true })
        .then(rows => { if (current && reads.isCurrent(currentGeneration)) setPolicyOptions(rows.filter(row => !row.is_deleted && row.policy_scope === 'Drilling')) })
        .catch(caught => {
          if (current && reads.isCurrent(currentGeneration)) {
            setPolicyOptions([])
            setActionError(caught instanceof Error ? caught.message : 'Drilling policy choices could not be loaded.')
          }
        })
    }
    return () => { current = false }
  }, [open, wellId, canManage, action?.kind, reads])

  const parentInstances = useMemo(() => {
    if (!activeTree) return [] as SectionInstance[]
    if (action?.kind !== 'sidetrack') return []
    return activeTree.sections.filter(section => section.path_id === action.parent.id)
  }, [activeTree, action])

  const closeAction = () => { if (!writing.current) { setAction(null); resetForms() } }
  const eligiblePath = (id: string) => Boolean(activeTree?.paths.some(path => path.id === id && ['active', 'suspended'].includes(path.status)))
  const selectedInterval = intervals.find(row => row.id === selectedIntervalId)
  useEffect(() => { if (tab === 0 && selectedInterval && !action && !loading) evidenceDetail.current?.focus() }, [tab, selectedInterval, action, loading])
  const actionInterval = action?.kind === 'interval' ? intervals.find(row => row.id === action.interval.id) : undefined
  const canSubmitInterval = Boolean(action?.kind === 'interval' && canVerifyAdvances && actionInterval
    && intervalDecisions(actionInterval, intervals, Boolean(well?.engineeringReady) && eligiblePath(actionInterval.path_id ?? '')).includes(action.decision))
  const awaitingReview = outcomeNeedsReview && !outcomeReviewed
  const reconcileTab = action?.kind === 'rig-open' || action?.kind === 'rig-close' ? 1
    : action?.kind === 'policy-set' ? 2 : 0

  const runAction = async (operation: () => Promise<unknown>, permitted: boolean = canPaths) => {
    if (writing.current || awaitingReview) return
    if (!managementAvailable || !permitted) {
      setActionError('This action is unavailable. Confirm the current workspace mode, well path and your permission.')
      return
    }
    const owner = readActionOwner.current
    const isCurrent = () => readActionOwner.current === owner
    writing.current = true
    setBusy(true)
    setActionError('')
    setOutcomeNeedsReview(false)
    setOutcomeReviewed(false)
    setReconcileReady(false)
    try {
      const result = await operation()
      if (!isCurrent()) return
      if ((action?.kind === 'advance' || action?.kind === 'interval') && result && typeof result === 'object' && 'id' in result && typeof result.id === 'string') {
        setSelectedIntervalId(result.id)
      }
      setAction(null); resetForms()
      await load(visibleTab.current, true)
      if (isCurrent()) onChanged?.()
    } catch (caught) {
      if (!isCurrent()) return
      const apiError = caught as Error & { code?: string; status?: number }
      const message = apiError.message || 'The change could not be saved.'
      setActionError(message)
      reportApiError(message, apiError.status)
      if (apiError.code === 'write-outcome-unknown') {
        setOutcomeNeedsReview(true)
        const reconciled = await load(reconcileTab, true)
        if (isCurrent()) setReconcileReady(reconciled)
      } else if (isRolloutGate(caught) || apiError.status === 409 || apiError.code === 'INVALID_SCOPE') {
        await load(reconcileTab, true)
      }
    } finally {
      if (isCurrent()) { writing.current = false; setBusy(false) }
    }
  }


  const submitSidetrack = () => {
    if (!well || action?.kind !== 'sidetrack') return
    const kickoff = num(stKickoff)
    if (kickoff === null || kickoff < 0) { setActionError('Enter a non-negative kickoff MD.'); return }
    const incidentDepth = num(stIncidentDepth)
    if (stIncidentDepth.trim() && (incidentDepth === null || incidentDepth < 0)) { setActionError('Incident MD must be non-negative.'); return }
    if (!stAt || stReason.trim().length < 3 || !stEvidence.trim()) { setActionError('Enter the field decision time, reason (at least 3 characters) and supporting evidence.'); return }
    return runAction(() => initiateSidetrack(well.id, action.parent.id, {
      decision_at: watInput(stAt)!,
      reason: stReason.trim(),
      evidence: stEvidence.trim(),
      kickoff_md: kickoff,
      kickoff_unit: stKickoffUnit,
      parent_section_instance_id: stParentInstance || null,
      proposed_td: num(stProposedTd),
      incident_depth: stIncidentDepth.trim() || null,
      incident_description: stIncident.trim(),
    }), canManage && eligiblePath(action.parent.id))
  }

  const submitAdvance = () => {
    if (!well || action?.kind !== 'advance') return
    const from = num(advFrom)
    const to = num(advTo)
    if (from === null || to === null || from < 0 || to < from) { setActionError('Enter non-negative measured depths in order.'); return }
    if (advEnd && (!advEffective || advEnd < advEffective)) { setActionError('Enter an activity start at or before the activity end.'); return }
    return runAction(() => recordAdvance(well.id, {
      path_id: action.path.id,
      section_instance_id: advSection || null,
      from_md: advFrom.trim(),
      to_md: advTo.trim(),
      input_unit: advUnit,
      work_kind: advKind,
      effective_from: watInput(advEffective),
      effective_to: watInput(advEnd),
      wat_report_date: advReportDate || null,
      evidence: advEvidence.trim(),
    }), canRecordAdvances && eligiblePath(action.path.id)
      && (!advSection || Boolean(activeTree?.sections.some(row => row.id === advSection && row.path_id === action.path.id))))
  }

  const openIntervalAction = (interval: DrilledInterval, decision: IntervalDecision) => {
    resetForms()
    setCorrection({
      from: interval.from_md_input ?? interval.from_md_m,
      to: interval.to_md_input ?? interval.to_md_m,
      fromUnit: interval.from_md_input != null && (interval.from_input_unit ?? interval.input_unit) === 'ft' ? 'ft' : 'm',
      toUnit: interval.to_md_input != null && (interval.to_input_unit ?? interval.input_unit) === 'ft' ? 'ft' : 'm',
      evidence: interval.evidence,
    })
    setAction({ kind: 'interval', interval, decision })
  }

  const submitInterval = () => {
    if (!well || action?.kind !== 'interval' || !canSubmitInterval) return
    const { interval, decision } = action
    const reason = intervalReason.trim()
    if (reason.length < 3) { setActionError('Enter a reason of at least 3 characters.'); return }
    return runAction(() => {
      if (decision === 'withdraw') return withdrawInterval(well.id, interval.id, reason)
      if (decision !== 'correct') return verifyInterval(well.id, interval.id, { state: decision === 'verify' ? 'verified' : 'rejected', reason })
      const from = depthCorrection(correction.from, correction.fromUnit, interval.from_md_input ?? interval.from_md_m)
      const to = depthCorrection(correction.to, correction.toUnit, interval.to_md_input ?? interval.to_md_m)
      return correctInterval(well.id, interval.id, {
        reason, evidence: correction.evidence.trim(),
        ...(from ? { from_md: from.value, from_unit: from.unit } : {}),
        ...(to ? { to_md: to.value, to_unit: to.unit } : {}),
      })
    }, canSubmitInterval)
  }

  const submitTransition = () => {
    if (!well || action?.kind !== 'transition') return
    if (trStatus !== 'cancelled' && trReason.trim().length < 3) {
      setActionError('A reason of at least 3 characters is required')
      return
    }
    return runAction(() => transitionPath(well.id, action.path.id, {
      status: trStatus,
      reason: trReason.trim(),
      expected_revision: action.path.revision,
    }))
  }

  const submitRigOpen = () => {
    if (!well) return
    if (!rigId || !rigFrom || rigReason.trim().length < 3) {
      setActionError('Choose a rig, an effective date and a reason of at least 3 characters')
      return
    }
    return runAction(() => createRigAssignment(well.id, {
      rig_id: rigId,
      scope: rigScope,
      effective_from: new Date(rigFrom).toISOString(),
      reason: rigReason.trim(),
    }))
  }

  const submitRigClose = () => {
    if (!well || action?.kind !== 'rig-close') return
    if (!rigCloseAt || rigCloseReason.trim().length < 3) {
      setActionError('An effective date and a reason of at least 3 characters are required')
      return
    }
    return runAction(() => closeRigAssignment(well.id, action.assignment.id, {
      effective_to: new Date(rigCloseAt).toISOString(),
      reason: rigCloseReason.trim(),
      confirm_dependencies: rigConfirmDeps,
    }))
  }

  const submitPolicy = () => {
    if (!well || action?.kind !== 'policy-set') return
    if (!polId || !polFrom) { setActionError('Choose a Drilling policy and an effective date'); return }
    return runAction(() => setPathPolicy(well.id, action.path.id, {
      policy_id: polId,
      effective_from: new Date(polFrom).toISOString(),
      reason: polReason.trim() || undefined,
    }))
  }

  const pathsByParent = useMemo(() => {
    const map = new Map<string | null, WellPath[]>()
    for (const path of activeTree?.paths ?? []) {
      const list = map.get(path.parent_path_id) ?? []
      list.push(path)
      map.set(path.parent_path_id, list)
    }
    return map
  }, [activeTree])

  const renderPath = (path: WellPath, depth: number) => {
    const sections = (activeTree?.sections ?? []).filter(section => section.path_id === path.id)
    const pathIntervals = intervals.filter(interval => interval.path_id === path.id)
    const conventionalTd = activeTree?.paths.length === 1 && path.path_type === 'MH' && path.origin === 'original'
      ? well?.conventionalPlanTdM : null
    const plannedTd = path.planned_td_m ?? conventionalTd
    const sidetrackEligible = ['active', 'suspended'].includes(path.status)
      && (pathIntervals.some(interval => interval.verification_state === 'verified' && interval.work_kind === 'new_hole' && !interval.superseded_at && !interval.withdrawn_at)
        || sections.some(section => ['started', 'completed', 'abandoned'].includes(section.execution_state) && Boolean(section.verified_start_at)))
    return <Box key={path.id} ml={depth ? 3 : 0} mb={1.25}>
      <Card variant="outlined" sx={{ borderRadius: 2 }}>
        <CardContent sx={{ py: 1.4, '&:last-child': { pb: 1.4 } }}>
          <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
            <Chip
              size="small"
              label={path.path_type}
              color={path.path_type === 'ST' ? 'warning' : path.path_type === 'MH' ? 'primary' : 'default'}
              variant="outlined"
              sx={{ fontWeight: 800, fontSize: 10.5 }}
            />
            <Typography fontWeight={800} fontSize={13.5}>{path.path_code}</Typography>
            <Tag tone={PATH_TONE[path.status] ?? 'neutral'}>{path.status.replaceAll('_', ' ')}</Tag>
            {path.origin === 'unplanned_field_decision' && <Tag tone="warning">Field decision</Tag>}
            {path.plan_adjustment_id && <Tag tone="info">Revision-linked</Tag>}
            <Box flex={1}/>
            {canRecordAdvances && ['active', 'suspended'].includes(path.status) &&
              <Button size="small" variant="outlined" startIcon={<PlayArrowRounded sx={{ fontSize: 15 }}/>}
                onClick={() => { resetForms(); setAction({ kind: 'advance', path }) }} disabled={awaitingReview}>
                Record advance
              </Button>}
            {canPaths && sidetrackEligible &&
              <Button size="small" variant="outlined" startIcon={<AltRouteRounded sx={{ fontSize: 15 }}/>}
                onClick={() => { resetForms(); setAction({ kind: 'sidetrack', parent: path }) }} disabled={!canManage || (outcomeNeedsReview && !outcomeReviewed)}>
                Initiate sidetrack
              </Button>}
            {canPaths && (TRANSITIONS[path.status] ?? []).length > 0 &&
              <IconButton size="small" title="Change status" aria-label={`Change status for ${path.path_code}`} onClick={() => { resetForms(); setAction({ kind: 'transition', path }) }} disabled={!canManage}>
                <SwapHorizRounded fontSize="small"/>
              </IconButton>}
            {canPaths && !['completed', 'abandoned', 'cancelled'].includes(path.status) &&
              <IconButton size="small" title="Casing policy for this path" aria-label={`Casing policy for ${path.path_code}`} onClick={() => { resetForms(); setAction({ kind: 'policy-set', path }) }} disabled={!canManage}>
                <TuneRounded fontSize="small"/>
              </IconButton>}
          </Box>
          <Box display="flex" gap={2.5} mt={0.75} flexWrap="wrap">
            <Typography color="text.secondary" fontSize={11.5}>
              Planned TD {plannedTd != null ? `${plannedTd} m${path.planned_td_m == null ? ' (configured plan)' : ''}` : '—'} · Actual TD {path.actual_td_m != null ? `${path.actual_td_m} m` : '—'}
            </Typography>
            <Typography color="text.secondary" fontSize={11.5}>
              {path.section_instance_count} wellbore occurrence{path.section_instance_count === 1 ? '' : 's'}
            </Typography>
            {path.decision_at && <Typography color="text.secondary" fontSize={11.5}>
              Decided {formatWatDateTime(path.decision_at)}
            </Typography>}
          </Box>
          {!!sections.length && <Box mt={1} display="grid" gap={0.6}>
            {sections.map(section => <Box key={section.id} display="flex" gap={1} alignItems="center" flexWrap="wrap"
              sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.25, px: 1.2, py: 0.7 }}>
              <Typography fontWeight={800} fontSize={12}>{section.wb_code}</Typography>
              <Tag tone={section.execution_state === 'completed' ? 'success' : section.execution_state === 'abandoned' ? 'warning' : 'neutral'}>
                {section.execution_state}
              </Tag>
              <Tag tone={section.evidence_state === 'verified' ? 'success' : section.evidence_state === 'rejected' ? 'error' : 'neutral'}>
                {section.evidence_state}
              </Tag>
              <Typography color="text.secondary" fontSize={11.5}>
                {section.origin.replaceAll('_', ' ')}
                {section.actual_md_from_m != null && section.actual_md_to_m != null
                  ? ` · ${section.actual_md_from_m}–${section.actual_md_to_m} m actual`
                  : ''}
              </Typography>
            </Box>)}
          </Box>}
          {!!pathIntervals.length && <Typography color="text.secondary" fontSize={11} mt={1}>
            {pathIntervals.length} meterage interval{pathIntervals.length === 1 ? '' : 's'}
            {' '}({pathIntervals.filter(item => item.effective).length} effective)
          </Typography>}
        </CardContent>
      </Card>
      {(pathsByParent.get(path.id) ?? []).map(child => renderPath(child, depth + 1))}
    </Box>
  }

  const intervalStatus = (row: DrilledInterval) => row.withdrawn_at ? 'withdrawn'
    : row.superseded_at ? 'superseded' : row.effective ? 'verified (effective)' : row.verification_state
  const actionLabels: Record<IntervalDecision, string> = { verify: 'Verify advance', reject: 'Reject evidence', correct: 'Propose correction', withdraw: 'Withdraw pending evidence' }
  const ivRows = intervals.filter(row => !evidencePath || row.path_id === evidencePath).map(row => ({
    ...row,
    path: activeTree?.paths.find(path => path.id === row.path_id)?.path_code ?? (row.path_id || 'Unassigned'),
    occurrence: activeTree?.sections.find(section => section.id === row.section_instance_id)?.wb_code ?? (row.section_instance_id || 'Unassigned'),
    status: intervalStatus(row),
  }))
  const intervalColumns: ColDef<(typeof ivRows)[number]>[] = [
    { field: 'path', headerName: 'Path' }, { field: 'occurrence', headerName: 'Occurrence' },
    { field: 'from_md_m', headerName: 'From MD (m)' }, { field: 'to_md_m', headerName: 'To MD (m)' },
    { field: 'work_kind', headerName: 'Work kind' }, { field: 'status', headerName: 'Status' },
    { field: 'effective_from', headerName: 'Activity time (WAT)', valueFormatter: ({ value }) => formatWatDateTime(value) },
    { field: 'wat_report_date', headerName: 'WAT report date' }, { field: 'evidence', headerName: 'Evidence' },
    { field: 'id', headerName: 'Evidence ID', hide: true },
    { headerName: 'Actions', sortable: false, filter: false, minWidth: 126, cellRenderer: ({ data }: { data?: DrilledInterval }) => data &&
      <Button size="small" aria-label={`View ${data.from_md_m} to ${data.to_md_m} m evidence`} onClick={() => setSelectedIntervalId(data.id)}>View evidence</Button> },
  ]
  const showTab = (value: number) => { visibleTab.current = value; setTab(value); void load(value) }
  const actionFeedback = <>
    <ErrorMessage message={actionError}/>
    {action && !managementAvailable && <Alert severity="warning">Management is not currently available. Your entries have not been discarded.</Alert>}
    {outcomeNeedsReview && <Alert severity="warning">
      The previous save may have reached the server. Review the refreshed record before any new submission.{' '}
      {!reconcileReady
        ? <Button size="small" onClick={async () => setReconcileReady(await load(action ? reconcileTab : tab, true))} disabled={loading}>Refresh and reconcile</Button>
        : <>
          {action?.kind === 'interval' && <Typography>Current status: {actionInterval ? intervalStatus(actionInterval) : 'No matching interval'}.
            {intervals.filter(row => row.supersedes_id === action.interval.id).map(row => <span key={row.id}> Correction {row.from_md_m}–{row.to_md_m} m: {intervalStatus(row)}.</span>)}
          </Typography>}
          {action?.kind === 'advance' && intervals.filter(row => row.path_id === action.path.id).slice(-5).reverse().map(row =>
            <Typography key={row.id}>{row.from_md_m}–{row.to_md_m} m · {intervalStatus(row)} · {formatWatDateTime(row.effective_from)} · {row.evidence || 'No evidence note'}</Typography>)}
          {action?.kind === 'sidetrack' && activeTree?.paths.filter(row => row.parent_path_id === action.parent.id).map(row => <Typography key={row.id}>{row.path_code} · {row.status} · {row.decision_reason}</Typography>)}
          {action?.kind === 'transition' && <Typography>Current status: {activeTree?.paths.find(row => row.id === action.path.id)?.status ?? 'Unknown'}.</Typography>}
          {reconcileTab === 1 && assignments.slice(0, 3).map(row => <Typography key={row.id}>{row.rig_code} · {formatWatDateTime(row.effective_from)} to {row.effective_to ? formatWatDateTime(row.effective_to) : 'open'}</Typography>)}
          {reconcileTab === 2 && policies.slice(0, 3).map(row => <Typography key={row.id}>{row.policy_code_snapshot} · {formatWatDateTime(row.effective_from)}</Typography>)}
          <Button size="small" onClick={() => setOutcomeReviewed(true)} disabled={outcomeReviewed}>I reviewed the records; allow one new submission</Button>
        </>}
    </Alert>}
  </>

  const roots = (pathsByParent.get(null) ?? []).length
    ? pathsByParent.get(null)!
    : (activeTree?.paths ?? []).filter(path => !path.parent_path_id || !activeTree?.paths.some(item => item.id === path.parent_path_id))

  const reportingAvailable = canRead && Boolean(rollout?.enhanced_reporting) && !settingsSyncBlocked
  const gateMessage = rollout && (!rollout.enhanced_reporting
    ? `${WELLBORE_REPORTING_OFF}${rollout.enhanced_writes ? ' The saved management-only mode requires owner review.' : ''}`
    : !rollout.enhanced_writes || (tree && !tree.enhanced_writes) ? WELLBORE_READ_ONLY : '')
  const initialPathEligible = reportingAvailable && canChangePaths && activeTree?.paths.length === 0 && Boolean(onConfigureInitialPaths)
  const footer = <Button color="inherit" onClick={onClose} disabled={busy || Boolean(action)}>Close</Button>
  const panelReady = reportingAvailable && !loading && !error && (tab === 1 || tab === 2 || currentTree)
  const retry = <Button size="small" onClick={() => void load(tab, true)} disabled={loading}>Retry {reportingAvailable ? 'current panel' : 'settings'}</Button>
  const meterRows = meterage ? [
    { id: 'total', code: `${meterage.well_code} total`, ...meterage, work_in_period_new_m: null, missing_boundary_split: false },
    ...meterage.paths.map(row => ({ id: row.path_id, code: row.path_code, ...row })),
  ] : []
  const meterColumns: ColDef<(typeof meterRows)[number]>[] = [
    { field: 'code', headerName: 'Well / path' },
    { field: 'original_planned_new_m', headerName: 'Original new (m)' },
    { field: 'first_authorized_target_m', headerName: 'First authorized target (m)' },
    { field: 'revised_planned_new_m', headerName: 'Revised new (m)' },
    { field: 'actual_new_m', headerName: 'Verified new (m)' },
    { field: 'enlargement_m', headerName: 'Enlargement (m)' },
    { field: 'other_work_m', headerName: 'Other work (m)' },
    { field: 'remaining_m', headerName: 'Remaining new (m)' },
    { field: 'variance_vs_revised_m', headerName: 'Actual − revised (m)' },
    { field: 'out_of_plan_m', headerName: 'Out of plan (m)' },
    { field: 'work_in_period_new_m', headerName: 'New in selected period (m)', valueFormatter: ({ value }) => value ?? '—' },
    { field: 'missing_boundary_split', headerName: 'Boundary split missing' },
    { headerName: 'Actions', sortable: false, filter: false, minWidth: 128, cellRenderer: ({ data }: { data?: (typeof meterRows)[number] }) => data &&
      <Button size="small" onClick={() => { setSelectedIntervalId(''); setEvidencePath(data.id === 'total' ? '' : data.id); showTab(0) }}>View evidence</Button> },
  ]

  return <PanelDialog
    open={open}
    title={`Wellbore paths — ${well?.code ?? ''}`}
    subtitle={`${well?.name ?? ''} · one physical well, separate approved funding, one chronological path history`}
    onClose={onClose}
    footer={footer}
    maxWidth="lg"
  >
    {!canRead && <ErrorMessage message="Read permission for Rig & Well is required."/>}
    <ErrorMessage message={error}/>
    {error && retry}
    {gateMessage && <Alert severity={rollout?.enhanced_reporting ? 'info' : 'warning'} sx={{ mb: 1.5 }}
      action={rollout?.can_manage_rollout && (!rollout.enhanced_reporting || !rollout.enhanced_writes) && onOpenSettings
        ? <Button color="inherit" size="small" onClick={() => onOpenSettings(tab)} disabled={Boolean(action)}>Open Wellbore Settings</Button>
        : undefined}>{gateMessage}</Alert>}

    {reportingAvailable && <Tabs value={tab} onChange={(_event, value: number) => showTab(value)} aria-label="Wellbore register" variant="scrollable" scrollButtons="auto">
      {['Paths & advances', 'Rig history', 'Policy history', 'Meterage'].map((label, index) =>
        <Tab key={label} label={label} id={`${tabId}-tab-${index}`} aria-controls={`${tabId}-panel`}/>)}
    </Tabs>}
    {!action && outcomeNeedsReview && actionFeedback}
    {loading && <Box display="flex" justifyContent="center" py={5}><CircularProgress size={28} aria-label="Loading wellbore information"/></Box>}
    {!loading && treeError && <><ErrorMessage message={treeError}/>{!error && retry}</>}
    {panelReady && <Box role="tabpanel" id={`${tabId}-panel`} aria-labelledby={`${tabId}-tab-${tab}`} pt={2}>
      <Box display="flex" justifyContent="flex-end" mb={1}>
        <Button size="small" startIcon={<HistoryRounded sx={{ fontSize: 15 }}/>} onClick={() => void load(tab, true)}>Refresh panel</Button>
      </Box>
      {tab === 0 && <Box>
        <Box display="flex" gap={1} mb={1.5} flexWrap="wrap" alignItems="center">
          {initialPathEligible && <Button size="small" variant="contained" startIcon={<AddRounded sx={{ fontSize: 16 }}/>} onClick={onConfigureInitialPaths}>
            Configure original paths
          </Button>}
          {canManage && well?.engineeringReady && canProposeMainHole(activeTree) && canPlanAdjust && onAddMainHoleRevision &&
            <Button size="small" variant="contained" startIcon={<AddRounded sx={{ fontSize: 16 }}/>} onClick={onAddMainHoleRevision}>
              Propose Main Hole — Plan Adjustment
            </Button>}
        </Box>
        {!roots.length
          ? <Typography color="text.secondary" fontSize={12.5} py={3}>
            No paths recorded yet. A conventional well starts with a Main Hole; a Pilot Hole can be added before the main hole begins.
          </Typography>
          : roots.map(path => renderPath(path, 0))}
        <Box component="section" aria-label="Drilling advance evidence" display="grid" gap={1.5} mt={2}>
          <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
            <Typography variant="h3">Drilling advance evidence</Typography>
            {evidencePath && <Button size="small" onClick={() => setEvidencePath('')}>Show evidence for all paths</Button>}
          </Box>
          {selectedInterval && <Card variant="outlined" ref={evidenceDetail} tabIndex={-1} role="region" aria-label="Selected drilling advance"><CardContent>
            <Box display="flex" gap={1} flexWrap="wrap" alignItems="center" mb={1}>
              <Typography variant="h4">{selectedInterval.from_md_m}–{selectedInterval.to_md_m} m MD</Typography>
              <Tag tone={selectedInterval.effective ? 'success' : 'neutral'}>{intervalStatus(selectedInterval)}</Tag>
              <Button size="small" onClick={() => setSelectedIntervalId('')}>Hide details</Button>
            </Box>
            <Typography>Recorded: {selectedInterval.from_md_input ?? selectedInterval.from_md_m} {selectedInterval.from_md_input != null ? selectedInterval.from_input_unit ?? selectedInterval.input_unit : 'm'} to {selectedInterval.to_md_input ?? selectedInterval.to_md_m} {selectedInterval.to_md_input != null ? selectedInterval.to_input_unit ?? selectedInterval.input_unit : 'm'} · Reference {selectedInterval.datum} · {selectedInterval.work_kind.replaceAll('_', ' ')}</Typography>
            <Typography>Activity {formatWatDateTime(selectedInterval.effective_from)}{selectedInterval.effective_to && ` to ${formatWatDateTime(selectedInterval.effective_to)}`} · WAT report date {selectedInterval.wat_report_date || 'not supplied'} · Source {selectedInterval.source}</Typography>
            {selectedInterval.verified_at && <Typography>Decision recorded {formatWatDateTime(selectedInterval.verified_at)}</Typography>}
            <Typography sx={{ overflowWrap: 'anywhere' }}>Evidence: {selectedInterval.evidence || 'No evidence note supplied'}</Typography>
            <Typography color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>Evidence ID: {selectedInterval.id}
              {selectedInterval.supersedes_id && <> · <Button size="small" onClick={() => setSelectedIntervalId(selectedInterval.supersedes_id!)} disabled={!intervals.some(row => row.id === selectedInterval.supersedes_id)}>View predecessor</Button></>}
              {selectedInterval.superseded_at && ` · Superseded ${formatWatDateTime(selectedInterval.superseded_at)}`}
              {selectedInterval.withdrawn_at && ` · Withdrawn ${formatWatDateTime(selectedInterval.withdrawn_at)}`}
            </Typography>
            <Box display="flex" gap={1} flexWrap="wrap" mt={1}>
              {canVerifyAdvances && intervalDecisions(selectedInterval, intervals, Boolean(well?.engineeringReady) && eligiblePath(selectedInterval.path_id ?? '')).map(decision =>
                <Button key={decision} variant="outlined" size="small" disabled={awaitingReview} onClick={() => openIntervalAction(selectedInterval, decision)}>{actionLabels[decision]}</Button>)}
            </Box>
          </CardContent></Card>}
          <DataTable rows={ivRows} columns={intervalColumns} searchPlaceholder="Search evidence, paths and occurrences…" canExport={false}/>
        </Box>
      </Box>}

      {tab === 1 && <Box>
        <Box display="flex" justifyContent="space-between" alignItems="center" mb={1.5}>
          <Typography fontSize={12.5} color="text.secondary">
            Effective-dated rig windows: one open assignment per scope, closed at the next handover with its reason kept forever.
          </Typography>
          <Button size="small" variant="contained" startIcon={<SwapHorizRounded sx={{ fontSize: 15 }}/>}
            disabled={!canPaths || !canManage}
            onClick={() => { resetForms(); setAction({ kind: 'rig-open' }) }}>
            Assign rig
          </Button>
        </Box>
        {!assignments.length
          ? <Typography color="text.secondary" fontSize={12.5} py={2}>No rig assignments recorded for this well yet.</Typography>
          : <Box display="grid" gap={1}>
            {assignments.map(row => <Box key={row.id} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, px: 1.5, py: 1.1 }}>
              <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
                <Typography fontWeight={800} fontSize={13}>{row.rig_code} {row.rig_name}</Typography>
                <Tag tone="neutral">{row.scope}</Tag>
                <Tag tone={row.effective_to ? 'info' : 'success'}>{row.effective_to ? 'closed' : 'open'}</Tag>
                <Typography color="text.secondary" fontSize={11.5}>
                  from {formatWatDateTime(row.effective_from)}{row.effective_to ? ` to ${formatWatDateTime(row.effective_to)}` : ''}
                </Typography>
                <Box flex={1}/>
                {!row.effective_to && canPaths && canManage &&
                  <Button size="small" onClick={() => { resetForms(); setAction({ kind: 'rig-close', assignment: row }) }}>
                    Close at handover
                  </Button>}
              </Box>
              <Typography color="text.secondary" fontSize={11.5} mt={0.4}>
                {row.reason} · recorded by {row.actor || 'workspace user'} · rev {row.revision}
              </Typography>
            </Box>)}
          </Box>}
      </Box>}

      {tab === 2 && <Box>
        <Box display="flex" justifyContent="space-between" alignItems="center" mb={1.5}>
          <Typography fontSize={12.5} color="text.secondary">
            Casing policy windows per path: a change closes the previous window at its effective date — work already issued keeps its policy.
          </Typography>
        </Box>
        {!policies.length
          ? <Typography color="text.secondary" fontSize={12.5} py={2}>No path policy history recorded yet.</Typography>
          : <Box display="grid" gap={1}>
            {policies.map(row => <Box key={row.id} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, px: 1.5, py: 1.1 }}>
              <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
                <Typography fontWeight={800} fontSize={13}>{row.policy_code_snapshot} {row.policy_name_snapshot}</Typography>
                <Tag tone={row.inherited ? 'neutral' : 'info'}>{row.inherited ? 'well default' : 'path override'}</Tag>
                <Tag tone="neutral">{row.approval}</Tag>
                <Typography color="text.secondary" fontSize={11.5}>
                  from {formatWatDateTime(row.effective_from)}{row.effective_to ? ` to ${formatWatDateTime(row.effective_to)}` : ' · open'}
                </Typography>
              </Box>
              <Typography color="text.secondary" fontSize={11.5} mt={0.4}>
                {(activeTree?.paths ?? []).find(path => path.id === row.path_id)?.path_code ?? row.path_id}
                {row.reason ? ` · ${row.reason}` : ''} · rev {row.revision}
              </Typography>
            </Box>)}
          </Box>}
      </Box>}

      {tab === 3 && <Box display="grid" gap={1.5}>
        <Typography color="text.secondary">Totals describe new drilled length, not terminal MD. Date filters affect the period column only; remaining and variance are against the revised plan.</Typography>
        <Box display="flex" alignItems="start" gap={1} flexWrap="wrap">
          <TextField label="Period from" type="date" value={periodFrom} onChange={event => setPeriodFrom(event.target.value)} InputLabelProps={{ shrink: true }}/>
          <TextField label="Period to" type="date" value={periodTo} onChange={event => setPeriodTo(event.target.value)} InputLabelProps={{ shrink: true }}
            error={Boolean(periodFrom && periodTo && periodTo < periodFrom)} helperText={periodFrom && periodTo && periodTo < periodFrom ? 'End must be on or after start.' : undefined}/>
          <TextField label="Evidence cutoff (WAT)" type="datetime-local" value={meterageCutoff}
            onChange={event => setMeterageCutoff(event.target.value)} InputLabelProps={{ shrink: true }} helperText="Blank shows current evidence."/>
          <Button variant="outlined" disabled={Boolean(periodFrom && periodTo && periodTo < periodFrom)} onClick={() => {
            period.current = { from: periodFrom, to: periodTo, asOf: meterageCutoff }; setMeterage(null); void load(3)
          }}>Apply filters</Button>
        </Box>
        {meterage && <>
          <Typography>{meterage.period_from || meterage.period_to ? `Period ${meterage.period_from || 'earliest'} to ${meterage.period_to || 'latest'} (WAT)` : 'All recorded activity'} · {meterage.as_of ? `Evidence as of ${formatWatDateTime(meterage.as_of)}` : `${meterage.pending_evidence_count} pending advances not counted`}</Typography>
          {meterage.first_authorized_unknown_paths > 0 && <Alert severity="warning">First authorized target is unavailable for {meterage.first_authorized_unknown_paths} path(s). The total includes only proven targets.</Alert>}
          {meterage.paths.some(row => row.missing_boundary_split) && <Alert severity="warning">Some period footage cannot be assigned without a measured boundary split. Check the flagged paths and their evidence.</Alert>}
          {meterage.paths.some(row => row.unresolved_datum_intervals) && <Alert severity="warning">Evidence with incompatible depth references was excluded from new footage. Review the source records for {meterage.paths.filter(row => row.unresolved_datum_intervals).map(row => row.path_code).join(', ')}.</Alert>}
          {meterage.paths.some(row => row.unresolved_kickoff) && <Alert severity="warning">New footage could not be credited on paths without a confirmed kickoff: {meterage.paths.filter(row => row.unresolved_kickoff).map(row => row.path_code).join(', ')}.</Alert>}
          <DataTable rows={meterRows} columns={meterColumns} searchPlaceholder="Search by well or path…" canExport={false}/>
        </>}
      </Box>}
    </Box>}

    {/* Action dialogs */}


    {action?.kind === 'sidetrack' && <FormDialog
      open
      title={`Initiate sidetrack on ${action.parent.path_code}`}
      subtitle="A sidetrack exists only after an actual field decision on a drilled parent — it can never be planned in advance."
      onClose={closeAction}
      onSubmit={submitSidetrack}
      busy={busy}
      submitLabel="Record field decision"
      submitDisabled={!canManage || (outcomeNeedsReview && !outcomeReviewed)}
    >
      <Box display="grid" gap={1.5}>
        {actionFeedback}
        <TextField label="Decision date & time (WAT)" type="datetime-local" required value={stAt}
          onChange={event => setStAt(event.target.value)} InputLabelProps={{ shrink: true }}
          helperText="When the decision was actually made in the field."/>
        <TextField label="Reason" required value={stReason} onChange={event => setStReason(event.target.value)}
          inputProps={{ maxLength: 1000 }} multiline minRows={2}/>
        <TextField label="Evidence" required value={stEvidence} onChange={event => setStEvidence(event.target.value)}
          inputProps={{ maxLength: 1000 }} helperText="Report, WAT note or instruction this decision rests on."/>
        <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '2fr 1fr' }} gap={1.5}>
          <TextField label="Kickoff MD" required value={stKickoff} onChange={event => setStKickoff(event.target.value)}
            inputMode="decimal" helperText="Measured depth where the branch kicks off — must sit inside an interval that ends by the decision."/>
          <FormControl size="small">
            <InputLabel>Unit</InputLabel>
            <Select label="Unit" value={stKickoffUnit} onChange={event => setStKickoffUnit(event.target.value as 'm' | 'ft')}>
              <MenuItem value="m">m</MenuItem>
              <MenuItem value="ft">ft</MenuItem>
            </Select>
          </FormControl>
        </Box>
        <FormControl size="small">
          <InputLabel>Parent section (when ambiguous)</InputLabel>
          <Select label="Parent section (when ambiguous)" value={stParentInstance}
            onChange={event => setStParentInstance(event.target.value)}>
            <MenuItem value="">Auto-resolve from the plan</MenuItem>
            {parentInstances.map(section => <MenuItem key={section.id} value={section.id}>
              {section.wb_code} · {section.hole_section_id}
            </MenuItem>)}
          </Select>
        </FormControl>
        <TextField label="Proposed TD (m)" value={stProposedTd} onChange={event => setStProposedTd(event.target.value)}
          inputMode="decimal"/>
        <TextField label={`Incident MD (${stKickoffUnit})`} value={stIncidentDepth} onChange={event => setStIncidentDepth(event.target.value)} inputMode="decimal"/>
        <TextField label="Incident description" value={stIncident} onChange={event => setStIncident(event.target.value)}
          inputProps={{ maxLength: 1000 }} multiline minRows={2}
          helperText="What happened — stuck pipe, loss, deviation — the incident is recorded separately from the kick-off point."/>
      </Box>
    </FormDialog>}

    {action?.kind === 'advance' && <FormDialog
      open
      title={`Record advance — ${action.path.path_code}`}
      subtitle="One physical advance on this path. It stays pending until a verifier accepts or rejects it."
      onClose={closeAction}
      onSubmit={submitAdvance}
      busy={busy}
      submitLabel="Record advance"
      submitDisabled={!canRecordAdvances || !eligiblePath(action.path.id) || awaitingReview}
    >
      <Box display="grid" gap={1.5}>
        {actionFeedback}
        <Box display="grid" gridTemplateColumns={{ xs: '1fr 1fr', sm: '1fr 1fr auto' }} gap={1.5} alignItems="end">
          <TextField label="From MD" required value={advFrom} onChange={event => setAdvFrom(event.target.value)} inputMode="decimal"/>
          <TextField label="To MD" required value={advTo} onChange={event => setAdvTo(event.target.value)} inputMode="decimal"/>
          <FormControl size="small" sx={{ minWidth: 90 }}>
            <InputLabel>Unit</InputLabel>
            <Select label="Unit" value={advUnit} onChange={event => setAdvUnit(event.target.value as 'm' | 'ft')}>
              <MenuItem value="m">m</MenuItem>
              <MenuItem value="ft">ft</MenuItem>
            </Select>
          </FormControl>
        </Box>
        <FormControl size="small">
          <InputLabel>Work kind</InputLabel>
          <Select label="Work kind" value={advKind} onChange={event => setAdvKind(event.target.value as typeof advKind)}>
            <MenuItem value="new_hole">New hole</MenuItem>
            <MenuItem value="reaming">Reaming</MenuItem>
            <MenuItem value="enlargement">Enlargement</MenuItem>
            <MenuItem value="trip">Trip</MenuItem>
            <MenuItem value="repeat_pass">Repeat pass</MenuItem>
            <MenuItem value="other">Other</MenuItem>
          </Select>
        </FormControl>
        <TextField select label="Section occurrence" value={advSection} onChange={event => setAdvSection(event.target.value)}>
          <MenuItem value="">Path only — no occurrence selected</MenuItem>
          {activeTree?.sections.filter(row => row.path_id === action.path.id).map(row => <MenuItem key={row.id} value={row.id}>{row.wb_code}</MenuItem>)}
        </TextField>
        <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: 'repeat(3, minmax(0, 1fr))' }} gap={1.5}>
          <TextField label="Activity start (WAT)" type="datetime-local" value={advEffective} onChange={event => setAdvEffective(event.target.value)} InputLabelProps={{ shrink: true }} helperText="Blank uses the recording time."/>
          <TextField label="Activity end (WAT)" type="datetime-local" value={advEnd} onChange={event => setAdvEnd(event.target.value)} InputLabelProps={{ shrink: true }}/>
          <TextField label="WAT report date" type="date" value={advReportDate} onChange={event => setAdvReportDate(event.target.value)} InputLabelProps={{ shrink: true }}/>
        </Box>
        <TextField label="Evidence" value={advEvidence} onChange={event => setAdvEvidence(event.target.value)}
          inputProps={{ maxLength: 1000 }} helperText="WAT report or daily record this advance comes from."/>
        <Alert severity="info" sx={{ fontSize: 12 }}>
          Trips, reaming and repeat passes never add to the path's new drilled length.
        </Alert>
      </Box>
    </FormDialog>}

    {action?.kind === 'interval' && <FormDialog
      open
      title={actionLabels[action.decision]}
      subtitle={`${action.interval.from_md_m}–${action.interval.to_md_m} m MD · ${action.interval.work_kind.replaceAll('_', ' ')}`}
      onClose={closeAction}
      onSubmit={submitInterval}
      busy={busy}
      submitLabel={actionLabels[action.decision]}
      submitDisabled={!canSubmitInterval || awaitingReview || intervalReason.trim().length < 3}
    >
      <Box display="grid" gap={1.5}>
        {actionFeedback}
        {action.decision === 'correct' ? <>
          <Typography>Approved evidence remains effective until the proposed correction is verified. To replace a depth, edit its value and choose the new value’s unit. A unit change alone does not change the recorded bound.</Typography>
          <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '2fr 1fr' }} gap={1.5}>
            <TextField label="From MD" type="number" required value={correction.from} inputProps={{ min: 0, step: 'any' }} onChange={event => setCorrection(prev => ({ ...prev, from: event.target.value }))}/>
            <TextField select label="From unit" value={correction.fromUnit} onChange={event => setCorrection(prev => ({ ...prev, fromUnit: event.target.value as DepthUnit }))}>
              <MenuItem value="m">Metres (m)</MenuItem><MenuItem value="ft">Feet (ft)</MenuItem>
            </TextField>
            <TextField label="To MD" type="number" required value={correction.to} inputProps={{ min: 0, step: 'any' }} onChange={event => setCorrection(prev => ({ ...prev, to: event.target.value }))}/>
            <TextField select label="To unit" value={correction.toUnit} onChange={event => setCorrection(prev => ({ ...prev, toUnit: event.target.value as DepthUnit }))}>
              <MenuItem value="m">Metres (m)</MenuItem><MenuItem value="ft">Feet (ft)</MenuItem>
            </TextField>
          </Box>
          <TextField label="Evidence note" value={correction.evidence} inputProps={{ maxLength: 1000 }} onChange={event => setCorrection(prev => ({ ...prev, evidence: event.target.value }))}/>
        </> : <Typography>{action.decision === 'verify'
          ? 'Verification accepts this evidence. If it is a correction, it replaces the previous effective version.'
          : 'This closes the pending evidence without deleting history. A verified predecessor remains effective.'}</Typography>}
        <TextField label="Audit reason" required multiline minRows={2} inputProps={{ maxLength: 1000 }}
          value={intervalReason} onChange={event => setIntervalReason(event.target.value)} helperText="At least 3 characters. This reason is recorded in the audit trail."/>
      </Box>
    </FormDialog>}

    {action?.kind === 'transition' && <FormDialog
      open
      title={`Change status — ${action.path.path_code}`}
      subtitle="Status changes keep the reason and the prior state; execution evidence stays independent."
      onClose={closeAction}
      onSubmit={submitTransition}
      busy={busy}
      submitLabel="Apply status"
      submitDisabled={!canManage || (outcomeNeedsReview && !outcomeReviewed)}
    >
      <Box display="grid" gap={1.5}>
        {actionFeedback}
        <FormControl size="small">
          <InputLabel>New status</InputLabel>
          <Select label="New status" value={trStatus} onChange={event => setTrStatus(event.target.value)}>
            {(TRANSITIONS[action.path.status] ?? []).filter(status => (TRANSITION_TARGETS as readonly string[]).includes(status)).map(status => <MenuItem key={status} value={status}>{status}</MenuItem>)}
          </Select>
        </FormControl>
        <TextField label="Reason" required={trStatus !== 'cancelled'} value={trReason}
          onChange={event => setTrReason(event.target.value)} inputProps={{ maxLength: 1000 }} multiline minRows={2}/>
        <Typography color="text.secondary" fontSize={11.5}>
          Current status: {action.path.status} · revision {action.path.revision} (checked on save).
        </Typography>
      </Box>
    </FormDialog>}

    {action?.kind === 'rig-open' && <FormDialog
      open
      title="Assign rig"
      subtitle="Opens a dated rig window for this well; the previous open window closes at the same instant."
      onClose={closeAction}
      onSubmit={submitRigOpen}
      busy={busy}
      submitLabel="Assign"
      submitDisabled={!canManage || (outcomeNeedsReview && !outcomeReviewed)}
    >
      <Box display="grid" gap={1.5}>
        {actionFeedback}
        <FormControl size="small">
          <InputLabel>Rig</InputLabel>
          <Select label="Rig" value={rigId} onChange={event => setRigId(event.target.value)}>
            {rigs.map(rig => <MenuItem key={rig.id} value={rig.id}>{rig.rig_code} {rig.rig_name}</MenuItem>)}
          </Select>
        </FormControl>
        <FormControl size="small">
          <InputLabel>Scope</InputLabel>
          <Select label="Scope" value={rigScope} onChange={event => setRigScope(event.target.value)}>
            <MenuItem value="drilling">Drilling</MenuItem>
            <MenuItem value="completion">Completion</MenuItem>
          </Select>
        </FormControl>
        <TextField label="Effective from" type="datetime-local" required value={rigFrom}
          onChange={event => setRigFrom(event.target.value)} InputLabelProps={{ shrink: true }}
          helperText="Cannot be in the future."/>
        <TextField label="Reason" required value={rigReason} onChange={event => setRigReason(event.target.value)}
          inputProps={{ maxLength: 1000 }} multiline minRows={2}/>
        <Alert severity="info" sx={{ fontSize: 12 }}>
          Mud movements recorded under the previous rig are reviewed for confirmation before the handover completes.
        </Alert>
      </Box>
    </FormDialog>}

    {action?.kind === 'rig-close' && <FormDialog
      open
      title={`Close rig window — ${action.assignment.rig_code}`}
      subtitle="The handover instant closes this window; the reason is kept with the row forever."
      onClose={closeAction}
      onSubmit={submitRigClose}
      busy={busy}
      submitLabel="Close window"
      submitDisabled={!canManage || (outcomeNeedsReview && !outcomeReviewed)}
    >
      <Box display="grid" gap={1.5}>
        {actionFeedback}
        <TextField label="Effective to" type="datetime-local" required value={rigCloseAt}
          onChange={event => setRigCloseAt(event.target.value)} InputLabelProps={{ shrink: true }}/>
        <TextField label="Reason" required value={rigCloseReason} onChange={event => setRigCloseReason(event.target.value)}
          inputProps={{ maxLength: 1000 }} multiline minRows={2}/>
        <Box display="flex" alignItems="center" gap={1}>
          <input type="checkbox" id="rig-confirm-deps" checked={rigConfirmDeps}
            onChange={event => setRigConfirmDeps(event.target.checked)}/>
          <Typography fontSize={12.5} component="label" htmlFor="rig-confirm-deps">
            I reviewed the mud movements recorded under the outgoing rig
          </Typography>
        </Box>
      </Box>
    </FormDialog>}

    {action?.kind === 'policy-set' && <FormDialog
      open
      title={`Casing policy — ${action.path.path_code}`}
      subtitle="Sets the path's policy window from an effective date; the previous window closes there."
      onClose={closeAction}
      onSubmit={submitPolicy}
      busy={busy}
      submitLabel="Set policy"
      submitDisabled={!canManage || (outcomeNeedsReview && !outcomeReviewed)}
    >
      <Box display="grid" gap={1.5}>
        {actionFeedback}
        <FormControl size="small">
          <InputLabel>Drilling policy</InputLabel>
          <Select label="Drilling policy" value={polId} onChange={event => setPolId(event.target.value)}>
            {policyOptions.map(policy => <MenuItem key={policy.id} value={policy.id}>
              {policy.code} {policy.name}
            </MenuItem>)}
          </Select>
        </FormControl>
        <TextField label="Effective from" type="datetime-local" required value={polFrom}
          onChange={event => setPolFrom(event.target.value)} InputLabelProps={{ shrink: true }}/>
        <TextField label="Reason" value={polReason} onChange={event => setPolReason(event.target.value)}
          inputProps={{ maxLength: 1000 }} helperText="Why this path takes the policy (recorded with the window)."/>
        <Alert severity="info" sx={{ fontSize: 12 }}>
          Only Drilling-scope policies apply to drilling paths. Work already issued keeps the policy it was issued under.
        </Alert>
      </Box>
    </FormDialog>}
  </PanelDialog>
}
