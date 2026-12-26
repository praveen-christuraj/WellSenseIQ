import { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink, useNavigate, useSearchParams } from 'react-router-dom'
import { Box, Button, Checkbox, FormControlLabel, Chip, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { RestartAlt, Tune } from '@mui/icons-material'
import { ErrorMessage } from '../../components/Common'
import { OpsAiReviewPanel } from '../../components/operations/OpsAiReviewPanel'
import { WellBundlePdfDialog } from '../../components/reports/WellBundlePdfDialog'
import { OpsShellV2 } from '../../components/operations/v2'
import { ChartPanel } from '../../components/ui/ChartPanel'
import { buildTimeAllocationOption, buildTimeDepthOption } from '../../lib/operationsCharts'
import { InteractiveChart, type ChartClickEvent } from '../../components/ui/InteractiveChart'
import { completionChart, completionTimeline } from '../../lib/completionCharts'
import { CompletionProgress } from '../../components/operations/CompletionProgress'
import { DataTable } from '../../components/DataTable'
import { WAT_LABEL } from '../../lib/time'
import { useAuth } from '../../context/AuthContext'
import { useColorMode } from '../../context/ThemeContext'
import { chartPalette, semantic } from '../../designSystem'
import {
  auditExport,
  computeTimeDepthAxes,
  formatOpsRop,
  opsScopeReference,
  opsTimeDepth,
  type OpsScopeReference,
  type OpsTimeDepth,
  type TimeDepthAxisOverrides,
} from '../../lib/operations'

const EMPTY_AXES: TimeDepthAxisOverrides = {
  xMin: '',
  xMax: '',
  xStep: '',
  yMin: '',
  yMax: '',
  yStep: '',
}

const DAY_PRESETS = ['1', '2', '5', '10', '15', '30']
const DEPTH_PRESETS = ['100', '200', '300', '500', '1000']
const ACTIVITY_PRESETS = ['1', '2', '5', '10', '20']

export default function OperationsAnalytics() {
  const { can } = useAuth()
  const go = useNavigate()
  const [search] = useSearchParams()
  const { mode } = useColorMode()
  const colors = chartPalette(mode)

  const [ref, setRef] = useState<OpsScopeReference | null>(null)
  const [well, setWell] = useState('')
  const [scope, setScope] = useState('drilling')
  const [data, setData] = useState<OpsTimeDepth | null>(null)
  const [error, setError] = useState('')
  const [view, setView] = useState('curve')
  const [programmeId, setProgrammeId] = useState('')
  const [smooth, setSmooth] = useState(true)
  const [axisOpen, setAxisOpen] = useState(false)
  const [bundleOpen, setBundleOpen] = useState(false)
  const [axisOverrides, setAxisOverrides] = useState<TimeDepthAxisOverrides>(EMPTY_AXES)

  useEffect(() => {
    opsScopeReference()
      .then((r) => {
        setRef(r)
        // A link from the dashboard or the well path page names its own well and
        // scope; only fall back to the first configured well when it does not.
        const asked = search.get('well') ?? ''
        const askedScope = search.get('scope') === 'completion' ? 'completion' : 'drilling'
        const target = r.wells.find((w) => w.id === asked)
        if (target) {
          setWell(target.id)
          setScope(
            askedScope === 'completion' && target.completion_available
              ? 'completion'
              : target.drilling_available
                ? 'drilling'
                : 'completion',
          )
          return
        }
        if (r.wells[0]) {
          setWell(r.wells[0].id)
          setScope(r.wells[0].drilling_available ? 'drilling' : 'completion')
        }
      })
      .catch((e) => setError(e.message))
    // The URL is read once on mount: the page owns its filters from then on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    let current = true
    setData(null)
    setAxisOverrides(EMPTY_AXES)
    if (well) {
      setError('')
      opsTimeDepth(well, scope)
        .then((d) => {
          if (current) setData(d)
        })
        .catch((e) => {
          if (current) setError(e.message)
        })
    }
    return () => {
      current = false
    }
  }, [well, scope])

  const events = can('ops-report:read')
    ? {
        click: (event: ChartClickEvent) => {
          if (event.chartRowId) go(`/operations/reports/${event.chartRowId}`)
        },
      }
    : undefined

  const isCompletion = scope === 'completion'
  const programmes = data?.completion_programmes ?? []
  const programme = programmes.find(p => p.id === programmeId) ?? programmes[0]
  const snapshot = programme?.snapshots.at(-1)
  const byReport = new Map(programmes.flatMap(p => p.snapshots.map(row => [row.report, row] as const)))
  const actual = data?.actual ?? []
  const plan = data?.plan ?? []
  const projection = isCompletion ? [] : (data?.projection ?? [])
  // Lead/lag is the milestone + confirmed sequence-ledger reading. The legacy
  // lag_series is schedule position (programme/depth comparison), a different metric.
  const leadLag = data?.lead_lag_series ?? []
  const rop = isCompletion ? [] : actual.filter((a) => a.rop !== null)

  // A completion has no depth axis; programme activities are plotted by ordinal number (1..n).
  const ordinal = isCompletion || data?.mode === 'activity'

  const axes = useMemo(() => {
    const xValues = [
      ...plan.map((p) => Number(p.cum_days)),
      ...actual.map((p) => Number(p.cum_days)),
      ...projection.map((p) => Number(p.cum_days)),
    ]
    const yValues = ordinal
      ? [
          ...plan.map((p) => Number(p.activity_no ?? NaN)),
          ...actual.map((p) => Number(p.activity_no ?? NaN)),
        ]
      : [
          ...plan.map((p) => Number(p.depth_m ?? NaN)),
          ...actual.map((p) => Number(p.depth_m ?? NaN)),
          ...projection.map((p) => Number(p.depth_m ?? NaN)),
        ]
    return computeTimeDepthAxes({
      mode: ordinal ? 'activity' : 'depth',
      xValues,
      yValues,
      overrides: axisOverrides,
    })
  }, [plan, actual, projection, ordinal, axisOverrides])

  const base = {
    animation: false,
    tooltip: { trigger: 'axis', confine: true },
    textStyle: { color: colors.axis },
    grid: { left: 24, right: 28, top: 48, bottom: 54, containLabel: true },
    legend: { top: 2, type: 'scroll', textStyle: { color: colors.axis } },
  }

  const ropTimeAxis = {
    type: 'value',
    name: 'Elapsed days',
    nameLocation: 'middle',
    nameGap: 30,
    axisLabel: { hideOverlap: true },
  }

  const depthOption = data ? buildTimeDepthOption(data, { ordinal, axes, colors }) : null
  // PT / NPT / UPA / SP keep the shared semantic hues, so a bar means the same thing
  // here as it does on the tour timeline, the KPI tiles and the allocation badges.
  const status = semantic(mode)
  const allocationOption = data ? buildTimeAllocationOption(data, {
    axis: colors.axis,
    grid: colors.grid,
    pt: status.info.main,
    npt: status.error.main,
    upa: colors.planned,
    sp: status.warning.main,
  }) : null

  const updateAxis = (field: keyof TimeDepthAxisOverrides, value: string) =>
    setAxisOverrides((prev) => ({ ...prev, [field]: value }))
  const resetAxes = () => setAxisOverrides(EMPTY_AXES)
  const yPresets = ordinal ? ACTIVITY_PRESETS : DEPTH_PRESETS
  const yUnit = ordinal ? 'act.' : 'm'

  const progressEmpty = ordinal
    ? !actual.some(p => p.activity_no != null) && !plan.some(p => p.activity_no != null)
    : !actual.some((p) => p.depth_m !== null) && !plan.some((p) => p.depth_m !== null)

  return (
    <OpsShellV2
      eyebrow={`Well Operations · Engineering Studio · ${WAT_LABEL}`}
      title="Operations analytics"
      facts="Compare submitted/approved measurements with active programme · click any point to inspect its report"
      actions={well ? <Stack direction="row" spacing={1}>
        {can('ops-report:export') || can('ops-analytics:export') ?
          <Button variant="outlined" size="small" onClick={() => setBundleOpen(true)}>Bundle PDF</Button> : null}
        {can('ops-report:read') ? (
          <Button
            component={RouterLink}
            to={`/operations/summary?well=${encodeURIComponent(well)}&scope=${encodeURIComponent(scope)}`}
            variant="outlined"
            size="small"
          >
            Operation summary
          </Button>
        ) : null}
      </Stack> : undefined}
    >
      <WellBundlePdfDialog open={bundleOpen} onClose={() => setBundleOpen(false)} initialWellId={well} initialScope={scope === 'completion' ? 'completion' : 'drilling'} />
      {error && <ErrorMessage message={error} />}
      <Box
        display="flex"
        gap={1.5}
        flexWrap="wrap"
        alignItems="center"
        sx={{
          p: 1.5,
          borderRadius: '8px',
          bgcolor: 'var(--ops-surface-1)',
          border: '1px solid var(--ops-border)',
        }}
      >
        <TextField
          size="small"
          sx={{ minWidth: 230 }}
          select
          label="Well"
          value={well}
          onChange={(e) => {
            setWell(e.target.value)
            setScope(ref?.wells.find((w) => w.id === e.target.value)?.drilling_available ? 'drilling' : 'completion')
          }}
        >
          {(ref?.wells ?? []).map((w) => (
            <MenuItem key={w.id} value={w.id}>
              {w.display_name}
            </MenuItem>
          ))}
          {(ref?.wells ?? []).length === 0 && (
            <MenuItem value="" disabled>
              {ref ? 'No well is configured yet' : 'Loading wells…'}
            </MenuItem>
          )}
        </TextField>
        <TextField
          size="small"
          select
          label="Scope"
          value={scope}
          onChange={(e) => setScope(e.target.value)}
          sx={{ minWidth: 170 }}
        >
          <MenuItem value="drilling" disabled={!ref?.wells.find((w) => w.id === well)?.drilling_available}>
            Drilling
          </MenuItem>
          <MenuItem value="completion" disabled={!ref?.wells.find((w) => w.id === well)?.completion_available}>
            Completion
          </MenuItem>
        </TextField>
      </Box>
      <Box display="grid" gap={2} gridTemplateColumns="minmax(0,1fr)">
        {isCompletion && <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap" alignItems="center">
          {[['curve', 'Progress curve'], ['timeline', 'Activity timeline'], ['checkpoints', 'Daily checkpoints']].map(([id, label]) =>
            <Button key={id} aria-pressed={id === view} variant={id === view ? 'contained' : 'outlined'} size="small" onClick={() => setView(id)}>{label}</Button>)}
          {view !== 'checkpoints' && programmes.length > 1 && <TextField select size="small" label="Programme"
            value={programme.id} onChange={e => setProgrammeId(e.target.value)}>
            {programmes.map(p => <MenuItem key={p.id} value={p.id}>{p.label} v{p.version}{p.active ? ' · active' : ' · historical'}</MenuItem>)}
          </TextField>}
          {view === 'curve' && <FormControlLabel control={<Checkbox checked={smooth} onChange={e => setSmooth(e.target.checked)} />} label="Smooth guide" />}
        </Stack>}
        {isCompletion && view !== 'checkpoints' ? <>
          {snapshot && <CompletionProgress snapshot={snapshot}/>}
          <ChartPanel
            title={view === 'curve' ? 'Time vs completion progress (%)' : 'Planned and actual activity intervals'}
            figureKey={view === 'curve' ? 'completion-progress' : 'completion-timeline'}
            meta={programme ? `${programme.label} v${programme.version} · ${programme.basis}` : ''}
            height={view === 'curve' ? 470 : 580}
            empty={!programme}
            emptyMessage="Activate a completion programme with positive planned hours."
            caption={view === 'curve'
              ? 'Weight follows effective planned hours. Markers show cumulative measurements or confirmed work. The line is a guide between observations. Red bands show NPT and amber bands show UPA. Select a marker to open the report.'
              : 'Each upper bar is planned work. Lower bars show verified log intervals. Split or uncoded lines have their own row because individual times are unknown. Select an endpoint to open the report.'}>
            {programme && <InteractiveChart notMerge option={view === 'curve' ? completionChart(programme, smooth, mode) : completionTimeline(programme, mode)}
              onEvents={events} style={{ height: '100%' }} />}
          </ChartPanel>
          {programme && !snapshot && <Typography variant="body2">No eligible verified reports for this programme. Check the report cut-off, completion start and baseline version.</Typography>}
        </> : <ChartPanel
          title={ordinal ? 'Last confirmed activity by report' : 'Time vs measured depth'}
          figureKey="time-depth"
          meta={
            !progressEmpty ? (
              <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap">
                <Typography variant="caption" sx={{ color: 'text.secondary', fontVariantNumeric: 'tabular-nums' }}>
                  X step {axes.xStep} d · Y step {axes.yStep} {yUnit}
                </Typography>
                {axes.isCustom && (
                  <Button
                    size="small"
                    variant="text"
                    startIcon={<RestartAlt fontSize="small" />}
                    onClick={resetAxes}
                    aria-label="Reset axes"
                  >
                    Reset axes
                  </Button>
                )}
                <Button
                  size="small"
                  variant={axisOpen || axes.isCustom ? 'outlined' : 'text'}
                  startIcon={<Tune fontSize="small" />}
                  onClick={() => setAxisOpen((open) => !open)}
                  aria-expanded={axisOpen}
                >
                  Axis scale
                </Button>
              </Stack>
            ) : undefined
          }
          toolbar={
            axisOpen && !progressEmpty ? (
              <Stack spacing={1.25} data-testid="time-depth-axis-controls">
                <Box
                  display="grid"
                  gap={1.25}
                  gridTemplateColumns={{ xs: '1fr', md: 'repeat(6, minmax(96px, 1fr)) auto' }}
                  alignItems="center"
                >
                  <TextField
                    size="small"
                    type="number"
                    label="X min (days)"
                    placeholder="0"
                    value={axisOverrides.xMin}
                    onChange={(e) => updateAxis('xMin', e.target.value)}
                    slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: 0, step: 'any' } }}
                  />
                  <TextField
                    size="small"
                    type="number"
                    label="X max (days)"
                    placeholder={String(axes.defaultXMax)}
                    value={axisOverrides.xMax}
                    onChange={(e) => updateAxis('xMax', e.target.value)}
                    slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: 0, step: 'any' } }}
                  />
                  <TextField
                    size="small"
                    type="number"
                    label="X step (days)"
                    placeholder={String(axes.defaultXStep)}
                    value={axisOverrides.xStep}
                    onChange={(e) => updateAxis('xStep', e.target.value)}
                    slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: 0.1, step: 'any' } }}
                  />
                  <TextField
                    size="small"
                    type="number"
                    label={ordinal ? 'Y min (activity)' : 'Y min (MD m)'}
                    placeholder="0"
                    value={axisOverrides.yMin}
                    onChange={(e) => updateAxis('yMin', e.target.value)}
                    slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: 0, step: ordinal ? 1 : 'any' } }}
                  />
                  <TextField
                    size="small"
                    type="number"
                    label={ordinal ? 'Y max (activity)' : 'Y max (MD m)'}
                    placeholder={String(axes.defaultYMax)}
                    value={axisOverrides.yMax}
                    onChange={(e) => updateAxis('yMax', e.target.value)}
                    slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: 1, step: ordinal ? 1 : 'any' } }}
                  />
                  <TextField
                    size="small"
                    type="number"
                    label={ordinal ? 'Y step (activity)' : 'Y step (MD m)'}
                    placeholder={String(axes.defaultYStep)}
                    value={axisOverrides.yStep}
                    onChange={(e) => updateAxis('yStep', e.target.value)}
                    slotProps={{ inputLabel: { shrink: true }, htmlInput: { min: 1, step: ordinal ? 1 : 'any' } }}
                  />
                  <Button
                    size="small"
                    variant="outlined"
                    startIcon={<RestartAlt fontSize="small" />}
                    onClick={resetAxes}
                    disabled={!axes.isCustom}
                  >
                    Reset
                  </Button>
                </Box>
                <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap alignItems="center">
                  <Typography variant="caption" sx={{ color: 'text.secondary', mr: 0.5 }}>
                    {ordinal ? 'Activity interval:' : 'Depth interval:'}
                  </Typography>
                  <Chip
                    size="small"
                    label={`Auto (${axes.defaultYStep} ${yUnit})`}
                    variant={!axisOverrides.yStep ? 'filled' : 'outlined'}
                    color={!axisOverrides.yStep ? 'primary' : 'default'}
                    onClick={() => updateAxis('yStep', '')}
                  />
                  {yPresets.map((preset) => (
                    <Chip
                      key={`y-${preset}`}
                      size="small"
                      label={ordinal ? `${preset}` : `${preset} m`}
                      variant={axisOverrides.yStep === preset ? 'filled' : 'outlined'}
                      color={axisOverrides.yStep === preset ? 'primary' : 'default'}
                      onClick={() => updateAxis('yStep', preset)}
                    />
                  ))}
                  <Typography variant="caption" sx={{ color: 'text.secondary', ml: 1.5, mr: 0.5 }}>
                    Day interval:
                  </Typography>
                  <Chip
                    size="small"
                    label={`Auto (${axes.defaultXStep} d)`}
                    variant={!axisOverrides.xStep ? 'filled' : 'outlined'}
                    color={!axisOverrides.xStep ? 'primary' : 'default'}
                    onClick={() => updateAxis('xStep', '')}
                  />
                  {DAY_PRESETS.map((preset) => (
                    <Chip
                      key={`x-${preset}`}
                      size="small"
                      label={`${preset} d`}
                      variant={axisOverrides.xStep === preset ? 'filled' : 'outlined'}
                      color={axisOverrides.xStep === preset ? 'primary' : 'default'}
                      onClick={() => updateAxis('xStep', preset)}
                    />
                  ))}
                </Stack>
                {axes.warning && (
                  <Typography variant="caption" sx={{ color: 'warning.main' }}>
                    {axes.warning}
                  </Typography>
                )}
              </Stack>
            ) : undefined
          }
          caption={
            ordinal
              ? !actual.some(p => p.activity_no != null)
                ? 'No verified progress points. Check report dates and link the last completed activity to its submitted or approved report.'
                : `Completion operations plot elapsed days against whole-number programme activities (currently ${axes.yMin}–${axes.yMax} in steps of ${axes.yStep}; use Axis scale to customise X and Y bounds or intervals). Rate of penetration (ROP) is N/A for completion operations.`
              : `Elapsed days from the scope milestone; if absent, programme start or first submitted period is used only for this secondary schedule chart. Printed DFS is validation-only. Depth runs in ${axes.yStep} m steps (${axes.yMin.toLocaleString('en-US')}–${axes.yMax.toLocaleString('en-US')} m; default 300 m, adjustable via Axis scale); the dashed projection assumes continuous rotation at the latest measured ROP.`
          }
          height={560}
          empty={progressEmpty}
          emptyMessage={
            ordinal
              ? 'Activate a programme and confirm a completed activity on a verified report.'
              : 'Activate a timeline or submit a report with measured depth.'
          }
        >
          <InteractiveChart option={depthOption ?? {}} onEvents={events} style={{ height: '100%' }} />
        </ChartPanel>}
        <Box display="grid" gap={2} gridTemplateColumns={{ xs: 'minmax(0,1fr)', lg: 'repeat(2,minmax(0,1fr))' }}>
          <ChartPanel
            title="Time allocation by report · PT / NPT / UPA / SP"
            figureKey="time-allocation"
            caption="Hours logged on each verified report, with the same definitions the Operation summary prints for that report: PT is time allocated to productive work; NPT and UPA are blocks classified non-productive and unplanned. SP is slow progress — a line allocated SP counts in full, and slow-progress hours flagged on any other line are added to SP as well — so SP sits inside those bars and the four are grouped, never stacked. Only submitted and approved reports are counted; click a bar to open its report."
            empty={!allocationOption}
            emptyMessage="No verified report in this scope has logged hours."
          >
            <InteractiveChart
              onEvents={events}
              style={{ height: '100%' }}
              option={allocationOption ?? {}}
            />
          </ChartPanel>
          <ChartPanel
            title="Rate of penetration"
            meta={isCompletion ? 'N/A' : 'm/h'}
            caption={
              isCompletion
                ? 'Rate of penetration (ROP) applies to drilling operations only and is always reported as N/A for completion scopes.'
                : 'Metres gained ÷ measured rotating hours. Missing denominators are not estimated from shift length.'
            }
            empty={isCompletion || !rop.length}
            emptyMessage={
              isCompletion
                ? 'N/A — Rate of penetration is not applicable to completion operations.'
                : 'No report has both footage and rotating hours.'
            }
          >
            <InteractiveChart
              onEvents={events}
              style={{ height: '100%' }}
              option={{
                ...base,
                xAxis: ropTimeAxis,
                yAxis: { type: 'value', name: 'm/h' },
                series: [
                  {
                    type: 'line',
                    color: colors.actual,
                    data: rop.map((a) => ({ value: [a.cum_days, a.rop], chartRowId: a.report_id })),
                  },
                ],
              }}
            />
          </ChartPanel>
        </Box>
        <DataTable
          rows={actual.map((a) => ({
            ...a,
            planned_pct: byReport.get(a.report_id)?.planned,
            actual_pct: byReport.get(a.report_id)?.actual,
            gap_pp: byReport.get(a.report_id)?.gap,
            earned: byReport.get(a.report_id)?.earned,
            evidence: byReport.get(a.report_id)?.latest,
            rop_display: formatOpsRop(a.rop, isCompletion, '', '—'),
            lead_lag_days: leadLag.find((row) => row.report_id === a.report_id)?.lead_days ?? null,
            lead_lag_comparison: leadLag.find((row) => row.report_id === a.report_id)?.comparison ?? null,
            lead_lag_basis: leadLag.find((row) => row.report_id === a.report_id)?.basis,
            baseline: leadLag.find((row) => row.report_id === a.report_id)?.baseline,
          }))}
          rowHeight={52}
          rowKey="report_id"
          exportName="operations-performance"
          canExport={can('ops-analytics:export')}
          onExport={auditExport('analytics')}
          columns={[
            { field: 'report_date', headerName: 'Report date' },
            { field: 'cum_days', headerName: 'Elapsed days' },
            { field: 'basis', headerName: 'Time basis' },
            ...(ordinal
              ? [{ field: 'activity_no' as const, headerName: 'Activity no.' }]
              : [{ field: 'depth_m' as const, headerName: 'MD (m)' }]),
            ...(isCompletion ? [
              { field: 'planned_pct' as const, headerName: 'Planned %' },
              { field: 'actual_pct' as const, headerName: 'Verified %' },
              { field: 'gap_pp' as const, headerName: 'Gap (pp)' },
              { field: 'earned' as const, headerName: 'Earned (h)' },
              { field: 'evidence' as const, headerName: 'Last evidence' },
            ] : [{ field: 'rop_display' as const, headerName: 'ROP (m/h)' }]),
            { field: 'lead_lag_days', headerName: 'Lead / lag (days)' },
            { field: 'lead_lag_comparison', headerName: 'Position' },
            { field: 'baseline', headerName: 'Baseline version' },
            { field: 'lead_lag_basis', headerName: 'Lead / lag basis' },
          ]}
        />
        <OpsAiReviewPanel wellId={well || undefined} scope={scope || undefined} />
      </Box>
    </OpsShellV2>
  )
}
