/**
 * Operations Dashboard — the operations half of the workspace, on one page.
 *
 * Before this page, an operations reader had to visit three places to answer one
 * question: the Command Centre for the current position, Analytics for the trend,
 * and Well Path for the geometry. This page composes those three *existing*
 * endpoints — `GET /operations/dashboard`, `GET /operations/analytics/time-depth`
 * and `GET /operations/well-path` — and draws them in one reading order. It adds
 * no new data path and no new permission: each panel keeps the capability its own
 * page already required, so the page can never show a reader more than the
 * underlying page would.
 *
 * The panels are independent by design. A reader who may see the dashboard but
 * not the well geometry gets the KPI strip and the trend, and a panel that says
 * plainly *why* the geometry is missing — not an empty box, and not a silent
 * omission that looks like a bug.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link as RouterLink } from 'react-router-dom'
import type { EChartsOption } from 'echarts'
import {
  ArrowForwardRounded, InsightsOutlined, RefreshRounded, TrackChangesOutlined,
} from '@mui/icons-material'
import { Box, Button, Chip, MenuItem, TextField, Typography } from '@mui/material'
import { ErrorMessage } from '../components/Common'
import { ChartPanel } from '../components/ui/ChartPanel'
import { InteractiveChart } from '../components/ui/InteractiveChart'
import { DatasetState } from '../components/ui/DatasetState'
import { SectionCard } from '../components/ui/SectionCard'
import { StatCard } from '../components/ui/StatCard'
import { RestoreCautions } from '../components/ui/Caution'
import { OpsKpiTile, useOpsScopeContext } from '../components/operations/v2'
import { useAuth } from '../context/AuthContext'
import { useColorMode } from '../context/ThemeContext'
import { chartPalette } from '../designSystem'
import { opsDashboard, opsTimeDepth, opsWellPath, type OpsDashboard, type OpsTimeDepth, type OpsWellPath } from '../lib/operations'
import { figure as num, monthsAgoIso, share as pct } from '../lib/moduleDashboards'

const CAUTION_PAGE = 'operations-dashboard'
const SCOPES: { value: '' | 'drilling' | 'completion'; label: string }[] = [
  { value: '', label: 'All scopes' },
  { value: 'drilling', label: 'Drilling' },
  { value: 'completion', label: 'Completion' },
]

export default function OperationsDashboard() {
  const { can } = useAuth()
  const { mode } = useColorMode()
  const palette = useMemo(() => chartPalette(mode), [mode])
  const { reference: ref, rigId, wellId, scope, selectedWell, setRigId, setWellId, setScope } = useOpsScopeContext({ syncUrl: true })

  const [dashboard, setDashboard] = useState<OpsDashboard | null>(null)
  const [dashboardError, setDashboardError] = useState('')
  const [timeDepth, setTimeDepth] = useState<OpsTimeDepth | null>(null)
  const [timeDepthError, setTimeDepthError] = useState('')
  const [wellPath, setWellPath] = useState<OpsWellPath | null>(null)
  const [wellPathError, setWellPathError] = useState('')
  const [from, setFrom] = useState(() => monthsAgoIso(6))
  const [to, setTo] = useState('')
  const [reloadAt, setReloadAt] = useState(0)

  const canDashboard = can('ops-dashboard:read') || can('dashboard:operations')
  const canAnalytics = can('ops-analytics:read') || can('dashboard:operations')
  const canWellPath = can('ops-dashboard:read') || can('ops-report:read') || can('ops-analytics:read') || can('dashboard:operations')

  // The dashboard request and the analytics request are independent: one may
  // fail while the other succeeds, and the page shows exactly what returned.
  useEffect(() => {
    if (!canDashboard) return
    let current = true
    setDashboardError('')
    opsDashboard({ rig_id: rigId, well_id: wellId, scope, from, to })
      .then((data) => { if (current) setDashboard(data) })
      .catch((error: unknown) => { if (current) { setDashboard(null); setDashboardError((error as Error).message) } })
    return () => { current = false }
  }, [canDashboard, rigId, wellId, scope, from, to, reloadAt])

  useEffect(() => {
    if (!canAnalytics || !wellId) return
    let current = true
    setTimeDepthError('')
    opsTimeDepth(wellId, scope)
      .then((data) => { if (current) setTimeDepth(data) })
      .catch((error: unknown) => { if (current) { setTimeDepth(null); setTimeDepthError((error as Error).message) } })
    return () => { current = false }
  }, [canAnalytics, wellId, scope, reloadAt])

  useEffect(() => {
    if (!canWellPath || !wellId) return
    let current = true
    setWellPathError('')
    opsWellPath(wellId, scope)
      .then((data) => { if (current) setWellPath(data) })
      .catch((error: unknown) => { if (current) { setWellPath(null); setWellPathError((error as Error).message) } })
    return () => { current = false }
  }, [canWellPath, wellId, scope, reloadAt])

  const reload = useCallback(() => setReloadAt(Date.now()), [])

  const kpis = dashboard?.kpis
  const trendOption = useMemo<EChartsOption | null>(() => {
    const rows = dashboard?.daily_trend ?? []
    if (!rows.length) return null
    return {
      grid: { left: 44, right: 18, top: 28, bottom: 40 },
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11.5 } },
      xAxis: { type: 'category', data: rows.map((row) => row.date.slice(5)), axisLabel: { fontSize: 10.5 } },
      yAxis: { type: 'value', name: 'hours', nameTextStyle: { fontSize: 10.5 }, axisLabel: { fontSize: 10.5 } },
      series: [
        { name: 'Productive', type: 'bar', stack: 'hours', data: rows.map((row) => row.logged_hours - row.npt_hours - row.upa_hours), itemStyle: { color: palette.series[0] } },
        { name: 'UPA', type: 'bar', stack: 'hours', data: rows.map((row) => row.upa_hours), itemStyle: { color: palette.series[2] } },
        { name: 'NPT', type: 'bar', stack: 'hours', data: rows.map((row) => row.npt_hours), itemStyle: { color: palette.series[4] } },
      ],
    }
  }, [dashboard, palette])

  // The endpoint reports a plan curve, a projection and the measured actual. A
  // completed well has no depth axis at all (`mode: 'activity'`), so in that case
  // the panel says so rather than drawing a flat line at zero.
  const timeDepthOption = useMemo<EChartsOption | null>(() => {
    if (!timeDepth) return null
    const byDepth = timeDepth.mode === 'depth'
    const pick = (rows: { cum_days: number; depth_m: number | null; activity_no?: number | null }[]) =>
      rows
        .map((row) => [row.cum_days, byDepth ? row.depth_m : (row.activity_no ?? null)] as [number, number | null])
        .filter((pair): pair is [number, number] => pair[1] !== null && Number.isFinite(pair[1]))
    const planned = pick(timeDepth.plan ?? [])
    const actual = pick(timeDepth.actual ?? [])
    const projection = pick(timeDepth.projection ?? [])
    if (!planned.length && !actual.length) return null
    return {
      grid: { left: 56, right: 18, top: 28, bottom: 40 },
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11.5 } },
      xAxis: { type: 'value', name: 'cumulative days', nameTextStyle: { fontSize: 10.5 }, axisLabel: { fontSize: 10.5 } },
      yAxis: {
        type: 'value',
        name: byDepth ? 'MD (m)' : 'Activity no.',
        nameTextStyle: { fontSize: 10.5 },
        axisLabel: { fontSize: 10.5 },
        inverse: byDepth,
      },
      series: [
        ...(planned.length ? [{ name: 'Plan', type: 'line' as const, data: planned, symbol: 'none' as const, lineStyle: { type: 'dashed' as const, width: 1.6, color: palette.planned }, itemStyle: { color: palette.planned } }] : []),
        ...(projection.length ? [{ name: 'Projection', type: 'line' as const, data: projection, symbol: 'none' as const, lineStyle: { type: 'dotted' as const, width: 1.6, color: palette.series[2] }, itemStyle: { color: palette.series[2] } }] : []),
        ...(actual.length ? [{ name: 'Actual', type: 'line' as const, data: actual, symbol: 'none' as const, lineStyle: { width: 2.2, color: palette.series[0] }, itemStyle: { color: palette.series[0] } }] : []),
      ],
    }
  }, [timeDepth, palette])

  const wellPathOption = useMemo<EChartsOption | null>(() => {
    const curve = wellPath?.curve ?? []
    if (!curve.length) return null
    return {
      grid: { left: 56, right: 18, top: 28, bottom: 40 },
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11.5 } },
      xAxis: { type: 'value', name: 'Vertical section (m)', nameTextStyle: { fontSize: 10.5 }, axisLabel: { fontSize: 10.5 } },
      yAxis: { type: 'value', name: 'TVD (m)', nameTextStyle: { fontSize: 10.5 }, axisLabel: { fontSize: 10.5 }, inverse: true },
      series: [{ name: 'Well path', type: 'line', data: curve.map((station) => [station.vsec_m, station.tvd_m]), symbol: 'none', lineStyle: { width: 2.2, color: palette.series[0] }, itemStyle: { color: palette.series[0] } }],
    }
  }, [wellPath, palette])

  const headerFacts = useMemo(() => {
    const parts: string[] = []
    if (selectedWell) parts.push(`${selectedWell.well_code} - ${selectedWell.well_name}`)
    if (scope) parts.push(scope)
    parts.push('Independent of the Costing dashboard')
    return parts
  }, [scope, selectedWell])

  return (
    <Box sx={{ px: { xs: 1.5, md: 2.5 }, py: 2, display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', gap: 1.5 }}>
        <Box sx={{ minWidth: 0 }}>
          <Typography sx={{ fontSize: 11, fontWeight: 700, letterSpacing: '.12em', textTransform: 'uppercase', color: 'text.secondary' }}>
            Well Operations
          </Typography>
          <Typography component="h1" sx={{ fontSize: { xs: 21, md: 25 }, fontWeight: 750, letterSpacing: '-.01em', lineHeight: 1.2 }}>
            Operations Dashboard
          </Typography>
          <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mt: .4 }}>
            {headerFacts.join('  |  ')}
          </Typography>
        </Box>
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
          <Button size="small" variant="outlined" startIcon={<RefreshRounded/>} onClick={reload}>Refresh</Button>
          <Button size="small" variant="outlined" component={RouterLink} to="/operations/summary" endIcon={<ArrowForwardRounded/>}>Operation summary</Button>
        </Box>
      </Box>

      <RestoreCautions page={CAUTION_PAGE}/>

      {/* Scope: the same controls, in the same order, as every operations page. */}
      <SectionCard title="Scope" subtitle="The range applies to the KPI strip and the daily trend; the geometry panels follow the selected well." bodyPadding={1.75}>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.25 }}>
          <TextField select size="small" label="Rig" value={rigId} onChange={(event) => { setRigId(event.target.value); setWellId('') }} sx={{ minWidth: 160 }}>
            <MenuItem value="">All rigs</MenuItem>
            {(ref?.rigs ?? []).map((rig) => <MenuItem key={rig.id} value={rig.id}>{rig.rig_code} - {rig.rig_name}</MenuItem>)}
          </TextField>
          <TextField select size="small" label="Well" value={wellId} onChange={(event) => setWellId(event.target.value)} sx={{ minWidth: 200 }}>
            <MenuItem value="">All wells</MenuItem>
            {(ref?.wells ?? []).filter((well) => !rigId || well.rig_id === rigId).map((well) => (
              <MenuItem key={well.id} value={well.id}>{well.well_code} - {well.well_name}</MenuItem>
            ))}
          </TextField>
          <TextField select size="small" label="Scope" value={scope} onChange={(event) => setScope(event.target.value as typeof scope)} sx={{ minWidth: 150 }}>
            <MenuItem value="">All scopes</MenuItem>
            {SCOPES.map((item) => <MenuItem key={item.value || 'all'} value={item.value}>{item.label}</MenuItem>)}
          </TextField>
          <TextField size="small" type="date" label="From" value={from} onChange={(event) => setFrom(event.target.value)} InputLabelProps={{ shrink: true }}/>
          <TextField size="small" type="date" label="To" value={to} onChange={(event) => setTo(event.target.value)} InputLabelProps={{ shrink: true }}/>
        </Box>
      </SectionCard>

      {!canDashboard ? (
        <SectionCard title="Operations figures">
          <DatasetState
            kind="denied"
            title="Operations figures are not permitted for this account"
            message="Reading the operations dashboard needs ops-dashboard:read, or the dashboard:operations capability. Ask an administrator to grant one of them."
          />
        </SectionCard>
      ) : dashboardError ? (
        <SectionCard title="Operations figures">
          <ErrorMessage message={dashboardError}/>
        </SectionCard>
      ) : !dashboard ? (
        <SectionCard title="Operations figures"><DatasetState kind="loading" title="Loading operations figures..."/></SectionCard>
      ) : (
        <>
          <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(4, 1fr)' } }}>
            <StatCard
              label="Reports in scope"
              value={`${kpis?.total_reports ?? 0}`}
              hint={`${kpis?.approved_reports ?? 0} approved | ${kpis?.submitted_reports ?? 0} submitted | ${kpis?.draft_reports ?? 0} draft`}
              icon={<InsightsOutlined/>}
              tone={(kpis?.draft_reports ?? 0) > 0 ? 'warning' : 'default'}
            />
            <StatCard
              label="Logged hours"
              value={`${num(kpis?.total_logged_hours, 1)} h`}
              hint={`Planned ${num(kpis?.planned_hours, 1)} h | unaccounted ${num(kpis?.unaccounted_hours, 1)} h`}
              icon={<TrackChangesOutlined/>}
              tone={(kpis?.unaccounted_hours ?? 0) > 0.01 ? 'warning' : 'default'}
            />
            <StatCard
              label="Productive share"
              value={pct(kpis?.productive_pct)}
              hint={`PT ${num(kpis?.productive_hours, 1)} h of ${num(kpis?.total_logged_hours, 1)} h logged`}
              tone={(kpis?.productive_pct ?? 0) >= 90 ? 'positive' : 'default'}
            />
            <StatCard
              label="Non-productive share"
              value={pct(kpis?.npt_pct)}
              hint={`NPT ${num(kpis?.npt_hours, 1)} h | UPA ${num(kpis?.upa_hours, 1)} h`}
              tone={(kpis?.npt_pct ?? 0) > 10 ? 'error' : (kpis?.npt_pct ?? 0) > 5 ? 'warning' : 'default'}
            />
          </Box>

          <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(4, 1fr)' } }}>
            <OpsKpiTile label="Wells covered" value={`${kpis?.wells_covered ?? 0} / ${kpis?.wells_total ?? 0}`} accent="cyan" detail="Wells with at least one report in range"/>
            <OpsKpiTile label="Schedule position" value={`${(kpis?.lag_days ?? 0) > 0 ? '+' : ''}${num(kpis?.lag_days, 1)} d`} accent={(kpis?.lag_days ?? 0) >= 0 ? 'emerald' : 'crimson'} detail={kpis?.schedule_position_basis || 'Schedule position'} />
            <OpsKpiTile label="Average ROP" value={kpis?.avg_rop === null || kpis?.avg_rop === undefined ? '-' : `${num(kpis.avg_rop, 1)} m/h`} accent="violet" detail="Rotating hours only, completion operations excluded"/>
            <OpsKpiTile label="Data quality" value={`${num(kpis?.data_quality_score, 0)} / 100`} accent={(kpis?.data_quality_score ?? 0) >= 80 ? 'emerald' : 'amber'} detail="Completeness of the reports in range"/>
          </Box>

          <SectionCard title="Daily time distribution" subtitle="Logged hours split into productive, unplanned (UPA) and non-productive (NPT) time. Baseline is the planned 24-hour day.">
            {trendOption
              ? <ChartPanel title="Daily time distribution" height={280} caption="Stacked logged hours by day. Each bar is one operating day in range." figureKey="ops-daily-time"><InteractiveChart option={trendOption} style={{ height: '100%' }}/></ChartPanel>
              : <DatasetState kind="empty" title="No daily trend in this range" message="Widen the date range or clear the rig and well filters." compact/>}
          </SectionCard>

          {(dashboard.npt_by_code.length > 0 || dashboard.npt_by_operation.length > 0) && (
            <Box sx={{ display: 'grid', gap: 1.5, gridTemplateColumns: { xs: '1fr', lg: '1fr 1fr' } }}>
              <SectionCard title="Downtime by code" subtitle="Hours lost, grouped by the Code Library operations code.">
                {dashboard.npt_by_code.length ? (
                  <Box component="table" sx={{ width: '100%', borderCollapse: 'collapse', '& th, & td': { px: 1, py: .6, borderBottom: '1px solid', borderColor: 'divider', fontSize: 12.5, textAlign: 'left' }, '& th': { fontWeight: 700, color: 'text.secondary', fontSize: 11.5, textTransform: 'uppercase', letterSpacing: '.06em' }, '& td:last-child, & th:last-child': { textAlign: 'right' } }}>
                    <thead><tr><th scope="col">Code</th><th scope="col">Description</th><th scope="col">Hours</th></tr></thead>
                    <tbody>
                      {dashboard.npt_by_code.slice(0, 10).map((row) => (
                        <tr key={row.code}><td><Chip size="small" label={row.code} variant="outlined" sx={{ height: 20, fontSize: 11.5 }}/></td><td>{row.name}</td><td>{num(row.hours, 1)}</td></tr>
                      ))}
                    </tbody>
                  </Box>
                ) : <DatasetState kind="empty" title="No coded downtime" compact/>}
              </SectionCard>
              <SectionCard title="Downtime by operation" subtitle="The operation that was running when the time was lost.">
                {dashboard.npt_by_operation.length ? (
                  <Box component="table" sx={{ width: '100%', borderCollapse: 'collapse', '& th, & td': { px: 1, py: .6, borderBottom: '1px solid', borderColor: 'divider', fontSize: 12.5, textAlign: 'left' }, '& th': { fontWeight: 700, color: 'text.secondary', fontSize: 11.5, textTransform: 'uppercase', letterSpacing: '.06em' }, '& td:last-child, & th:last-child': { textAlign: 'right' } }}>
                    <thead><tr><th scope="col">Operation</th><th scope="col">Hours</th></tr></thead>
                    <tbody>
                      {dashboard.npt_by_operation.slice(0, 10).map((row) => (
                        <tr key={row.operation_code}><td>{row.operation_code}</td><td>{num(row.hours, 1)}</td></tr>
                      ))}
                    </tbody>
                  </Box>
                ) : <DatasetState kind="empty" title="No downtime by operation" compact/>}
              </SectionCard>
            </Box>
          )}
        </>
      )}

      {/* ---- Analytics: time versus depth ---------------------------------- */}
      <SectionCard
        title="Time versus depth"
        subtitle={canAnalytics ? 'Cumulative days against measured depth: the actual line against the plan.' : undefined}
        action={canAnalytics ? <Button size="small" component={RouterLink} to="/operations/analytics" endIcon={<ArrowForwardRounded/>}>Full analytics</Button> : undefined}
      >
        {!canAnalytics ? (
          <DatasetState kind="denied" title="Time-versus-depth is not permitted" message="It needs ops-analytics:read or dashboard:operations." compact/>
        ) : !wellId ? (
          <DatasetState kind="empty" title="Choose a well to draw its time-versus-depth curve" compact/>
        ) : timeDepthError ? (
          <ErrorMessage message={timeDepthError}/>
        ) : !timeDepth ? (
          <DatasetState kind="loading" title="Loading time-versus-depth..." compact/>
        ) : timeDepthOption ? (
          <ChartPanel title="Time versus depth" height={300} caption="Cumulative days against measured depth: plan, projection and actual." figureKey="ops-time-depth"><InteractiveChart option={timeDepthOption} style={{ height: '100%' }}/></ChartPanel>
        ) : (
          <DatasetState kind="empty" title="No time-versus-depth data for this well" compact/>
        )}
      </SectionCard>

      {/* ---- Well path ----------------------------------------------------- */}
      <SectionCard
        title="Well path"
        subtitle={canWellPath ? 'Vertical section against true vertical depth for the selected well.' : undefined}
        action={canWellPath ? <Button size="small" component={RouterLink} to="/operations/well-path" endIcon={<ArrowForwardRounded/>}>Full well path</Button> : undefined}
      >
        {!canWellPath ? (
          <DatasetState kind="denied" title="Well geometry is not permitted" message="It needs ops-dashboard:read, ops-report:read or ops-analytics:read." compact/>
        ) : !wellId ? (
          <DatasetState kind="empty" title="Choose a well to draw its path" compact/>
        ) : wellPathError ? (
          <ErrorMessage message={wellPathError}/>
        ) : !wellPath ? (
          <DatasetState kind="loading" title="Loading well path..." compact/>
        ) : wellPathOption ? (
          <Box>
            <ChartPanel title="Well path" height={320} caption={`Vertical section against TVD. Azimuth ${num(wellPath.vertical_section_azimuth_deg, 0)} deg, datum ${wellPath.datum || 'not recorded'}.`} figureKey="ops-well-path"><InteractiveChart option={wellPathOption} style={{ height: '100%' }}/></ChartPanel>
            {wellPath.summary ? (
              <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.1, mt: 1.25 }}>
                <Chip size="small" variant="outlined" label={`MD ${num(wellPath.summary.md_m, 0)} m`}/>
                <Chip size="small" variant="outlined" label={`TVD ${num(wellPath.summary.tvd_m, 0)} m`}/>
                <Chip size="small" variant="outlined" label={`Departure ${num(wellPath.summary.departure_m, 0)} m`}/>
                <Chip size="small" variant="outlined" label={`VS azimuth ${num(wellPath.vertical_section_azimuth_deg, 0)} deg`}/>
                <Chip size="small" variant="outlined" label={`Max inclination ${num(wellPath.summary.max_inc_deg, 1)} deg`}/>
                <Chip size="small" variant="outlined" label={`Max DLS ${num(wellPath.summary.max_dls_deg_per_30m, 2)} deg/30 m`}/>
                <Chip size="small" variant="outlined" label={`Stations ${wellPath.summary.stations}`}/>
              </Box>
            ) : null}
          </Box>
        ) : (
          <DatasetState kind="empty" title="No survey stations for this well" compact/>
        )}
      </SectionCard>
    </Box>
  )
}
