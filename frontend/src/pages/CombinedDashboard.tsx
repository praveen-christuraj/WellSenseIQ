/**
 * Portfolio Overview — the combined dashboard.
 *
 * The user's word for this page was "Combined Dashboard"; the name used in the
 * interface is **Portfolio Overview**, because the page is not a merge of two
 * datasets. Costing and Well Operations are sibling modules with no foreign key
 * between them (`docs/operations-costing-decoupling.md`), so nothing is joined
 * here: the page calls each service on its own terms and places the two answers
 * side by side, at the same scope, so a reader can compare expenditure against
 * the operation that consumed it.
 *
 * That independence is also the permission model. Each half is drawn only when
 * the caller may read that half, and each half states plainly when it is absent.
 * A reader with both families sees the whole page; a reader with one sees the
 * half they may read plus an honest note explaining the other, rather than an
 * empty panel that looks broken or, worse, a zero that looks like a fact.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink } from 'react-router-dom'
import type { EChartsOption } from 'echarts'
import {
  ArrowForwardRounded, AssessmentOutlined, Inventory2Outlined, RefreshRounded,
} from '@mui/icons-material'
import { Box, Button, Chip, MenuItem, TextField, Typography } from '@mui/material'
import { ErrorMessage } from '../components/Common'
import { ChartPanel } from '../components/ui/ChartPanel'
import { DatasetState } from '../components/ui/DatasetState'
import { InteractiveChart } from '../components/ui/InteractiveChart'
import { SectionCard } from '../components/ui/SectionCard'
import { StatCard } from '../components/ui/StatCard'
import { RestoreCautions } from '../components/ui/Caution'
import { useAuth } from '../context/AuthContext'
import { useColorMode } from '../context/ThemeContext'
import { chartPalette } from '../designSystem'
import { useOpsScopeContext } from '../components/operations/v2'
import {
  opsDashboard,
  type OpsDashboard,
} from '../lib/operations'
import {
  dashboardQuery, percent, presetRange,
  type BusinessDashboard as BusinessDashboardData,
} from '../lib/businessDashboard'
import { formatKpiMoney, formatKpiMoneyFull, isKpiCompacted } from '../lib/currency'
import { api } from '../lib/api'
import { canReadCosting, canReadOperations, DASHBOARD_COMBINED } from '../lib/moduleAccess'
import { figure as num, share } from '../lib/moduleDashboards'

const CAUTION_PAGE = 'combined-dashboard'

export default function CombinedDashboard() {
  const { can } = useAuth()
  const { mode } = useColorMode()
  const palette = useMemo(() => chartPalette(mode), [mode])

  const costing = canReadCosting(can)
  const operations = canReadOperations(can) || can('ops-dashboard:read')
  const canOpsDashboard = can('ops-dashboard:read') || can('dashboard:operations')
  const hasCombinedGrant = can(DASHBOARD_COMBINED)

  const { reference: ref, rigId, wellId, setRigId, setWellId } = useOpsScopeContext({ syncUrl: true })

  const [range, setRange] = useState(() => presetRange('quarter'))
  const [costingData, setCostingData] = useState<BusinessDashboardData | null>(null)
  const [costingError, setCostingError] = useState('')
  const [opsData, setOpsData] = useState<OpsDashboard | null>(null)
  const [opsError, setOpsError] = useState('')
  const [reloadAt, setReloadAt] = useState(0)

  // ---- Costing half: the same endpoint contract the Costing dashboard uses.
  useEffect(() => {
    if (!costing) return
    let current = true
    setCostingError('')
    const query = dashboardQuery({ from: range.from, to: range.to, rig: rigId, well: wellId })
    api<BusinessDashboardData>(`/dashboard/business${query ? `?${query}` : ''}`, { action: 'Load costing dashboard' })
      .then((data) => { if (current) setCostingData(data) })
      .catch((error: unknown) => { if (current) { setCostingData(null); setCostingError((error as Error).message) } })
    return () => { current = false }
  }, [costing, range.from, range.to, rigId, wellId, reloadAt])

  // ---- Operations half: its own service, its own capability.
  useEffect(() => {
    if (!canOpsDashboard) return
    let current = true
    setOpsError('')
    opsDashboard({ rig_id: rigId, well_id: wellId, from: range.from, to: range.to })
      .then((data) => { if (current) setOpsData(data) })
      .catch((error: unknown) => { if (current) { setOpsData(null); setOpsError((error as Error).message) } })
    return () => { current = false }
  }, [canOpsDashboard, rigId, wellId, range.from, range.to, reloadAt])

  const costingKpis = costingData?.kpis
  const kpis = opsData?.kpis
  const currency = costingData?.currency || 'USD'

  /**
   * Expenditure against operational time, both on the same scope. This is a
   * *comparison*, not a join: two independent series, one chart, so a reader can
   * see whether a cost rise coincides with a downtime rise.
   */
  const compareOption = useMemo<EChartsOption | null>(() => {
    const costSeries = (costingData?.daily ?? []).map((row) => ({ date: row.cost_date, value: Number(row.actual ?? 0) }))
    const opsByDate = new Map((opsData?.daily_trend ?? []).map((row) => [row.date, row]))
    if (!costSeries.length && !opsByDate.size) return null
    const dates = [...new Set([...costSeries.map((row) => row.date), ...opsByDate.keys()])].sort()
    const costByDate = new Map(costSeries.map((row) => [row.date, row.value]))
    return {
      grid: { left: 62, right: 62, top: 32, bottom: 42 },
      tooltip: { trigger: 'axis' },
      legend: { top: 0, textStyle: { fontSize: 11.5 } },
      xAxis: { type: 'category', data: dates.map((date) => date.slice(5)), axisLabel: { fontSize: 10.5 } },
      yAxis: [
        { type: 'value', name: currency, nameTextStyle: { fontSize: 10.5 }, axisLabel: { fontSize: 10.5 } },
        { type: 'value', name: 'NPT h', nameTextStyle: { fontSize: 10.5 }, axisLabel: { fontSize: 10.5 }, splitLine: { show: false } },
      ],
      series: [
        { name: `Daily cost (${currency})`, type: 'bar', data: dates.map((date) => costByDate.get(date) ?? null), itemStyle: { color: palette.series[0] } },
        { name: 'NPT hours', type: 'line', yAxisIndex: 1, data: dates.map((date) => opsByDate.get(date)?.npt_hours ?? null), symbol: 'none', lineStyle: { width: 2, color: palette.series[3] }, itemStyle: { color: palette.series[3] } },
      ],
    }
  }, [costingData, opsData, currency, palette])

  const reload = () => setReloadAt(Date.now())
  const bothFamilies = costing && operations
  const neither = !costing && !operations

  return (
    <Box sx={{ px: { xs: 1.5, md: 2.5 }, py: 2, display: 'grid', gap: 2 }}>
      <Box sx={{ display: 'flex', flexWrap: 'wrap', alignItems: 'flex-end', justifyContent: 'space-between', gap: 1.5 }}>
        <Box sx={{ minWidth: 0 }}>
          <Typography sx={{ fontSize: 11, fontWeight: 700, letterSpacing: '.12em', textTransform: 'uppercase', color: 'text.secondary' }}>
            Combined View
          </Typography>
          <Typography component="h1" sx={{ fontSize: { xs: 21, md: 25 }, fontWeight: 750, letterSpacing: '-.01em', lineHeight: 1.2 }}>
            Portfolio Overview
          </Typography>
          <Typography sx={{ fontSize: 12.5, color: 'text.secondary', mt: .4, maxWidth: 820 }}>
            Costing and Well Operations side by side at the same scope. The two modules are independent: nothing is joined, and each half is shown only when your account may read it.
          </Typography>
        </Box>
        <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap', alignItems: 'center' }}>
          <Button size="small" variant="outlined" startIcon={<RefreshRounded/>} onClick={reload}>Refresh</Button>
        </Box>
      </Box>

      <RestoreCautions page={CAUTION_PAGE}/>

      <Box sx={{ display: 'flex', gap: .75, flexWrap: 'wrap' }}>
        <Chip size="small" variant={costing ? 'filled' : 'outlined'} color={costing ? 'success' : 'default'} label={costing ? 'Costing: permitted' : 'Costing: not permitted'} icon={<Inventory2Outlined/>}/>
        <Chip size="small" variant={operations ? 'filled' : 'outlined'} color={operations ? 'success' : 'default'} label={operations ? 'Well Operations: permitted' : 'Well Operations: not permitted'} icon={<AssessmentOutlined/>}/>
        {hasCombinedGrant ? <Chip size="small" variant="outlined" label="dashboard:combined granted"/> : null}
      </Box>

      {neither ? (
        <SectionCard title="Nothing to show yet">
          <DatasetState
            kind="denied"
            title="This account cannot read either module"
            message="The Portfolio Overview compares costing and operations. It needs at least one readable family: rig-well:read, afe:read or daily-cost:read for costing, or ops-dashboard:read for operations."
            action={<Button size="small" variant="outlined" component={RouterLink} to="/">Back to the landing page</Button>}
          />
        </SectionCard>
      ) : null}

      {/* ---- Scope and range: one control set, applied to both halves. -------- */}
      <SectionCard title="Scope" subtitle="One scope for both halves, so the two answers are comparable." bodyPadding={1.75}>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.25, alignItems: 'center' }}>
          <TextField select size="small" label="Rig" value={rigId} onChange={(event) => { setRigId(event.target.value); setWellId('') }} sx={{ minWidth: 160 }}>
            <MenuItem value="">All rigs</MenuItem>
            {(ref?.rigs ?? []).map((rig) => <MenuItem key={rig.id} value={rig.id}>{rig.rig_code} - {rig.rig_name}</MenuItem>)}
          </TextField>
          <TextField select size="small" label="Well" value={wellId} onChange={(event) => setWellId(event.target.value)} sx={{ minWidth: 210 }}>
            <MenuItem value="">All wells</MenuItem>
            {(ref?.wells ?? []).filter((well) => !rigId || well.rig_id === rigId).map((well) => (
              <MenuItem key={well.id} value={well.id}>{well.well_code} - {well.well_name}</MenuItem>
            ))}
          </TextField>
          <TextField size="small" type="date" label="From" value={range.from} onChange={(event) => setRange((prev) => ({ ...prev, from: event.target.value }))} InputLabelProps={{ shrink: true }}/>
          <TextField size="small" type="date" label="To" value={range.to} onChange={(event) => setRange((prev) => ({ ...prev, to: event.target.value }))} InputLabelProps={{ shrink: true }}/>
          <Box sx={{ display: 'flex', gap: .75, ml: { sm: 'auto' } }}>
            {(['7d', '30d', 'month', 'quarter', 'all'] as const).map((preset) => (
              <Button key={preset} size="small" variant="text" onClick={() => setRange(presetRange(preset))} sx={{ minWidth: 0, px: 1, textTransform: 'none' }}>
                {preset === 'all' ? 'All time' : preset === 'month' ? 'This month' : preset === 'quarter' ? 'This quarter' : `Last ${preset.replace('d', ' days')}`}
              </Button>
            ))}
          </Box>
        </Box>
      </SectionCard>

      {/* ---- The two halves ------------------------------------------------- */}
      <Box sx={{ display: 'grid', gap: 2, gridTemplateColumns: { xs: '1fr', xl: bothFamilies ? '1fr 1fr' : '1fr' } }}>
        <SectionCard
          title="Costing"
          subtitle={costing ? 'Actual cost against effective AFE for the scope and range above.' : undefined}
          action={costing ? <Button size="small" component={RouterLink} to="/business-dashboard" endIcon={<ArrowForwardRounded/>}>Full costing dashboard</Button> : undefined}
        >
          {!costing ? (
            <DatasetState kind="denied" title="Costing is not permitted for this account" message="It needs one of rig-well:read, afe:read or daily-cost:read." compact/>
          ) : costingError ? (
            <ErrorMessage message={costingError}/>
          ) : !costingData ? (
            <DatasetState kind="loading" title="Loading costing figures..." compact/>
          ) : (
            <Box sx={{ display: 'grid', gap: 1.25 }}>
              <Box sx={{ display: 'grid', gap: 1.25, gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', md: 'repeat(3, 1fr)' } }}>
                <StatCard
                  label="Actual cost"
                  value={formatKpiMoney(costingKpis?.raw_actual_amount ?? costingKpis?.actual_amount ?? null, currency)}
                  hint="Pure recorded daily cost"
                  title={isKpiCompacted(costingKpis?.raw_actual_amount ?? costingKpis?.actual_amount ?? null) ? `Exact: ${formatKpiMoneyFull(costingKpis?.raw_actual_amount ?? costingKpis?.actual_amount ?? null, currency)}` : undefined}
                />
                <StatCard
                  label="Reconciled cost"
                  value={formatKpiMoney(costingKpis?.reconciled_amount ?? costingKpis?.actual_amount ?? null, currency)}
                  tone={costingKpis?.has_any_reconciliation ? (Number(costingKpis.total_reconciliation_adjustment ?? 0) > 0 ? 'warning' : 'positive') : 'info'}
                  hint={costingKpis?.has_any_reconciliation ? 'Includes Mud & S&C overlays' : 'No reconciliations applied'}
                  title={isKpiCompacted(costingKpis?.reconciled_amount ?? costingKpis?.actual_amount ?? null) ? `Exact: ${formatKpiMoneyFull(costingKpis?.reconciled_amount ?? costingKpis?.actual_amount ?? null, currency)}` : undefined}
                />
                <StatCard label="Effective AFE" value={formatKpiMoney(costingKpis?.effective_afe_amount ?? null, currency)} hint="Authorised budget for the scope" title={isKpiCompacted(costingKpis?.effective_afe_amount ?? null) ? `Exact: ${formatKpiMoneyFull(costingKpis?.effective_afe_amount ?? null, currency)}` : undefined}/>
                <StatCard label="Balance" value={formatKpiMoney(costingKpis?.afe_balance ?? null, currency)} tone={(Number(costingKpis?.afe_balance ?? 0)) < 0 ? 'error' : 'default'} hint="Effective AFE less reconciled" title={isKpiCompacted(costingKpis?.afe_balance ?? null) ? `Exact: ${formatKpiMoneyFull(costingKpis?.afe_balance ?? null, currency)}` : undefined}/>
                <StatCard label="Reconciled / AFE" value={percent(costingKpis?.utilisation_percent ?? null)} tone={(Number(costingKpis?.utilisation_percent ?? 0)) > 100 ? 'error' : 'positive'} hint="Above 100% is an overrun"/>
              </Box>
              {(costingData.excluded_entry_count > 0 || costingData.conversion_pending_afes > 0) ? (
                <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>
                  {costingData.excluded_entry_count > 0 ? `${costingData.excluded_entry_count} draft entries excluded from the totals. ` : ''}
                  {costingData.conversion_pending_afes > 0 ? `${costingData.conversion_pending_afes} AFE(s) awaiting currency conversion.` : ''}
                </Typography>
              ) : null}
            </Box>
          )}
        </SectionCard>

        <SectionCard
          title="Well Operations"
          subtitle={operations ? 'Reports, productive time and downtime for the same scope and range.' : undefined}
          action={operations ? <Button size="small" component={RouterLink} to="/operations-dashboard" endIcon={<ArrowForwardRounded/>}>Full operations dashboard</Button> : undefined}
        >
          {!operations ? (
            <DatasetState kind="denied" title="Well Operations is not permitted for this account" message="It needs ops-dashboard:read, ops-report:read or ops-analytics:read." compact/>
          ) : !canOpsDashboard ? (
            <DatasetState kind="denied" title="Operations figures need ops-dashboard:read" message="You can open the operations pages, but the dashboard figures need ops-dashboard:read or dashboard:operations." compact/>
          ) : opsError ? (
            <ErrorMessage message={opsError}/>
          ) : !opsData ? (
            <DatasetState kind="loading" title="Loading operations figures..." compact/>
          ) : (
            <Box sx={{ display: 'grid', gap: 1.25, gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)' } }}>
              <StatCard label="Reports in scope" value={`${kpis?.total_reports ?? 0}`} hint={`${kpis?.approved_reports ?? 0} approved | ${kpis?.submitted_reports ?? 0} submitted`}/>
              <StatCard label="Logged hours" value={`${num(kpis?.total_logged_hours, 1)} h`} hint={`Planned ${num(kpis?.planned_hours, 1)} h`}/>
              <StatCard label="Productive share" value={share(kpis?.productive_pct)} tone={(kpis?.productive_pct ?? 0) >= 90 ? 'positive' : 'default'} hint="Productive time of logged hours"/>
              <StatCard label="Non-productive share" value={share(kpis?.npt_pct)} tone={(kpis?.npt_pct ?? 0) > 10 ? 'error' : (kpis?.npt_pct ?? 0) > 5 ? 'warning' : 'default'} hint="NPT of logged hours"/>
            </Box>
          )}
        </SectionCard>
      </Box>

      {/* ---- The one chart that needs both halves ---------------------------- */}
      <SectionCard
        title="Expenditure against downtime"
        subtitle="Two independent series on one date axis. A shared rise is a question worth asking; it is not evidence that one caused the other."
      >
        {bothFamilies && compareOption ? (
          <ChartPanel title="Expenditure against downtime" height={300} caption={`Daily actual cost (${currency}, left) against NPT hours (right).`} figureKey="combined-cost-vs-npt">
            <InteractiveChart option={compareOption} style={{ height: '100%' }}/>
          </ChartPanel>
        ) : (
          <DatasetState
            kind={bothFamilies ? 'empty' : 'denied'}
            title={bothFamilies ? 'Nothing to compare in this range' : 'This chart needs both families'}
            message={bothFamilies ? 'Widen the range or clear the rig and well filters.' : 'It appears when the account may read both costing and operations, so that neither half is implied by the other.'}
            compact
          />
        )}
      </SectionCard>

      {costing && !operations ? (
        <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>
          This account reads costing only, so the operations half is not shown and no operations figure is implied.
        </Typography>
      ) : null}
      {operations && !costing ? (
        <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>
          This account reads Well Operations only, so the costing half is not shown and no cost figure is implied.
        </Typography>
      ) : null}
    </Box>
  )
}
