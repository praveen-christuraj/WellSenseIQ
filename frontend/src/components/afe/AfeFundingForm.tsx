import { useEffect, useState } from 'react'
import { Button, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { FormDialog, useFormDirty, useUnsavedChangesGuard } from '../Common'
import { ErrorDetails } from './AfeShared'
import type { Afe } from '../../lib/afe'
import type { PathTree } from '../../lib/drillingPaths'
import { ApiError, reportApiError } from '../../lib/api'
import { formatWatDate } from '../../lib/time'
import {
  FUNDING_KIND_HELP, FUNDING_KIND_LABEL, isFundingDate, readFundingPredecessors, stageFundingAssignment,
  type FundingAssignment, type FundingKind, type FundingPredecessor,
} from '../../lib/afeFunding'

export function AfeFundingForm({ afe, afes, tree, coverage, existing, canEdit, onClose, onSaved }: {
  afe: Afe
  afes: Afe[]
  tree: PathTree
  coverage: FundingAssignment[]
  existing: FundingAssignment | null
  canEdit: boolean
  onClose: () => void
  onSaved: (rows: FundingAssignment[]) => void
}) {
  const other = coverage.find(row => row.path_id !== existing?.path_id)
  const terms = existing ?? other
  const [form, setForm] = useState(() => ({
    kind: terms?.funding_kind ?? 'original',
    pathId: existing?.path_id ?? '',
    wholePath: !existing?.section_instance_ids.length,
    sectionIds: existing?.section_instance_ids ?? [],
    predecessorId: terms?.assignments[0]?.predecessor_assignment_id ?? '',
    start: terms?.coverage_from ?? '',
    end: terms?.coverage_to ?? '',
  }))
  const [predecessors, setPredecessors] = useState<FundingPredecessor[] | null>(null)
  const [lookupError, setLookupError] = useState<unknown>(null)
  const [retry, setRetry] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const dirty = useFormDirty(form, true)
  const needsPredecessor = form.kind !== 'original'

  useEffect(() => {
    if (!needsPredecessor) return
    const controller = new AbortController()
    setPredecessors(null)
    setLookupError(null)
    readFundingPredecessors(afe, afes, controller.signal).then(rows => {
      if (!controller.signal.aborted) setPredecessors(rows)
    }, caught => {
      if (controller.signal.aborted) return
      setLookupError(caught)
      if (caught instanceof ApiError) reportApiError(caught.message, caught.status)
    })
    return () => controller.abort()
  }, [afe, afes, needsPredecessor, retry])

  const predecessor = predecessors?.find(item => item.coverage.some(row => row.assignments.some(ref => ref.id === form.predecessorId)))
  const replacement = form.kind === 'replacement'
  const paths = tree.paths.filter(path => (existing ? path.id === existing.path_id : !coverage.some(row => row.path_id === path.id))
    && path.status !== 'cancelled' && (!replacement || predecessor?.coverage.some(row => row.path_id === path.id)))
  const path = paths.find(row => row.id === form.pathId)
  const occurrences = tree.sections.filter(row => row.path_id === path?.id && row.execution_state !== 'cancelled')
  const priorPath = replacement ? predecessor?.coverage.find(row => row.path_id === path?.id) : undefined
  const sectionIds = replacement ? (priorPath?.section_instance_ids.length ? priorPath.section_instance_ids : null)
    : form.wholePath ? null : form.sectionIds
  const invalidSections = sectionIds !== null && (!sectionIds.length || sectionIds.length > 100
    || sectionIds.some(id => !occurrences.some(row => row.id === id)))
  const invalidDates = Boolean((form.start && !isFundingDate(form.start)) || (form.end && !isFundingDate(form.end)))
  const reversedDates = Boolean(form.start && form.end && form.end < form.start)
  const priorTerms = predecessor?.coverage[0]
  const earliestStart = [formatWatDate(priorTerms?.approved_at), priorTerms?.coverage_from ?? ''].sort()[1]
  const latestEnd = priorTerms?.coverage_to ?? ''
  const startTooEarly = Boolean(earliestStart && form.start && form.start < earliestStart)
  const endTooLate = Boolean(latestEnd && (!form.end || form.end > latestEnd))
  const valid = canEdit && Boolean(path) && !invalidSections && !invalidDates && !reversedDates && !startTooEarly && !endTooLate
    && (!needsPredecessor || Boolean(predecessor && form.start))

  const save = async () => {
    if (!valid || busy) return false
    setBusy(true)
    setError(null)
    try {
      const rows = await stageFundingAssignment(afe.id, {
        path_id: form.pathId,
        section_instance_ids: sectionIds,
        funding_kind: form.kind,
        coverage_from: form.start || null,
        coverage_to: form.end || null,
        predecessor_assignment_id: needsPredecessor ? predecessor!.referenceId : null,
      })
      onSaved(rows)
      return true
    } catch (caught) {
      setError(caught)
      return false
    } finally {
      setBusy(false)
    }
  }
  const guard = useUnsavedChangesGuard({ when: dirty || busy, onSave: save,
    message: 'This funding assignment has unsaved changes. Save or deliberately discard them before leaving.' })

  return <>
    <FormDialog open title={existing ? `Edit coverage · ${existing.path_code}` : 'Stage path coverage'}
      subtitle={`${afe.afe_code} · Coverage applies to the saved AFE award only after approval. Dates are inclusive West Africa Time (WAT).`}
      onClose={onClose} onSubmit={() => void save()} busy={busy} dirty={dirty} submitDisabled={!valid}
      submitLabel="Save draft coverage" busyLabel="Saving coverage…" maxWidth="sm">
      <Stack spacing={2}>
        <TextField select fullWidth label="Funding kind" value={form.kind} disabled={busy || Boolean(other)}
          onChange={event => setForm({ ...form, kind: event.target.value as FundingKind, predecessorId: '' })}
          helperText={FUNDING_KIND_HELP[form.kind]}>
          {Object.entries(FUNDING_KIND_LABEL).map(([value, label]) => <MenuItem key={value} value={value}>{label}</MenuItem>)}
        </TextField>
        {other && <Typography variant="body2" color="text.secondary">
          All paths on this AFE share one set of funding terms. To change the terms, remove the other staged paths, edit the remaining path, then add the other paths back.
        </Typography>}
        {needsPredecessor && <>
          <TextField select fullWidth required label="Predecessor award" value={predecessor?.referenceId ?? ''}
            disabled={busy || !predecessors?.length || Boolean(other && predecessor)}
            onChange={event => setForm({ ...form, predecessorId: event.target.value })}
            helperText={lookupError ? 'The predecessor list could not be loaded.' : !predecessors ? 'Loading approved candidates…'
              : !predecessors.length ? 'No approved AFE with recorded coverage on this well and scope.'
              : form.predecessorId && !predecessor ? 'The recorded predecessor is no longer available. Select an approved award.'
              : 'Select a currently approved AFE on this well and scope.'}>
            <MenuItem value="" disabled>Select an award</MenuItem>
            {predecessors?.map(item => <MenuItem key={item.referenceId} value={item.referenceId}>
              {item.afe.afe_code} · {item.afe.afe_name}
            </MenuItem>)}
          </TextField>
          {lookupError != null && <>
            <ErrorDetails error={lookupError}/>
            <Button onClick={() => setRetry(retry + 1)} sx={{ alignSelf: 'flex-start' }}>Retry predecessor lookup</Button>
          </>}
        </>}
        <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
          <TextField type="date" fullWidth label="Coverage start (WAT)" required={needsPredecessor} value={form.start}
            disabled={busy || Boolean(other)} slotProps={{ inputLabel: { shrink: true } }}
            onChange={event => setForm({ ...form, start: event.target.value })}
            error={startTooEarly}
            helperText={earliestStart ? `On or after ${earliestStart}.` : needsPredecessor ? 'Required for successor funding.' : 'Leave blank for an open start.'}/>
          <TextField type="date" fullWidth label="Coverage end (WAT)" value={form.end} required={Boolean(latestEnd)}
            disabled={busy || Boolean(other)} slotProps={{ inputLabel: { shrink: true } }}
            onChange={event => setForm({ ...form, end: event.target.value })}
            error={invalidDates || reversedDates || endTooLate}
            helperText={invalidDates ? 'Enter valid calendar dates.' : reversedDates ? 'End cannot precede start.'
              : latestEnd ? `Required; on or before ${latestEnd}.` : 'Leave blank for an open end.'}/>
        </Stack>
        <TextField select fullWidth required label="Drilling path" value={path?.id ?? ''}
          disabled={busy || Boolean(existing) || !paths.length}
          onChange={event => setForm({ ...form, pathId: event.target.value, sectionIds: [] })}
          helperText={replacement && !predecessor ? 'Select the predecessor first.' : !paths.length ? 'No eligible path matches this selection.'
            : path?.status === 'field_decision' ? 'Draft coverage is allowed. This path must become eligible before AFE approval.' : undefined}>
          <MenuItem value="" disabled>Select a path</MenuItem>
          {paths.map(item => <MenuItem key={item.id} value={item.id}>{item.path_code}{item.status === 'field_decision' ? ' · Field decision' : ''}</MenuItem>)}
        </TextField>
        {path && replacement && <Typography variant="body2">
          Replacement coverage: {sectionIds === null ? 'Whole path' : sectionIds.map(id => occurrences.find(row => row.id === id)?.wb_code ?? `${id} (unavailable)`).join(', ')}
        </Typography>}
        {path && !replacement && <>
          <TextField select fullWidth label="Coverage on path" value={form.wholePath ? 'whole' : 'selected'} disabled={busy}
            onChange={event => setForm({ ...form, wholePath: event.target.value === 'whole' })}>
            <MenuItem value="whole">Whole path</MenuItem>
            <MenuItem value="selected">Selected wellbore occurrences</MenuItem>
          </TextField>
          {!form.wholePath && <TextField select fullWidth required label="Wellbore occurrences" value={form.sectionIds} disabled={busy}
            slotProps={{ select: { multiple: true, renderValue: selected => (selected as string[]).map(id => occurrences.find(row => row.id === id)?.wb_code ?? `${id} (unavailable)`).join(', ') } }}
            onChange={event => setForm({ ...form, sectionIds: typeof event.target.value === 'string' ? event.target.value.split(',') : event.target.value })}
            helperText="Choose the exact WB occurrences, not the master hole-section type (maximum 100).">
            {occurrences.map(row => <MenuItem key={row.id} value={row.id}>{row.wb_code}</MenuItem>)}
            {form.sectionIds.filter(id => !occurrences.some(row => row.id === id)).map(id => <MenuItem key={id} value={id}>{id} · Unavailable (deselect)</MenuItem>)}
          </TextField>}
        </>}
        {path && invalidSections && <Typography variant="body2" color="error" role="alert">Choose between 1 and 100 eligible occurrences, or use whole-path coverage if applicable.</Typography>}
        <ErrorDetails error={error}/>
      </Stack>
    </FormDialog>
    {guard}
  </>
}
