import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AddRounded, AltRouteRounded, HistoryRounded, PlayArrowRounded, SwapHorizRounded, TuneRounded,
} from '@mui/icons-material'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, FormControl,
  IconButton, InputLabel, MenuItem, Select, Tab, Tabs, TextField, Typography,
} from '@mui/material'
import { ErrorMessage, FormDialog, PanelDialog, Tag } from './Common'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import {
  createRigAssignment, closeRigAssignment, getRollout, getPathTree, initiateSidetrack,
  isRolloutGate, listIntervals, listPolicyHistory, listRigAssignments, recordAdvance,
  setPathPolicy, transitionPath, wellboreMode, type DrilledInterval, type PathPolicyRow,
  type PathTree, type RigAssignment, type RolloutSetting, type SectionInstance, type WellPath,
} from '../lib/drillingPaths'
import type { MasterDataRecord } from '../lib/masterData'
import type { Rig } from '../lib/rigWell'
import { formatWatDateTime } from '../lib/time'

type Props = {
  open: boolean
  well: { id: string; code: string; name: string; scopeEligible?: boolean } | null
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

/** One wellbore register dialog: paths, advances, rig handovers, policy history. */
export default function WellPathsDialog({ open, well, onClose, onChanged, onOpenSettings, onAddMainHoleRevision, onConfigureInitialPaths, initialTab = 0 }: Props) {
  const { can, user } = useAuth()
  const canPaths = can('rig-well:paths')
  const canUpdateWell = can('rig-well:update')
  const canVerify = can('rig-well:verify')
  const canPlanAdjust = can('rig-well:plan-adjust')
  const canRead = can('rig-well:read')
  const [tab, setTab] = useState(initialTab)
  const [tree, setTree] = useState<PathTree | null>(null)
  const [intervals, setIntervals] = useState<DrilledInterval[]>([])
  const [assignments, setAssignments] = useState<RigAssignment[]>([])
  const [policies, setPolicies] = useState<PathPolicyRow[]>([])
  const [rigs, setRigs] = useState<Rig[]>([])
  const [policyOptions, setPolicyOptions] = useState<MasterDataRecord[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [gateMessage, setGateMessage] = useState('')
  const [rollout, setRollout] = useState<RolloutSetting | null>(null)
  const [settingsSyncBlocked, setSettingsSyncBlocked] = useState(false)
  const currentTree = Boolean(tree && tree.well_id === well?.id)
  const managementAvailable = !settingsSyncBlocked && Boolean(rollout?.enhanced_reporting && rollout.enhanced_writes && currentTree && well?.scopeEligible !== false)
  const canManage = managementAvailable && canPaths
  const canChangePaths = managementAvailable && canUpdateWell && currentTree
  const activeTree = currentTree ? tree : null
  const [action, setAction] = useState<Action>(null)
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')
  const generation = useRef(0)
  const inFlightPanels = useRef(new Map<string, Promise<unknown>>())
  const loadedPanels = useRef(new Set<string>())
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
  // Record advance form
  const [advFrom, setAdvFrom] = useState('')
  const [advTo, setAdvTo] = useState('')
  const [advUnit, setAdvUnit] = useState<'m' | 'ft'>('m')
  const [advKind, setAdvKind] = useState<'new_hole' | 'reaming' | 'enlargement' | 'trip' | 'repeat_pass' | 'other'>('new_hole')
  const [advEvidence, setAdvEvidence] = useState('')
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
    setStParentInstance(''); setStProposedTd(''); setStIncident('')
    setAdvFrom(''); setAdvTo(''); setAdvUnit('m'); setAdvKind('new_hole'); setAdvEvidence('')
    setTrStatus('active'); setTrReason('')
    setRigId(''); setRigScope('drilling'); setRigFrom(''); setRigReason('')
    setRigCloseAt(''); setRigCloseReason(''); setRigConfirmDeps(false)
    setPolId(''); setPolFrom(''); setPolReason('')
    setActionError('')
  }

  const load = useCallback(async (requestedTab = tab, refreshSettings = false) => {
    if (!well || !canRead) return false
    if (refreshSettings) generation.current += 1
    const currentGeneration = generation.current
    setLoading(true)
    setError('')
    if (refreshSettings) {
      loadedPanels.current.clear()
      setTree(null); setIntervals([]); setAssignments([]); setPolicies([])
      setRollout(null)
      setSettingsSyncBlocked(true)
    }
    try {
      let currentSettings = rollout
      if (refreshSettings || !currentSettings) {
        currentSettings = await getRollout(user?.organization_slug ?? 'current')
        if (generation.current !== currentGeneration) return false
        setRollout(currentSettings)
        setSettingsSyncBlocked(false)
      }
      if (!currentSettings.enhanced_reporting) {
        setTree(null); setIntervals([]); setAssignments([]); setPolicies([])
        setGateMessage('Wellbore reporting is off for this workspace. A workspace owner can enable it under Rig & Well Management → Wellbore Settings.')
        setError('')
        return true
      }
      setGateMessage(currentSettings.enhanced_writes ? '' : 'You can view wellbore records. Management is off for this workspace.')
      const requestPanel = async <T,>(key: string, operation: () => Promise<T>, apply: (value: T) => void) => {
        const resourceKey = `${user?.organization_slug ?? 'current'}:${well.id}:${key}`
        const requestKey = `${currentGeneration}:${resourceKey}`
        if (loadedPanels.current.has(requestKey)) return
        let request = inFlightPanels.current.get(resourceKey) as Promise<T> | undefined
        if (!request) {
          request = operation()
          inFlightPanels.current.set(resourceKey, request)
        }
        try {
          const value = await request
          if (generation.current === currentGeneration) {
            apply(value)
            loadedPanels.current.add(requestKey)
          }
        } finally {
          if (inFlightPanels.current.get(resourceKey) === request) inFlightPanels.current.delete(resourceKey)
        }
      }
      if (requestedTab === 0) {
        if (!tree || refreshSettings) {
          await requestPanel('tree', () => getPathTree(well.id), value => setTree(value))
        }
        const treeKey = `${currentGeneration}:${user?.organization_slug ?? 'current'}:${well.id}:tree`
        if (generation.current === currentGeneration && (tree || loadedPanels.current.has(treeKey))) {
          await requestPanel('intervals', () => listIntervals(well.id), value => setIntervals(value))
        }
      } else if (requestedTab === 1) {
        await requestPanel('rig-history', () => listRigAssignments(well.id), value => setAssignments(value.assignments))
      } else if (requestedTab === 2) {
        await requestPanel('policy-history', () => listPolicyHistory(well.id), value => setPolicies(value.policy_history))
      }
      return true
    } catch (caught) {
      if (generation.current !== currentGeneration) return false
      if (isRolloutGate(caught)) {
        setTree(null); setIntervals([]); setAssignments([]); setPolicies([])
        setGateMessage(caught instanceof Error ? caught.message : 'Wellbore reporting is no longer available.')
      } else {
        if (refreshSettings) setSettingsSyncBlocked(true)
        setError(caught instanceof Error ? caught.message : 'Wellbore information could not be loaded. Try again.')
      }
      return false
    } finally {
      if (generation.current === currentGeneration) setLoading(false)
    }
  }, [well?.id, canRead, rollout, tab, user?.organization_slug])

  useEffect(() => {
    generation.current += 1
    loadedPanels.current.clear()
    setTree(null); setIntervals([]); setAssignments([]); setPolicies([])
    setRollout(null); setSettingsSyncBlocked(false); setError(''); setGateMessage(''); setLoading(false)
    setAction(null); setOutcomeNeedsReview(false); setOutcomeReviewed(false); setReconcileReady(false)
    if (open && well) {
      setTab(initialTab)
      resetForms()
      void load(initialTab, true)
    }
    return () => { generation.current += 1 }
    // Initial settings are intentionally fetched once per dialog/well open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, well?.id, user?.organization_slug])

  useEffect(() => {
    if (!open || !well || !canManage || !action) return
    const currentGeneration = generation.current
    if (action.kind === 'rig-open') {
      void api<Rig[]>('/rig-well/rigs', { silent: true })
        .then(rows => { if (generation.current === currentGeneration) setRigs(rows) })
        .catch(caught => {
          if (generation.current === currentGeneration) {
            setRigs([])
            setActionError(caught instanceof Error ? caught.message : 'Rig choices could not be loaded.')
          }
        })
    }
    if (action.kind === 'policy-set') {
      void api<MasterDataRecord[]>('/master-data/casing-policies', { silent: true })
        .then(rows => { if (generation.current === currentGeneration) setPolicyOptions(rows.filter(row => !row.is_deleted && row.policy_scope === 'Drilling')) })
        .catch(caught => {
          if (generation.current === currentGeneration) {
            setPolicyOptions([])
            setActionError(caught instanceof Error ? caught.message : 'Drilling policy choices could not be loaded.')
          }
        })
    }
  }, [open, well?.id, canManage, action?.kind])

  const parentInstances = useMemo(() => {
    if (!activeTree) return [] as SectionInstance[]
    if (action?.kind !== 'sidetrack') return []
    return activeTree.sections.filter(section => section.path_id === action.parent.id)
  }, [activeTree, action])

  const closeAction = () => { setAction(null); resetForms() }

  const runAction = async (operation: () => Promise<unknown>, permitted: boolean = canPaths) => {
    const reconcileTab = action?.kind === 'rig-open' || action?.kind === 'rig-close' ? 1
      : action?.kind === 'policy-set' ? 2 : 0
    if (!managementAvailable || !currentTree || !permitted) {
      setActionError('Management is unavailable until current workspace settings and this well’s tree are confirmed.')
      return
    }
    setBusy(true)
    setActionError('')
    setOutcomeNeedsReview(false)
    setOutcomeReviewed(false)
    setReconcileReady(false)
    try {
      await operation()
      closeAction()
      await load(reconcileTab, true)
      onChanged?.()
    } catch (caught) {
      if (isRolloutGate(caught)) {
        setActionError(caught instanceof Error ? caught.message : 'The workspace setting changed. Review it before submitting again.')
        await load(reconcileTab, true)
      } else {
        const apiError = caught as Error & { code?: string }
        setActionError(apiError.message || 'The change could not be saved')
        if (apiError.code === 'write-outcome-unknown') {
          setOutcomeNeedsReview(true)
          setOutcomeReviewed(false)
          const reconciled = await load(reconcileTab, true)
          setReconcileReady(Boolean(reconciled))
        } else if (['PATH_ALREADY_EXISTS', 'PATH_CONCURRENT_CHANGE', 'PATH_REVISION_CONFLICT', 'PATH_STATE_CONFLICT', 'INVALID_SCOPE'].includes(apiError.code ?? '')) {
          await load(reconcileTab, true)
        }
      }
    } finally {
      setBusy(false)
    }
  }


  const submitSidetrack = () => {
    if (!well || action?.kind !== 'sidetrack') return
    const kickoff = num(stKickoff)
    if (kickoff === null) { setActionError('Kickoff MD is required'); return }
    if (!stAt) { setActionError('The field decision date and time is required'); return }
    return runAction(() => initiateSidetrack(well.id, action.parent.id, {
      decision_at: new Date(stAt).toISOString(),
      reason: stReason.trim(),
      evidence: stEvidence.trim(),
      kickoff_md: kickoff,
      kickoff_unit: stKickoffUnit,
      parent_section_instance_id: stParentInstance || null,
      proposed_td: num(stProposedTd),
      incident_description: stIncident.trim(),
    }))
  }

  const submitAdvance = () => {
    if (!well || action?.kind !== 'advance') return
    const from = num(advFrom)
    const to = num(advTo)
    if (from === null || to === null) { setActionError('From and to MD are required'); return }
    return runAction(() => recordAdvance(well.id, {
      path_id: action.path.id,
      from_md: from,
      to_md: to,
      input_unit: advUnit,
      work_kind: advKind,
      evidence: advEvidence.trim(),
    }), canVerify)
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
            {canVerify && ['active', 'suspended'].includes(path.status) &&
              <Button size="small" variant="outlined" startIcon={<PlayArrowRounded sx={{ fontSize: 15 }}/>}
                onClick={() => { resetForms(); setAction({ kind: 'advance', path }) }} disabled={!managementAvailable || (outcomeNeedsReview && !outcomeReviewed)}>
                Record advance
              </Button>}
            {canPaths && sidetrackEligible &&
              <Button size="small" variant="outlined" startIcon={<AltRouteRounded sx={{ fontSize: 15 }}/>}
                onClick={() => { resetForms(); setAction({ kind: 'sidetrack', parent: path }) }} disabled={!canManage || (outcomeNeedsReview && !outcomeReviewed)}>
                Initiate sidetrack
              </Button>}
            {canPaths && (TRANSITIONS[path.status] ?? []).length > 0 &&
              <IconButton size="small" title="Change status" onClick={() => { resetForms(); setAction({ kind: 'transition', path }) }} disabled={!canManage}>
                <SwapHorizRounded fontSize="small"/>
              </IconButton>}
            {canPaths && !['completed', 'abandoned', 'cancelled'].includes(path.status) &&
              <IconButton size="small" title="Casing policy for this path" onClick={() => { resetForms(); setAction({ kind: 'policy-set', path }) }} disabled={!canManage}>
                <TuneRounded fontSize="small"/>
              </IconButton>}
          </Box>
          <Box display="flex" gap={2.5} mt={0.75} flexWrap="wrap">
            <Typography color="text.secondary" fontSize={11.5}>
              Planned TD {path.planned_td_m ? `${path.planned_td_m} m` : '—'} · Actual TD {path.actual_td_m ? `${path.actual_td_m} m` : '—'}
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

  const actionFeedback = <>
    <ErrorMessage message={actionError}/>
    {outcomeNeedsReview && <Alert severity="warning" sx={{ fontSize: 12 }}>
      The previous save may have reached the server. Review the refreshed record before any new submission.{' '}
      {!reconcileReady
        ? <Button size="small" onClick={async () => setReconcileReady(await load(tab, true))} disabled={loading}>Refresh and reconcile</Button>
        : <Button size="small" onClick={() => setOutcomeReviewed(true)} disabled={outcomeReviewed}>I reviewed the current records; allow one new submission</Button>}
    </Alert>}
  </>

  const roots = (pathsByParent.get(null) ?? []).length
    ? pathsByParent.get(null)!
    : (activeTree?.paths ?? []).filter(path => !path.parent_path_id || !activeTree?.paths.some(item => item.id === path.parent_path_id))

  const reportingAvailable = Boolean(rollout?.enhanced_reporting && currentTree)
  const hasPilotHole = Boolean(activeTree?.paths.some(path => path.path_type === 'PH'))
  const hasMainHole = Boolean(activeTree?.paths.some(path => path.path_type === 'MH'))
  const initialPathEligible = reportingAvailable && canChangePaths && activeTree?.paths.length === 0 && Boolean(onConfigureInitialPaths)
  const footer = <Button color="inherit" onClick={onClose}>Close</Button>

  return <PanelDialog
    open={open}
    title={`Wellbore paths — ${well?.code ?? ''}`}
    subtitle={`${well?.name ?? ''} · one physical well, separate approved funding, one chronological path history`}
    onClose={onClose}
    footer={footer}
    maxWidth="lg"
  >
    <ErrorMessage message={error}/>
    {error && !rollout && <Button size="small" onClick={() => void load(tab, true)} disabled={loading}>Retry settings</Button>}
    {gateMessage && <Alert severity={rollout?.enhanced_reporting ? 'info' : 'warning'} sx={{ mb: 1.5, fontSize: 12.5 }}
      action={rollout?.can_manage_rollout && (!rollout.enhanced_reporting || !rollout.enhanced_writes) && onOpenSettings
        ? <Button color="inherit" size="small" onClick={() => onOpenSettings(tab)}>Open Wellbore Settings</Button>
        : undefined}>{gateMessage}</Alert>}

    {rollout?.enhanced_reporting && <Tabs value={tab} onChange={(_event, value) => { setTab(value); void load(value, false) }} sx={{ mb: 1.5, minHeight: 36, '& .MuiTab-root': { minHeight: 36, fontSize: 12.5 } }}>
      <Tab label="Paths & advances"/>
      <Tab label="Rig history"/>
      <Tab label="Policy history"/>
    </Tabs>}

    {loading || (Boolean(rollout?.enhanced_reporting) && !currentTree && !error)
      ? <Box display="flex" justifyContent="center" py={5}><CircularProgress size={28}/></Box>
      : !rollout?.enhanced_reporting ? null
      : error ? <Button size="small" onClick={() => void load(tab, true)} disabled={loading}>Retry current panel</Button>
      : tab === 0 && <Box>
        <Box display="flex" gap={1} mb={1.5} flexWrap="wrap" alignItems="center">
          {initialPathEligible && <Button size="small" variant="contained" startIcon={<AddRounded sx={{ fontSize: 16 }}/>} onClick={onConfigureInitialPaths}>
            Configure original paths
          </Button>}
          {reportingAvailable && canManage && hasPilotHole && !hasMainHole && canPlanAdjust && onAddMainHoleRevision &&
            <Button size="small" variant="contained" startIcon={<AddRounded sx={{ fontSize: 16 }}/>} onClick={onAddMainHoleRevision}>
              Propose Main Hole — Plan Adjustment
            </Button>}
          <Box flex={1}/>
          <Button size="small" startIcon={<HistoryRounded sx={{ fontSize: 15 }}/>} onClick={() => void load(tab, true)}>
            Refresh
          </Button>
        </Box>
        {!roots.length
          ? <Typography color="text.secondary" fontSize={12.5} py={3}>
            No paths recorded yet. A conventional well starts with a Main Hole; a Pilot Hole can be added before the main hole begins.
          </Typography>
          : roots.map(path => renderPath(path, 0))}
        {!canRead && <Typography color="text.secondary" fontSize={12}>Read permission for Rig & Well is required.</Typography>}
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

    {/* ------------------------------------------------------------------ */}
    {/* Action dialogs                                                       */}
    {/* ------------------------------------------------------------------ */}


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
        <TextField label="Decision date & time" type="datetime-local" required value={stAt}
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
      submitDisabled={!canManage || (outcomeNeedsReview && !outcomeReviewed)}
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
        <TextField label="Evidence" value={advEvidence} onChange={event => setAdvEvidence(event.target.value)}
          inputProps={{ maxLength: 1000 }} helperText="WAT report or daily record this advance comes from."/>
        <Alert severity="info" sx={{ fontSize: 12 }}>
          Trips, reaming and repeat passes never add to the path's new drilled length.
        </Alert>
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
