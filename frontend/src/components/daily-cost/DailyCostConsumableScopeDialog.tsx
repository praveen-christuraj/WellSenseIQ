import { useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Box,
  Chip,
  FormControl,
  FormControlLabel,
  FormLabel,
  MenuItem,
  Radio,
  RadioGroup,
  TextField,
  Typography,
} from '@mui/material'
import { FormDialog } from '../Common'
import {
  deriveClassification,
  type ConsumableScopeAssignment,
  type DailyCostBaseline,
  type DailyCostConsumableInput,
  type DailyCostReference,
} from '../../lib/dailyCost'
import type { DepthUnit } from '../../lib/units'

/** `bulk` edits ticked lines (keep / assign per field); `new` places lines about to be added. */
export type ConsumableScopeMode = 'bulk' | 'new'

/** Where the dialog starts: the sheet's own context, so the usual case is one click. */
export type ConsumableScopeInitial = {
  activity_id?: string | null
  sub_activity_id?: string | null
  hole_section_id?: string | null
  section_instance_id?: string | null
  phase_id?: string | null
  actual_depth?: string | null
  actual_depth_unit?: DepthUnit | null
}

type FieldMode = 'keep' | 'assign'

type Props = {
  open: boolean
  mode: ConsumableScopeMode
  title: string
  subtitle?: string
  /** The usage about to be placed (`new` mode), shown so the user sees what the scope applies to. */
  items?: { code: string; name: string; quantity: string }[]
  /** The ticked lines (`bulk` mode): the dialog starts from what they share. */
  lines?: DailyCostConsumableInput[]
  initial?: ConsumableScopeInitial | null
  baseline: DailyCostBaseline
  reference: DailyCostReference
  wellId: string
  scope?: 'drilling' | 'completion'
  onClose: () => void
  onApply: (assignment: ConsumableScopeAssignment) => void
}

function commonValue<T>(items: T[]): T | null {
  if (!items.length || items.some(item => item !== items[0])) return null
  return items[0]
}

/**
 * Activity, well sub activity, hole section / phase, actual depth (and, for a
 * bulk edit, quantity) for several consumable lines at once. Consumables are
 * always charged to a hole section (the API refuses one without it), so a
 * placed batch must name a section; the phase stays optional. The responsible
 * party follows the Activity's classification exactly as the line editor does:
 * Planned work is "Not Applicable", UPA/NPT work needs the sub activity's
 * responsible party or a vendor already on the line.
 *
 * Nothing here reaches the server: the page applies the assignment to the
 * draft payload, and the normal preview and save validate it.
 */
export function DailyCostConsumableScopeDialog({
  open, mode, title, subtitle, items = [], lines = [], initial = null, baseline, reference, wellId,
  scope = 'drilling', onClose, onApply,
}: Props) {
  const bulk = mode === 'bulk'
  const [activityId, setActivityId] = useState('')
  const [subActivityId, setSubActivityId] = useState('')
  const [scopeMode, setScopeMode] = useState<FieldMode>('keep')
  const [sectionId, setSectionId] = useState('')
  const [phaseId, setPhaseId] = useState('')
  const [depthMode, setDepthMode] = useState<FieldMode>('keep')
  const [actualDepth, setActualDepth] = useState('')
  const [actualDepthUnit, setActualDepthUnit] = useState<DepthUnit>('m')
  const [quantityMode, setQuantityMode] = useState<FieldMode>('keep')
  const [quantity, setQuantity] = useState('')
  const [error, setError] = useState('')

  const sections = baseline.sections
  const selectedSection = sections.find(section => (section.instance_id || section.hole_section_id) === sectionId) ?? null
  const activity = reference.activities.find(item => item.id === activityId) ?? null
  const classification = deriveClassification(activity)
  const subActivities = useMemo(
    () => reference.sub_activities.filter(
      item => item.well_id === wellId && (item.scope ?? 'drilling') === scope && item.activity_id === activityId,
    ),
    [reference.sub_activities, activityId, wellId, scope],
  )
  const selectedSub = subActivities.find(item => item.id === subActivityId) ?? null

  // Starts from what the ticked lines share (bulk) or from the sheet's context
  // (placement). Only `open` is a dependency: the dialog is re-opened for each
  // selection, and re-running on a parent re-render would wipe what was typed.
  useEffect(() => {
    if (!open) return
    const start = bulk && lines.length
      ? {
          activity_id: commonValue(lines.map(line => line.activity_id)),
          sub_activity_id: commonValue(lines.map(line => line.sub_activity_id ?? '')) || null,
           hole_section_id: commonValue(lines.map(line => line.hole_section_id ?? '')) || null,
           section_instance_id: commonValue(lines.map(line => line.section_instance_id ?? '')) || null,
          phase_id: commonValue(lines.map(line => line.phase_id ?? '')) || null,
          actual_depth: commonValue(lines.map(line => line.actual_depth ?? '')) || null,
          actual_depth_unit: commonValue(lines.map(line => line.actual_depth_unit ?? 'm')),
        }
      : initial
    setActivityId(start?.activity_id ?? '')
    setSubActivityId(start?.sub_activity_id ?? '')
    setScopeMode(bulk ? 'keep' : 'assign')
     const possible = sections.filter(section => section.hole_section_id === start?.hole_section_id)
     setSectionId(start?.section_instance_id || (possible.length === 1 ? possible[0].instance_id || possible[0].hole_section_id : ''))
    setPhaseId(start?.phase_id ?? '')
    setDepthMode(bulk ? 'keep' : 'assign')
    setActualDepth(start?.actual_depth ?? '')
    setActualDepthUnit(start?.actual_depth_unit ?? 'm')
    setQuantityMode('keep')
    setQuantity('')
    setError('')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const setActivity = (nextActivityId: string) => {
    setActivityId(nextActivityId)
    if (!reference.sub_activities.some(item => (
      item.id === subActivityId && item.well_id === wellId && (item.scope ?? 'drilling') === scope
      && item.activity_id === nextActivityId
    ))) setSubActivityId('')
    setError('')
  }

  const depthBlank = actualDepth.trim() === ''
  const depthMissing = bulk && depthMode === 'assign' && depthBlank
  const depthInvalid = depthMode === 'assign' && !depthBlank && (!Number.isFinite(Number(actualDepth)) || Number(actualDepth) < 0)
  const quantityInvalid = bulk && quantityMode === 'assign' && (
    quantity.trim() === '' || !Number.isFinite(Number(quantity)) || Number(quantity) <= 0 || Number(quantity) > 1_000_000
  )
  const submitDisabled = !activityId || !selectedSub || (scopeMode === 'assign' && !selectedSection)
    || depthMissing || depthInvalid || quantityInvalid

  const apply = () => {
    setError('')
    if (!activity) { setError('Select one Activity for the consumable lines.'); return }
    if (!selectedSub) { setError('Select a well sub activity that belongs to this well and Activity.'); return }
    if (classification !== 'Planned' && !selectedSub.responsible_party.trim()) {
      // A ticked line may already name its own vendor or party; a placed line has nothing else.
      const uncovered = bulk ? lines.filter(line => !line.vendor_id && !line.party_name.trim()).length : 1
      if (uncovered) {
        setError(`The selected ${classification} Activity needs a responsible party. Choose a sub activity with a responsible party${bulk ? ', or edit the lines individually' : ''}.`)
        return
      }
    }
    if (scopeMode === 'assign') {
      if (!selectedSection) {
        setError('Choose a section from this daily sheet’s locked AFE baseline. Consumables are always charged to a hole section.')
        return
      }
      if (phaseId && !selectedSection.phases.some(phase => phase.phase_id === phaseId)) {
        setError('Choose a phase that belongs to the selected section.')
        return
      }
    }
    if (depthMode === 'assign') {
      if (depthBlank) {
        if (bulk) { setError('Enter a valid non-negative actual depth for the selected consumable lines, or keep each line’s current depth.'); return }
      } else if (!Number.isFinite(Number(actualDepth)) || Number(actualDepth) < 0) {
        setError('Enter a valid non-negative actual depth.')
        return
      }
    }
    if (bulk && quantityMode === 'assign') {
      const charged = Number(quantity)
      if (quantity.trim() === '' || !Number.isFinite(charged) || charged <= 0 || charged > 1_000_000) {
        setError('Enter a usage quantity greater than zero and no more than 1,000,000.')
        return
      }
    }
    const depthText = actualDepth.trim()
    onApply({
      activity_id: activity.id,
      sub_activity_id: selectedSub.id,
      section: scopeMode === 'assign' && selectedSection ? selectedSection.hole_section_id : 'keep',
      ...(scopeMode === 'assign' && selectedSection?.instance_id ? { section_instance_id: selectedSection.instance_id } : {}),
      phase: scopeMode === 'assign' ? phaseId || null : 'keep',
      depth: depthMode === 'keep' ? 'keep' : depthText === '' ? null : { value: depthText, unit: actualDepthUnit },
      ...(bulk ? { quantity: quantityMode === 'keep' ? 'keep' : quantity.trim() } : {}),
    })
  }

  const itemLabel = items.length === 1 ? '1 line' : `${items.length} lines`

  return <FormDialog
    open={open}
    title={title}
    subtitle={subtitle}
    onClose={onClose}
    onSubmit={apply}
    submitLabel={bulk ? 'Apply to selected lines' : `Place ${itemLabel} on the sheet`}
    submitDisabled={submitDisabled}
    maxWidth="sm"
  >
    <Box display="grid" gap={1.7}>
      {items.length > 0 && <Box display="flex" gap={.6} flexWrap="wrap">
        {items.map((item, index) => <Chip key={`${item.code}-${index}`} size="small" variant="outlined" label={`${item.code} · ${item.name} · ${item.quantity}`} sx={{ maxWidth: '100%' }}/>)}
      </Box>}
      <Box display="grid" gap={1.5} sx={{ gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
        <TextField select required label="Activity" value={activityId} onChange={event => setActivity(event.target.value)}>
          <MenuItem value="">Select an Activity</MenuItem>
          {reference.activities.map(item => <MenuItem key={item.id} value={item.id}>{item.display_name}</MenuItem>)}
        </TextField>
        <TextField
          select
          required
          label="Well sub activity"
          value={subActivityId}
          disabled={!activityId}
          onChange={event => { setSubActivityId(event.target.value); setError('') }}
          helperText="The sub activity must belong to this well and selected Activity."
        >
          <MenuItem value="">Select a sub activity</MenuItem>
          {subActivities.map(item => <MenuItem key={item.id} value={item.id}>{item.display_name}{item.responsible_party ? ` · ${item.responsible_party}` : ''}</MenuItem>)}
        </TextField>
      </Box>
      {activityId && <Typography fontSize={12} color="text.secondary">
        Classification from this Activity: <strong>{classification}</strong> · Responsible party:{' '}
        <strong>{classification === 'Planned' ? 'Not Applicable' : selectedSub?.responsible_party || '—'}</strong>
      </Typography>}
      {bulk
        ? <FormControl>
          <FormLabel>Hole section and phase</FormLabel>
          <RadioGroup row value={scopeMode} onChange={event => setScopeMode(event.target.value as FieldMode)}>
            <FormControlLabel value="keep" control={<Radio size="small"/>} label="Keep each line’s current scope"/>
            <FormControlLabel value="assign" control={<Radio size="small"/>} label="Set one section and phase for all"/>
          </RadioGroup>
        </FormControl>
        : <Typography fontSize={12} fontWeight={700}>Hole section and phase</Typography>}
      {scopeMode === 'assign' && <Box display="grid" gap={1.5} sx={{ gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
        <TextField select required label="Hole section (required)" value={sectionId} onChange={event => { setSectionId(event.target.value); setPhaseId('') }} helperText="Consumables are always charged to a hole section.">
          <MenuItem value="">Select a section</MenuItem>
          {sections.map(section => <MenuItem key={section.instance_id || section.hole_section_id} value={section.instance_id || section.hole_section_id}>
            {section.section_code} · {section.section_name}{section.wb_code ? ` · ${section.wb_code}` : section.instance_id ? ` · ${section.instance_id.slice(0, 8)}` : ''}
          </MenuItem>)}
        </TextField>
        <TextField select label="Phase" value={phaseId} disabled={!selectedSection} onChange={event => setPhaseId(event.target.value)} helperText={!selectedSection ? 'Choose a section first.' : 'Optional; leave No phase to apply the whole section.'}>
          <MenuItem value="">No phase</MenuItem>
          {selectedSection?.phases.map(phase => <MenuItem key={phase.phase_id} value={phase.phase_id}>{phase.phase_code} · {phase.phase_name}</MenuItem>)}
        </TextField>
      </Box>}
      {bulk
        ? <FormControl>
          <FormLabel>Actual depth</FormLabel>
          <RadioGroup row value={depthMode} onChange={event => setDepthMode(event.target.value as FieldMode)}>
            <FormControlLabel value="keep" control={<Radio size="small"/>} label="Keep each line’s current depth"/>
            <FormControlLabel value="assign" control={<Radio size="small"/>} label="Set one depth for all"/>
          </RadioGroup>
        </FormControl>
        : <Typography fontSize={12} fontWeight={700}>Actual depth (optional)</Typography>}
      {depthMode === 'assign' && <Box display="grid" gap={1.5} sx={{ gridTemplateColumns: { xs: '1fr', sm: '1fr 1fr' } }}>
        <TextField
          type="number"
          required={bulk}
          label="Actual depth"
          value={actualDepth}
          onChange={event => setActualDepth(event.target.value)}
          inputProps={{ min: 0, step: 0.001 }}
          error={depthMissing || depthInvalid}
          helperText={depthMissing ? 'Enter a depth or keep each line’s current depth.' : depthInvalid ? 'Enter a non-negative number.' : bulk ? 'The last entered depth for the date and section governs the register.' : 'Leave empty to record no depth on these lines.'}
        />
        <TextField select label="Depth unit" value={actualDepthUnit} onChange={event => setActualDepthUnit(event.target.value as DepthUnit)} helperText="Feet are standardized to metres using the exact factor ft × 0.3048.">
          <MenuItem value="m">Metres (m)</MenuItem>
          <MenuItem value="ft">Feet (ft)</MenuItem>
        </TextField>
      </Box>}
      {bulk && <FormControl>
        <FormLabel>Usage quantity</FormLabel>
        <RadioGroup row value={quantityMode} onChange={event => setQuantityMode(event.target.value as FieldMode)}>
          <FormControlLabel value="keep" control={<Radio size="small"/>} label="Keep each line’s own quantity"/>
          <FormControlLabel value="assign" control={<Radio size="small"/>} label="Set one quantity for all"/>
        </RadioGroup>
      </FormControl>}
      {bulk && quantityMode === 'assign' && <TextField
        type="number"
        required
        label="Usage quantity"
        value={quantity}
        onChange={event => setQuantity(event.target.value)}
        inputProps={{ min: 0.001, max: 1_000_000, step: 0.001 }}
        error={quantityInvalid}
        helperText={quantityInvalid ? 'Enter a quantity greater than zero and no more than 1,000,000.' : 'Applied to every selected consumable line, in the item’s unit of measure.'}
      />}
      {error && <Alert severity="error">{error}</Alert>}
      <Typography fontSize={11.5} color="text.secondary">
        {bulk
          ? 'Bulk edits remain a draft until this daily sheet is saved. Preview validates the selection before any changes reach the server.'
          : 'The lines join the draft with this Activity, sub activity and scope, each still editable. Preview validates them before anything reaches the server; save to commit.'}
      </Typography>
    </Box>
  </FormDialog>
}
