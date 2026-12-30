import { useEffect, useMemo, useRef, useState } from 'react'
import { Link as RouterLink } from 'react-router-dom'
import { AddRounded, ArrowDownwardRounded, ArrowUpwardRounded, DeleteOutlineRounded, PostAddOutlined, UndoRounded } from '@mui/icons-material'
import { Alert, Box, Button, Card, CardContent, CircularProgress, Divider, MenuItem, Paper, TextField, Tooltip, Typography } from '@mui/material'
import { ErrorMessage, FormDialog, Tag } from './Common'
import { TemplatePickerDialog } from './templates/TemplatePickerDialog'
import { PlanStatusTag, WellStatusTag, WellTransitionDialog } from './WellLifecycle'
import { useAuth } from '../context/AuthContext'
import { api, body, reportApiError } from '../lib/api'
import { convertPlanDepthUnit, getPathTree, isRolloutGate, wellboreManagementEnabled, type PathTree } from '../lib/drillingPaths'
import { useWellboreRollout } from '../lib/useWellboreRollout'
import { isOpenWellStatus, trackingLabel, type MasterConfigurationOption, type RigWellConfigurationOptions, type Well, type WellConfiguration, type WellTransitionOption } from '../lib/rigWell'
import type { Template } from '../lib/recordTemplates'
import { formatDepthMeters } from '../lib/units'

type PhaseInput = { key: string; phase_id: string; days: string; remarks: string }
type SectionInput = {
  key: string
  hole_section_id: string
  from_depth: string
  to_depth: string
  remarks: string
  phases: PhaseInput[]
  /** Durable identity round-tripped to the server (blank on a brand-new row). */
  instance_id?: string | null
  path_id?: string | null
  drilling_kind?: 'new_hole' | 'enlargement' | 'shared'
  /** First configuration with PH + MH planned together: which path drills this row. */
  path_role?: 'PH' | 'MH'
}

const numberValue = (value: string) => {
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

export function WellConfigurationDialog({ open, well, initialScope, onClose, onSaved }: {
  open: boolean
  well: Well | null
  initialScope?: 'drilling' | 'completion'
  onClose: () => void
  onSaved: () => void
}) {
  const { can } = useAuth()
  const writing = useRef(false)
  const keyCounter = useRef(0)
  const nextKey = () => `row-${++keyCounter.current}`
  const [options, setOptions] = useState<RigWellConfigurationOptions>({ hole_sections: [], phases: [] })
  const [scope, setScope] = useState<'drilling' | 'completion'>('drilling')
  const [revision, setRevision] = useState(0)
  const [transition, setTransition] = useState<WellTransitionOption | null>(null)
  const [dirty, setDirty] = useState(false)
  useEffect(() => {
    if (!open) return
    const defaultScope: 'drilling' | 'completion' = initialScope
      ?? (well?.drilling_is_deleted && !well?.completion_is_deleted ? 'completion' : 'drilling')
    setScope(defaultScope)
    setDirty(false)
    setError('')
    setTransition(null)
    setPathSelection('')
    setOutcomeUnknown(false)
    setOutcomeReconciled(false)
    setOutcomeAcknowledged(false)
    setReconciledConfiguration(null)
  }, [open, well?.id, initialScope])
  const [configuration, setConfiguration] = useState<WellConfiguration | null>(null)
  const [sections, setSections] = useState<SectionInput[]>([])
  const [depthUnit, setDepthUnit] = useState<'m' | 'ft'>('m')
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [outcomeUnknown, setOutcomeUnknown] = useState(false)
  const [outcomeReconciled, setOutcomeReconciled] = useState(false)
  const [outcomeAcknowledged, setOutcomeAcknowledged] = useState(false)
  const [reconciledConfiguration, setReconciledConfiguration] = useState<WellConfiguration | null>(null)
  const [templatePickerOpen, setTemplatePickerOpen] = useState(false)
  const [templateNotice, setTemplateNotice] = useState('')
  /** First-configuration path choice (Revision 2 §4.5): '' = conventional MH default. */
  const [pathSelection, setPathSelection] = useState<'' | 'mh' | 'ph' | 'ph_mh'>('')

  /**
   * Fill the plan from a well configuration template.
   *
   * Sections and phases are resolved against this workspace's Master Data, so a
   * template cannot point at a section that no longer exists. Depths and days
   * come from the template as a starting point and stay editable — the well's own
   * overlap and ordering rules still run when the plan is saved.
   */
  const applyWellTemplate = (template: Template) => {
    setTemplatePickerOpen(false)
    const resolved = template.sections
      .filter(section => section.is_available)
      .map(section => ({
        key: nextKey(),
        hole_section_id: section.hole_section_id,
        from_depth: section.from_depth,
        to_depth: section.to_depth,
        remarks: section.remarks,
        phases: section.phases
          .filter(phase => phase.is_available)
          .map(phase => ({
            key: nextKey(),
            phase_id: phase.phase_id,
            days: phase.days,
            remarks: phase.remarks,
          })),
      }))
    if (!resolved.length) {
      setTemplateNotice(`“${template.name}” has no section that is still available in Master Data.`)
      return
    }
    setSections(resolved)
    setDirty(true)
    setTemplateNotice(
      `${resolved.length} hole section${resolved.length === 1 ? '' : 's'} filled from “${template.name}”. `
      + 'Review the depths and planned days, then save the plan.',
    )
    void api(`/record-templates/${template.id}/apply`, { method: 'POST', silent: true }).catch(() => undefined)
  }

  // The plan is editable only as a Draft of a scope that is still upcoming or
  // active — exactly the rule the API enforces when the plan is saved.
  const readOnly = !can('rig-well:update') || !configuration || !isOpenWellStatus(configuration.status) || configuration.config_status !== 'draft'
  const firstDrillingPlan = scope === 'drilling' && configuration?.sections.length === 0 && !well?.drilling_is_deleted
  const mode = useWellboreRollout(open && !readOnly && scope === 'drilling')
  const enhancedMode = wellboreManagementEnabled(mode.setting)
  const wellId = well?.id
  const [treeResult, setTreeResult] = useState<{ setting: typeof mode.setting; tree: PathTree | null; error: string } | null>(null)
  const currentPathTree = treeResult?.setting === mode.setting && treeResult?.tree?.well_id === wellId ? treeResult?.tree : null
  const hasEstablishedPaths = Boolean(currentPathTree?.paths.length)
  const canChoosePaths = Boolean(firstDrillingPlan && enhancedMode && currentPathTree?.enhanced_writes && !hasEstablishedPaths)
  const choosingEnhanced = firstDrillingPlan && (pathSelection === 'ph' || pathSelection === 'ph_mh')
  // Legacy single-MH saves need no explicit path selection. Keep the occurrence IDs
  // and omit the redundant path IDs only for the conventional geometry.
  const conventional = Boolean(scope === 'drilling' && configuration?.sections.every(row => !row.path_id || row.path_code === 'MH-01')
    && new Set(configuration.sections.map(row => row.path_id).filter(Boolean)).size <= 1)
  const needsEnhancedMode = choosingEnhanced || (scope === 'drilling' && (!conventional || (currentPathTree?.paths.length ?? 0) > 1))
  const modeBlocksSave = needsEnhancedMode && (!enhancedMode || (choosingEnhanced ? !canChoosePaths : !currentPathTree?.enhanced_writes))
  const checkExistingPaths = scope === 'drilling' && Boolean(firstDrillingPlan || (configuration && !conventional))

  useEffect(() => {
    if (!checkExistingPaths || !enhancedMode || !wellId) return
    let current = true
    const setting = mode.setting
    setTreeResult(null)
    void getPathTree(wellId).then(tree => {
      if (current) setTreeResult({ setting, tree, error: '' })
    }).catch(caught => {
      if (!current) return
      const message = caught instanceof Error ? caught.message : 'The current paths could not be confirmed.'
      setTreeResult({ setting, tree: null, error: message })
      reportApiError(message, caught?.status)
    })
    return () => { current = false }
  }, [checkExistingPaths, enhancedMode, wellId, mode.setting])

  const totalDays = useMemo(
    () => sections.reduce((total, section) => total + section.phases.reduce((sum, phase) => sum + numberValue(phase.days), 0), 0),
    [sections],
  )
  const finalDepth = sections.reduce((deepest, row) => numberValue(row.to_depth) > numberValue(deepest) ? row.to_depth : deepest, sections[0]?.to_depth ?? '')
  const changeDepthUnit = (next: 'm' | 'ft') => {
    if (next === depthUnit) return
    const converted = sections.map(row => ({
      ...row,
      from_depth: convertPlanDepthUnit(row.from_depth, depthUnit, next),
      to_depth: convertPlanDepthUnit(row.to_depth, depthUnit, next),
    }))
    if (converted.some(row => row.from_depth === null || row.to_depth === null)) {
      setError('Changing units would round one or more depths. Keep the current unit to preserve the exact geometry, or deliberately clear and re-enter those depths in the new unit.')
      return
    }
    setSections(converted.map(row => ({ ...row, from_depth: row.from_depth!, to_depth: row.to_depth! })))
    setDepthUnit(next); setDirty(true); setError('')
  }

  useEffect(() => {
    if (!open || !well) return
    let current = true
    setLoading(true)
    setError('')
    setConfiguration(null)
    setSections([])
    Promise.all([
      api<RigWellConfigurationOptions>('/rig-well/configuration-options'),
      api<WellConfiguration>(`/rig-well/wells/${well.id}/configuration?scope=${scope}`),
    ]).then(([referenceOptions, result]) => {
      if (!current) return
      setOptions(referenceOptions)
      setConfiguration(result)
      setDepthUnit(result.depth_unit)
      setSections(result.sections.map(section => ({
        key: nextKey(),
        hole_section_id: section.hole_section_id,
        from_depth: String(section.from_depth),
        to_depth: String(section.to_depth),
        remarks: section.remarks ?? '',
        instance_id: section.instance_id ?? null,
        path_id: section.path_id ?? null,
        drilling_kind: section.drilling_kind ?? 'new_hole',
        phases: section.phases.map(phase => ({
          key: nextKey(),
          phase_id: phase.phase_id,
          days: String(phase.days),
          remarks: phase.remarks ?? '',
        })),
      })))
    }).catch(caught => {
      if (current) setError(caught instanceof Error ? caught.message : 'Well configuration could not be loaded')
    }).finally(() => {
      if (current) setLoading(false)
    })
    return () => { current = false }
  }, [open, well?.id, scope, revision])

  const updateSection = (key: string, patch: Partial<SectionInput>) => {
    setDirty(true)
    setSections(rows => rows.map(row => row.key === key ? { ...row, ...patch } : row))
  }
  const updatePhase = (sectionKey: string, phaseKey: string, patch: Partial<PhaseInput>) => {
    setDirty(true)
    setSections(rows => rows.map(section => section.key === sectionKey
      ? { ...section, phases: section.phases.map(phase => phase.key === phaseKey ? { ...phase, ...patch } : phase) }
      : section))
  }
  const addSection = () => { setDirty(true); setSections(rows => [...rows, {
    key: nextKey(), hole_section_id: '', from_depth: '', to_depth: '', remarks: '', phases: [],
    ...(pathSelection === 'ph_mh' ? { path_role: 'PH' as const } : {}),
  }]) }
  const removeSection = (key: string) => { setDirty(true); setSections(rows => rows.filter(row => row.key !== key)) }
  const moveSection = (index: number, direction: -1 | 1) => {
    setDirty(true)
    setSections(rows => {
      const target = index + direction
      if (target < 0 || target >= rows.length) return rows
      const reordered = [...rows]
      ;[reordered[index], reordered[target]] = [reordered[target], reordered[index]]
      return reordered
    })
  }
  const addPhase = (sectionKey: string) => { setDirty(true); setSections(rows => rows.map(section => section.key === sectionKey
    ? { ...section, phases: [...section.phases, { key: nextKey(), phase_id: '', days: '', remarks: '' }] }
    : section)) }
  const removePhase = (sectionKey: string, phaseKey: string) => { setDirty(true); setSections(rows => rows.map(section => section.key === sectionKey
    ? { ...section, phases: section.phases.filter(phase => phase.key !== phaseKey) }
    : section)) }

  const validate = (): string[] => {
    const problems: string[] = []
    if (!sections.length) return ['Add at least one hole section to create a well plan.']
    // The same master may occur once per distinct interval — a second drilling
    // path (late MH, later ST) carries its own occurrence of the same size.
    // Ordering and duplicates are validated PER PATH: a late MH legitimately
    // enlarges the pilot's range on another path. Rows without a path form one
    // default group, keeping the conventional single-path rules unchanged.
    const seenSections = new Set<string>()
    const previousToByPath = new Map<string, number | null>()
    sections.forEach((section, index) => {
      const label = `Section ${index + 1}`
      const pathKey = firstDrillingPlan && pathSelection === 'ph_mh' ? section.path_role ?? 'PH' : section.path_id ?? ''
      if (!section.hole_section_id) problems.push(`${label}: choose a Hole Section.`)
      if ((currentPathTree?.paths.length ?? 0) > 1 && !section.path_id && !section.instance_id) problems.push(`${label}: choose its existing drilling path.`)
      const intervalKey = `${pathKey}|${section.hole_section_id}|${section.from_depth}|${section.to_depth}`
      if (section.hole_section_id && seenSections.has(intervalKey)) problems.push(`${label}: this Hole Section already occupies this depth interval.`)
      if (section.hole_section_id) seenSections.add(intervalKey)
      if (!previousToByPath.has(pathKey)) previousToByPath.set(pathKey, null)
      if (section.from_depth.trim() === '' || section.to_depth.trim() === '') {
        problems.push(`${label}: enter both start and end depth.`)
      } else {
        const from = Number(section.from_depth)
        const to = Number(section.to_depth)
        if (!Number.isFinite(from) || !Number.isFinite(to) || from < 0 || to < 0) problems.push(`${label}: depths must be non-negative numbers.`)
        else {
          if (from > to) problems.push(`${label}: start depth cannot exceed end depth.`)
          const previousTo = previousToByPath.get(pathKey) ?? null
          if (previousTo !== null && from < previousTo) problems.push(`${label}: start depth must be at or beyond the previous section's end depth on its path.`)
          previousToByPath.set(pathKey, to)
        }
      }
      if (!section.phases.length) problems.push(`${label}: add at least one Phase.`)
      const seenPhases = new Set<string>()
      section.phases.forEach((phase, phaseIndex) => {
        if (!phase.phase_id) problems.push(`${label}, phase ${phaseIndex + 1}: choose a Phase.`)
        if (phase.phase_id && seenPhases.has(phase.phase_id)) problems.push(`${label}: a Phase can appear only once per section.`)
        if (phase.phase_id) seenPhases.add(phase.phase_id)
        if (phase.days.trim() === '' || !Number.isFinite(Number(phase.days)) || Number(phase.days) < 0) {
          problems.push(`${label}, phase ${phaseIndex + 1}: enter a non-negative day count.`)
        }
      })
    })
    return problems
  }

  const reconcileConfiguration = async () => {
    if (!well) return false
    try {
      const latest = await api<WellConfiguration>(`/rig-well/wells/${well.id}/configuration?scope=${scope}`, { silent: true })
      setReconciledConfiguration(latest)
      setOutcomeReconciled(true)
      setError('Current server plan refreshed. Compare the saved plan below with your draft before deciding whether another save is appropriate.')
      return true
    } catch (caught) {
      setReconciledConfiguration(null)
      setOutcomeReconciled(false)
      setError(caught instanceof Error ? `${caught.message} The save outcome remains unknown; retry this read before submitting again.` : 'The save outcome remains unknown; retry the current plan read before submitting again.')
      return false
    }
  }

  const save = async () => {
    if (!well || !configuration || readOnly || loading || writing.current || modeBlocksSave || (outcomeUnknown && !outcomeAcknowledged)) return
    setError('')
    setOutcomeUnknown(false)
    setOutcomeReconciled(false)
    setOutcomeAcknowledged(false)
    const problems = validate()
    if (problems.length) {
      setError(problems.join(' '))
      return
    }
    writing.current = true
    setSaving(true)
    try {
      await api(`/rig-well/wells/${well.id}/configuration`, {
        method: 'PUT',
        body: body({
          scope,
          depth_unit: depthUnit,
          // First configuration of a drilling scope offers the path choice once
          // (conventional MH default, PH only, or PH with MH). A later save
          // never re-selects: the paths already exist.
          ...(firstDrillingPlan && pathSelection
            ? { path_selection: pathSelection }
            : {}),
          sections: sections.map(section => ({
            hole_section_id: section.hole_section_id,
            from_depth: section.from_depth,
            to_depth: section.to_depth,
            remarks: section.remarks.trim(),
            // Durable occurrence identity — the server keeps it through the
            // save cycle instead of re-deriving it from depths or order.
            ...(section.instance_id ? { instance_id: section.instance_id } : {}),
            ...(section.path_id && (!conventional || enhancedMode) ? { path_id: section.path_id } : {}),
            ...(section.drilling_kind ? { drilling_kind: section.drilling_kind } : {}),
            ...(firstDrillingPlan && pathSelection === 'ph_mh'
              ? { path_role: section.path_role ?? 'PH' }
              : {}),
            phases: section.phases.map(phase => ({
              phase_id: phase.phase_id,
              days: phase.days,
              remarks: phase.remarks.trim(),
            })),
          })),
        }),
        silent: true,
      })
      onSaved()
      setDirty(false)
      setRevision(value => value + 1)
    } catch (caught) {
      const apiError = caught as Error & { code?: string }
      const message = apiError.message || 'The well plan could not be saved'
      setError(message)
      reportApiError(message, (caught as { status?: number })?.status)
      if (isRolloutGate(caught)) mode.refresh()
      if (apiError.code === 'write-outcome-unknown') {
        setOutcomeUnknown(true)
        setOutcomeReconciled(false)
        setOutcomeAcknowledged(false)
        await reconcileConfiguration()
      }
    } finally {
      writing.current = false
      setSaving(false)
    }
  }

  const optionById = (items: MasterConfigurationOption[], id: string) => items.find(item => item.id === id)

  // Moves the server offers for this scope; one the role may not make is hidden.
  const moves = (configuration?.transitions ?? []).filter(
    option => option.permitted !== false,
  )

  return <><FormDialog
    open={open}
    title={well ? `Well plan · ${well.well_code}` : 'Well plan'}
    subtitle={well ? `${well.rig_display}  /  ${well.well_name}. Build the well from Hole Sections, then assign one or more Master Data Phases per section.` : undefined}
    onClose={() => { if (!saving) { setError(''); onClose() } }}
    onSubmit={() => void save()}
    busy={saving}
    dirty={dirty}
    submitDisabled={loading || readOnly || modeBlocksSave || (outcomeUnknown && !outcomeAcknowledged)}
    submitLabel="Save draft plan"
    maxWidth="lg"
  >
    <TextField select label="Well scope" fullWidth value={scope} disabled={loading || saving || dirty}
      onChange={event => { setError(''); setScope(event.target.value as 'drilling' | 'completion') }}
      helperText={dirty ? 'Save the draft before switching scopes, or Cancel to discard edits.' : 'Each scope has its own sections, phases, depths, planned days and lifecycle.'} sx={{ mb: 2 }}>
      <MenuItem value="drilling" disabled={Boolean(well?.drilling_is_deleted)}>Drilling Well Configuration{well?.drilling_is_deleted ? ' (deleted)' : ''}</MenuItem>
      <MenuItem value="completion" disabled={Boolean(well?.completion_is_deleted)}>Completion Well Configuration{well?.completion_is_deleted ? ' (deleted)' : ''}</MenuItem>
    </TextField>
    {loading ? <Box py={8} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={26}/></Box> : <Box display="grid" gap={2} pt={.5}>
      {configuration && <Box display="flex" alignItems="center" justifyContent="space-between" gap={1} flexWrap="wrap" sx={{ bgcolor: 'action.hover', borderRadius: 1.5, px: 2, py: 1.3 }}>
        <Box><Typography fontSize={12} fontWeight={800}>{configuration.rig_code} / {configuration.well_code} — {configuration.well_name}</Typography><Typography fontSize={11} color="text.secondary" mt={.25}>Plan total · {sections.length} section(s) · {totalDays.toFixed(3)} days</Typography></Box>
        <Box display="grid" gridTemplateColumns="max-content max-content" columnGap={1} rowGap={.5} alignItems="center">
          <Typography fontSize={11} fontWeight={700} color="text.secondary">Well status</Typography><WellStatusTag status={configuration.status} />
          <Typography fontSize={11} fontWeight={700} color="text.secondary">Plan status</Typography><PlanStatusTag status={configuration.config_status} />
        </Box>
      </Box>}

      {configuration && moves.length > 0 && <Box display="flex" gap={1} flexWrap="wrap" alignItems="center">
        {moves.map(option => (
          <Tooltip key={option.action} title={option.allowed ? option.description : option.reason}>
            <span>
              <Button
                size="small"
                variant={option.direction === 'rollback' ? 'text' : 'outlined'}
                color={option.direction === 'rollback' ? 'inherit' : 'primary'}
                startIcon={option.direction === 'rollback' ? <UndoRounded sx={{ fontSize: 15 }} /> : undefined}
                disabled={saving || dirty || !option.allowed}
                onClick={() => setTransition(option)}
              >
                {option.label}
              </Button>
            </span>
          </Tooltip>
        ))}
      </Box>}
      {!can('rig-well:update') && configuration && <Alert severity="info">Your role has view-only access to this well plan. Contact an administrator if you need update access.</Alert>}
      {can('rig-well:update') && configuration && readOnly && <Alert severity="info">
        {isOpenWellStatus(configuration.status)
          ? 'This plan is Configured, so it is read-only. Reopen it as Draft to edit it.'
          : `This scope is in ${trackingLabel(configuration.status)} and its plan is closed. Return the scope to Active, then reopen the plan as Draft, to edit it.`}
      </Alert>}
      {options.hole_sections.length === 0 && <Alert severity="warning" action={can('master-data:read') ? <Button component={RouterLink} to="/master-data/records?module=hole-sections" size="small">Hole Sections</Button> : undefined}>No active Hole Sections are configured for this workspace yet.</Alert>}
      {options.phases.length === 0 && <Alert severity="warning" action={can('master-data:read') ? <Button component={RouterLink} to="/master-data/records?module=phases" size="small">Phases</Button> : undefined}>No active Phases are configured for this workspace yet.</Alert>}

      {!readOnly && scope === 'drilling' && (mode.error || treeResult?.error) && <Box>
        <ErrorMessage message={mode.error || treeResult?.error || ''}/>
        <Button size="small" onClick={() => { setTreeResult(null); mode.refresh() }}>Retry wellbore checks</Button>
      </Box>}
      {modeBlocksSave && !firstDrillingPlan && <Alert severity="warning">Saving this branch-aware plan requires Wellbore Settings → Management enabled. The current assignments will be preserved.</Alert>}
      {firstDrillingPlan && hasEstablishedPaths && !choosingEnhanced && <Typography color="text.secondary">This well already has registered drilling paths. Saving the plan does not select a new original path.</Typography>}
      {firstDrillingPlan && !readOnly && (!hasEstablishedPaths || choosingEnhanced) && (
        <TextField
          select
          label="Drilling paths"
          value={pathSelection}
          onChange={event => { setDirty(true); setPathSelection(event.target.value as typeof pathSelection) }}
          helperText={
            !canChoosePaths
              ? (mode.loading || (enhancedMode && !treeResult)
                ? 'Checking enhanced choices. Conventional Main Hole remains available.'
                : 'Pilot Hole choices require Management enabled and a confirmed empty path register. Conventional Main Hole does not require enhanced mode.')
              : pathSelection === 'ph'
                ? 'PH only — no Main Hole placeholder is created. Use Plan Adjustments to propose a later Main Hole.'
                : pathSelection === 'ph_mh'
                  ? 'Both paths are planned from the start. Assign each section to one of the two paths.'
                  : 'Conventional default: one Main Hole path (MH-01).'
          }
        >
          <MenuItem value="">Main Hole — conventional default (MH-01)</MenuItem>
          <MenuItem value="ph" disabled={!canChoosePaths}>Pilot Hole only (no MH placeholder)</MenuItem>
          <MenuItem value="ph_mh" disabled={!canChoosePaths}>Pilot Hole with Main Hole (PH + MH)</MenuItem>
        </TextField>
      )}

      <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1fr 1fr 1fr' }} gap={1.5}>
        <TextField select label="Depth unit" value={depthUnit} disabled={readOnly} onChange={event => changeDepthUnit(event.target.value as 'm' | 'ft')} helperText={depthUnit === 'ft' ? 'Standardized automatically to metres (ft × 0.3048 exact)' : 'Choose the unit before entering depths where possible.'}>
          <MenuItem value="m">Metres (m)</MenuItem><MenuItem value="ft">Feet (ft)</MenuItem>
        </TextField>
        <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, px: 1.5, py: 1 }}>
          <Typography fontSize={10} fontWeight={800} color="text.secondary" textTransform="uppercase">Planned total depth (standardized m)</Typography>
          <Typography fontSize={15} fontWeight={800} mt={.3}>
            {finalDepth
              ? depthUnit === 'ft'
                ? `${formatDepthMeters(finalDepth, 'ft')} (${Number(finalDepth).toLocaleString()} ft)`
                : formatDepthMeters(finalDepth, 'm')
              : '—'}
          </Typography>
        </Box>
        <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, px: 1.5, py: 1 }}><Typography fontSize={10} fontWeight={800} color="text.secondary" textTransform="uppercase">Planned duration</Typography><Typography fontSize={15} fontWeight={800} mt={.3}>{totalDays.toFixed(3)} days</Typography></Box>
      </Box>

      {templateNotice && <Alert severity="info" onClose={() => setTemplateNotice('')} sx={{ mb: 1.5 }}>{templateNotice}</Alert>}

      <Box display="flex" justifyContent="space-between" alignItems="center" gap={1} flexWrap="wrap">
        <Box><Typography fontWeight={800} fontSize={13}>Hole sections and phases</Typography><Typography color="text.secondary" fontSize={11.5} mt={.25}>Order sections from shallow to deep. Depth intervals may touch but cannot overlap.</Typography></Box>
        {!readOnly && <Box display="flex" gap={1} flexWrap="wrap">
          {can('template:read') && <Button size="small" variant="outlined" startIcon={<PostAddOutlined/>}
            onClick={() => setTemplatePickerOpen(true)} disabled={!options.hole_sections.length}>Use a template</Button>}
          <Button size="small" variant="outlined" startIcon={<AddRounded/>} onClick={addSection} disabled={!options.hole_sections.length}>Add section</Button>
        </Box>}
      </Box>

      {!sections.length && <Paper variant="outlined" sx={{ p: 3, textAlign: 'center', borderStyle: 'dashed' }}><Typography fontWeight={700} fontSize={13}>No plan sections yet</Typography><Typography color="text.secondary" fontSize={12} mt={.5}>Add the first Hole Section, then assign the planned Phase and days.</Typography></Paper>}

      {sections.map((section, sectionIndex) => {
        const phaseDays = section.phases.reduce((sum, phase) => sum + numberValue(phase.days), 0)
        const selectedSection = optionById(options.hole_sections, section.hole_section_id)
        return <Card key={section.key} variant="outlined" sx={{ borderRadius: 1.5 }}>
          <CardContent sx={{ p: '16px !important' }}>
            <Box display="flex" justifyContent="space-between" alignItems="center" gap={1} mb={1.5}>
              <Box display="flex" alignItems="center" gap={1}><Box className="table-icon" sx={{ width: 28, height: 28, fontSize: 11.5, fontWeight: 800 }}>{String(sectionIndex + 1).padStart(2, '0')}</Box><Typography fontWeight={800} fontSize={13}>Hole Section {sectionIndex + 1}{selectedSection ? ` · ${selectedSection.code}` : ''}</Typography><Tag>{phaseDays.toFixed(3)} days</Tag>
                {scope === 'drilling' && currentPathTree && currentPathTree.paths.length > 1 && !section.instance_id && (
                  <TextField select size="small" label="Existing drilling path" value={section.path_id ?? ''} disabled={readOnly || !enhancedMode}
                    onChange={event => updateSection(section.key, { path_id: event.target.value })}>
                    <MenuItem value="" disabled>Choose a path</MenuItem>
                    {currentPathTree.paths.filter(path => path.status !== 'cancelled').map(path => <MenuItem key={path.id} value={path.id}>{path.path_code}</MenuItem>)}
                  </TextField>
                )}
                {scope === 'drilling' && pathSelection === 'ph_mh' && !configuration?.sections.length && (
                  <TextField
                    select
                    size="small"
                    label="Path"
                    value={section.path_role ?? 'PH'}
                    disabled={readOnly}
                    onChange={event => updateSection(section.key, { path_role: event.target.value as 'PH' | 'MH' })}
                    sx={{ minWidth: 140, ml: 1 }}
                  >
                    <MenuItem value="PH">Pilot Hole (PH)</MenuItem>
                    <MenuItem value="MH">Main Hole (MH)</MenuItem>
                  </TextField>
                )}
              </Box>
              {!readOnly && <Box display="flex" gap={.2}>
                <Button size="small" aria-label="Move section up" disabled={sectionIndex === 0} onClick={() => moveSection(sectionIndex, -1)}><ArrowUpwardRounded fontSize="small"/></Button>
                <Button size="small" aria-label="Move section down" disabled={sectionIndex === sections.length - 1} onClick={() => moveSection(sectionIndex, 1)}><ArrowDownwardRounded fontSize="small"/></Button>
                <Button size="small" color="error" aria-label="Remove section" onClick={() => removeSection(section.key)}><DeleteOutlineRounded fontSize="small"/></Button>
              </Box>}
            </Box>
            <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1.5fr 1fr 1fr 1fr' }} gap={1.2}>
              <TextField select label="Hole Section" required value={section.hole_section_id} disabled={readOnly} onChange={event => updateSection(section.key, { hole_section_id: event.target.value })}>
                {section.hole_section_id && !selectedSection && <MenuItem value={section.hole_section_id} disabled>Deleted or unavailable section · choose another</MenuItem>}
                {options.hole_sections.map(option => <MenuItem key={option.id} value={option.id}>{option.code} — {option.name}</MenuItem>)}
              </TextField>
              <TextField type="number" label={`From (${depthUnit})`} required value={section.from_depth} disabled={readOnly} inputProps={{ min: 0, step: 0.001 }} helperText={depthUnit === 'ft' && section.from_depth.trim() !== '' ? `= ${formatDepthMeters(section.from_depth, 'ft')}` : 'Up to 3 decimal places.'} onChange={event => updateSection(section.key, { from_depth: event.target.value })}/>
              <TextField type="number" label={`To (${depthUnit})`} required value={section.to_depth} disabled={readOnly} inputProps={{ min: 0, step: 0.001 }} helperText={depthUnit === 'ft' && section.to_depth.trim() !== '' ? `= ${formatDepthMeters(section.to_depth, 'ft')}` : 'Up to 3 decimal places.'} onChange={event => updateSection(section.key, { to_depth: event.target.value })}/>
              <TextField label="Section remarks" value={section.remarks} disabled={readOnly} inputProps={{ maxLength: 1000 }} onChange={event => updateSection(section.key, { remarks: event.target.value })}/>
            </Box>
            <Divider sx={{ my: 1.6 }}/>
            <Box display="flex" justifyContent="space-between" alignItems="center" gap={1} mb={1}>
              <Box><Typography fontWeight={800} fontSize={12}>Phases</Typography><Typography color="text.secondary" fontSize={11}>Choose the phases applicable to this section and record planned days.</Typography></Box>
              {!readOnly && <Button size="small" startIcon={<AddRounded/>} onClick={() => addPhase(section.key)} disabled={!options.phases.length}>Add phase</Button>}
            </Box>
            {!section.phases.length && <Typography color="text.secondary" fontSize={12} sx={{ py: 1 }}>At least one Phase is needed for each section.</Typography>}
            <Box display="grid" gap={1}>
              {section.phases.map((phase, phaseIndex) => {
                const selectedPhase = optionById(options.phases, phase.phase_id)
                return <Box key={phase.key} display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1.6fr .6fr 1.4fr auto' }} gap={1} alignItems="center">
                  <TextField select label={`Phase ${phaseIndex + 1}`} required value={phase.phase_id} disabled={readOnly} onChange={event => updatePhase(section.key, phase.key, { phase_id: event.target.value })}>
                    {phase.phase_id && !selectedPhase && <MenuItem value={phase.phase_id} disabled>Deleted or unavailable phase · choose another</MenuItem>}
                    {options.phases.map(option => <MenuItem key={option.id} value={option.id}>{option.code} — {option.name}</MenuItem>)}
                  </TextField>
                  <TextField type="number" label="Days" required value={phase.days} disabled={readOnly} inputProps={{ min: 0, step: 0.001 }} helperText="Up to 3 decimal places." onChange={event => updatePhase(section.key, phase.key, { days: event.target.value })}/>
                  <TextField label="Phase remarks" value={phase.remarks} disabled={readOnly} inputProps={{ maxLength: 1000 }} onChange={event => updatePhase(section.key, phase.key, { remarks: event.target.value })}/>
                  {!readOnly && <Button color="error" size="small" aria-label="Remove phase" onClick={() => removePhase(section.key, phase.key)}><DeleteOutlineRounded fontSize="small"/></Button>}
                </Box>
              })}
            </Box>
          </CardContent>
        </Card>
      })}
      <ErrorMessage message={error}/>
      {outcomeUnknown && <Alert severity="warning">
        The configuration save may have committed. Review the refreshed server plan before any second submission.{' '}
        {!outcomeReconciled
          ? <Button size="small" onClick={() => void reconcileConfiguration()} disabled={loading || saving}>Refresh current plan</Button>
          : <Button size="small" onClick={() => setOutcomeAcknowledged(true)} disabled={outcomeAcknowledged}>I reviewed the current plan; allow one new submission</Button>}
        {reconciledConfiguration && <Box mt={1}>
          <Typography fontWeight={800} fontSize={12}>
            Saved server plan · {reconciledConfiguration.config_status} · {reconciledConfiguration.sections.length} section(s) · {reconciledConfiguration.total_days} planned days
          </Typography>
          {reconciledConfiguration.sections.map((section, index) => <Typography key={`${section.instance_id ?? section.id}-${index}`} fontSize={11.5}>
            {section.path_code ? `${section.path_code} · ` : ''}{section.section_code} {section.section_name} · {section.from_depth}–{section.to_depth} {reconciledConfiguration.depth_unit} · {section.phases.map(phase => `${phase.phase_code} ${phase.days}d`).join(', ')}
          </Typography>)}
          {!reconciledConfiguration.sections.length && <Typography fontSize={11.5}>No sections saved.</Typography>}
        </Box>}
      </Alert>}
    </Box>}
  </FormDialog>
    <TemplatePickerDialog
      open={templatePickerOpen && !readOnly}
      kind="well"
      wellId={well?.id ?? ''}
      onClose={() => setTemplatePickerOpen(false)}
      onApply={template => applyWellTemplate(template)}
    />
    <WellTransitionDialog
      well={well}
      scope={scope}
      revision={configuration?.lifecycle_revision}
      option={transition}
      status={configuration?.status ?? 'upcoming'}
      plan={configuration?.config_status ?? 'draft'}
      onClose={() => setTransition(null)}
      onDone={() => { setTransition(null); setRevision(value => value + 1); onSaved() }}
    />
  </>
}
