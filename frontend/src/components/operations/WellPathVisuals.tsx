import { Box, Chip, Stack, Typography } from '@mui/material'
import { VisualExpand } from '../ui/VisualExpand'
import type { OpsWellPath } from '../../lib/operations'
import { fmtDepth, hasSeparatedSurveyRuns, type DepthWindow } from '../../lib/wellPath'
import { WellTrajectoryDiagram } from './WellDiagram'
import { useColorMode } from '../../context/ThemeContext'
import { chartPalette, surface } from '../../designSystem'

// Casing, open hole and the selection ring come from the shared series palette so the
// schematic never carries a private colour set; depth markers reuse chart ink.
const SELECT = (palette: ReturnType<typeof chartPalette>) => palette.series[4]

function range(values: number[], fallback: number): [number, number] {
  const max = Math.max(fallback, ...values.filter(Number.isFinite))
  return [0, Math.ceil(max * 1.08 / 100) * 100 || fallback]
}

/** Construction on MD only. Callouts are kept in a separate responsive key, never over the plot. */
export function WellConstructionVisual({ path, selectedMd = null, mdWindow }: { path: OpsWellPath; selectedMd?: number | null; mdWindow?: DepthWindow }) {
  const { mode } = useColorMode()
  const palette = chartPalette(mode)
  const theme = surface(mode)
  const colors = {
    casing: palette.series[0], hole: palette.series[4], actual: palette.actual, planned: palette.planned,
    axis: palette.axis, grid: palette.grid, paper: theme.paper,
  }
  const md = path.depth.md_m ?? path.summary.current_md_m
  const bit = path.depth.bit_depth_m ?? path.snapshot.bit_depth_m
  const separated = hasSeparatedSurveyRuns(path)
  const last = separated ? null : path.curve.at(-1)?.md_m ?? null
  const values = [...path.sections.map(s => s.to_depth_m), md ?? 0, bit ?? 0, last ?? 0, path.open_hole?.to_depth_m ?? 0]
  const autoRange = range(values, 100)
  const min = mdWindow?.from ?? autoRange[0]
  const max = Math.max(mdWindow?.to ?? autoRange[1], min + 0.001)
  const top = 28, bottom = 350
  const y = (value: number) => top + ((Math.max(min, Math.min(max, value)) - min) / (max - min)) * (bottom - top)
  const ticks = Array.from({ length: 6 }, (_, i) => min + (max - min) * i / 5)
  const casingX = 300
  const seats = path.sections
  const markers = [
    { label: 'Hole depth', value: md, color: colors.hole, dash: '6 3', date: path.depth.report_date },
    { label: 'Bit / string', value: bit, color: SELECT(palette), dash: '', date: null },
    { label: 'Last survey station', value: last, color: colors.actual, dash: '2 2', date: null },
  ].filter(item => item.value !== null && item.value !== undefined)

  return <Box>
    <Box component="svg" role="img" aria-label={`Well construction on measured depth for ${path.well_code}`} viewBox="0 0 600 390" sx={{ width: '100%', height: 'auto', maxHeight: 460 }}>
      <text x="34" y="18" fill={colors.axis} fontSize="12" fontWeight="700">MD (m)</text>
      {ticks.map(tick => <g key={tick}>
        <line x1="54" x2="550" y1={y(tick)} y2={y(tick)} stroke={colors.grid} strokeDasharray="3 4" />
        <text x="46" y={y(tick) + 4} textAnchor="end" fill={colors.axis} fontSize="11">{fmtDepth(tick, 0)}</text>
      </g>)}
      <line x1={casingX} x2={casingX} y1={y(0)} y2={y(max)} stroke={colors.axis} strokeWidth="1" />
      {seats.filter(section => section.from_depth_m <= max && section.to_depth_m >= min).map((section, i) => {
        const width = Math.max(12, Math.min(54, 10 + section.casing_size_in * 1.1))
        const y1 = y(section.from_depth_m), y2 = y(section.to_depth_m)
        return <g key={`${section.casing_label}-${i}`}>
          <title>{`${section.casing_label}: ${fmtDepth(section.from_depth_m)} to ${fmtDepth(section.to_depth_m)} m MD; shoe ${fmtDepth(section.to_depth_m)} m`}</title>
          <rect x={casingX - width / 2} y={y1} width={width} height={Math.max(2, y2 - y1)} fill={colors.casing} fillOpacity=".16" stroke={colors.casing} strokeWidth="2" />
          <path d={`M ${casingX - width / 2} ${y2} L ${casingX} ${y2 + 6} L ${casingX + width / 2} ${y2}`} fill="none" stroke={colors.casing} strokeWidth="2" />
        </g>
      })}
      {path.open_hole && path.open_hole.from_depth_m <= max && path.open_hole.to_depth_m >= min && <g>
        <line x1={casingX - 15} x2={casingX - 15} y1={y(path.open_hole.from_depth_m)} y2={y(path.open_hole.to_depth_m)} stroke={colors.axis} strokeWidth="2" />
        <line x1={casingX + 15} x2={casingX + 15} y1={y(path.open_hole.from_depth_m)} y2={y(path.open_hole.to_depth_m)} stroke={colors.axis} strokeWidth="2" />
      </g>}
      {markers.map((marker, i) => {
        const depth = Number(marker.value)
        if (depth < min || depth > max) return null
        const offset = (i - 1) * 6
        return <g key={marker.label}>
          <line x1="58" x2="548" y1={y(depth) + offset} y2={y(depth) + offset} stroke={marker.color} strokeWidth="1.5" strokeDasharray={marker.dash || undefined} />
          <circle cx={casingX} cy={y(depth) + offset} r="4" fill={marker.color} stroke="white" strokeWidth="1" />
        </g>
      })}
      {selectedMd !== null && selectedMd >= min && selectedMd <= max && <circle cx={casingX} cy={y(selectedMd)} r="8" fill="none" stroke={SELECT(palette)} strokeWidth="2" />}
      <text x="300" y="378" textAnchor="middle" fill={colors.axis} fontSize="11">Construction schematic · measured depth increases downward</text>
    </Box>
    <Stack direction="row" gap={1.5} flexWrap="wrap" sx={{ mt: 1, mb: 1.25 }}>
      {markers.map(marker => <Stack key={marker.label} direction="row" gap={0.6} alignItems="center">
        <Box sx={{ width: 14, borderTop: `2px ${marker.dash ? 'dashed' : 'solid'} ${marker.label === 'Hole depth' ? colors.hole : marker.label === 'Last survey station' ? colors.actual : marker.color}` }} />
        <Typography variant="caption">{marker.label}: {fmtDepth(Number(marker.value), 2)} m MD{marker.date ? ` · ${marker.date}` : ''}</Typography>
      </Stack>)}
    </Stack>
    <Stack direction="row" gap={0.75} flexWrap="wrap">
      {seats.map((seat, i) => <Chip key={`${seat.casing_label}-${i}`} size="small" variant="outlined" label={`${seat.casing_label} · shoe ${fmtDepth(seat.to_depth_m, 2)} m MD`} title={seat.source} />)}
      {path.open_hole && <Chip size="small" variant="outlined" label={`Open hole · ${fmtDepth(path.open_hole.from_depth_m, 2)}–${fmtDepth(path.open_hole.to_depth_m, 2)} m MD`} />}
      {!seats.length && <Chip size="small" variant="outlined" label="No casing seats recorded" />}
    </Stack>
    <Typography variant="caption" color="text.secondary" display="block" mt={1}>{separated ? 'Casing and operating depths are well/report-level records, not marks on a selected run.' : path.assumption || 'Casing and hole extents reflect recorded data only.'}</Typography>
  </Box>
}

/** Independent vertical-section plot; all labels and the key sit outside the drawing area. */
export function WellTrajectoryVisual(props: { path: OpsWellPath; selectedMd?: number | null; mdWindow?: DepthWindow }) {
  return hasSeparatedSurveyRuns(props.path) ? <WellTrajectoryDiagram {...props} /> : <LegacyTrajectoryVisual {...props} />
}

function LegacyTrajectoryVisual({ path, selectedMd = null, mdWindow }: { path: OpsWellPath; selectedMd?: number | null; mdWindow?: DepthWindow }) {
  const { mode } = useColorMode()
  const palette = chartPalette(mode)
  const theme = surface(mode)
  const colors = {
    casing: palette.series[0], hole: palette.series[4], actual: palette.actual, planned: palette.planned,
    axis: palette.axis, grid: palette.grid, paper: theme.paper,
  }
  const actual = path.curve.filter(point => (mdWindow?.from == null || point.md_m >= mdWindow.from) && (mdWindow?.to == null || point.md_m <= mdWindow.to))
  const planned = (path.planned_trajectory?.curve ?? []).filter(point => (mdWindow?.from == null || point.md_m >= mdWindow.from) && (mdWindow?.to == null || point.md_m <= mdWindow.to))
  const points = [...actual, ...planned]
  const tvd = range(points.map(p => p.tvd_m), 100)
  const departure = points.length ? Math.max(50, ...points.map(p => Math.abs(p.vsec_m))) : 50
  const x0 = 70, x1 = 550, y0 = 30, y1 = 350
  const x = (value: number) => x0 + ((value + departure) / (2 * departure)) * (x1 - x0)
  const y = (value: number) => y0 + (value / tvd[1]) * (y1 - y0)
  const ticks = Array.from({ length: 6 }, (_, i) => tvd[0] + (tvd[1] - tvd[0]) * i / 5)
  const linePoints = (rows: typeof actual) => rows.map(p => `${x(p.vsec_m)},${y(p.tvd_m)}`).join(' ')
  const selected = selectedMd === null ? null : actual.find(p => Math.abs(p.md_m - selectedMd) < 0.05)
  return <Box>
    <Box component="svg" role="img" aria-label={`Surveyed vertical section trajectory for ${path.well_code}`} viewBox="0 0 600 390" sx={{ width: '100%', height: 'auto', maxHeight: 460 }}>
      <text x="20" y="18" fill={colors.axis} fontSize="12" fontWeight="700">TVD / vertical section</text>
      {ticks.map(tick => <g key={tick}>
        <line x1={x0} x2={x1} y1={y(tick)} y2={y(tick)} stroke={colors.grid} strokeDasharray="3 4" />
        <text x={x0 - 8} y={y(tick) + 4} textAnchor="end" fill={colors.axis} fontSize="11">{fmtDepth(tick, 0)}</text>
      </g>)}
      <line x1={x(0)} x2={x(0)} y1={y0} y2={y1} stroke={colors.grid} />
      {actual.length > 1 && <polyline points={linePoints(actual)} fill="none" stroke={colors.actual} strokeWidth="3" strokeLinejoin="round" />}
      {planned.length > 1 && <polyline points={linePoints(planned)} fill="none" stroke={colors.planned} strokeWidth="2.5" strokeDasharray="7 5" />}
      {actual.map(point => <circle key={`a-${point.md_m}`} cx={x(point.vsec_m)} cy={y(point.tvd_m)} r={2.5} fill={colors.actual}><title>{`${fmtDepth(point.md_m, 2)} m MD · ${fmtDepth(point.tvd_m, 2)} m TVD`}</title></circle>)}
      {selected && <circle cx={x(selected.vsec_m)} cy={y(selected.tvd_m)} r={7} fill="none" stroke={SELECT(palette)} strokeWidth="2" />}
      <text x="310" y="378" textAnchor="middle" fill={colors.axis} fontSize="11">Projected distance along vertical-section plane (m)</text>
    </Box>
    <Stack direction="row" gap={1.5} flexWrap="wrap" sx={{ mt: 1 }}>
      {actual.length > 0 && <Stack direction="row" gap={0.6} alignItems="center"><Box sx={{ width: 16, borderTop: `3px solid ${colors.actual}` }} /><Typography variant="caption">Surveyed trajectory · {actual.length} stations</Typography></Stack>}
      {planned.length > 0 && <Stack direction="row" gap={0.6} alignItems="center"><Box sx={{ width: 16, borderTop: `3px dashed ${colors.planned}` }} /><Typography variant="caption">Planned trajectory · v{path.planned_trajectory?.version_no}</Typography></Stack>}
      {!actual.length && !planned.length && <Typography variant="caption" color="text.secondary">No trajectory stations recorded in this MD window.</Typography>}
      <Typography variant="caption" color="text.secondary">MD is available in each station tooltip; the vertical axis is TVD. Open hole and casing remain on the separate MD construction visual.</Typography>
    </Stack>
  </Box>
}

export function WellConstructionExpand({ path, selectedMd, window }: { path: OpsWellPath; selectedMd: number | null; window: DepthWindow }) {
  return <VisualExpand visual={{ title: `Well construction · ${path.well_code}`, subtitle: 'Casing, shoe, hole, bit and survey marker on measured depth. Exact values are shown in the key outside the plot.' }}>
    {() => <WellConstructionVisual path={path} selectedMd={selectedMd} mdWindow={window} />}
  </VisualExpand>
}

export function WellTrajectoryExpand({ path, selectedMd, window }: { path: OpsWellPath; selectedMd: number | null; window: DepthWindow }) {
  return <VisualExpand visual={{ title: `Well trajectory · ${path.well_code}`, subtitle: 'The trajectory is plotted on its own vertical-section/TVD visual, separate from construction MD.' }}>
    {() => <WellTrajectoryVisual path={path} selectedMd={selectedMd} mdWindow={window} />}
  </VisualExpand>
}
