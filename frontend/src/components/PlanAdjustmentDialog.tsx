import { PlanFinancialImpact } from './PlanFinancialImpact'
import { useEffect, useMemo, useRef, useState } from 'react'
import { AddRounded, ArrowDownwardRounded, ArrowUpwardRounded, DeleteOutlineRounded } from '@mui/icons-material'
import { Alert, Box, Button, Card, CardContent, CircularProgress, Divider, FormControlLabel, MenuItem, Paper, Switch, TextField, Typography } from '@mui/material'
import { ErrorMessage, FormDialog, Tag } from './Common'
import { useAuth } from '../context/AuthContext'
import { api, reportApiError } from '../lib/api'
import { canProposeMainHole, getPathTree, isRolloutGate, wellboreManagementEnabled, type PathTree } from '../lib/drillingPaths'
import { useWellboreRollout } from '../lib/useWellboreRollout'
import {
  SOW_CHANGE_LABEL, SOW_CHANGE_TONE, SOW_STATUS_LABEL, SOW_STATUS_TONE,
  approveWellPlanAdjustment, createWellPlanAdjustment, listWellPlanAdjustments,
  updateWellPlanAdjustment, voidWellPlanAdjustment,
  type AdjustmentScope, type LineChange, type PlanSectionEntry, type PlanSectionRow,
  type WellPlanAdjustment,
} from '../lib/sowAdjustment'
import { formatDays, isOpenWellStatus, planLabel, trackingLabel, type MasterConfigurationOption, type RigWellConfigurationOptions, type Well, type WellConfiguration } from '../lib/rigWell'
import { formatWatDateTime } from '../lib/time'

type PhaseInput = {
  key: string
  pair_key: string | null
  phase_id: string
  days: string
  remarks: string
}
type WorkKind = 'new_hole' | 'enlargement' | 'other'
type OccurrenceIdentity = { path_id?: string | null; section_instance_id?: string | null; work_kind?: WorkKind | null }
type SectionInput = OccurrenceIdentity & {
  key: string
  pair_key: string | null
  hole_section_id: string
  from_depth: string
  to_depth: string
  remarks: string
  phases: PhaseInput[]
}

// One baseline snapshot per seeded row, so every edited value can read against
// the value it replaces ('new value against the entered value').
type PhaseBaseline = { phase_id: string; days: string; remarks: string }
type SectionBaseline = {
  hole_section_id: string
  from_depth: string
  to_depth: string
  remarks: string
  phases: Map<string, PhaseBaseline>
}
type BaselineMap = Map<string, SectionBaseline>

type Decision = { adjustment: WellPlanAdjustment; action: 'approve' | 'void' } | null

const numberValue = (value: string) => {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

const sameNumber = (left: string, right: string) => Number(left) === Number(right)

function phaseChange(phase: PhaseInput, baseline: SectionBaseline | undefined): LineChange {
  if (!baseline) return 'added'
  const before = baseline.phases.get(phase.pair_key ?? '')
  if (!before) return 'added'
  const movedParent = false
  const changed = before.phase_id !== phase.phase_id
    || !sameNumber(before.days, phase.days)
    || (before.remarks || '') !== (phase.remarks || '')
  return changed || movedParent ? 'modified' : 'kept'
}

function sectionChange(section: SectionInput, baseline: BaselineMap): LineChange {
  const before = baseline.get(section.pair_key ?? '')
  if (!before) return 'added'
  const ownChanged = before.hole_section_id !== section.hole_section_id
    || !sameNumber(before.from_depth, section.from_depth)
    || !sameNumber(before.to_depth, section.to_depth)
    || (before.remarks || '') !== (section.remarks || '')
  const phasesChanged = section.phases.some(phase => phaseChange(phase, before) !== 'kept')
    || [...before.phases.keys()].some(key => !section.phases.some(phase => (phase.pair_key ?? '') === key))
  return ownChanged || phasesChanged ? 'modified' : 'kept'
}

export function PlanAdjustmentDialog({ open, well, initialScope, intent, onClose, onChanged }: {
  open: boolean
  well: Well
  initialScope?: AdjustmentScope
  intent?: 'add-main-hole'
  onClose: () => void
  onChanged: () => void
}) {
  const { can } = useAuth()
  const canAdjust = can('rig-well:plan-adjust')
  const canApprove = can('rig-well:plan-approve')
  const mainHoleIntent = intent === 'add-main-hole'
  const startingScope = mainHoleIntent ? 'drilling' : initialScope ?? (well.drilling_is_deleted && !well.completion_is_deleted ? 'completion' : 'drilling')
  const keyCounter = useRef(0)
  const generation = useRef(0)
  const writing = useRef(false)
  const nextRowKey = () => `row-${++keyCounter.current}`
  const [scope, setScope] = useState<AdjustmentScope>(startingScope)
  const [dirty, setDirty] = useState(false)
  const [geometryDirty, setGeometryDirty] = useState(false)
  const [options, setOptions] = useState<RigWellConfigurationOptions>({ hole_sections: [], phases: [] })
  const [configuration, setConfiguration] = useState<WellConfiguration | null>(null)
  const [adjustments, setAdjustments] = useState<WellPlanAdjustment[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reason, setReason] = useState('')
  const [scopeSummary, setScopeSummary] = useState('')
  // Declares that this revision adds a Main Hole path (adds_path_type = MH).
  // The approved revision — not a free-text id — authorizes the late MH.
  const [addsMainHole, setAddsMainHole] = useState(mainHoleIntent)
  const [sections, setSections] = useState<SectionInput[]>([])
  const [baseline, setBaseline] = useState<BaselineMap>(new Map())
  const [configuredTotalDays, setConfiguredTotalDays] = useState(0)
  const [configuredSections, setConfiguredSections] = useState(0)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [formError, setFormError] = useState('')
  const [saving, setSaving] = useState(false)
  const [decision, setDecision] = useState<Decision>(null)
  const [remarks, setRemarks] = useState('')
  const [decisionError, setDecisionError] = useState('')
  const [deciding, setDeciding] = useState(false)
  const [uncertainWrite, setUncertainWrite] = useState<'form' | 'decision' | null>(null)
  const [uncertainReconciled, setUncertainReconciled] = useState(false)
  const [uncertainAcknowledged, setUncertainAcknowledged] = useState(false)
  const [notice, setNotice] = useState('')
  const [expanded, setExpanded] = useState<string | null>(null)

  const openDraft = adjustments.find(item => item.configuration_scope === scope && item.status === 'draft' && item.id !== editingId) ?? null
  const scoped = adjustments.filter(item => item.configuration_scope === scope)
  const configured = scope === 'drilling' ? well.config_status === 'configured' : well.completion_config_status === 'configured'
  const scopeStatus = scope === 'drilling' ? well.status : well.completion_status
  const planClosed = !isOpenWellStatus(scopeStatus)
  const depthUnit: 'm' | 'ft' = (configuration?.depth_unit as 'm' | 'ft') ?? well.depth_unit ?? 'm'
  const mode = useWellboreRollout(open && scope === 'drilling' && (canAdjust || canApprove))
  const enhanced = wellboreManagementEnabled(mode.setting)
  const [pathCheck, setPathCheck] = useState<{ setting: typeof mode.setting; tree: PathTree | null; error: string } | null>(null)
  const pathTree = pathCheck?.setting === mode.setting && pathCheck?.tree?.well_id === well.id ? pathCheck.tree : null
  const lateEligible = enhanced && scope === 'drilling' && well.status === 'active' && configured && !well.drilling_is_deleted && canProposeMainHole(pathTree)
  const editing = adjustments.find(item => item.id === editingId)
  const enhancedDraft = addsMainHole || editing?.adds_path_type === 'MH'
  const branchAware = scope === 'drilling' && Boolean((pathTree && pathTree.paths.length > 1)
    || configuration?.sections.some(row => row.path_id && row.path_code !== 'MH-01'))
  const sectionBlocked = branchAware && !addsMainHole && (!enhanced || !pathTree || !pathTree.enhanced_writes
    || sections.some(row => !row.path_id && !row.section_instance_id))
  const saveDisabled = !canAdjust || !configured || planClosed || loading || Boolean(error) || saving || deciding
    || reason.trim().length < 3 || !sections.length || Boolean(openDraft) || sectionBlocked
    || (enhancedDraft && !lateEligible) || (uncertainWrite === 'form' && !uncertainAcknowledged)
  const currentDecision = adjustments.find(row => row.id === decision?.adjustment.id)
  const decisionAllowed = Boolean(decision && canApprove && currentDecision && (
    decision.action === 'approve' ? currentDecision.status === 'draft' : currentDecision.status !== 'void'
  ) && (currentDecision.adds_path_type !== 'MH' || (decision.action === 'approve' ? lateEligible : enhanced && pathTree)))

  useEffect(() => {
    if (!open || !enhanced || scope !== 'drilling') return
    let current = true
    const setting = mode.setting
    setPathCheck(null)
    void getPathTree(well.id).then(tree => {
      if (current) setPathCheck({ setting, tree, error: '' })
    }).catch(caught => {
      if (!current) return
      const message = caught instanceof Error ? caught.message : 'The current paths could not be confirmed.'
      setPathCheck({ setting, tree: null, error: message })
      reportApiError(message, caught?.status)
    })
    return () => { current = false }
  }, [open, enhanced, scope, mode.setting, well.id])

  const totalDays = useMemo(
    () => sections.reduce((total, section) => total + section.phases.reduce((sum, phase) => sum + numberValue(phase.days), 0), 0),
    [sections],
  )

  const revisedDays = totalDays + (addsMainHole ? configuredTotalDays : 0)
  const revisedCount = sections.length + (addsMainHole ? configuredSections : 0)
  const [baseRevision, setBaseRevision] = useState(0)
  const seedFromConfiguration = (config: WellConfiguration, mainHole = false, history = scoped) => {
    const current = history.find(row => row.status === 'approved')
    setBaseRevision(current?.revision_number ?? 0)
    if (current) {
      const grid = current.sections_after.map((section, i) => ({
        ...section, pair_key: `s${i}`,
        phases: section.phases.map((phase, j) => ({ ...phase, pair_key: `p${i}-${j}` })),
      }))
      seedFromDraft({ ...current, sections_before: grid, sections_after: grid, adds_path_type: null,
        planned_days_before: current.planned_days_after, section_count_before: current.section_count_after })
      if (mainHole) setSections([])
      return
    }
    const seededBaseline: BaselineMap = new Map()
    const seeded: SectionInput[] = config.sections.map((section, sectionIndex) => {
      const sectionPair = `s${sectionIndex}`
      const phases = new Map<string, PhaseBaseline>()
      const phaseRows: PhaseInput[] = section.phases.map((phase, phaseIndex) => {
        const phasePair = `p${sectionIndex}-${phaseIndex}`
        phases.set(phasePair, { phase_id: phase.phase_id, days: String(phase.days), remarks: phase.remarks ?? '' })
        return {
          key: nextRowKey(), pair_key: phasePair, phase_id: phase.phase_id,
          days: String(phase.days), remarks: phase.remarks ?? '',
        }
      })
      seededBaseline.set(sectionPair, {
        hole_section_id: section.hole_section_id,
        from_depth: String(section.from_depth),
        to_depth: String(section.to_depth),
        remarks: section.remarks ?? '',
        phases,
      })
      return {
        key: nextRowKey(), pair_key: sectionPair, hole_section_id: section.hole_section_id,
        path_id: section.path_id, section_instance_id: section.instance_id,
        work_kind: section.drilling_kind === 'shared' ? 'other' : section.drilling_kind,
        from_depth: String(section.from_depth), to_depth: String(section.to_depth),
        remarks: section.remarks ?? '', phases: phaseRows,
      }
    })
    setSections(mainHole ? [] : seeded)
    setBaseline(seededBaseline)
    setConfiguredTotalDays(config.sections.reduce((total, section) => total + section.phases.reduce((sum, phase) => sum + numberValue(String(phase.days)), 0), 0))
    setConfiguredSections(config.sections.length)
  }

  const seedFromDraft = (adjustment: WellPlanAdjustment) => {
    // Edit a draft against the snapshot it was recorded with: the before rows
    // are the entered values, the after rows seed the editable grid.
    const seededBaseline: BaselineMap = new Map()
    for (const row of adjustment.sections_before) {
      const phases = new Map<string, PhaseBaseline>()
      for (const phase of row.phases) {
        phases.set(phase.pair_key, { phase_id: phase.phase_id, days: String(phase.days), remarks: phase.remarks })
      }
      seededBaseline.set(row.pair_key, {
        hole_section_id: row.hole_section_id,
        from_depth: String(row.from_depth),
        to_depth: String(row.to_depth),
        remarks: row.remarks,
        phases,
      })
    }
    const isMainHole = adjustment.adds_path_type === 'MH'
    const seeded: SectionInput[] = (adjustment.sections_after as (PlanSectionRow & OccurrenceIdentity)[])
      .filter(row => !isMainHole || !(row.path_id || row.section_instance_id || seededBaseline.has(row.pair_key)))
      .map(row => ({
      key: nextRowKey(),
      pair_key: isMainHole ? null : row.pair_key,
      hole_section_id: row.hole_section_id,
      path_id: row.path_id, section_instance_id: row.section_instance_id, work_kind: row.work_kind,
      from_depth: String(row.from_depth),
      to_depth: String(row.to_depth),
      remarks: row.remarks ?? '',
      phases: row.phases.map(phase => ({
        key: nextRowKey(), pair_key: phase.pair_key, phase_id: phase.phase_id,
        days: String(phase.days), remarks: phase.remarks ?? '',
      })),
    }))
    setSections(seeded)
    setBaseline(seededBaseline)
    setConfiguredTotalDays(Number(adjustment.planned_days_before))
    setConfiguredSections(adjustment.section_count_before)
  }

  const load = async (activeScope: AdjustmentScope, preserveCurrentForm = false, proposeMainHole = false): Promise<WellPlanAdjustment[] | null> => {
    const request = ++generation.current
    setLoading(true)
    setError('')
    try {
      const [referenceOptions, config, rows] = await Promise.all([
        api<RigWellConfigurationOptions>('/rig-well/configuration-options', { silent: true }),
        api<WellConfiguration>(`/rig-well/wells/${well.id}/configuration?scope=${activeScope}`, { silent: true }),
        listWellPlanAdjustments(well.id),
      ])
      if (request !== generation.current) return null
      setOptions(referenceOptions)
      setConfiguration(config)
      setAdjustments(rows)
      if (!preserveCurrentForm) {
        const pending = proposeMainHole && rows.find(row => row.configuration_scope === 'drilling' && row.status === 'draft' && row.adds_path_type === 'MH')
        if (pending) { startEdit(pending); setExpanded(pending.id) }
        else seedFromConfiguration(config, proposeMainHole, rows.filter(row => row.configuration_scope === activeScope))
      }
      return rows
    } catch (caught) {
      if (request === generation.current) setError(caught instanceof Error ? caught.message : 'Plan adjustments could not be loaded')
      return null
    } finally {
      if (request === generation.current) setLoading(false)
    }
  }

  useEffect(() => {
    if (!open) return
    setScope(startingScope)
    setAddsMainHole(mainHoleIntent)
    setReason(''); setScopeSummary(''); setEditingId(null); setFormError(''); setExpanded(null)
    setDirty(false); setGeometryDirty(false)
    setUncertainWrite(null); setUncertainReconciled(false); setUncertainAcknowledged(false); setNotice('')
    void load(startingScope, false, mainHoleIntent)
    return () => { generation.current += 1 }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, well.id, startingScope, mainHoleIntent])

  const changeScope = (next: AdjustmentScope) => {
    if (dirty || writing.current || mainHoleIntent) return
    setScope(next); setEditingId(null); setAddsMainHole(false)
    setReason(''); setScopeSummary(''); setFormError('')
    void load(next)
  }

  const editGeometry = (update: (rows: SectionInput[]) => SectionInput[]) => {
    setDirty(true); setGeometryDirty(true); setSections(update)
  }
  const updateSection = (key: string, patch: Partial<SectionInput>) =>
    editGeometry(rows => rows.map(row => row.key === key ? { ...row, ...patch } : row))
  const updatePhase = (sectionKey: string, phaseKey: string, patch: Partial<PhaseInput>) =>
    editGeometry(rows => rows.map(section => section.key === sectionKey
      ? { ...section, phases: section.phases.map(phase => phase.key === phaseKey ? { ...phase, ...patch } : phase) }
      : section))
  const addSection = () => editGeometry(rows => [...rows, {
    key: nextRowKey(), pair_key: null, hole_section_id: '', from_depth: '', to_depth: '', remarks: '', phases: [],
    ...(addsMainHole ? { work_kind: 'new_hole' } : {}),
  }])
  const removeSection = (key: string) => editGeometry(rows => rows.filter(row => row.key !== key))
  const moveSection = (index: number, direction: -1 | 1) => editGeometry(rows => {
    const target = index + direction
    if (target < 0 || target >= rows.length) return rows
    const reordered = [...rows]
    ;[reordered[index], reordered[target]] = [reordered[target], reordered[index]]
    return reordered
  })
  const addPhase = (sectionKey: string) => editGeometry(rows => rows.map(section => section.key === sectionKey
    ? { ...section, phases: [...section.phases, { key: nextRowKey(), pair_key: null, phase_id: '', days: '', remarks: '' }] }
    : section))
  const removePhase = (sectionKey: string, phaseKey: string) => editGeometry(rows => rows.map(section => section.key === sectionKey
    ? { ...section, phases: section.phases.filter(phase => phase.key !== phaseKey) }
    : section))

  const startEdit = (adjustment: WellPlanAdjustment) => {
    setEditingId(adjustment.id)
    setReason(adjustment.reason)
    setScopeSummary(adjustment.sow_summary)
    setAddsMainHole(adjustment.adds_path_type === 'MH')
    seedFromDraft(adjustment)
    setFormError(''); setDirty(false); setGeometryDirty(false)
  }

  const cancelEdit = () => {
    setEditingId(null)
    setReason(''); setScopeSummary(''); setFormError('')
    setAddsMainHole(mainHoleIntent)
    setDirty(false); setGeometryDirty(false)
    if (configuration) seedFromConfiguration(configuration, mainHoleIntent)
  }

  const toPayload = (): (PlanSectionEntry & OccurrenceIdentity)[] => sections.map(section => ({
    pair_key: section.pair_key,
    hole_section_id: section.hole_section_id,
    ...(scope === 'drilling' ? {
      path_id: section.path_id ?? null,
      section_instance_id: section.section_instance_id ?? null,
      work_kind: section.work_kind ?? (addsMainHole ? 'new_hole' : null),
    } : {}),
    from_depth: section.from_depth,
    to_depth: section.to_depth,
    remarks: section.remarks.trim(),
    phases: section.phases.map(phase => ({
      pair_key: phase.pair_key,
      phase_id: phase.phase_id,
      days: phase.days,
      remarks: phase.remarks.trim(),
    })),
  }))

  const submitForm = async () => {
    if (saveDisabled || writing.current) return
    if (sections.some(row => !row.hole_section_id || !row.from_depth.trim() || !row.to_depth.trim()
      || !Number.isFinite(Number(row.from_depth)) || !Number.isFinite(Number(row.to_depth))
      || Number(row.from_depth) < 0 || Number(row.to_depth) < Number(row.from_depth)
      || (addsMainHole && Number(row.to_depth) === Number(row.from_depth))
      || !row.phases.length || row.phases.some(phase => !phase.phase_id || !phase.days.trim() || !Number.isFinite(Number(phase.days)) || Number(phase.days) < 0))) {
      setFormError('Every section needs valid depths and at least one phase with planned days. Main Hole additions must have positive length.')
      return
    }
    writing.current = true
    setSaving(true)
    setFormError('')
    setUncertainWrite(null)
    setUncertainReconciled(false)
    setUncertainAcknowledged(false)
    try {
      const addsPathType = addsMainHole && scope === 'drilling' ? 'MH' as const : null
      if (editingId) {
        await updateWellPlanAdjustment(editingId, {
          reason: reason.trim(), sow_summary: scopeSummary.trim(), sections: toPayload(),
          adds_path_type: addsPathType,
        })
      } else {
        await createWellPlanAdjustment(well.id, {
          base_plan_revision: baseRevision,
          configuration_scope: scope, reason: reason.trim(), sow_summary: scopeSummary.trim(), sections: toPayload(),
          adds_path_type: addsPathType,
        })
      }
      cancelEdit()
      await load(scope, false, mainHoleIntent)
      onChanged()
    } catch (caught) {
      const apiError = caught as Error & { code?: string; status?: number }
      const message = apiError.message || 'The plan adjustment could not be saved'
      setFormError(message)
      reportApiError(message, apiError.status)
      if (isRolloutGate(caught)) mode.refresh()
      if (apiError.status === 409) await load(scope, true)
      if (apiError.code === 'write-outcome-unknown') {
        setUncertainWrite('form')
        setUncertainReconciled(false)
        const latest = await load(scope, true)
        setUncertainReconciled(Boolean(latest))
        setFormError(`${apiError.message} The current revision list was refreshed; inspect it before allowing another submission.`)
      }
    } finally {
      writing.current = false
      setSaving(false)
    }
  }

  const submitDecision = async () => {
    if (!decision || !decisionAllowed || loading || writing.current || remarks.trim().length < 3 || (uncertainWrite === 'decision' && !uncertainAcknowledged)) return
    writing.current = true
    setDeciding(true)
    setDecisionError('')
    setUncertainWrite(null)
    setUncertainReconciled(false)
    setUncertainAcknowledged(false)
    try {
      if (decision.action === 'approve') await approveWellPlanAdjustment(decision.adjustment.id, remarks.trim())
      else await voidWellPlanAdjustment(decision.adjustment.id, remarks.trim())
      setDecision(null)
      setRemarks('')
      cancelEdit()
      await load(scope, false, mainHoleIntent)
      mode.refresh()
      onChanged()
    } catch (caught) {
      const apiError = caught as Error & { code?: string; status?: number }
      const message = apiError.message || 'The decision could not be recorded'
      setDecisionError(message)
      reportApiError(message, apiError.status)
      if (isRolloutGate(caught) || apiError.code === 'PLAN_SUPERSEDED') mode.refresh()
      if (apiError.status === 409) await load(scope, true)
      if (apiError.code === 'write-outcome-unknown' && decision) {
        const action = decision.action
        const adjustmentId = decision.adjustment.id
        setUncertainWrite('decision')
        setUncertainReconciled(false)
        setUncertainAcknowledged(false)
        const latest = await load(scope, true)
        const current = latest?.find(item => item.id === adjustmentId)
        const targetStatus = action === 'approve' ? 'approved' : 'void'
        if (current?.status === targetStatus) {
          setDecision(null)
          setRemarks('')
          setUncertainWrite(null)
          setNotice(`Revision ${current.revision_number} is ${targetStatus}. The refreshed record confirms the outcome; no second decision was sent.`)
          onChanged()
        } else {
          setUncertainReconciled(Boolean(latest))
          setDecisionError(`${apiError.message} The current revision status is ${current?.status ?? 'not confirmed'}. Review it before allowing another decision.`)
        }
      }
    } finally {
      writing.current = false
      setDeciding(false)
    }
  }

  const optionById = (items: MasterConfigurationOption[], id: string) => items.find(item => item.id === id)

  const changeLabel = (change: LineChange) =>
    <Tag tone={SOW_CHANGE_TONE[change]}>{SOW_CHANGE_LABEL[change]}</Tag>

  const wasChip = (before: string | undefined, unit = '') =>
    before === undefined ? null : (
      <Typography component="span" fontSize={11} color="warning.main" fontWeight={700}>
        was {before}{unit}
      </Typography>
    )

  const revisionSummary = (adjustment: WellPlanAdjustment) => {
    const afterRows = adjustment.sections_after
    const beforeRows = adjustment.sections_before
    const added = afterRows.filter(row => row.change === 'added').length
    const removed = beforeRows.filter(row => row.change === 'removed').length
    const modified = afterRows.filter(row => row.change === 'modified').length
    return [added ? `${added} new section(s)` : '', removed ? `${removed} removed section(s)` : '', modified ? `${modified} modified section(s)` : '']
      .filter(Boolean).join(' · ') || 'No line changes'
  }

  return <>
    <FormDialog
      open={open && decision == null}
      title={`${mainHoleIntent ? 'Propose Main Hole' : 'Plan adjustments'} · ${well.well_code}`}
      subtitle={mainHoleIntent ? 'Enter the new Main Hole sections only. The existing Pilot Hole and its history are preserved.' : 'Compare the configured plan with proposed revisions to its sections and phases.'}
      onClose={onClose}
      onSubmit={() => void submitForm()}
      busy={saving}
      dirty={dirty}
      submitDisabled={saveDisabled}
      submitLabel={editingId ? 'Save draft' : 'Save draft revision'}
      maxWidth="lg"
    >
      <Box display="grid" gap={2}>
        {notice && <Alert severity="success">{notice}</Alert>}
        <TextField select label="Configuration scope" fullWidth value={scope} disabled={mainHoleIntent || dirty || saving || loading} onChange={event => changeScope(event.target.value as AdjustmentScope)}>
          <MenuItem value="drilling" disabled={Boolean(well.drilling_is_deleted)}>Drilling{well.drilling_is_deleted ? ' (deleted)' : ''}</MenuItem>
          <MenuItem value="completion" disabled={Boolean(well.completion_is_deleted)}>Completion{well.completion_is_deleted ? ' (deleted)' : ''}</MenuItem>
        </TextField>
        <ErrorMessage message={error}/>
        {error && <Button size="small" onClick={() => void load(scope, dirty || Boolean(editingId), mainHoleIntent)}>Retry plan information</Button>}
        {scope === 'drilling' && (mode.error || pathCheck?.error) && <Box>
          <ErrorMessage message={mode.error || pathCheck?.error || ''}/>
          <Button size="small" onClick={() => { setPathCheck(null); mode.refresh() }}>Retry wellbore checks</Button>
        </Box>}
        {loading
          ? <Box py={4} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={26}/></Box>
          : <>
            <Alert severity="info">
              Starting {scope} plan: {formatDays(configuredTotalDays)} across {configuredSections} section(s)
              {configuration ? ` · Plan status ${planLabel(configuration.config_status)} · Well status ${trackingLabel(configuration.status)}` : ''}
              {scope === 'drilling' && well.has_plan_adjustment && well.adjusted_total_days != null && <> · Effective {formatDays(well.adjusted_total_days)} (Rev {well.plan_revision})</>}
            </Alert>
            {!configured && <Alert severity="warning">
              {planClosed
                ? `The ${scope} scope is in ${trackingLabel(scopeStatus)} and its plan is closed. Return the scope to Active in the well register before recording an adjustment.`
                : `Mark the ${scope} plan as Configured before recording an adjustment — only adjustments to a configured plan are allowed.`}
            </Alert>}
            {canAdjust && configured && <Box sx={{ p: 1.8, border: '1px solid', borderColor: 'divider', borderRadius: 1.5 }}>
              <Typography fontWeight={800} fontSize={14} mb={.3}>{editingId ? 'Edit draft revision' : 'New adjustment draft'}</Typography>
              <Typography color="text.secondary" fontSize={12} mb={1.5}>
                {editingId
                  ? 'Only draft revisions can be edited. Approving a revision locks it.'
                  : openDraft
                    ? `Revision ${openDraft.revision_number} is still a draft. Approve or void it before starting another.`
                    : 'Review the starting plan, then change the affected sections and phases.'}
              </Typography>
              <Box display="grid" gap={1.5}>
                 <TextField label="Reason" required fullWidth value={reason} onChange={event => { setDirty(true); setReason(event.target.value) }} inputProps={{ maxLength: 500 }} helperText="Why the plan changed — recorded permanently with the revision."/>
                 <TextField label="Scope summary" fullWidth multiline minRows={2} value={scopeSummary} onChange={event => { setDirty(true); setScopeSummary(event.target.value) }} inputProps={{ maxLength: 2000 }} helperText="Narrative of what the scope change adds or removes."/>
                 {scope === 'drilling' && <>
                   <FormControlLabel control={<Switch checked={addsMainHole} disabled={mainHoleIntent || Boolean(editingId) || geometryDirty || !lateEligible}
                     onChange={event => {
                       setAddsMainHole(event.target.checked); setDirty(true)
                       if (configuration) seedFromConfiguration(configuration, event.target.checked)
                     }} size="small"/>} label="This draft proposes a new Main Hole"/>
                   {!lateEligible && <Typography color="text.secondary">A Main Hole proposal requires Management enabled, a confirmed active Pilot Hole, and no existing Main Hole.</Typography>}
                   {addsMainHole && <Typography>Only the new Main Hole geometry is staged. The existing Pilot Hole plan stays in force; this draft grants no funding or authority to drill.</Typography>}
                   {sectionBlocked && <Typography color="text.secondary">Branch-aware adjustments need Management enabled and a current path for each new section.</Typography>}
                 </>}
                <Box display="flex" justifyContent="space-between" alignItems="center" gap={1} flexWrap="wrap">
                  <Box><Typography fontWeight={800} fontSize={13}>Revised sections and phases</Typography>
                     <Typography color="text.secondary" mt={.25}>{addsMainHole ? 'Add the Main Hole sections in depth order.' : 'Changed values are marked against the entered plan.'}</Typography></Box>
                  <Button size="small" variant="outlined" startIcon={<AddRounded/>} onClick={addSection} disabled={!options.hole_sections.length}>Add section</Button>
                </Box>
                <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1fr 1fr 1fr' }} gap={1.2}>
                  <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, px: 1.5, py: 1 }}>
                    <Typography fontSize={10} fontWeight={800} color="text.secondary" textTransform="uppercase">Revised planned days</Typography>
                    <Typography fontSize={15} fontWeight={800} mt={.3}>
                       {revisedDays.toFixed(3)} d
                       <Typography component="span" fontSize={11.5} color="text.secondary" ml={1}>
                         against {configuredTotalDays.toFixed(3)} d entered ({(revisedDays - configuredTotalDays) >= 0 ? '+' : ''}{(revisedDays - configuredTotalDays).toFixed(3)} d)
                      </Typography>
                    </Typography>
                  </Box>
                  <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, px: 1.5, py: 1 }}>
                    <Typography fontSize={10} fontWeight={800} color="text.secondary" textTransform="uppercase">Revised section count</Typography>
                    <Typography fontSize={15} fontWeight={800} mt={.3}>
                       {revisedCount}
                       <Typography component="span" fontSize={11.5} color="text.secondary" ml={1}>
                         against {configuredSections} entered ({revisedCount - configuredSections >= 0 ? '+' : ''}{revisedCount - configuredSections})
                      </Typography>
                    </Typography>
                  </Box>
                  <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, px: 1.5, py: 1 }}>
                    <Typography fontSize={10} fontWeight={800} color="text.secondary" textTransform="uppercase">Depth unit (from plan)</Typography>
                    <Typography fontSize={15} fontWeight={800} mt={.3}>{depthUnit === 'ft' ? 'Feet (ft)' : 'Metres (m)'}</Typography>
                  </Box>
                </Box>
                {!sections.length && <Paper variant="outlined" sx={{ p: 2.5, textAlign: 'center', borderStyle: 'dashed' }}>
                  <Typography fontWeight={700} fontSize={13}>No revised sections</Typography>
                  <Typography color="text.secondary" fontSize={12} mt={.5}>Add at least one Hole Section with its phases — the same way the well configuration is entered.</Typography>
                </Paper>}
                {sections.map((section, sectionIndex) => {
                  const before = baseline.get(section.pair_key ?? '')
                  const change = sectionChange(section, baseline)
                  const selectedSection = optionById(options.hole_sections, section.hole_section_id)
                  const phaseDays = section.phases.reduce((sum, phase) => sum + numberValue(phase.days), 0)
                  return <Card key={section.key} variant="outlined" sx={{ borderRadius: 1.5, borderColor: change === 'added' ? 'success.main' : change === 'modified' ? 'info.main' : 'divider' }}>
                    <CardContent sx={{ p: '14px !important' }}>
                      <Box display="flex" justifyContent="space-between" alignItems="center" gap={1} mb={1.2}>
                        <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
                          <Box className="table-icon" sx={{ width: 26, height: 26, fontSize: 10.5, fontWeight: 800 }}>{String(sectionIndex + 1).padStart(2, '0')}</Box>
                          <Typography fontWeight={800} fontSize={12.5}>Hole Section {sectionIndex + 1}{selectedSection ? ` · ${selectedSection.code}` : ''}</Typography>
                          <Tag>{phaseDays.toFixed(3)} days</Tag>
                          {change !== 'kept' && changeLabel(change)}
                        </Box>
                        <Box display="flex" gap={.2}>
                          <Button size="small" aria-label="Move section up" disabled={sectionIndex === 0} onClick={() => moveSection(sectionIndex, -1)}><ArrowUpwardRounded fontSize="small"/></Button>
                          <Button size="small" aria-label="Move section down" disabled={sectionIndex === sections.length - 1} onClick={() => moveSection(sectionIndex, 1)}><ArrowDownwardRounded fontSize="small"/></Button>
                          <Button size="small" color="error" aria-label="Remove section" onClick={() => removeSection(section.key)}><DeleteOutlineRounded fontSize="small"/></Button>
                        </Box>
                      </Box>
                      <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1.5fr 1fr 1fr 1fr' }} gap={1.2}>
                        <TextField select label="Hole Section" required value={section.hole_section_id} onChange={event => updateSection(section.key, { hole_section_id: event.target.value })}
                          helperText={before && before.hole_section_id !== section.hole_section_id ? wasChip(options.hole_sections.find(option => option.id === before.hole_section_id)?.code ?? 'previous selection') : undefined}>
                          {section.hole_section_id && !selectedSection && <MenuItem value={section.hole_section_id} disabled>Deleted or unavailable section · choose another</MenuItem>}
                          {options.hole_sections.map(option => <MenuItem key={option.id} value={option.id}>{option.code} — {option.name}</MenuItem>)}
                        </TextField>
                        <TextField type="number" label={`From (${depthUnit})`} required value={section.from_depth} inputProps={{ min: 0, step: 0.001 }}
                          helperText={before && !sameNumber(before.from_depth, section.from_depth) ? wasChip(before.from_depth) : undefined}
                          onChange={event => updateSection(section.key, { from_depth: event.target.value })}/>
                        <TextField type="number" label={`To (${depthUnit})`} required value={section.to_depth} inputProps={{ min: 0, step: 0.001 }}
                          helperText={before && !sameNumber(before.to_depth, section.to_depth) ? wasChip(before.to_depth) : undefined}
                          onChange={event => updateSection(section.key, { to_depth: event.target.value })}/>
                        <TextField label="Section remarks" value={section.remarks} inputProps={{ maxLength: 1000 }}
                          helperText={before && (before.remarks || '') !== (section.remarks || '') ? wasChip(before.remarks || 'empty') : undefined}
                          onChange={event => updateSection(section.key, { remarks: event.target.value })}/>
                       </Box>
                       {addsMainHole ? <TextField select size="small" label="Main Hole work kind" value={section.work_kind ?? 'new_hole'} sx={{ mt: 1.5 }}
                         onChange={event => updateSection(section.key, { work_kind: event.target.value as WorkKind })}>
                         <MenuItem value="new_hole">New hole</MenuItem>
                         <MenuItem value="enlargement">Enlargement</MenuItem>
                         <MenuItem value="other">Other work</MenuItem>
                       </TextField> : branchAware && <TextField select size="small" label="Drilling path" value={section.path_id ?? ''}
                         disabled={Boolean(section.pair_key || section.section_instance_id || !pathTree)} sx={{ mt: 1.5 }}
                         onChange={event => updateSection(section.key, { path_id: event.target.value })}>
                         <MenuItem value="" disabled>Choose the path for this section</MenuItem>
                         {!pathTree?.paths.some(path => path.id === section.path_id) && section.path_id && <MenuItem value={section.path_id}>{configuration?.sections.find(row => row.path_id === section.path_id)?.path_code ?? 'Existing path'}</MenuItem>}
                         {pathTree?.paths.map(path => <MenuItem key={path.id} value={path.id}>{path.path_code}</MenuItem>)}
                       </TextField>}
                       <Divider sx={{ my: 1.4 }}/>
                       <Box display="flex" justifyContent="space-between" alignItems="center" gap={1} mb={1}>
                        <Typography fontWeight={800} fontSize={12}>Phases</Typography>
                        <Button size="small" startIcon={<AddRounded/>} onClick={() => addPhase(section.key)} disabled={!options.phases.length}>Add phase</Button>
                      </Box>
                      {!section.phases.length && <Typography color="text.secondary" fontSize={12} sx={{ py: .8 }}>At least one Phase is needed for each section.</Typography>}
                      <Box display="grid" gap={1}>
                        {section.phases.map((phase, phaseIndex) => {
                          const phaseBefore = before?.phases.get(phase.pair_key ?? '')
                          const changePhase = phaseChange(phase, before)
                          const selectedPhase = optionById(options.phases, phase.phase_id)
                          return <Box key={phase.key} display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1.6fr .6fr 1.4fr auto' }} gap={1} alignItems="center">
                            <TextField select label={`Phase ${phaseIndex + 1}`} required value={phase.phase_id} onChange={event => updatePhase(section.key, phase.key, { phase_id: event.target.value })}
                              helperText={phaseBefore && phaseBefore.phase_id !== phase.phase_id
                                ? wasChip(options.phases.find(option => option.id === phaseBefore.phase_id)?.code ?? 'previous phase')
                                : changePhase === 'added' ? <Typography component="span" fontSize={11} color="success.main" fontWeight={700}>New phase</Typography> : undefined}>
                              {phase.phase_id && !selectedPhase && <MenuItem value={phase.phase_id} disabled>Deleted or unavailable phase · choose another</MenuItem>}
                              {options.phases.map(option => <MenuItem key={option.id} value={option.id}>{option.code} — {option.name}</MenuItem>)}
                            </TextField>
                            <TextField type="number" label="Days" required value={phase.days} inputProps={{ min: 0, step: 0.001 }}
                              helperText={phaseBefore && !sameNumber(phaseBefore.days, phase.days) ? wasChip(`${phaseBefore.days} d`) : undefined}
                              onChange={event => updatePhase(section.key, phase.key, { days: event.target.value })}/>
                            <TextField label="Phase remarks" value={phase.remarks} inputProps={{ maxLength: 1000 }}
                              helperText={phaseBefore && (phaseBefore.remarks || '') !== (phase.remarks || '') ? wasChip(phaseBefore.remarks || 'empty') : undefined}
                              onChange={event => updatePhase(section.key, phase.key, { remarks: event.target.value })}/>
                            <Button color="error" size="small" aria-label="Remove phase" onClick={() => removePhase(section.key, phase.key)}><DeleteOutlineRounded fontSize="small"/></Button>
                          </Box>
                        })}
                      </Box>
                    </CardContent>
                  </Card>
                })}
                <ErrorMessage message={formError}/>
                {uncertainWrite === 'form' && <Alert severity="warning">
                  The previous save may have created or updated a draft. Review the refreshed revision list before any second submission.{' '}
                  {!uncertainReconciled
                    ? <Button size="small" onClick={async () => setUncertainReconciled(Boolean(await load(scope, true)))} disabled={loading}>Refresh revisions</Button>
                    : <Button size="small" onClick={() => setUncertainAcknowledged(true)} disabled={uncertainAcknowledged}>I reviewed the list; allow one new submission</Button>}
                </Alert>}
                 {editingId && !mainHoleIntent && <Box><Button color="inherit" disabled={saving || dirty} onClick={cancelEdit}>Stop viewing draft</Button></Box>}
              </Box>
            </Box>}
            {!editingId && baseRevision > 0 && <Alert severity="info">New adjustments start from approved plan Rev {baseRevision}.</Alert>}
            {scoped.length === 0
              ? <Typography color="text.secondary" fontSize={13}>No {scope} adjustments recorded yet.</Typography>
              : scoped.map(adjustment => <Box key={adjustment.id} sx={{ p: 1.8, border: '1px solid', borderColor: 'divider', borderRadius: 1.5 }}>
                <Box display="flex" justifyContent="space-between" alignItems="center" gap={1.5} flexWrap="wrap">
                  <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
                    <Typography fontWeight={800} fontSize={14}>Revision {adjustment.revision_number}</Typography>
                    <Tag tone={SOW_STATUS_TONE[adjustment.status]}>{SOW_STATUS_LABEL[adjustment.status]}</Tag>
                    {adjustment.adds_path_type === 'MH' && <Tag tone="info">Adds Main Hole</Tag>}
                    <Typography fontSize={12} color="text.secondary">
                      {formatWatDateTime(adjustment.created_at)} by {adjustment.created_by || 'workspace user'}
                    </Typography>
                  </Box>
                  <Typography fontWeight={800} fontSize={14}>
                    {formatDays(adjustment.planned_days_after)}{' '}
                    <Typography component="span" fontSize={12.5} color="text.secondary">
                      ({Number(adjustment.delta_days) > 0 ? '+' : ''}{Number(adjustment.delta_days).toLocaleString(undefined, { maximumFractionDigits: 3 })} d)
                    </Typography>
                  </Typography>
                </Box>
                <Typography fontSize={12.5} mt={1}><strong>Reason:</strong> {adjustment.reason}</Typography>
                {adjustment.sow_summary && <Typography fontSize={12.5} mt={.4} color="text.secondary">{adjustment.sow_summary}</Typography>}
                <Typography fontSize={12} color="text.secondary" mt={.4}>
                  Was {formatDays(adjustment.planned_days_before)} across {adjustment.section_count_before} section(s) · Now {adjustment.section_count_after} section(s) · {revisionSummary(adjustment)}
                </Typography>
                <Button size="small" sx={{ mt: .8 }} onClick={() => setExpanded(expanded === adjustment.id ? null : adjustment.id)}>
                  {expanded === adjustment.id ? 'Hide revision grid' : 'Show revision grid'}
                </Button>
                {expanded === adjustment.id && <Box mt={1.2} display="grid" gap={1}>
                  {['before' as const, 'after' as const].map(side => {
                    const rows: PlanSectionRow[] = side === 'before' ? adjustment.sections_before : adjustment.sections_after
                    return <Box key={side} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, p: 1.2 }}>
                      <Typography fontSize={11} fontWeight={800} color="text.secondary" textTransform="uppercase" mb={.8}>
                        {side === 'before' ? 'Entered plan (before)' : 'Revised plan (after)'}
                      </Typography>
                      {rows.length === 0
                        ? <Typography fontSize={12} color="text.secondary">—</Typography>
                        : rows.map(row => <Box key={`${side}-${row.pair_key}`} mb={1}>
                          <Box display="flex" gap={.8} alignItems="center" flexWrap="wrap">
                            <Typography fontSize={12} fontWeight={700}>
                              {row.section_code || row.section_name} · {Number(row.from_depth).toLocaleString()}–{Number(row.to_depth).toLocaleString()} {adjustment.depth_unit}
                            </Typography>
                            <Tag>{Number(row.total_days).toLocaleString()} d</Tag>
                            {row.change !== 'kept' && changeLabel(row.change)}
                          </Box>
                          {row.phases.map(phase => <Box key={`${side}-${row.pair_key}-${phase.pair_key}`} display="flex" gap={.8} alignItems="center" flexWrap="wrap" ml={2}>
                            <Typography fontSize={11.5} color="text.secondary">
                              {phase.phase_code || phase.phase_name} · {Number(phase.days).toLocaleString()} d
                            </Typography>
                            {phase.change !== 'kept' && changeLabel(phase.change)}
                          </Box>)}
                        </Box>)}
                    </Box>
                  })}
                </Box>}
                {can('afe:read') && adjustment.status !== 'void' &&
                  !scoped.some(row => row.status === 'approved' && row.revision_number > adjustment.revision_number) &&
                  <PlanFinancialImpact key={adjustment.updated_at} wellId={well.id} scope={scope} planId={adjustment.id}/>}
                {adjustment.status !== 'draft' && <Typography fontSize={12} color="text.secondary" mt={.4}>
                  {adjustment.status === 'approved' ? 'Approved' : 'Voided'} by {adjustment.approved_by || 'workspace user'}
                  {adjustment.approved_at ? ` on ${formatWatDateTime(adjustment.approved_at)}` : ''}
                </Typography>}
                 {(canAdjust || canApprove) && <Box display="flex" gap={1} mt={1.2} flexWrap="wrap">
                   {canAdjust && adjustment.status === 'draft' && <Button size="small" variant="outlined" disabled={dirty || saving || editingId === adjustment.id || (mainHoleIntent && adjustment.adds_path_type !== 'MH')} onClick={() => startEdit(adjustment)}>Edit draft</Button>}
                   {adjustment.status === 'draft' && canApprove && <Button size="small" variant="contained" disabled={dirty || saving || (adjustment.adds_path_type === 'MH' && !lateEligible)} onClick={() => { setDecision({ adjustment, action: 'approve' }); setRemarks(''); setDecisionError('') }}>Approve</Button>}
                   {adjustment.status !== 'void' && canApprove && <Button size="small" variant="outlined" color="error" disabled={dirty || saving || (adjustment.adds_path_type === 'MH' && (!enhanced || !pathTree?.enhanced_writes))} onClick={() => { setDecision({ adjustment, action: 'void' }); setRemarks(''); setDecisionError('') }}>Void</Button>}
                 </Box>}
              </Box>)}
          </>}
      </Box>
    </FormDialog>

    <FormDialog
      open={decision != null}
      title={decision?.action === 'approve' ? `Approve revision ${decision.adjustment.revision_number}?` : `Void revision ${decision?.adjustment.revision_number}?`}
      subtitle={decision?.action === 'approve'
        ? decision.adjustment.adds_path_type === 'MH'
          ? 'Approval creates the new Main Hole and its occurrences from this revision. It preserves the Pilot Hole and does not approve funding.'
          : 'The revised planned days become the effective plan for this scope. Earlier approved revisions are superseded.'
        : 'Voiding removes this revision from planned-days comparisons. The previously approved revision (if any) becomes effective again.'}
      onClose={() => { if (!deciding) setDecision(null) }}
      onSubmit={() => void submitDecision()}
      busy={deciding}
      submitDisabled={!decisionAllowed || loading || remarks.trim().length < 3 || (uncertainWrite === 'decision' && !uncertainAcknowledged)}
      submitLabel={decision?.action === 'approve' ? 'Approve revision' : 'Void revision'}
      danger={decision?.action === 'void'}
    >
      <Box display="grid" gap={1.7} pt={.5}>
        <TextField label="Approval remarks" required fullWidth multiline minRows={3} value={remarks} onChange={event => setRemarks(event.target.value)} inputProps={{ maxLength: 1000 }} helperText="At least 3 characters. Recorded permanently with the revision."/>
        <ErrorMessage message={decisionError}/>
        {uncertainWrite === 'decision' && <Alert severity="warning">
          The decision may have committed. The latest revision status was refreshed; do not repeat it until you review the current row.{' '}
          {!uncertainReconciled
            ? <Button size="small" onClick={async () => setUncertainReconciled(Boolean(await load(scope, true)))} disabled={loading}>Refresh revision status</Button>
            : <Button size="small" onClick={() => setUncertainAcknowledged(true)} disabled={uncertainAcknowledged}>I reviewed the latest status; allow one decision</Button>}
        </Alert>}
      </Box>
    </FormDialog>
  </>
}
