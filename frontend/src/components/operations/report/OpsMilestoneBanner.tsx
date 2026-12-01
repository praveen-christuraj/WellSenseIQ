import { useEffect, useMemo, useState } from 'react'
import { Alert, Box, Button, Chip, Paper, Stack, TextField, Typography } from '@mui/material'
import { useAuth } from '../../../context/AuthContext'
import { saveReportMilestone, type OpsReport } from '../../../lib/operations'
import { formatWatDateTime, fromWatDateTimeInput, WAT_LABEL } from '../../../lib/time'

const DATE_ONLY_MARKER = '(date-only legacy)'

/** Milestone columns are naive WAT wall times; do not treat these as naive UTC. */
function toMilestoneInput(value: string | null | undefined): string {
  if (!value) return ''
  if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)) {
    const match = value.trim().replace(' ', 'T').match(/^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})/)
    if (match) return match[1]
  }
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return ''
  // API values are normally naive WAT. This branch is for explicitly zoned data.
  const shifted = new Date(parsed.getTime() + 3_600_000)
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}-${String(shifted.getUTCDate()).padStart(2, '0')}T${String(shifted.getUTCHours()).padStart(2, '0')}:${String(shifted.getUTCMinutes()).padStart(2, '0')}`
}

function formatMilestoneOrigin(value: string | null | undefined): string {
  if (!value) return 'Not recorded'
  if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)) {
    return `${value.replace('T', ' ').slice(0, 16)} WAT`
  }
  return formatWatDateTime(value)
}

function baseMilestoneLabel(value: string, scope: string): { label: string; dateOnlyLegacy: boolean } {
  const dateOnlyLegacy = value.toLowerCase().includes(DATE_ONLY_MARKER)
  const label = value.replace(/\s*\(date-only legacy\)/i, '').trim()
  return {
    label: label || (scope === 'completion' ? 'Completion start date & time' : 'Spud date & time'),
    dateOnlyLegacy,
  }
}

function fmt(value: string | number | null | undefined, suffix = ''): string {
  if (value === null || value === undefined || value === '') return '—'
  const number = Number(value)
  return Number.isFinite(number) ? `${number.toFixed(3)}${suffix}` : '—'
}

function tone(comparison: string): 'success' | 'error' | 'default' {
  return comparison === 'ahead' ? 'success' : comparison === 'behind' ? 'error' : 'default'
}

/**
 * One scope origin banner. Only the earliest non-deleted report can edit it;
 * subsequent reports display the shared origin, Actual Days and as-of lead/lag.
 */
export function OpsMilestoneBanner({
  report,
  dirty,
  onSaved,
}: {
  report: OpsReport
  dirty: boolean
  onSaved: () => Promise<void>
}) {
  const { can } = useAuth()
  const savedInput = toMilestoneInput(report.origin_at)
  const parsedLabel = useMemo(() => baseMilestoneLabel(report.origin_label ?? '', report.scope), [report.origin_label, report.scope])
  const [instant, setInstant] = useState(savedInput)
  const [label, setLabel] = useState(parsedLabel.label)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    setInstant(savedInput)
    setLabel(parsedLabel.label)
    setError('')
    setNotice('')
  }, [report.id, report.origin_at, report.origin_label, savedInput, parsedLabel.label])

  const isFirst = report.is_first_report
  const hasOrigin = !!report.origin_at
  const canUpdate = can('ops-report:update')
  const canEditMilestone = can('ops-report:milestone-edit')
  const canEditInstant = hasOrigin ? canEditMilestone : isFirst && canUpdate
  const canEditLabel = canUpdate && (isFirst || hasOrigin)
  const showEditor = isFirst || (hasOrigin && (canEditMilestone || canUpdate))
  const instantChanged = instant !== savedInput
  const labelChanged = label.trim() !== parsedLabel.label
  const savePermission = !hasOrigin
    ? isFirst && canUpdate
    : (!instantChanged || canEditMilestone) && (!labelChanged || canUpdate)
  const canSave = showEditor && !dirty && !busy && savePermission && (
    instantChanged || labelChanged || (isFirst && !hasOrigin)
  )
  const defaultLabel = report.scope === 'completion' ? 'Completion start date & time' : 'Spud date & time'
  const sourceValidationNotes = report.extraction_notes
    .split(/\r?\n/)
    .filter((line) => /^milestone validation:/i.test(line.trim()))

  const save = async () => {
    if ((!isFirst && !hasOrigin) || dirty || busy) return
    setError('')
    setNotice('')
    if (!hasOrigin && !canUpdate) {
      setError('First-time milestone review and entry needs ops-report:update.')
      return
    }
    if (hasOrigin && instantChanged && !canEditMilestone) {
      setError('Editing the saved milestone instant needs ops-report:milestone-edit.')
      return
    }
    if (labelChanged && !canUpdate) {
      setError('Changing the milestone label needs ops-report:update.')
      return
    }
    if (hasOrigin && instantChanged && !instant) {
      setError('The milestone date & time cannot be cleared once entered. Edit it instead.')
      return
    }
    if (instant && !fromWatDateTimeInput(instant)) {
      setError('Enter a valid milestone date and time in WAT.')
      return
    }
    setBusy(true)
    try {
      const nextLabel = label.trim() || defaultLabel
      const keepDateOnlyFlag = parsedLabel.dateOnlyLegacy && !instantChanged
      const storedLabel = `${nextLabel}${keepDateOnlyFlag ? ` ${DATE_ONLY_MARKER}` : ''}`
      const payload: { scope: 'drilling' | 'completion'; origin_at?: string; origin_label?: string } = {
        scope: report.scope as 'drilling' | 'completion',
      }
      // Blank on first review is deliberate: it saves the review label without
      // inventing an origin. Existing origins are never cleared.
      if (instantChanged && instant) payload.origin_at = fromWatDateTimeInput(instant) ?? undefined
      if (!hasOrigin || labelChanged) {
        payload.origin_label = storedLabel
      }
      await saveReportMilestone(report.id, payload)
      setNotice(
        !hasOrigin && !instant
          ? 'Milestone review saved. No source date/time was supplied, so Actual Days and lead/lag remain blank until the origin is confirmed.'
          : 'Milestone origin saved. Actual Days and the as-of lead/lag have been recalculated.',
      )
      await onSaved()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The milestone origin could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  const leadText = report.lead_hours === null
    ? '—'
    : `${Number(report.lead_hours) > 0 ? '+' : ''}${fmt(report.lead_hours, ' h')} · ${Number(report.lead_days) > 0 ? '+' : ''}${fmt(report.lead_days, ' d')}`
  const scopeLeadText = report.scope_lead_hours === null
    ? '—'
    : `${Number(report.scope_lead_hours) > 0 ? '+' : ''}${fmt(report.scope_lead_hours, ' h')} · ${Number(report.scope_lead_days) > 0 ? '+' : ''}${fmt(report.scope_lead_days, ' d')}`

  return (
    <Paper variant="outlined" sx={{ p: { xs: 1.5, md: 2 }, borderColor: 'primary.light', borderRadius: 2 }}>
      <Stack spacing={1.5}>
        <Box display="flex" justifyContent="space-between" alignItems="center" gap={1} flexWrap="wrap">
          <Box>
            <Typography variant="subtitle1" fontWeight={800}>Milestone origin · {report.scope}</Typography>
            <Typography variant="caption" color="text.secondary">
              One origin for this well and scope. It starts Actual Days; PDF spud date and DFS are validation-only.
            </Typography>
          </Box>
          <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
            {isFirst && <Chip size="small" color="primary" variant="outlined" label="First report · origin review" />}
            {!isFirst && <Chip size="small" variant="outlined" label={showEditor ? 'Shared origin · editable by your role' : 'Shared origin · read only here'} />}
            {report.lead_provisional && <Chip size="small" color="warning" label="Provisional draft reading" />}
            {parsedLabel.dateOnlyLegacy && <Chip size="small" color="warning" variant="outlined" label="Date-only legacy backfill" />}
          </Stack>
        </Box>

        {report.milestone_finding && (
          <Alert severity="warning" sx={{ py: 0.2 }}>{report.milestone_finding}</Alert>
        )}
        {sourceValidationNotes.length > 0 && (
          <Alert severity="info" sx={{ py: 0.2 }}>
            <Stack spacing={0.35}>
              {sourceValidationNotes.map((note, index) => <Typography key={`${index}-${note}`} variant="body2">{note}</Typography>)}
            </Stack>
          </Alert>
        )}
        {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
        {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

        {showEditor && (
          <Box display="grid" gap={1.25} gridTemplateColumns={{ xs: 'minmax(0,1fr)', md: 'repeat(3,minmax(0,1fr))' }}>
            <TextField
              size="small"
              type="datetime-local"
              label={`${label || defaultLabel} (${WAT_LABEL})`}
              value={instant}
              disabled={!canEditInstant || busy || dirty}
              onChange={(event) => setInstant(event.target.value)}
              slotProps={{ inputLabel: { shrink: true } }}
              helperText={hasOrigin
                ? canEditMilestone
                  ? 'Editing this instant requires ops-report:milestone-edit; it recalculates all Actual Days.'
                  : 'Already set. Editing the instant needs ops-report:milestone-edit.'
                : canUpdate
                  ? 'Review the source; if it has no date/time, leave blank and save the review without guessing.'
                  : 'First-time review and entry needs ops-report:update.'}
            />
            <TextField
              size="small"
              label="Milestone label"
              value={label}
              disabled={!canEditLabel || busy || dirty}
              onChange={(event) => setLabel(event.target.value)}
              inputProps={{ maxLength: 80 }}
              helperText={!canEditLabel
                ? 'Changing the milestone label needs ops-report:update.'
                : report.scope === 'completion'
                  ? 'Completion origin is the completion start, not progress completion.'
                  : 'Use “Spud date & time” or “Side track date & time”. A label change never resets the clock.'}
            />
            <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
              <Button variant="contained" size="small" disabled={!canSave} onClick={() => void save()}>
                {busy ? 'Saving…' : !hasOrigin ? 'Save milestone review' : 'Save milestone'}
              </Button>
              {dirty && <Typography variant="caption" color="text.secondary">Save or discard report edits before changing the milestone.</Typography>}
              {!hasOrigin && !canUpdate && (
                <Typography variant="caption" color="text.secondary">Needs ops-report:update to review or enter the origin.</Typography>
              )}
            </Box>
          </Box>
        )}
        {!isFirst && !hasOrigin && (
          <Alert severity="info" sx={{ py: 0.2 }}>
            The milestone has not been entered yet. Review and save it from the first non-deleted report for this well and scope.
          </Alert>
        )}

        <Box display="grid" gap={1.25} gridTemplateColumns={{ xs: 'repeat(2,minmax(0,1fr))', lg: 'repeat(6,minmax(0,1fr))' }}>
          <Metric label={`Origin · ${report.origin_label || defaultLabel}`} value={formatMilestoneOrigin(report.origin_at)} />
          <Metric label="Actual Days" value={fmt(report.actual_days, ' d')} />
          <Metric label="Cumulative Actual Hours" value={fmt(report.actual_hours, ' h')} />
          <Metric label="Per-report as-of lead / lag" value={leadText} tone={tone(report.lead_comparison)} />
          <Metric label="SP deducted" value={fmt(report.slow_progress_total_hours, ' h')} tone="warning" />
          <Metric label="Scope total · latest verified" value={scopeLeadText} tone={tone(report.scope_lead_comparison)} />
        </Box>

        <Typography variant="caption" color="text.secondary">
          Formula: planned hours for explicitly closed codes + actual logged hours for in-progress/overrun-open codes − cumulative SP − cumulative Actual Hours to report end. Positive is lead; negative is lag.
        </Typography>
        {report.lead_basis && (
          <Typography variant="caption" color="text.secondary">Reading basis: {report.lead_basis}</Typography>
        )}
        <Stack direction="row" gap={1.5} flexWrap="wrap">
          <Typography variant="caption" color="text.secondary">Planned considered: {fmt(report.planned_considered_hours, ' h')}</Typography>
          <Typography variant="caption" color="text.secondary">Planned after SP: {fmt(report.planned_adjusted_hours, ' h')}</Typography>
          <Typography variant="caption" color="text.secondary">Logged: {fmt(report.lead_logged_hours, ' h')}</Typography>
          <Typography variant="caption" color="text.secondary">Unplanned: {fmt(report.lead_unplanned_hours, ' h')}</Typography>
          <Typography variant="caption" color="text.secondary">Unaccounted: {fmt(report.lead_unaccounted_hours, ' h')}</Typography>
          <Typography variant="caption" color="text.secondary">Planned overrun: {fmt(report.lead_planned_overrun_hours, ' h')}</Typography>
        </Stack>
        {report.scope_lead_as_of && (
          <Typography variant="caption" color="text.secondary">
            Scope-total secondary reading as of {formatWatDateTime(report.scope_lead_as_of)}. The headline above is this report's own as-of reading.
          </Typography>
        )}
      </Stack>
    </Paper>
  )
}

function Metric({ label, value, tone: color = 'default' }: { label: string; value: string; tone?: 'success' | 'error' | 'warning' | 'default' }) {
  return (
    <Box sx={{ p: 1.1, borderRadius: 1.5, border: '1px solid', borderColor: color === 'default' ? 'divider' : `${color}.light`, minWidth: 0 }}>
      <Typography variant="caption" color="text.secondary" display="block">{label}</Typography>
      <Typography variant="subtitle2" fontWeight={800} color={color === 'default' ? 'text.primary' : `${color}.main`} noWrap>
        {value}
      </Typography>
    </Box>
  )
}
