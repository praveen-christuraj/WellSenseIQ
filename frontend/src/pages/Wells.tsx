import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link as RouterLink, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { AddRounded, ArrowDropDownRounded, DeleteOutlineRounded, EditOutlined, ListAltRounded, TuneRounded } from '@mui/icons-material'
import { Alert, Box, Button, CircularProgress, Divider, IconButton, ListItemText, ListSubheader, Menu, MenuItem, Paper, Tab, Tabs, TextField, Tooltip, Typography } from '@mui/material'
import type { ColDef } from 'ag-grid-community'
import { DataTable } from '../components/DataTable'
import { ErrorMessage, FormDialog, PageHeading, Tag, useFormDirty } from '../components/Common'
import { Caution, RestoreCautions } from '../components/ui/Caution'
import { ImportDialog } from '../components/ImportDialog'
import { PlanAdjustmentDialog } from '../components/PlanAdjustmentDialog'
import WellPathsDialog from '../components/WellPathsDialog'
import WellboreAnnualDialog from '../components/WellboreAnnualDialog'
import { WellConfigurationDialog } from '../components/WellConfigurationDialog'
import { CasingPolicyAssignDialog, type PolicyAssignTarget } from '../components/CasingPolicyAssignDialog'
import { LifecycleHistory, PlanStatusTag, WellStatusTag, WellTransitionDialog } from '../components/WellLifecycle'
import { useAuth } from '../context/AuthContext'
import { api, body } from '../lib/api'
import { rolloutSessionKey } from '../lib/drillingPaths'
import type { ImportRow } from '../lib/export'
import {
  emptyWellForm,
  formatDays,
  formatDepth,
  planLabel,
  scopeTransitions,
  trackingLabel,
  WELL_IMPORT_HEADERS,
  WELL_IMPORT_OPTIONAL_HEADERS,
  type BlockOption,
  type CasingPolicyOption,
  type ImportResult,
  type RigOption,
  type Well,
  type WellConfigurationScope,
  type WellPayload,
  type WellStatus,
  type WellTransitionOption,
} from '../lib/rigWell'
import { formatWatDate } from '../lib/time'

// One tab per well status, in ladder order. Each tab lists the scopes that carry
// that status, so a well drilling with its completion still planned shows its
// Drilling scope under Active and its Completion scope under Upcoming. The plan
// status (Draft / Configured / Completed) is a column, never a tab of its own.
type WellTab = WellStatus

const TABS: { key: WellTab; label: string; hint: string }[] = [
  {
    key: 'upcoming', label: 'Upcoming',
    hint: 'Created and under planning — budgetable once the plan is configured, not yet started. Starting a scope moves it to Active.',
  },
  {
    key: 'active', label: 'Active',
    hint: 'Operations are running. Daily costs, AFEs and plan adjustments are accepted while the plan is Configured.',
  },
  {
    key: 'final_review', label: 'Final review',
    hint: 'Operations have ended and the plan is closed. Costs are reviewed here before the scope is signed off as Completed.',
  },
  {
    key: 'completed', label: 'Completed',
    hint: 'Signed off. Plan and daily costs are locked; a completed scope can be rolled back to Final review.',
  },
]

type ScopeRow = { well: Well; scope: WellConfigurationScope }

// The casing (Drilling) or completion (Completion) policy a scope is tracked against.
function scopePolicyId(well: Well, scope: WellConfigurationScope): string | null {
  return (scope === 'completion' ? well.completion_casing_policy_id : well.drilling_casing_policy_id) ?? null
}

// Filter value for live scopes that have no policy yet (the bulk-assignment worklist).
const MISSING_POLICY = '__missing__'

function PolicyCell({ well, scope }: { well: Well; scope: WellConfigurationScope }) {
  const code = scope === 'completion' ? well.completion_casing_policy_code : well.drilling_casing_policy_code
  const name = scope === 'completion' ? well.completion_casing_policy_name : well.drilling_casing_policy_name
  if (!code) return <Box display="flex" alignItems="center" height="100%"><Tag tone="warning">No policy</Tag></Box>
  return (
    <Box display="flex" flexDirection="column" justifyContent="center" height="100%" lineHeight={1.25} minWidth={0}>
      <Typography fontSize={12.5} fontWeight={700}>{code}</Typography>
      <Typography fontSize={11} color="text.secondary" noWrap>{name}</Typography>
    </Box>
  )
}

function scopeState(well: Well, scope: WellConfigurationScope) {
  return scope === 'completion'
    ? {
        status: well.completion_status,
        config_status: well.completion_config_status,
        section_count: well.completion_section_count,
        sub_activity_count: well.completion_sub_activity_count ?? 0,
        total_depth: well.completion_total_depth,
        total_depth_m: well.completion_total_depth_m,
        total_days: well.completion_total_days,
        depth_unit: well.completion_depth_unit,
      }
    : {
        status: well.status,
        config_status: well.config_status,
        section_count: well.section_count,
        sub_activity_count: well.drilling_sub_activity_count ?? 0,
        total_depth: well.total_depth,
        total_depth_m: well.total_depth_m,
        total_days: well.total_days,
        depth_unit: well.depth_unit,
      }
}

function scopeName(scope: WellConfigurationScope) {
  return scope === 'drilling' ? 'Drilling' : 'Completion'
}

export function WellActions({
  well,
  scope,
  canEdit,
  canDelete,
  canAdjustPlan,
  canPaths,
  onEdit,
  onConfigure,
  onDelete,
  onTransition,
  onAdjustPlan,
  onActivateOtherScope,
  onHistory,
  onPaths,
}: {
  well: Well
  scope: WellConfigurationScope
  canEdit: boolean
  canDelete: boolean
  canAdjustPlan: boolean
  canPaths: boolean
  onEdit: () => void
  onConfigure: () => void
  onDelete: () => void
  onTransition: (option: WellTransitionOption) => void
  onAdjustPlan: () => void
  onActivateOtherScope: (otherScope: WellConfigurationScope) => void
  onHistory?: () => void
  onPaths: () => void
}) {
  const plan = scopeState(well, scope)
  const label = scopeName(scope)
  const otherScope: WellConfigurationScope = scope === 'drilling' ? 'completion' : 'drilling'
  const otherIsMissing = otherScope === 'completion' ? well.completion_purged : well.drilling_purged
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const menuOpen = Boolean(anchor)
  const close = () => setAnchor(null)
  // The server lists every move that starts at this scope's status and says
  // whether it is possible now. A move the role is not allowed to make is not
  // offered at all; a move with a missing precondition is shown with the reason.
  const moves = scopeTransitions(well, scope).filter(option => option.permitted !== false)
  const forward = moves.filter(option => option.direction === 'forward')
  const rollback = moves.filter(option => option.direction === 'rollback')
  const moveItem = (option: WellTransitionOption) => (
    <MenuItem
      key={option.action}
      disabled={!option.allowed}
      onClick={() => { if (!option.allowed) return; close(); onTransition(option) }}
      sx={{ alignItems: 'flex-start', whiteSpace: 'normal', maxWidth: 380, '&.Mui-disabled': { opacity: 1 } }}
    >
      <ListItemText
        primary={option.label}
        secondary={option.allowed ? undefined : option.reason}
        primaryTypographyProps={{ fontSize: 13.5, color: option.allowed ? 'text.primary' : 'text.disabled' }}
        secondaryTypographyProps={{ fontSize: 11.5, color: 'text.secondary' }}
      />
    </MenuItem>
  )
  const subheader = (text: string) => (
    <ListSubheader key={text} sx={{ lineHeight: '28px', fontSize: 10.5, fontWeight: 800, letterSpacing: '.06em', bgcolor: 'transparent' }}>
      {text}
    </ListSubheader>
  )
  return (
    <Box display="flex" alignItems="center" height="100%" gap={.1}>
      {canEdit && <Button size="small" aria-label={`Edit well ${well.well_code}`} onClick={onEdit} startIcon={<EditOutlined sx={{ fontSize: 15 }}/>}>Edit</Button>}
      <Tooltip title={`View or edit ${label.toLowerCase()} well plan`}>
        <IconButton size="small" aria-label={`${canEdit ? 'Configure' : 'View'} ${label} plan ${well.well_code}`} onClick={onConfigure}><TuneRounded fontSize="small"/></IconButton>
      </Tooltip>
      <Tooltip title={`Open ${label.toLowerCase()} sub activities`}>
        <IconButton
          component={RouterLink}
          to={`/rig-well/sub-activities?rig_id=${encodeURIComponent(well.rig_id)}&well_id=${encodeURIComponent(well.id)}&scope=${scope}`}
          size="small"
          aria-label={`Open ${label} sub activities for ${well.well_code}`}
        >
          <ListAltRounded fontSize="small"/>
        </IconButton>
      </Tooltip>
      {canAdjustPlan && plan.config_status !== 'draft' && <Tooltip title={`SOW plan adjustments (${label.toLowerCase()} planned days)`}>
        <Button size="small" onClick={onAdjustPlan}>Plan adj.</Button>
      </Tooltip>}
      {canPaths && <Tooltip title="Wellbore paths, sidetracks, advances, rig and policy history">
        <Button size="small" onClick={onPaths}>Paths</Button>
      </Tooltip>}
      {(moves.length > 0 || canEdit || canDelete || onHistory) && <>
        <Button size="small" color="inherit" endIcon={<ArrowDropDownRounded/>} aria-label={`Change ${label} status of ${well.well_code}`} onClick={event => setAnchor(event.currentTarget)}>Status</Button>
        <Menu anchorEl={anchor} open={menuOpen} onClose={close}>
          {onHistory && <MenuItem onClick={() => { close(); onHistory() }}>Status history</MenuItem>}
          {forward.length > 0 && subheader('MOVE FORWARD')}
          {forward.map(moveItem)}
          {rollback.length > 0 && subheader('ROLL BACK ONE STEP')}
          {rollback.map(moveItem)}
          {moves.length > 0 && (canEdit && otherIsMissing || canDelete) && <Divider key="divider" />}
          {canEdit && otherIsMissing && <MenuItem onClick={() => { close(); onActivateOtherScope(otherScope) }}>Add {scopeName(otherScope)} scope</MenuItem>}
          {canDelete && <MenuItem sx={{ color: 'error.main' }} onClick={() => { close(); onDelete() }}>Move {label} scope to Deleted Entries</MenuItem>}
        </Menu>
      </>}
    </Box>
  )
}

const SCOPE_PRESETS: { value: string; label: string; scopes: WellConfigurationScope[] }[] = [
  { value: 'both', label: 'Drilling & Completion', scopes: ['drilling', 'completion'] },
  { value: 'drilling', label: 'Drilling only (no completion planned)', scopes: ['drilling'] },
  { value: 'completion', label: 'Completion only', scopes: ['completion'] },
]

function scopePresetValue(scopes: WellConfigurationScope[]): string {
  if (scopes.includes('drilling') && scopes.includes('completion')) return 'both'
  if (scopes.includes('completion')) return 'completion'
  return 'drilling'
}

const CAUTION_PAGE = 'wells'

export default function Wells() {
  const { user } = useAuth()
  const sessionKey = rolloutSessionKey(user)
  return sessionKey ? <WellsRegister key={sessionKey} sessionKey={sessionKey}/> : null
}

function WellsRegister({ sessionKey }: { sessionKey: string }) {
  const { can } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab')
  const active: WellTab = TABS.some(tab => tab.key === requested) ? (requested as WellTab) : 'upcoming'
  const [rows, setRows] = useState<Well[]>([])
  const [rigs, setRigs] = useState<RigOption[]>([])
  const [blocks, setBlocks] = useState<BlockOption[]>([])
  const [blockFilter, setBlockFilter] = useState('')
  const [selectedRows, setSelectedRows] = useState<ScopeRow[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [formOpen, setFormOpen] = useState(false)
  const [formRecord, setFormRecord] = useState<Well | null>(null)
  const [form, setForm] = useState<WellPayload>(emptyWellForm)
  const formDirty = useFormDirty(form, formOpen)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [importOpen, setImportOpen] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleteRecord, setDeleteRecord] = useState<ScopeRow | null>(null)
  const [deleteError, setDeleteError] = useState('')
  const [deleting, setDeleting] = useState(false)
  const [configurationTarget, setConfigurationTarget] = useState<ScopeRow | null>(null)
  const [adjustTarget, setAdjustTarget] = useState<(ScopeRow & { intent?: 'add-main-hole' }) | null>(null)
  const [pathsTarget, setPathsTarget] = useState<(ScopeRow & { tab?: number }) | null>(null)
  const [annualOpen, setAnnualOpen] = useState(false)
  const loadedBlock = useRef<string | null>(null)
  const loadGeneration = useRef(0)
  const [historyTarget, setHistoryTarget] = useState<ScopeRow | null>(null)
  const [transitionTarget, setTransitionTarget] = useState<ScopeRow | null>(null)
  const [transitionOption, setTransitionOption] = useState<WellTransitionOption | null>(null)
  const [policies, setPolicies] = useState<CasingPolicyOption[]>([])
  const [policyFilter, setPolicyFilter] = useState('')
  const [assignOpen, setAssignOpen] = useState(false)

  const load = useCallback(async () => {
    const generation = ++loadGeneration.current
    loadedBlock.current = null
    setLoading(true)
    setError('')
    try {
      const query = blockFilter ? `?block_id=${encodeURIComponent(blockFilter)}` : ''
      const [wellRows, rigOptions, blockOptions, policyOptions] = await Promise.all([
        api<Well[]>(`/rig-well/wells${query}`),
        api<RigOption[]>('/rig-well/rigs/dropdown'),
        api<BlockOption[]>('/rig-well/blocks/dropdown'),
        // Policies are Master Data; a viewer without master-data:read still sees the register.
        api<CasingPolicyOption[]>('/master-data/casing-policies?include_deleted=false').catch(() => [] as CasingPolicyOption[]),
      ])
      if (generation !== loadGeneration.current) return
      loadedBlock.current = blockFilter
      setRows(wellRows)
      setRigs(rigOptions)
      setBlocks(blockOptions)
      setPolicies(policyOptions)
      setSelectedRows([])
    } catch (caught) {
      if (generation === loadGeneration.current) setError(caught instanceof Error ? caught.message : 'Wells could not be loaded')
    } finally {
      if (generation === loadGeneration.current) setLoading(false)
    }
  }, [blockFilter])

  useEffect(() => { void load(); return () => { loadGeneration.current += 1 } }, [load])

  const scopeRows = useMemo<ScopeRow[]>(() => rows.flatMap(well => {
    const out: ScopeRow[] = []
    if (!well.drilling_is_deleted) out.push({ well, scope: 'drilling' })
    if (!well.completion_is_deleted) out.push({ well, scope: 'completion' })
    return out
  }), [rows])

  useEffect(() => {
    const state = location.state as { reopenWellId?: string; reopenScope?: WellConfigurationScope; reopenPathsTab?: number; blockFilter?: string; policyFilter?: string; sessionKey?: string } | null
    if (!state?.reopenWellId || state.sessionKey !== sessionKey || loading) return
    const desiredBlock = state.blockFilter ?? ''
    if (blockFilter !== desiredBlock) {
      setBlockFilter(desiredBlock)
      return
    }
    if (loadedBlock.current !== blockFilter || error) return
    const target = scopeRows.find(row => row.well.id === state.reopenWellId && row.scope === state.reopenScope)
      ?? scopeRows.find(row => row.well.id === state.reopenWellId)
    if (!target) {
      setNotice('The well from the prior Paths view is no longer available in this workspace list.')
      navigate(`${location.pathname}${location.search}`, { replace: true, state: null })
      return
    }
    const tab = Number.isInteger(state.reopenPathsTab) ? Math.max(0, Math.min(3, state.reopenPathsTab!)) : 0
    setPathsTarget({ ...target, tab })
    setPolicyFilter(state.policyFilter ?? '')
    navigate(`${location.pathname}${location.search}`, { replace: true, state: null })
  }, [location, loading, blockFilter, error, scopeRows, navigate, sessionKey])

  const tabRows = useMemo<ScopeRow[]>(
    () => scopeRows.filter(row => scopeState(row.well, row.scope).status === active),
    [scopeRows, active],
  )

  // Scope rows per well status (the tabs) and per plan status (the summary line).
  const counts = useMemo(() => {
    const tally = {
      upcoming: 0, active: 0, final_review: 0, completed: 0,
      plan: { draft: 0, configured: 0, completed: 0 },
    }
    scopeRows.forEach(row => {
      const { status, config_status } = scopeState(row.well, row.scope)
      tally[status] += 1
      tally.plan[config_status] += 1
    })
    return tally
  }, [scopeRows])

  // Rows after the policy filter; the tab still decides which scopes are listed.
  const visibleRows = useMemo<ScopeRow[]>(() => {
    if (!policyFilter) return tabRows
    if (policyFilter === MISSING_POLICY) return tabRows.filter(row => !scopePolicyId(row.well, row.scope))
    return tabRows.filter(row => scopePolicyId(row.well, row.scope) === policyFilter)
  }, [tabRows, policyFilter])
  const missingPolicyCount = useMemo(
    () => scopeRows.filter(row => !scopePolicyId(row.well, row.scope)).length,
    [scopeRows],
  )
  const assignTargets = useMemo<PolicyAssignTarget[]>(
    () => selectedRows.map(row => ({ well_id: row.well.id, well_code: row.well.well_code, scope: row.scope })),
    [selectedRows],
  )
  // Which policy fields the form shows: only scopes that are live on the well.
  const formPolicyScopes = {
    drilling: formRecord ? !formRecord.drilling_is_deleted : form.scopes.includes('drilling'),
    completion: formRecord ? !formRecord.completion_is_deleted : form.scopes.includes('completion'),
  }

  const openCreate = () => {
    setFormRecord(null)
    setForm(emptyWellForm())
    setFormError('')
    setFormOpen(true)
  }
  const openEdit = (well: Well) => {
    setFormRecord(well)
    setForm({
      rig_id: well.rig_id,
      block_id: well.block_id,
      well_code: well.well_code,
      well_name: well.well_name,
      well_location: well.well_location,
      objective: well.objective,
      remarks: well.remarks,
      scopes: ['drilling', 'completion'],
      drilling_casing_policy_id: well.drilling_casing_policy_id ?? null,
      completion_casing_policy_id: well.completion_casing_policy_id ?? null,
    })
    setFormError('')
    setFormOpen(true)
  }

  const activateScope = async (well: Well, scope: WellConfigurationScope) => {
    setError('')
    try {
      await api(`/rig-well/wells/${well.id}/scopes/${scope}/activate`, { method: 'POST' })
      setNotice(`${scopeName(scope)} scope added to ${well.well_code}.`)
      await load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Well scope could not be added')
    }
  }

  const save = async () => {
    setSaving(true)
    setFormError('')
    const basePayload = {
      rig_id: form.rig_id,
      block_id: form.block_id,
      well_code: form.well_code.trim(),
      well_name: form.well_name.trim(),
      well_location: form.well_location.trim(),
      objective: form.objective.trim(),
      remarks: form.remarks.trim(),
    }
    try {
      if (formRecord) {
        // Only changed policies are sent: an unchanged policy is never re-sent, so a
        // started scope's policy cannot be cleared by accident (D2).
        const policyPayload: Partial<Pick<WellPayload, 'drilling_casing_policy_id' | 'completion_casing_policy_id'>> = {}
        if (form.drilling_casing_policy_id !== (formRecord.drilling_casing_policy_id ?? null)) {
          policyPayload.drilling_casing_policy_id = form.drilling_casing_policy_id
        }
        if (form.completion_casing_policy_id !== (formRecord.completion_casing_policy_id ?? null)) {
          policyPayload.completion_casing_policy_id = form.completion_casing_policy_id
        }
        await api(`/rig-well/wells/${formRecord.id}`, { method: 'PATCH', body: body({ ...basePayload, ...policyPayload }) })
        setNotice(`${formRecord.well_code} was updated.`)
      } else {
        const created = await api<Well>('/rig-well/wells', {
          method: 'POST',
          body: body({
            ...basePayload,
            scopes: form.scopes,
            drilling_casing_policy_id: form.scopes.includes('drilling') ? form.drilling_casing_policy_id : null,
            completion_casing_policy_id: form.scopes.includes('completion') ? form.completion_casing_policy_id : null,
          }),
        })
        setNotice(`${created.well_code} was created under ${created.rig_code} in block ${created.block_code}.`)
      }
      setFormOpen(false)
      setFormRecord(null)
      await load()
    } catch (caught) {
      setFormError(caught instanceof Error ? caught.message : 'Could not save this well')
    } finally {
      setSaving(false)
    }
  }

  const openDelete = (target?: ScopeRow) => {
    setDeleteRecord(target ?? null)
    setDeleteError('')
    setDeleteOpen(true)
  }
  const confirmDelete = async () => {
    setDeleting(true)
    setDeleteError('')
    const targets = deleteRecord ? [deleteRecord] : selectedRows
    try {
      if (deleteRecord) {
        await api(`/rig-well/wells/${deleteRecord.well.id}?scope=${deleteRecord.scope}`, { method: 'DELETE' })
      } else {
        await api('/rig-well/wells/bulk-delete', {
          method: 'POST',
          body: body({ items: targets.map(item => ({ id: item.well.id, scope: item.scope })) }),
        })
      }
      setDeleteOpen(false)
      setDeleteRecord(null)
      setSelectedRows([])
      setNotice(
        targets.length === 1
          ? `${targets[0].well.well_code} (${scopeName(targets[0].scope)}) was moved to Deleted Entries.`
          : `${targets.length} well scopes were moved to Deleted Entries.`,
      )
      await load()
    } catch (caught) {
      setDeleteError(caught instanceof Error ? caught.message : 'Could not move these well scopes to Deleted Entries')
    } finally {
      setDeleting(false)
    }
  }

  const importRows = async (importedRows: ImportRow[]): Promise<string[]> => {
    const result = await api<ImportResult>('/rig-well/wells/import', { method: 'POST', body: body({ rows: importedRows }) })
    await load()
    if (result.imported_count) setNotice(`Imported or updated ${result.imported_count} wells.`)
    if (!result.error_count) return []
    return [
      `Imported or updated ${result.imported_count} of ${importedRows.length} rows. Resolve the issues below and re-import failed rows.`,
      ...result.errors,
    ]
  }

  const onExport = async (format: 'csv' | 'xlsx' | 'pdf', recordCount: number) => {
    await api('/rig-well/export-audit', {
      method: 'POST',
      body: body({ module: 'wells', format, record_count: recordCount, include_deleted: false }),
    })
  }

  const openTransition = (row: ScopeRow, option: WellTransitionOption) => {
    setTransitionTarget(row)
    setTransitionOption(option)
  }
  const closeTransition = () => { setTransitionTarget(null); setTransitionOption(null) }
  const transitionDone = (option: WellTransitionOption) => {
    if (transitionTarget) {
      const state = scopeState(transitionTarget.well, transitionTarget.scope)
      const changes = [
        state.status !== option.to_status ? `well status ${trackingLabel(state.status)} → ${trackingLabel(option.to_status)}` : '',
        state.config_status !== option.to_plan ? `plan status ${planLabel(state.config_status)} → ${planLabel(option.to_plan)}` : '',
      ].filter(Boolean).join(', ')
      setNotice(
        `${transitionTarget.well.well_code} · ${scopeName(transitionTarget.scope)}: `
        + `${option.direction === 'rollback' ? 'rolled back' : 'updated'} — ${changes}.`,
      )
    }
    closeTransition()
    void load()
  }

  const columns = useMemo<ColDef<ScopeRow>[]>(() => [
    { headerName: 'WELL CODE', field: 'well.well_code', minWidth: 125, flex: .75 },
    { headerName: 'WELL NAME', field: 'well.well_name', minWidth: 180, flex: 1.1 },
    { headerName: 'RIG', field: 'well.rig_display', minWidth: 170, flex: 1 },
    { headerName: 'BLOCK', field: 'well.block_code', minWidth: 190, flex: 1, valueFormatter: params => params.data ? `${params.data.well.block_code} \u2014 ${params.data.well.block_name}` : '' },
    {
      headerName: 'POLICY', minWidth: 190, flex: 1,
      headerTooltip: 'Casing policy (Drilling) or completion policy (Completion) this scope is tracked against',
      valueGetter: params => {
        if (!params.data) return ''
        return (params.data.scope === 'completion' ? params.data.well.completion_casing_policy_code : params.data.well.drilling_casing_policy_code) ?? ''
      },
      cellRenderer: ({ data }: { data: ScopeRow }) => data && <PolicyCell well={data.well} scope={data.scope} />,
    },
    { headerName: 'SCOPE', field: 'scope', minWidth: 115, maxWidth: 130, cellRenderer: ({ data }: { data: ScopeRow }) => <Box display="flex" alignItems="center" height="100%"><Tag tone="info">{scopeName(data.scope)}</Tag></Box> },
    {
      headerName: 'WELL STATUS', minWidth: 135, maxWidth: 155,
      valueGetter: params => params.data ? trackingLabel(scopeState(params.data.well, params.data.scope).status) : '',
      cellRenderer: ({ data }: { data: ScopeRow }) => <Box display="flex" alignItems="center" height="100%"><WellStatusTag status={scopeState(data.well, data.scope).status} /></Box>,
    },
    {
      headerName: 'PLAN STATUS', minWidth: 135, maxWidth: 155,
      valueGetter: params => params.data ? planLabel(scopeState(params.data.well, params.data.scope).config_status) : '',
      cellRenderer: ({ data }: { data: ScopeRow }) => <Box display="flex" alignItems="center" height="100%"><PlanStatusTag status={scopeState(data.well, data.scope).config_status} /></Box>,
    },
    {
      headerName: 'PLANNED DEPTH (m)', minWidth: 165,
      valueGetter: params => {
        if (!params.data) return null
        const plan = scopeState(params.data.well, params.data.scope)
        return formatDepth(plan.total_depth, plan.depth_unit, plan.total_depth_m)
      },
    },
    {
      headerName: 'PLANNED DAYS', minWidth: 125,
      valueGetter: params => params.data ? formatDays(scopeState(params.data.well, params.data.scope).total_days) : '',
    },
    {
      headerName: 'ADJ PLANNED DAYS', field: 'well.adjusted_total_days', minWidth: 150,
      headerTooltip: 'Adjusted planned days from the approved plan adjustment (drilling scope)',
      valueGetter: params => {
        if (!params.data || params.data.scope !== 'drilling') return '\u2014'
        return params.data.well.adjusted_total_days == null ? '\u2014' : formatDays(params.data.well.adjusted_total_days)
      },
    },
    {
      headerName: 'SUB ACTIVITIES', minWidth: 125, maxWidth: 145,
      valueGetter: params => params.data ? scopeState(params.data.well, params.data.scope).sub_activity_count : 0,
      valueFormatter: params => Number(params.value ?? 0).toLocaleString(),
    },
    { headerName: 'UPDATED', field: 'well.updated_at', minWidth: 135, valueFormatter: params => params.value ? formatWatDate(params.value) : '' },
    {
      headerName: 'ACTIONS', width: 300, minWidth: 300, maxWidth: 300, flex: 0, sortable: false,
      cellRenderer: ({ data }: { data: ScopeRow }) => data && <WellActions
        well={data.well}
        scope={data.scope}
        canEdit={can('rig-well:update')}
        canDelete={can('rig-well:delete')}
        canAdjustPlan={can('rig-well:plan-adjust')}
        canPaths={can('rig-well:read')}
        onEdit={() => openEdit(data.well)}
        onConfigure={() => setConfigurationTarget(data)}
        onDelete={() => openDelete(data)}
        onTransition={option => openTransition(data, option)}
        onAdjustPlan={() => setAdjustTarget(data)}
        onActivateOtherScope={otherScope => void activateScope(data.well, otherScope)}
        onHistory={can('rig-well:read') ? () => setHistoryTarget(data) : undefined}
        onPaths={() => setPathsTarget(data)}
      />,
    },
  ], [can])

  const transitionState = transitionTarget ? scopeState(transitionTarget.well, transitionTarget.scope) : null
  const activeTab = TABS.find(tab => tab.key === active) ?? TABS[0]

  return (
    <>      <RestoreCautions page={CAUTION_PAGE}/>

      <PageHeading
        eyebrow="RIG & WELL MANAGEMENT / WELL REGISTER"
        title="Wells"
        subtitle="Every well belongs to one active rig. Each well tracks its Drilling and Completion scopes separately. A scope has a well status (Upcoming, Active, Final review, Completed) and a plan status (Draft, Configured, Completed); every status move can be rolled back one step from the Status menu."
        action={<Box display="flex" gap={1} flexWrap="wrap">
          {can('rig-well:read') && <Button variant="outlined" onClick={() => setAnnualOpen(true)}>Annual wellbore counts</Button>}
          <Button component={RouterLink} to="/rig-well/wellbore-settings" variant="outlined">Wellbore Settings</Button>
          <Button component={RouterLink} to="/rig-well/deleted" variant="outlined" startIcon={<DeleteOutlineRounded/>}>Deleted entries</Button>
          {can('rig-well:create') && <Button variant="contained" startIcon={<AddRounded/>} onClick={openCreate} disabled={!rigs.length || !blocks.length}>Add well</Button>}
        </Box>}
      />

      {!rigs.length && <Caution
        cautionKey="no-rigs"
        page={CAUTION_PAGE}
        signature={[rigs.length]}
        sx={{ mb: 1.8 }}
        action={can('rig-well:create') ? <Button component={RouterLink} to="/rig-well/rigs" size="small" color="inherit">Create a rig</Button> : undefined}
      >
        Create at least one active rig before adding wells. Rigs are maintained in the Rig register.
      </Caution>}
      {!blocks.length && <Caution
        cautionKey="no-blocks"
        page={CAUTION_PAGE}
        signature={[blocks.length]}
        sx={{ mb: 1.8 }}
        action={can('rig-well:create') ? <Button component={RouterLink} to="/rig-well/blocks" size="small" color="inherit">Create a block</Button> : undefined}
      >
        Create at least one active block before adding wells. Every well takes its block from the Block register, and the well register is segregated by block.
      </Caution>}
      {missingPolicyCount > 0 && <Caution
        cautionKey="casing-policy-missing"
        page={CAUTION_PAGE}
        signature={[missingPolicyCount]}
        sx={{ mb: 1.8 }}
        action={<Button size="small" color="inherit" onClick={() => setPolicyFilter(MISSING_POLICY)}>Show them</Button>}
      >
        {missingPolicyCount} well scope{missingPolicyCount === 1 ? ' has' : 's have'} no casing or completion policy. A scope cannot become Active until its policy is set, including Active wells loaded before policies existed. Filter to them, select them and use Assign policy.
      </Caution>}
      {notice && <Alert severity="success" onClose={() => setNotice('')} sx={{ mb: 1.5 }}>{notice}</Alert>}
      <ErrorMessage message={error} />

      <Box borderBottom={1} borderColor="divider" mb={2}>
        <Tabs value={active} onChange={(_event, value: WellTab) => setParams(value === 'upcoming' ? {} : { tab: value })} aria-label="Well register tabs">
          {TABS.map(tab => <Tab key={tab.key} value={tab.key} label={`${tab.label} (${counts[tab.key]})`} id={`wells-tab-${tab.key}`} aria-controls={`wells-panel-${tab.key}`} />)}
        </Tabs>
      </Box>
      <Box role="tabpanel" id={`wells-panel-${active}`} aria-labelledby={`wells-tab-${active}`}>
        <Paper variant="outlined" sx={{ p: { xs: 1.5, sm: 2.2 }, mb: 1.8, borderRadius: 1.5 }}>
          <Box display="flex" justifyContent="space-between" alignItems="center" gap={2} flexWrap="wrap">
            <Box>
              <Typography fontWeight={800} fontSize={15}>{activeTab.label} well scopes</Typography>
              <Typography color="text.secondary" fontSize={11.5} mt={.25}>{activeTab.hint}</Typography>
              <Typography color="text.secondary" fontSize={12} mt={.35}>
                Well status: {counts.upcoming} upcoming · {counts.active} active · {counts.final_review} in final review · {counts.completed} completed.
                {' '}Plan status: {counts.plan.draft} draft · {counts.plan.configured} configured · {counts.plan.completed} completed
                {blockFilter ? ` · segregated to ${blocks.find(block => block.id === blockFilter)?.display_name ?? 'the selected block'}` : '.'}
              </Typography>
            </Box>
            <Box display="flex" gap={1} flexWrap="wrap" alignItems="center">
              <TextField
                select
                size="small"
                label="Casing policy"
                value={policyFilter}
                onChange={event => setPolicyFilter(event.target.value)}
                sx={{ minWidth: 220 }}
              >
                <MenuItem value="">All policies</MenuItem>
                <MenuItem value={MISSING_POLICY}>No policy yet ({missingPolicyCount})</MenuItem>
                {policies.filter(policy => !policy.is_deleted).map(policy => (
                  <MenuItem key={policy.id} value={policy.id}>{policy.policy_scope} · {policy.code} — {policy.name}</MenuItem>
                ))}
              </TextField>
              <TextField
                select
                size="small"
                label="Segregate by block"
                value={blockFilter}
                onChange={event => setBlockFilter(event.target.value)}
                sx={{ minWidth: 245 }}
              >
                <MenuItem value="">All blocks ({blocks.reduce((total, block) => total + block.well_count, 0)} wells)</MenuItem>
                {blocks.map(block => <MenuItem key={block.id} value={block.id}>{block.display_name} ({block.well_count})</MenuItem>)}
              </TextField>
              {blockFilter && <Button size="small" variant="outlined" onClick={() => setBlockFilter('')}>Clear</Button>}
              {can('rig-well:update') && <Button variant="outlined" size="small" disabled={!selectedRows.length} onClick={() => setAssignOpen(true)}>
                Assign policy{selectedRows.length ? ` (${selectedRows.length})` : ''}
              </Button>}
              {can('rig-well:delete') && <Button color="error" variant="outlined" size="small" startIcon={<DeleteOutlineRounded/>} disabled={!selectedRows.length} onClick={() => openDelete()}>Move {selectedRows.length || ''} to Deleted Entries</Button>}
            </Box>
          </Box>
          {selectedRows.length > 0 && <Alert severity="info" sx={{ mt: 1.5 }}>
            {selectedRows.length} scope row{selectedRows.length === 1 ? '' : 's'} selected. Only the selected scope{selectedRows.length === 1 ? '' : 's'} will be moved to Deleted Entries; any active sibling scope remains untouched.
          </Alert>}
        </Paper>
        {loading ? <Box py={8} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={26} /></Box> : <DataTable
          fillHeight
          rows={visibleRows}
          columns={columns}
          rowKey={row => `${row.well.id}|${row.scope}`}
          searchPlaceholder="Search wells by code, rig, block, location, objective..."
          exportName={`wells-${active}`}
          onImport={can('rig-well:import') ? () => setImportOpen(true) : undefined}
          canExport={can('rig-well:export')}
          onExport={onExport}
          selectable={can('rig-well:delete') || can('rig-well:update')}
          onSelectionChange={setSelectedRows}
          emptyAction={can('rig-well:create') ? <Button variant="contained" size="small" startIcon={<AddRounded/>} onClick={openCreate} disabled={!rigs.length || !blocks.length}>Add the first well</Button> : undefined}
        />}
      </Box>

      <FormDialog
        open={formOpen}
        title={formRecord ? `Edit well ${formRecord.well_code}` : 'Add well'}
        subtitle="Assign the well to an active rig and block. Well codes are unique across the workspace."
        onClose={() => { if (!saving) { setFormOpen(false); setFormRecord(null) } }}
        onSubmit={() => void save()}
        busy={saving}
        dirty={formDirty}
        submitDisabled={!rigs.length || !blocks.length || !form.rig_id || !form.block_id || !form.well_code.trim() || !form.well_name.trim() || !form.well_location.trim() || !form.objective.trim()}
        submitLabel={formRecord ? 'Save changes' : 'Create well'}
      >
        <Box display="grid" gap={2} pt={.5}>
          <TextField select label="Rig" required fullWidth value={form.rig_id} onChange={event => setForm({ ...form, rig_id: event.target.value })}>
            {rigs.map(rig => <MenuItem key={rig.id} value={rig.id}>{rig.display_name}</MenuItem>)}
          </TextField>
          <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1fr 1.4fr' }} gap={1.5}>
            <TextField label="Well code" required fullWidth value={form.well_code} onChange={event => setForm({ ...form, well_code: event.target.value })} inputProps={{ maxLength: 50 }} helperText="Workspace-unique; normalized to uppercase." />
            <TextField label="Well name" required fullWidth value={form.well_name} onChange={event => setForm({ ...form, well_name: event.target.value })} inputProps={{ maxLength: 200 }} />
          </Box>
          <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1.4fr 1fr' }} gap={1.5}>
            <TextField label="Well location" required fullWidth value={form.well_location} onChange={event => setForm({ ...form, well_location: event.target.value })} inputProps={{ maxLength: 300 }} />
            <TextField select label="Block" required fullWidth value={form.block_id} onChange={event => setForm({ ...form, block_id: event.target.value })} helperText={blocks.length ? 'Blocks are maintained in the Block register.' : 'Create a block first.'}>
              {blocks.map(block => <MenuItem key={block.id} value={block.id}>{block.display_name}</MenuItem>)}
            </TextField>
          </Box>
          {!formRecord && (
            <TextField
              select
              label="Planned scopes"
              required
              fullWidth
              value={scopePresetValue(form.scopes)}
              onChange={event => {
                const preset = SCOPE_PRESETS.find(item => item.value === event.target.value)
                setForm({ ...form, scopes: preset ? [...preset.scopes] : ['drilling', 'completion'] })
              }}
              helperText="Choose both scopes or start with only Drilling / Completion. You can add or remove scopes independently later."
            >
              {SCOPE_PRESETS.map(item => <MenuItem key={item.value} value={item.value}>{item.label}</MenuItem>)}
            </TextField>
          )}
          {(formPolicyScopes.drilling || formPolicyScopes.completion) && (
            <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1fr 1fr' }} gap={1.5}>
              {formPolicyScopes.drilling && <TextField
                select
                label="Drilling casing policy"
                fullWidth
                value={form.drilling_casing_policy_id ?? ''}
                onChange={event => setForm({ ...form, drilling_casing_policy_id: event.target.value || null })}
                helperText="Required before the Drilling scope can become Active. Optional now."
              >
                <MenuItem value="">Not yet chosen</MenuItem>
                {policies.filter(policy => !policy.is_deleted && policy.policy_scope === 'Drilling').map(policy => (
                  <MenuItem key={policy.id} value={policy.id}>{policy.code} — {policy.name}</MenuItem>
                ))}
              </TextField>}
              {formPolicyScopes.completion && <TextField
                select
                label="Completion policy"
                fullWidth
                value={form.completion_casing_policy_id ?? ''}
                onChange={event => setForm({ ...form, completion_casing_policy_id: event.target.value || null })}
                helperText="Required before the Completion scope can become Active. Optional now."
              >
                <MenuItem value="">Not yet chosen</MenuItem>
                {policies.filter(policy => !policy.is_deleted && policy.policy_scope === 'Completion').map(policy => (
                  <MenuItem key={policy.id} value={policy.id}>{policy.code} — {policy.name}</MenuItem>
                ))}
              </TextField>}
            </Box>
          )}
          <TextField label="Objective" required fullWidth multiline minRows={2} value={form.objective} onChange={event => setForm({ ...form, objective: event.target.value })} inputProps={{ maxLength: 500 }} />
          <TextField label="Remarks" fullWidth multiline minRows={2} value={form.remarks} onChange={event => setForm({ ...form, remarks: event.target.value })} inputProps={{ maxLength: 1000 }} />
          <ErrorMessage message={formError} />
        </Box>
      </FormDialog>

      <FormDialog
        open={deleteOpen}
        title={deleteRecord ? `Move ${scopeName(deleteRecord.scope)} scope to Deleted Entries?` : 'Move selected well scopes to Deleted Entries?'}
        subtitle="Only dependencies belonging to the selected scope (its sub activities, AFEs and cost entries) are checked. Sibling active scopes remain untouched."
        onClose={() => { if (!deleting) { setDeleteOpen(false); setDeleteRecord(null) } }}
        onSubmit={() => void confirmDelete()}
        busy={deleting}
        submitLabel="Move to Deleted Entries"
      >
        <Box display="grid" gap={1.5} pt={.5}>
          <Typography fontSize={13}>
            {deleteRecord
              ? `The ${scopeName(deleteRecord.scope)} scope of “${deleteRecord.well.well_code} — ${deleteRecord.well.well_name}” under ${deleteRecord.well.rig_code} will be moved to Deleted Entries.`
              : `${selectedRows.length} selected well scope${selectedRows.length === 1 ? '' : 's'} will be moved to Deleted Entries.`}
          </Typography>
          <ErrorMessage message={deleteError} />
        </Box>
      </FormDialog>

      <ImportDialog
        open={importOpen}
        onClose={() => setImportOpen(false)}
        title="Import wells"
        subtitle="Preview before import. Rig and block codes must resolve to active records in this workspace. Existing well codes are updated and deleted matches are restored."
        headers={WELL_IMPORT_HEADERS}
        optionalHeaders={WELL_IMPORT_OPTIONAL_HEADERS}
        sample={{ rig_code: 'RIG-001', block_code: 'BLOCK-A', well_code: 'WELL-001', well_name: 'North appraisal well', well_location: 'North field', objective: 'Appraisal', remarks: 'Sample row' }}
        templateName="well-register-template.csv"
        onRows={importRows}
      />

      <CasingPolicyAssignDialog
        open={assignOpen}
        targets={assignTargets}
        policies={policies}
        onClose={() => setAssignOpen(false)}
        onDone={(result, scope) => {
          setAssignOpen(false)
          setSelectedRows([])
          setNotice(
            `${result.updated_count} ${scopeName(scope)} scope${result.updated_count === 1 ? '' : 's'} assigned a policy.`
            + (result.skipped_count ? ` ${result.skipped_count} skipped: ${result.skipped_reason}` : ''),
          )
          void load()
        }}
      />

      <WellConfigurationDialog
        open={!!configurationTarget}
        well={configurationTarget?.well ?? null}
        initialScope={configurationTarget?.scope}
        onClose={() => setConfigurationTarget(null)}
        onSaved={() => { setNotice('Scoped well configuration updated.'); void load() }}
      />

      {annualOpen && can('rig-well:read') && <WellboreAnnualDialog onClose={() => setAnnualOpen(false)}/>}
      {adjustTarget && <PlanAdjustmentDialog
        key={`${adjustTarget.well.id}:${adjustTarget.scope}:${adjustTarget.intent ?? ''}`}
        open={!!adjustTarget}
        well={adjustTarget.well}
        initialScope={adjustTarget.scope}
        intent={adjustTarget.intent}
        onClose={() => setAdjustTarget(null)}
        onChanged={() => { setNotice('Plan adjustment recorded.'); void load() }}
      />}

      <WellPathsDialog
        key={pathsTarget ? `${pathsTarget.well.id}:${pathsTarget.scope}` : 'closed'}
        open={!!pathsTarget}
        well={pathsTarget
          ? {
              id: pathsTarget.well.id,
              code: pathsTarget.well.well_code,
              name: pathsTarget.well.well_name,
              conventionalPlanTdM: !pathsTarget.well.drilling_is_deleted ? pathsTarget.well.total_depth_m : null,
              engineeringReady: pathsTarget.well.config_status === 'configured' && pathsTarget.well.section_count > 0,
              scopeEligible: pathsTarget.scope === 'drilling'
                && !pathsTarget.well.drilling_is_deleted
                && !['final_review', 'completed'].includes(scopeState(pathsTarget.well, pathsTarget.scope).status),
            }
          : null}
        initialTab={pathsTarget?.tab ?? 0}
        onOpenSettings={tab => navigate('/rig-well/wellbore-settings', { state: {
          returnTo: `${location.pathname}${location.search}`,
          wellId: pathsTarget?.well.id,
          scope: pathsTarget?.scope,
          tab,
          blockFilter,
          policyFilter,
          sessionKey,
        } })}
        onAddMainHoleRevision={() => {
          if (pathsTarget) {
            const target = pathsTarget
            setPathsTarget(null)
            setAdjustTarget({ ...target, intent: 'add-main-hole' })
          }
        }}
        onConfigureInitialPaths={() => {
          if (pathsTarget) {
            const target = pathsTarget
            setPathsTarget(null)
            setConfigurationTarget(target)
          }
        }}
        onClose={() => setPathsTarget(null)}
        onChanged={() => void load()}
      />

      {historyTarget && <LifecycleHistory well={historyTarget.well} scope={historyTarget.scope}
        canExport={can('rig-well:export')} onClose={() => setHistoryTarget(null)} />}
      <WellTransitionDialog
        well={transitionTarget?.well ?? null}
        scope={transitionTarget?.scope ?? 'drilling'}
        option={transitionOption}
        status={transitionState?.status ?? 'upcoming'}
        plan={transitionState?.config_status ?? 'draft'}
        onClose={closeTransition}
        onDone={transitionDone}
      />
    </>
  )
}
