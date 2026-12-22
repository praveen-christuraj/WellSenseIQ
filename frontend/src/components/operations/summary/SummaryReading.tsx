import { useMemo, useState } from 'react'
import { Box, Button, Paper, Stack, Typography } from '@mui/material'
import { createPortal } from 'react-dom'
import { formatWatDateTime, formatWatShort } from '../../../lib/time'
import type { OpsSummaryActivity, OpsWellSummary } from '../../../lib/operations'
import type { PathTree } from '../../../lib/drillingPaths'
import { ATTRIBUTED_SUMMARY_NOTE, isAttributed, occurrenceName, pathName } from '../../../lib/operationsAttribution'
import { DayNarrativeCard } from './DayNarrativeCard'
import { ActivityDetailRail } from './ActivityDetailRail'

const f = (v: number | null | undefined, unit = '') => v == null ? '—' : `${Number(v).toLocaleString(undefined, { maximumFractionDigits: 3 })}${unit}`
const signed = (v: number | null | undefined, unit = '') => v == null ? '—' : `${v > 0 ? '+' : ''}${f(v, unit)}`
const formatOriginWat = (value: string | null | undefined) => {
  if (!value) return 'Not recorded'
  return /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)
    ? formatWatDateTime(value)
    : `${value.replace('T', ' ').slice(0, 16)} WAT`
}

export function SummaryReading({ summary, lineId, onSelectLine, tree = null }: {
  summary: OpsWellSummary; lineId: string; onSelectLine: (id: string) => void; tree?: PathTree | null
}) {
  const attributed = isAttributed(summary)
  const placement = (row: Pick<OpsWellSummary, 'path_id' | 'section_instance_id'>) => isAttributed(row)
    ? ` · ${pathName(tree, row.path_id)} · ${occurrenceName(tree, row.section_instance_id)}` : ''
  const [full, setFull] = useState(true)
  const selected = useMemo(() => summary.activities.find(a => a.id === lineId) ?? summary.activities[0] ?? null, [summary, lineId])
  const k = summary.kpis
  const grouped = useMemo(() => {
    const days = new Map<string, OpsSummaryActivity[]>()
    summary.activities.forEach(a => days.set(a.report_date, [...(days.get(a.report_date) ?? []), a]))
    return [...days.entries()]
  }, [summary.activities])
  const move = (delta: number) => {
    const i = summary.activities.findIndex(a => a.id === selected?.id)
    const next = summary.activities[Math.min(summary.activities.length - 1, Math.max(0, i + delta))]
    if (next) onSelectLine(next.id)
  }
  const print = <div className="afe-print-sheet operation-summary-print">
    <h1>Operation summary · {summary.well_code} · {summary.well_name}</h1>
    <p>{summary.scope_label} · {summary.first_report_date || '—'} → {summary.last_report_date || '—'} · {summary.timezone_label}</p>
    {attributed && <p>{placement(summary)}<br />{ATTRIBUTED_SUMMARY_NOTE}</p>}
    {!attributed && <>
    <h2>Milestone origins</h2>
    {summary.milestone_origins.map(origin => <p key={origin.scope}>{origin.scope} · {origin.label}: {formatOriginWat(origin.origin_at)} · Actual Days {f(origin.actual_days, ' d')}{origin.date_only_legacy ? ' · date-only legacy' : ''}{origin.finding ? ` · ${origin.finding}` : ''}</p>)}
    <h2>Per-report as-of lead / lag</h2>
    <p>{signed(k.lead_lag_hours, ' h')} · {signed(k.lead_lag_days, ' d')}{k.lead_lag_provisional ? ' · provisional draft reading' : ''} · {k.lead_lag_scope} · {k.lead_lag_as_of ? formatWatDateTime(k.lead_lag_as_of) : 'as-of unknown'}</p>
    <p>Actual Days {f(k.actual_days, ' d')} · cumulative Actual Hours {f(k.actual_hours, ' h')} · SP (of PT, label only) {f(k.slow_progress_hours, ' h')}.</p>
    <p>Scope total · latest verified (secondary): {signed(k.scope_lead_hours, ' h')} · {signed(k.scope_lead_days, ' d')} · {k.scope_lead_scope} · {k.scope_lead_as_of ? formatWatDateTime(k.scope_lead_as_of) : 'as-of unknown'}.</p>
    <h2>Schedule position &amp; sequence outcome · secondary</h2>
    <p>Schedule position: {f(k.schedule_position_days, ' d')} (positive = lead) · {k.schedule_position_basis} · {k.schedule_position_source}</p>
    <p>Sequence outcome: {f(k.sequence_variance_days, ' d')} · planned less confirmed hours on finished codes ÷ 24.</p>
        </>}
    <p>Logged {f(k.total_logged_hours, ' h')} · PT {f(k.pt_hours, ' h')} · UPA {f(k.upa_hours, ' h')} · NPT {f(k.npt_hours, ' h')}</p>
    <h2>The daily record, in words</h2>
    {summary.daily_rollup.map(day => <section key={day.report_id} className="summary-print-day">
      <h3>{day.report_date} · Day {day.day_number ?? '—'} · {day.report_type} {day.report_no} · {day.status} · {formatWatShort(day.period_start_at) || '—'} → {formatWatShort(day.period_end_at) || '—'}</h3>
      {!attributed && <p>Actual Days {f(day.actual_days, ' d')} · Actual Hours {f(day.actual_hours, ' h')} · per-report lead / lag {signed(day.lead_hours, ' h')} · {signed(day.lead_days, ' d')}{day.lead_provisional ? ' · provisional' : ''} · cumulative SP (of PT, label only) {f(day.slow_progress_hours, ' h')}</p>}
      <p>MD {f(day.depth_start_m, ' m')} → {f(day.depth_end_m, ' m')} · TVD {f(day.tvd_m, ' m')} · Logged {f(day.logged_hours, ' h')} · PT {f(day.pt_hours, ' h')} · UPA {f(day.upa_hours, ' h')} · NPT {f(day.npt_hours, ' h')}</p>
      <p>Current status: {day.current_status || 'Not recorded'}</p><p>Operation summary: {day.operation_summary || 'Not recorded'}</p>
      <p>24-hour forecast: {day.forward_plan || 'Not recorded'}</p><p>HSE summary: {day.hse_summary || 'Not recorded'}</p>
    </section>)}
    <h2>Activity register</h2>
    {summary.activities.map(a => <p key={a.id} className="summary-print-line">{a.report_date} · {a.start_wat} → {a.end_wat} · {a.allocation} · {f(a.duration_hours, ' h')} · {a.narrative}</p>)}
    <h2>PT / UPA / NPT by agency and code</h2>
    {summary.pt_npt_breakdown.map(row => <p key={row.id}>{row.classification} · {row.allocation} · {row.responsible_party || 'Unassigned'} · {row.code || '—'} · {f(row.hours, ' h')} · {row.sample_reason}</p>)}
    <h2>Phase &amp; section</h2>
    {summary.phase_breakdown.map((row, i) => <p key={i}>{row.phase} · {row.hole_section} · {f(row.total_hours, ' h')} · {f(row.footage_m, ' m')}</p>)}
    <h2>Directional surveys</h2>
    {summary.surveys.map((station, i) => <p key={i}>{station.report_date} · MD {f(station.md_m, ' m')} · TVD {f(station.tvd_m, ' m')} · Inclination {f(station.inc_deg, '°')} · Azimuth {f(station.azi_deg, '°')}</p>)}
  </div>
  return <>
    {createPortal(print, document.body)}
    <Stack spacing={2}>
      <Paper variant="outlined" sx={{ p: 2, borderColor: 'var(--ops-border)' }}>
        <Typography variant="h6">{summary.well_code} · {summary.well_name}</Typography>
        <Typography color="text.secondary" fontSize={13}>{summary.rig_name || summary.rig_code} · {summary.scope_label} · {summary.first_report_date || '—'} → {summary.last_report_date || '—'} · {summary.latest_status || 'No status recorded'}</Typography>
        {!attributed && <Typography fontSize={12} color="text.secondary" mt={1}>
          Milestone origins: {summary.milestone_origins.length
            ? summary.milestone_origins.map(origin => `${origin.scope} · ${origin.label}: ${formatOriginWat(origin.origin_at)} · Actual Days ${f(origin.actual_days, ' d')}`).join(' | ')
            : 'No origin recorded.'}
        </Typography>}
        <Stack direction="row" flexWrap="wrap" gap={2} mt={2}>
          {!attributed && <>
          <Box>
            <Typography fontSize={12} color="text.secondary">Per-report as-of lead / lag{k.lead_lag_provisional ? ' · PROVISIONAL' : ''}</Typography>
            <Typography fontWeight={700}>{signed(k.lead_lag_hours, ' h')} · {signed(k.lead_lag_days, ' d')}</Typography>
            <Typography fontSize={11} color="text.secondary">{k.lead_lag_scope || 'No scope'} · {k.lead_lag_as_of ? formatWatDateTime(k.lead_lag_as_of) : 'as-of unknown'} · {k.lead_lag_basis || 'No basis'}</Typography>
          </Box>
          <Box>
            <Typography fontSize={12} color="text.secondary">Actual Days · cumulative Actual Hours</Typography>
            <Typography fontWeight={700}>{f(k.actual_days, ' d')} · {f(k.actual_hours, ' h')}</Typography>
            <Typography fontSize={11} color="text.secondary">{k.lead_lag_report_status || 'No report'} as of the report end</Typography>
          </Box>
          <Box>
            <Typography fontSize={12} color="text.secondary">SP (of PT · label only)</Typography>
            <Typography fontWeight={700}>{f(k.slow_progress_hours, ' h')}</Typography>
            <Typography fontSize={11} color="text.secondary">Non-additive subset of PT; not deducted</Typography>
          </Box>
          <Box>
            <Typography fontSize={12} color="text.secondary">Scope total · latest verified (secondary)</Typography>
            <Typography fontWeight={700}>{signed(k.scope_lead_hours, ' h')} · {signed(k.scope_lead_days, ' d')}</Typography>
            <Typography fontSize={11} color="text.secondary">{k.scope_lead_scope || 'No scope'} · {k.scope_lead_as_of ? formatWatDateTime(k.scope_lead_as_of) : 'as-of unknown'}</Typography>
          </Box>
          <Box>
            <Typography fontSize={12} color="text.secondary">Schedule position (secondary)</Typography>
            <Typography fontWeight={700}>{f(k.schedule_position_days, ' d')} {k.schedule_position_days == null ? '' : k.schedule_position_days < 0 ? 'behind' : k.schedule_position_days > 0 ? 'ahead' : 'on programme'}</Typography>
            <Typography fontSize={11} color="text.secondary">{k.schedule_position_basis} · {k.schedule_position_source}</Typography>
          </Box>
          <Box><Typography fontSize={12} color="text.secondary">Sequence outcome (secondary)</Typography><Typography fontWeight={700}>{f(k.sequence_variance_days, ' d')}</Typography><Typography fontSize={11} color="text.secondary">Finished codes · planned − confirmed hours ÷ 24</Typography></Box>
          </>}
          <Box><Typography fontSize={12} color="text.secondary">Logged · PT / UPA / NPT / SP (of PT)</Typography><Typography fontWeight={700}>{f(k.total_logged_hours, ' h')} · {f(k.pt_hours, ' h')} / {f(k.upa_hours, ' h')} / {f(k.npt_hours, ' h')} / {f(k.sp_hours, ' h')}</Typography></Box>
          <Box><Typography fontSize={12} color="text.secondary">Current MD / TVD · footage · ROP</Typography><Typography fontWeight={700}>{f(k.current_md_m, ' m')} / {f(k.current_tvd_m, ' m')} · {f(k.total_footage_m, ' m')} · {f(k.avg_rop_m_per_hr, ' m/h')}</Typography></Box>
        </Stack>
      </Paper>
      <Box>
        <Stack direction="row" justifyContent="space-between" alignItems="center"><Typography variant="h6">The daily record, in words</Typography><Button size="small" onClick={() => setFull(v => !v)}>{full ? 'Compact narratives' : 'Full narratives'}</Button></Stack>
        {summary.daily_rollup.length ? summary.daily_rollup.map(d => <DayNarrativeCard key={d.report_id} day={d} full={full} attributed={attributed} />) : <Typography color="text.secondary">No daily reports in this window.</Typography>}
      </Box>
      <Box><Typography variant="h6" mb={1}>Activity register · {summary.activities.length} lines</Typography>
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'minmax(0, 1fr) minmax(260px, .85fr)' }, gap: 2, alignItems: 'start' }}>
          <Box role="listbox" tabIndex={0} aria-label="Activity lines; use up and down arrows" aria-activedescendant={selected ? `summary-line-${selected.id}` : undefined}
            onKeyDown={e => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); move(e.key === 'ArrowDown' ? 1 : -1) } }} sx={{ maxHeight: 650, overflowY: 'auto' }}>
            {grouped.map(([date, lines]) => <Box key={date}><Typography fontWeight={700} fontSize={12} my={1}>{date} · {lines.length} lines</Typography>{lines.map(a => <Paper key={a.id} id={`summary-line-${a.id}`} component="button" type="button" role="option" aria-selected={a.id === selected?.id} onClick={() => onSelectLine(a.id)}
              sx={{ display: 'block', width: '100%', textAlign: 'left', p: 1.25, mb: 0.6, cursor: 'pointer', border: '1px solid', borderColor: a.id === selected?.id ? 'primary.main' : 'var(--ops-border)', bgcolor: a.id === selected?.id ? 'action.selected' : 'background.paper' }}>
              <Typography fontSize={12} fontWeight={700}>{a.start_wat} → {a.end_wat} · {a.allocation} · {f(a.duration_hours, ' h')}</Typography>
              <Typography fontSize={12} noWrap>{a.narrative || a.activity_label || 'No description'}</Typography>
              <Typography fontSize={11} color="text.secondary">{a.activity_label || 'Activity not classified'} · MD {f(a.depth_from_m)} → {f(a.depth_to_m, ' m')}{placement(a)}</Typography>
            </Paper>)}</Box>)}
          </Box>
          <ActivityDetailRail activity={selected} />
        </Box>
      </Box>
      <Paper variant="outlined" sx={{ p: 2 }}><Typography variant="h6">Aggregates</Typography>
        <Typography fontSize={12} mb={1}>PT / UPA / NPT by agency and code · phase and hole section · directional surveys</Typography>
        <Stack spacing={1}>{summary.pt_npt_breakdown.map(r => <Typography key={r.id} fontSize={12}>{r.classification} · {r.allocation} · {r.responsible_party || 'Unassigned'} · {r.code || '—'}: {f(r.hours, ' h')}</Typography>)}</Stack>
        <Stack spacing={1} mt={1}>{summary.phase_breakdown.map((r, i) => <Typography key={i} fontSize={12}>{r.phase} · {r.hole_section}{placement(r)}: {f(r.total_hours, ' h')} · {f(r.footage_m, ' m')}</Typography>)}</Stack>
        <Typography fontSize={12} mt={1}>{summary.surveys.length} survey stations. Use By day for the full tables.</Typography>
      </Paper>
    </Stack>
  </>
}
