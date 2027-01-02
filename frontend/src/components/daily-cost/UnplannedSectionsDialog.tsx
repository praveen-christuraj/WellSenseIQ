import { useCallback, useEffect, useMemo, useState } from 'react'
import { AddRounded, DeleteOutlineRounded, EditOutlined, RestoreRounded } from '@mui/icons-material'
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Stack, TextField, Typography,
} from '@mui/material'
import { ErrorMessage, Tag } from '../Common'
import { api, body } from '../../lib/api'
import { dailyMoney, displayDate, type DailyCostReference, type DailyCostUnplannedSection, type WellScopeKey } from '../../lib/dailyCost'
import { formatDepthMeters } from '../../lib/units'

/** Master Data rows as the list endpoints return them. */
type MasterRow = { id: string; code: string; name: string; is_deleted?: boolean }

type Props = {
  open: boolean
  onClose: () => void
  reference: DailyCostReference | null
  /** Preset when opened from a well row; the dialog then does not ask for a well. */
  wellId?: string
  scope?: WellScopeKey
  canEdit: boolean
  /** Called after any change, so the register and open sheets can refresh their totals. */
  onChanged?: () => void
}

type FormState = {
  holeSectionId: string
  phaseIds: string[]
  fromDepth: string
  toDepth: string
  reason: string
}

const EMPTY_FORM: FormState = { holeSectionId: '', phaseIds: [], fromDepth: '', toDepth: '', reason: '' }
const REASON_MIN = 3

/**
 * Unplanned sections: hole sections drilled without an SOW adjustment or AFE
 * allowance. Services and Consumables may be costed against them; the cost
 * joins the sheet totals and is highlighted, and the AFE is never changed.
 * Lives inside the Daily cost register, opened from its toolbar or a well row.
 */
export function UnplannedSectionsDialog({ open, onClose, reference, wellId, scope, canEdit, onChanged }: Props) {
  const presetWell = Boolean(wellId)
  const [selectedWellId, setSelectedWellId] = useState(wellId ?? '')
  const [selectedScope, setSelectedScope] = useState<WellScopeKey>(scope ?? 'drilling')
  const [rows, setRows] = useState<DailyCostUnplannedSection[]>([])
  const [includeDeleted, setIncludeDeleted] = useState(false)
  const [holeSections, setHoleSections] = useState<MasterRow[]>([])
  const [phases, setPhases] = useState<MasterRow[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<DailyCostUnplannedSection | 'new' | null>(null)
  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!open) return
    setSelectedWellId(wellId ?? '')
    setSelectedScope(scope ?? 'drilling')
    setEditing(null)
    setError('')
  }, [open, wellId, scope])

  useEffect(() => {
    if (!open) return
    void Promise.all([
      api<MasterRow[]>('/master-data/hole-sections?include_deleted=false'),
      api<MasterRow[]>('/master-data/phases?include_deleted=false'),
    ]).then(([sections, phaseRows]) => {
      setHoleSections(sections.filter(row => !row.is_deleted))
      setPhases(phaseRows.filter(row => !row.is_deleted))
    }).catch(() => setError('Could not load Master Data hole sections and phases.'))
  }, [open])

  const load = useCallback(async () => {
    if (!open || !selectedWellId) { setRows([]); return }
    setLoading(true)
    try {
      const query = new URLSearchParams({ well_id: selectedWellId, scope: selectedScope, include_deleted: String(includeDeleted) })
      setRows(await api<DailyCostUnplannedSection[]>(`/daily-cost/unplanned-sections?${query.toString()}`))
      setError('')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not load unplanned sections.')
    } finally {
      setLoading(false)
    }
  }, [open, selectedWellId, selectedScope, includeDeleted])

  useEffect(() => { void load() }, [load])

  const well = useMemo(() => (reference?.wells ?? []).find(item => item.id === selectedWellId) ?? null, [reference, selectedWellId])

  // Sections already in the AFE plan of this well and scope are not unplanned.
  const planned = useMemo(() => {
    const sections = well ? (selectedScope === 'completion' ? well.completion_sections ?? [] : well.sections) : []
    return new Set(sections.map(section => section.hole_section_id))
  }, [well, selectedScope])

  const liveUsed = useMemo(() => new Set(rows.filter(row => !row.is_deleted).map(row => row.hole_section_id)), [rows])

  // A new unplanned section needs a Master Data hole section that is neither in the plan nor already declared.
  const sectionChoices = holeSections.filter(section => !planned.has(section.id) && !liveUsed.has(section.id))

  const startNew = () => {
    setForm(EMPTY_FORM)
    setEditing('new')
    setError('')
  }

  const startEdit = (row: DailyCostUnplannedSection) => {
    setForm({
      holeSectionId: row.hole_section_id,
      phaseIds: row.phases.map(phase => phase.phase_id),
      fromDepth: row.from_depth ?? '',
      toDepth: row.to_depth ?? '',
      reason: row.reason,
    })
    setEditing(row)
    setError('')
  }

  const validate = (): string => {
    if (editing === 'new' && !form.holeSectionId) return 'Choose the hole section drilled outside the plan.'
    if (form.reason.trim().length < REASON_MIN) return `Give a reason of at least ${REASON_MIN} characters; it is shown on the sheet and in reports.`
    for (const depth of [form.fromDepth, form.toDepth]) {
      if (depth && !/^(?:\d+(?:\.\d{0,3}0*)?|\.\d{1,3}0*)$/.test(depth)) {
        return 'Enter non-negative depths in metres with up to three decimal places.'
      }
    }
    if (form.fromDepth && form.toDepth && Number(form.toDepth) < Number(form.fromDepth)) return 'To depth cannot be shallower than from depth.'
    return ''
  }

  const save = async () => {
    const problem = validate()
    if (problem) { setError(problem); return }
    const payloadDepths = {
      from_depth: form.fromDepth === '' ? null : form.fromDepth,
      to_depth: form.toDepth === '' ? null : form.toDepth,
      reason: form.reason.trim(),
      phase_ids: form.phaseIds,
    }
    setBusy(true)
    try {
      if (editing === 'new') {
        await api('/daily-cost/unplanned-sections', {
          method: 'POST',
          body: body({ well_id: selectedWellId, scope: selectedScope, hole_section_id: form.holeSectionId, ...payloadDepths }),
        })
      } else if (editing) {
        await api(`/daily-cost/unplanned-sections/${editing.id}`, { method: 'PUT', body: body(payloadDepths) })
      }
      setEditing(null)
      await load()
      onChanged?.()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not save the unplanned section.')
    } finally {
      setBusy(false)
    }
  }

  const setDeleted = async (row: DailyCostUnplannedSection, deleted: boolean) => {
    setBusy(true)
    try {
      await api(`/daily-cost/unplanned-sections/${row.id}/${deleted ? 'delete' : 'restore'}`, { method: 'POST' })
      await load()
      onChanged?.()
      setError('')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Could not change the unplanned section.')
    } finally {
      setBusy(false)
    }
  }

  const wellOptions = reference?.wells ?? []
  const scopeLabel = selectedScope === 'completion' ? 'Completion' : 'Drilling'
  const formOpen = editing !== null

  return (
    <Dialog open={open} onClose={busy ? undefined : onClose} fullWidth maxWidth="md" aria-labelledby="unplanned-sections-title">
      <DialogTitle id="unplanned-sections-title" sx={{ pb: 1 }}>
        Unplanned sections
        <Typography component="div" fontSize={12.5} color="text.secondary" fontWeight={400}>
          Sections drilled outside the SOW or AFE. Their services and consumables are added to the totals and highlighted; the AFE does not change.
        </Typography>
      </DialogTitle>
      <DialogContent dividers>
        <Stack direction={{ xs: 'column', sm: 'row' }} gap={1.5} mb={1.5}>
          {!presetWell && (
            <TextField
              select label="Well" size="small" fullWidth value={selectedWellId}
              onChange={event => { setSelectedWellId(event.target.value); setEditing(null) }}
            >
              {wellOptions.map(item => <MenuItem key={item.id} value={item.id}>{item.well_code} · {item.well_name}</MenuItem>)}
            </TextField>
          )}
          {!scope && (
            <TextField
              select label="Scope" size="small" sx={{ minWidth: 180 }} value={selectedScope}
              onChange={event => { setSelectedScope(event.target.value as WellScopeKey); setEditing(null) }}
            >
              <MenuItem value="drilling">Drilling</MenuItem>
              <MenuItem value="completion">Completion</MenuItem>
            </TextField>
          )}
        </Stack>

        {presetWell && <Typography fontSize={13} mb={1.25}>{well?.well_code} · {well?.well_name} · <strong>{scopeLabel}</strong></Typography>}

        {!selectedWellId && <Alert severity="info">Choose a well to see its unplanned sections.</Alert>}

        {selectedWellId && !formOpen && (
          <>
            <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1} mb={1} flexWrap="wrap">
              <Button size="small" variant="outlined" onClick={() => setIncludeDeleted(value => !value)}>
                {includeDeleted ? 'Hide deleted' : 'Show deleted'}
              </Button>
              {canEdit && (
                <Button size="small" variant="contained" startIcon={<AddRounded />} onClick={startNew} disabled={!sectionChoices.length}>
                  Add unplanned section
                </Button>
              )}
            </Stack>
            {!sectionChoices.length && canEdit && (
              <Typography fontSize={12} color="text.secondary" mb={1}>
                Every Master Data hole section is already in this plan or declared as unplanned for this scope.
              </Typography>
            )}
            {loading && <Typography fontSize={13} color="text.secondary">Loading…</Typography>}
            {!loading && !rows.length && <Alert severity="info">No unplanned sections for {scopeLabel.toLowerCase()} on this well.</Alert>}
            <Stack gap={1}>
              {rows.map(row => (
                <Box key={row.id} sx={{
                  border: '1px solid', borderColor: row.is_deleted ? 'divider' : 'warning.main', borderRadius: 1.5, p: 1.25,
                  bgcolor: row.is_deleted ? 'action.disabledBackground' : 'var(--wcp-tone-warning-bg, transparent)',
                }}>
                  <Stack direction="row" justifyContent="space-between" gap={1} flexWrap="wrap" alignItems="center">
                    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
                      <Typography fontWeight={750} fontSize={14}>{row.section_code} · {row.section_name}</Typography>
                      <Chip size="small" label="Outside AFE" color="warning" variant="outlined" />
                      {row.is_deleted && <Tag tone="neutral">Deleted</Tag>}
                    </Stack>
                    <Typography className="tnum" fontWeight={750} fontSize={13}>
                      {dailyMoney(row.total_cost)}
                    </Typography>
                  </Stack>
                  <Typography fontSize={12} color="text.secondary" mt={.5}>
                    Depth {formatDepthMeters(row.from_depth)} → {formatDepthMeters(row.to_depth)}
                    {row.phases.length ? ` · Phases: ${row.phases.map(phase => phase.phase_code).join(', ')}` : ''}
                    {` · ${row.line_count} cost line${row.line_count === 1 ? '' : 's'} · Services ${dailyMoney(row.services_cost)} · Consumables ${dailyMoney(row.consumables_cost)}`}
                  </Typography>
                  <Typography fontSize={12} mt={.5}>Reason: {row.reason}</Typography>
                  <Typography fontSize={11} color="text.secondary">Recorded by {row.created_by || '—'} on {displayDate(row.created_at.slice(0, 10))}</Typography>
                  {canEdit && (
                    <Stack direction="row" gap={1} mt={.75}>
                      {!row.is_deleted && (
                        <>
                          <Button size="small" startIcon={<EditOutlined />} onClick={() => startEdit(row)} disabled={busy}>Edit</Button>
                          <Button size="small" color="error" startIcon={<DeleteOutlineRounded />} disabled={busy || row.line_count > 0}
                            title={row.line_count > 0 ? 'Delete the cost lines recorded against this section first' : undefined}
                            onClick={() => void setDeleted(row, true)}>
                            Delete
                          </Button>
                        </>
                      )}
                      {row.is_deleted && (
                        <Button size="small" startIcon={<RestoreRounded />} disabled={busy} onClick={() => void setDeleted(row, false)}>Restore</Button>
                      )}
                    </Stack>
                  )}
                </Box>
              ))}
            </Stack>
          </>
        )}

        {formOpen && (
          <Stack gap={1.5}>
            <Typography fontWeight={750} fontSize={14}>{editing === 'new' ? 'New unplanned section' : `Edit ${(editing as DailyCostUnplannedSection).section_code}`}</Typography>
            {editing === 'new' ? (
              <TextField select label="Hole section (Master Data)" size="small" value={form.holeSectionId}
                onChange={event => setForm(current => ({ ...current, holeSectionId: event.target.value }))}>
                {sectionChoices.map(section => <MenuItem key={section.id} value={section.id}>{section.code} · {section.name}</MenuItem>)}
              </TextField>
            ) : (
              <TextField label="Hole section" size="small" value={`${(editing as DailyCostUnplannedSection).section_code} · ${(editing as DailyCostUnplannedSection).section_name}`} disabled />
            )}
            <TextField
              select SelectProps={{ multiple: true }} label="Phases (optional; Master Data phases)" size="small"
              value={form.phaseIds}
              onChange={event => {
                const value = event.target.value
                setForm(current => ({ ...current, phaseIds: typeof value === 'string' ? value.split(',') : value }))
              }}
              helperText="Leave empty to choose any Master Data phase on the sheet."
            >
              {phases.map(phase => <MenuItem key={phase.id} value={phase.id}>{phase.code} · {phase.name}</MenuItem>)}
            </TextField>
            <Stack direction="row" gap={1.5}>
              <TextField label="From depth (m)" type="number" size="small" fullWidth value={form.fromDepth}
                inputProps={{ min: 0, step: 0.001 }}
                onChange={event => setForm(current => ({ ...current, fromDepth: event.target.value }))} />
              <TextField label="To depth (m)" type="number" size="small" fullWidth value={form.toDepth}
                inputProps={{ min: 0, step: 0.001 }}
                onChange={event => setForm(current => ({ ...current, toDepth: event.target.value }))} />
            </Stack>
            <TextField
              label="Reason (required)" size="small" multiline minRows={2} value={form.reason}
              onChange={event => setForm(current => ({ ...current, reason: event.target.value }))}
              inputProps={{ maxLength: 500 }} helperText={`${form.reason.length}/500 — why this section was drilled without an SOW or AFE allowance`}
            />
          </Stack>
        )}
        <ErrorMessage message={error} />
      </DialogContent>
      <DialogActions>
        {formOpen ? (
          <>
            <Button onClick={() => { setEditing(null); setError('') }} disabled={busy}>Back to list</Button>
            <Button variant="contained" onClick={() => void save()} disabled={busy}>{busy ? 'Saving…' : 'Save unplanned section'}</Button>
          </>
        ) : (
          <Button onClick={onClose} disabled={busy}>Close</Button>
        )}
      </DialogActions>
    </Dialog>
  )
}
