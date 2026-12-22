import { useState } from 'react'
import { Box, Checkbox, FormControlLabel, MenuItem, Stack, TextField, Typography } from '@mui/material'
import type { OpsWellPath } from '../../lib/operations'
import { fmtDepth, hasSeparatedSurveyRuns, surveyTracks, type DepthWindow } from '../../lib/wellPath'
import type { PathTree } from '../../lib/drillingPaths'
import { VisualExpand } from '../ui/VisualExpand'
import { DoglegIntervals } from './DoglegIntervals'
import { WellConstructionDiagram, WellTrajectoryDiagram } from './WellDiagram'
import { WellSourceContent, type WellMark } from './WellSourceDialog'
import { formatRange, parseNumber, parseRange, validRange, VisualDepthControls } from './VisualDepthControls'

const AUTO = { from: null, to: null }

export function DoglegExpand({ path, selectedMd, window }: { path: OpsWellPath; selectedMd: number | null; window: DepthWindow }) {
  return <VisualExpand visual={{ title: 'Dogleg severity by interval', subtitle: 'Select an interval for its calculation and original report values. Recorded severity is a separate mark.' }}>
    {() => <DoglegInspector path={path} initialMd={selectedMd} initialWindow={window} />}
  </VisualExpand>
}

function DoglegInspector({ path, initialMd, initialWindow }: { path: OpsWellPath; initialMd: number | null; initialWindow: DepthWindow }) {
  const [range, setRange] = useState(() => formatRange(initialWindow))
  const [severity, setSeverity] = useState('')
  const [labels, setLabels] = useState(false)
  const [selected, setSelected] = useState(initialMd)
  const max = parseNumber(severity)
  const validMax = severity === '' || (max !== null && max > 0)
  const parsed = parseRange(range)
  const window = validRange(parsed) ? parsed : AUTO
  const visible = path.intervals.filter(row => (window.from === null || row.to_md_m > window.from) && (window.to === null || row.from_md_m < window.to))
  const markVisible = selected !== null && visible.some(row => Math.abs(row.to_md_m - selected) <= 0.05)
  return <Stack spacing={2}>
    <VisualDepthControls range={range} onChange={setRange} reset={() => {
      setRange(formatRange(initialWindow)); setSeverity(''); setLabels(false); setSelected(initialMd)
    }} />
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" useFlexGap>
      <TextField size="small" type="number" label="Severity axis max (°/30 m)" value={severity} error={!validMax}
        helperText={validMax ? 'Blank uses the data extent.' : 'Enter a positive rate.'} onChange={event => setSeverity(event.target.value)} />
      <FormControlLabel control={<Checkbox checked={labels} onChange={event => setLabels(event.target.checked)} />} label="Severity labels" />
      <TextField select size="small" sx={{ minWidth: 215 }} label="Inspect interval (m MD)" value={markVisible ? selected : ''}
        onChange={event => setSelected(event.target.value ? Number(event.target.value) : null)}>
        <MenuItem value="">Select an interval</MenuItem>
        {visible.map(row => <MenuItem key={row.to_md_m} value={row.to_md_m}>{fmtDepth(row.from_md_m, 3)}–{fmtDepth(row.to_md_m, 3)}</MenuItem>)}
      </TextField>
    </Stack>
    <DoglegIntervals intervals={path.intervals} selectedMd={selected} onSelectMd={setSelected} height={430}
      window={window} severityMax={validMax ? max : null} showLabels={labels} />
    {markVisible && selected !== null && <WellSourceContent path={path} mark={{ kind: 'interval', toMd: selected }} />}
  </Stack>
}

export function WellConstructionExpand({ path, selectedMd, window = AUTO }: { path: OpsWellPath; selectedMd?: number | null; window?: DepthWindow }) {
  const hole = path.snapshot.hole_depth_m ?? path.summary.current_md_m
  if (!path.sections.length && hole === null && path.snapshot.bit_depth_m === null) return null
  return <VisualExpand visual={{ title: `Well diagram · casing and hole · ${path.well_code}`, subtitle: hasSeparatedSurveyRuns(path)
    ? 'Measured depths from casing and well/report records. These marks are not assigned to any survey run.'
    : 'Casing seats, shoes, open hole, hole depth, bit and survey marks on measured depth (MD). Every value is repeated in the legend under the drawing.' }}>
    {() => <ConstructionInspector path={path} initialMd={selectedMd} initialWindow={window} />}
  </VisualExpand>
}

function ConstructionInspector({ path, initialMd, initialWindow }: { path: OpsWellPath; initialMd?: number | null; initialWindow: DepthWindow }) {
  const [md, setMd] = useState(() => formatRange(initialWindow))
  const [labels, setLabels] = useState(true)
  const curve = hasSeparatedSurveyRuns(path) ? [] : path.curve
  const [selected, setSelected] = useState(initialMd == null || !curve.length ? '' : `station:${initialMd}`)
  const mdRange = parseRange(md)
  const [kind, rawDepth = ''] = selected.split(':')
  const depth = Number(rawDepth)
  const mark: WellMark | null = kind === 'hole' || kind === 'bit' ? { kind }
    : kind === 'seat' ? { kind, depth } : kind === 'station' ? { kind, md: depth } : null
  const hole = path.snapshot.hole_depth_m ?? path.summary.current_md_m
  return <Stack spacing={1.5}>
    <VisualDepthControls range={md} onChange={setMd} reset={() => {
      setMd(formatRange(initialWindow)); setLabels(true); setSelected('')
    }} />
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" useFlexGap>
      <FormControlLabel control={<Checkbox checked={labels} onChange={event => setLabels(event.target.checked)} />} label="Marker annotations" />
      <TextField select size="small" sx={{ minWidth: 230 }} label="Inspect construction or survey mark" value={selected}
        onChange={event => setSelected(event.target.value)}>
        <MenuItem value="">Select a mark</MenuItem>
        {hole != null && <MenuItem value="hole">Hole marker · {fmtDepth(hole)} m MD</MenuItem>}
        {path.snapshot.bit_depth_m != null && <MenuItem value="bit">Bit / string · {fmtDepth(path.snapshot.bit_depth_m)} m MD</MenuItem>}
        {path.casing_seats.map(seat => <MenuItem key={`${seat.size_label}-${seat.depth_m}`} value={`seat:${seat.depth_m}`}>{seat.size_label} shoe · {fmtDepth(seat.depth_m)} m MD</MenuItem>)}
        {curve.map(point => <MenuItem key={point.md_m} value={`station:${point.md_m}`}>Actual station · {fmtDepth(point.md_m, 3)} m MD</MenuItem>)}
      </TextField>
    </Stack>
    <Box sx={{ overflowX: 'auto' }}><Box sx={{ minWidth: { xs: 450, sm: 0 }, maxWidth: 1050, mx: 'auto' }}>
      <WellConstructionDiagram path={path} height={600} selectedMd={kind === 'station' ? depth : null}
        mdWindow={validRange(mdRange) ? mdRange : AUTO} annotations={labels} />
    </Box></Box>
    {mark && <WellSourceContent path={path} mark={mark} />}
  </Stack>
}

export function WellTrajectoryExpand({ path, selectedMd, window = AUTO, tree }: { path: OpsWellPath; selectedMd?: number | null; window?: DepthWindow; tree?: PathTree | null }) {
  if (!surveyTracks(path).length) return null
  return <VisualExpand visual={{ title: `Trajectory · vertical section · ${path.well_code}`, subtitle: 'The surveyed and planned paths on true vertical depth (TVD) and projected distance along the vertical-section plane. The plane bearing is in the legend.' }}>
    {() => hasSeparatedSurveyRuns(path) ? <WellTrajectoryDiagram path={path} mdWindow={window} tree={tree} />
      : <TrajectoryInspector path={path} initialMd={selectedMd} initialWindow={window} />}
  </VisualExpand>
}

function TrajectoryInspector({ path, initialMd, initialWindow }: { path: OpsWellPath; initialMd?: number | null; initialWindow: DepthWindow }) {
  const [tvd, setTvd] = useState(() => formatRange(AUTO))
  const [labels, setLabels] = useState(true)
  const [selected, setSelected] = useState(initialMd == null ? '' : String(initialMd))
  const tvdRange = parseRange(tvd)
  const stations = path.curve.filter(row => (initialWindow.from === null || row.md_m >= initialWindow.from) && (initialWindow.to === null || row.md_m <= initialWindow.to))
  const markVisible = selected !== '' && stations.some(row => Math.abs(row.md_m - Number(selected)) <= 0.05)
  const mark: WellMark | null = markVisible ? { kind: 'station', md: Number(selected) } : null
  return <Stack spacing={1.5}>
    <VisualDepthControls range={tvd} onChange={setTvd} axis="TVD" reset={() => {
      setTvd(formatRange(AUTO)); setLabels(true); setSelected('')
    }} />
    <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" useFlexGap>
      <FormControlLabel control={<Checkbox checked={labels} onChange={event => setLabels(event.target.checked)} />} label="Marker annotations" />
      <TextField select size="small" sx={{ minWidth: 230 }} label="Inspect survey station (m MD)" value={markVisible ? selected : ''}
        onChange={event => setSelected(event.target.value)}>
        <MenuItem value="">Select a station</MenuItem>
        {stations.map(point => <MenuItem key={point.md_m} value={String(point.md_m)}>{fmtDepth(point.md_m, 3)} m MD · {fmtDepth(point.tvd_m, 2)} m TVD</MenuItem>)}
      </TextField>
    </Stack>
    <Box sx={{ overflowX: 'auto' }}><Box sx={{ minWidth: { xs: 450, sm: 0 }, maxWidth: 1050, mx: 'auto' }}>
      <WellTrajectoryDiagram path={path} height={600} selectedMd={markVisible ? Number(selected) : null}
        mdWindow={initialWindow} tvdWindow={validRange(tvdRange, true) ? tvdRange : AUTO} annotations={labels} />
    </Box></Box>
    {path.planned_trajectory?.curve.length ? <Typography variant="caption" color="text.secondary">{path.comparison_basis}</Typography> : null}
    {mark && <WellSourceContent path={path} mark={mark} />}
  </Stack>
}
