import { useState } from 'react'
import { Box, Button, Chip, Paper, Stack, Typography } from '@mui/material'
import type { OpsSummaryDay } from '../../../lib/operations'
import { formatWatShort } from '../../../lib/time'

const f = (n: number | null | undefined, unit = '') => n == null ? '—' : `${Number(n).toLocaleString(undefined, { maximumFractionDigits: 3 })}${unit}`

/** A whole day's account, not the one-line truncation from the register. */
export function DayNarrativeCard({ day, full = false, attributed = false }: { day: OpsSummaryDay; full?: boolean; attributed?: boolean }) {
  const [open, setOpen] = useState(false)
  const provisional = !['submitted', 'approved'].includes(day.status)
  const narrative = [
    ['Current status', day.current_status],
    ['Operation summary', day.operation_summary],
    ['24-hour forecast', day.forward_plan],
    ['HSE summary', day.hse_summary],
  ] as const
  const copy = async () => {
    await navigator.clipboard.writeText([
      `${day.report_date} · ${day.report_type} ${day.report_no} · ${day.status}`,
      ...narrative.map(([label, text]) => `${label}: ${text || 'Not recorded'}`),
    ].join('\n\n'))
  }
  return <Paper variant="outlined" sx={{ p: 2, mb: 1.5, breakInside: 'avoid', borderColor: 'var(--ops-border)', bgcolor: 'var(--ops-surface-1)' }}>
    <Stack direction="row" justifyContent="space-between" alignItems="flex-start" flexWrap="wrap" gap={1}>
      <Box>
        <Typography variant="subtitle1" fontWeight={700}>{day.report_date} · Day {day.day_number ?? '—'} · {day.report_type} {day.report_no}</Typography>
        <Typography fontSize={12} color="text.secondary">{day.scope} · Window {formatWatShort(day.period_start_at) || '—'} → {formatWatShort(day.period_end_at) || '—'} · {day.hole_section || 'Section not recorded'} · MD {f(day.depth_start_m, ' m')} → {f(day.depth_end_m, ' m')} · TVD {f(day.tvd_m, ' m')}</Typography>
      </Box>
      <Chip size="small" color={provisional ? 'warning' : 'success'} label={`${provisional ? 'Provisional · ' : ''}${day.status}`} />
    </Stack>
    {!attributed && <>
    <Typography fontSize={12} sx={{ mt: 1 }}>Actual Days {f(day.actual_days, ' d')} · cumulative Actual Hours {f(day.actual_hours, ' h')} · per-report as-of lead / lag {day.lead_hours == null ? '—' : `${day.lead_hours > 0 ? '+' : ''}${f(day.lead_hours, ' h')}`} · {day.lead_days == null ? '—' : `${day.lead_days > 0 ? '+' : ''}${f(day.lead_days, ' d')}`}{day.lead_provisional ? ' · provisional' : ''} · cumulative SP (of PT, label only) {f(day.slow_progress_hours, ' h')}</Typography>
    <Typography fontSize={11} color="text.secondary">{day.lead_basis || 'No lead / lag basis'}{day.schedule_position_days == null ? '' : ` · schedule position ${f(day.schedule_position_days, ' d')} (secondary)`}</Typography>
    </>}
    <Typography fontSize={12}>{attributed ? 'Selected activity · ' : ''}Logged {f(day.logged_hours, ' h')} · Progress {f(day.progress_m, ' m')} · PT {f(day.pt_hours, ' h')} · UPA {f(day.upa_hours, ' h')} · NPT {f(day.npt_hours, ' h')} · SP (of PT) {f(day.sp_hours, ' h')}</Typography>
    {(open || full) && <Stack spacing={1.25} mt={2}>
      {attributed && <Typography variant="subtitle2" color="text.secondary">Whole-report narratives</Typography>}
      {narrative.map(([label, text]) => <Box key={label}>
        <Typography fontWeight={700} fontSize={12}>{label}</Typography>
        <Typography fontSize={13} whiteSpace="pre-wrap" sx={{ overflowWrap: 'anywhere' }}>{text || 'Not recorded'}</Typography>
      </Box>)}
    </Stack>}
    <Stack direction="row" gap={1} mt={1} className="summary-narrative-actions">
      {!full && <Button size="small" onClick={() => setOpen(v => !v)}>{open ? 'Compact' : 'Full narrative'}</Button>}
      <Button size="small" onClick={() => void copy()}>Copy day</Button>
    </Stack>
  </Paper>
}
