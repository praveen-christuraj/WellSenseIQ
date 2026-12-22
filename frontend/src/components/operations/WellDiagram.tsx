import { useId, useMemo, useState, type ReactNode } from 'react'
import { Alert, Box, Stack, TextField, Typography } from '@mui/material'
import { useColorMode } from '../../context/ThemeContext'
import { chartPalette, surface, type Mode } from '../../designSystem'
import type { OpsWellPath, OpsWellPathSection } from '../../lib/operations'
import { fmtDepth, hasSeparatedSurveyRuns, surveyTracks, usableTrajectory, type DepthWindow } from '../../lib/wellPath'
import type { PathTree } from '../../lib/drillingPaths'

/**
 * The well drawings — construction on measured depth, trajectory on true
 * vertical depth — as two independent figures.
 *
 * They deliberately do **not** share one axis:
 *
 * * **Well construction** is a construction drawing on a **measured-depth**
 *   axis. Every recorded casing seat is a string whose wall width follows the
 *   pipe size and ends in a shoe; open hole is uncased and is drawn as two thin
 *   walls with a hatch; the hole depth is a rule; the bit / string is a triangle;
 *   the last and selected survey stations are marks on the centreline. Width
 *   helps identify equipment; it is not a clearance drawing.
 * * **Vertical section** is the integrated trajectory on a **true vertical
 *   depth** axis. It is the shadow of the path on a vertical plane, not the
 *   shape of the hole.
 *
 * Sharing one axis between the two made a deviated well look shallower than its
 * own shoe, and made the depth caption disagree with whichever axis was drawn.
 * A seat is never converted into a TVD here.
 *
 * Below the last survey station the section line stops. The remaining depth is
 * annotated as *unsurveyed* — never drawn as a continuation of the line. Below
 * the last known shoe the construction drawing says "coverage unknown" unless
 * the record supports open hole.
 *
 * Labels never sit on top of each other: every mark label lives in a lane
 * beside the drawing, joined to its mark by a leader, and the lane is stacked
 * apart by `layoutLane`. The legend under each drawing repeats every value in
 * full, so a label the lane could not hold hides nothing.
 *
 * The SVG is deterministic: same records, same drawing, in both themes and in
 * the PDF (the print path rasterises this component through the existing chart
 * export).
 */

const TOP = 40
/** Each drawing is only as wide as its content: nothing is reserved for a label that never comes. */
const CONSTRUCTION_WIDTH = 580
const SECTION_WIDTH = 700
/** Construction: measured depth. */
const CONSTRUCTION_BOTTOM = 52
const MD_LABEL_X = 46
const GRID_LEFT = 52
const GRID_RIGHT = 214
const CASING_CX = 133
const MAX_HALF_WIDTH = 26
const RULE_LEFT = 60
/** The bit mark sits just outside the widest pipe, tied to the centreline by a tick. */
const BIT_X = CASING_CX + MAX_HALF_WIDTH + 2
/** Where the label lane starts; leaders run from a mark to here. */
const LANE_X = 236
/** Trajectory: true vertical depth. */
const SECTION_BOTTOM = 78
const SECTION_LEFT = 70
const SECTION_RIGHT = 700

type GlyphKind = 'pipe' | 'shoe' | 'open' | 'rule' | 'bit' | 'station' | 'ring' | 'actual' | 'planned' | 'note'

/**
 * One colour per element, taken only from the chart palette so light and dark
 * both stay inside the design system. Text is always ink: several palette
 * colours are below the contrast floor for small type, so colour is carried by
 * the mark and its legend glyph, never by a label.
 */
function diagramColors(mode: Mode) {
  const palette = chartPalette(mode)
  const s = surface(mode)
  const series = palette.series
  return {
    ink: s.text,
    muted: s.textMuted,
    line: s.divider,
    paper: s.paper,
    /** One colour per casing string; neighbouring strings never share a hue. */
    casing: [series[2], series[8], series[3], series[7], series[10], series[11]],
    openHole: series[4],
    holeDepth: series[6],
    bit: series[5],
    station: palette.actual,
    actual: palette.actual,
    planned: palette.planned,
    selected: s.text,
  }
}

/** Axis top: the data extent plus a little air, so the deepest mark is not on the frame. */
function paddedMax(values: (number | null | undefined)[], fallback = 100): number {
  const finite = values.filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
  return Math.max(fallback, ...finite) * 1.04
}

/** Round tick values inside [min, max]; the step is always a human number. */
function axisTicks(min: number, max: number, target = 6): number[] {
  if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) return []
  const raw = (max - min) / target
  const magnitude = Math.pow(10, Math.floor(Math.log10(raw)))
  const normalised = raw / magnitude
  const step = (normalised <= 1 ? 1 : normalised <= 2 ? 2 : normalised <= 2.5 ? 2.5 : normalised <= 5 ? 5 : 10) * magnitude
  const ticks: number[] = []
  for (let value = Math.ceil(min / step - 1e-9) * step; value <= max + 1e-9; value += step) {
    ticks.push(Number(value.toFixed(6)))
    if (ticks.length > 40) break
  }
  return ticks
}

const tickText = (tick: number, span: number) =>
  tick.toLocaleString(undefined, { maximumFractionDigits: span < 10 ? 3 : 0 })

/** Metres with a unit, e.g. `1,333.00 m`. */
const metres = (value: number | null | undefined, digits = 2) => `${fmtDepth(value, digits)} m`

/** Rough advance width at a small type size; the lane is empty space, so close is enough. */
function labelWidth(text: string, fontSize: number): number {
  return text.length * fontSize * 0.56 + 6
}

/** Shorten a name, never its value, so a lane label stays inside the drawing. */
function fitName(name: string, value: string, maxWidth: number): string {
  const room = maxWidth - labelWidth(value, 11.5) - 10
  const maxChars = Math.floor(room / (11.5 * 0.56))
  return name.length <= maxChars ? name : `${name.slice(0, Math.max(1, maxChars - 1))}…`
}

type LaneLabel = {
  key: string
  name: string
  value: string
  colour: string
  glyph: GlyphKind
  anchorX: number
  anchorY: number
  /** Lower goes first when the lane cannot hold every label. */
  priority: number
}

type PlacedLabel = LaneLabel & { y: number }

/**
 * Stack labels in their own lane so no two can print on top of each other.
 * Sorted by the depth they describe, pushed apart to a minimum gap, then
 * clamped back inside the plot from the bottom. When the lane is too short for
 * every label the lowest-priority ones are dropped; the legend under the
 * drawing always lists every value, so a dropped label hides nothing.
 */
function layoutLane(labels: LaneLabel[], top: number, bottom: number, gap: number): PlacedLabel[] {
  const capacity = Math.max(1, Math.floor((bottom - top) / gap) + 1)
  const kept = [...labels]
  while (kept.length > capacity) {
    let victim = 0
    for (let index = 1; index < kept.length; index += 1) {
      if (kept[index].priority < kept[victim].priority) victim = index
    }
    kept.splice(victim, 1)
  }
  const placed = kept
    .sort((a, b) => a.anchorY - b.anchorY || b.priority - a.priority)
    .map(label => ({ ...label, y: label.anchorY }))
  for (let index = 0; index < placed.length; index += 1) {
    placed[index].y = Math.max(placed[index].y, index === 0 ? top : placed[index - 1].y + gap)
  }
  for (let index = placed.length - 1; index >= 0; index -= 1) {
    placed[index].y = Math.min(placed[index].y, index === placed.length - 1 ? bottom : placed[index + 1].y - gap)
  }
  for (let index = 0; index < placed.length; index += 1) {
    placed[index].y = Math.max(placed[index].y, index === 0 ? top : placed[index - 1].y + gap)
  }
  return placed
}

/** The small symbol that carries an element's colour and shape, about 10 units wide. */
function LaneGlyph({ kind, colour, x, y }: { kind: GlyphKind; colour: string; x: number; y: number }) {
  switch (kind) {
    case 'pipe':
      return <rect x={x} y={y - 5} width={10} height={10} fill={colour} fillOpacity={0.2} stroke={colour} strokeWidth={1.6} />
    case 'shoe':
      return <path d={`M ${x} ${y - 4} L ${x + 5} ${y + 3} L ${x + 10} ${y - 4}`} fill="none" stroke={colour} strokeWidth={1.6} />
    case 'open':
      return <g stroke={colour} strokeWidth={1.6}>
        <line x1={x + 1} y1={y - 5} x2={x + 1} y2={y + 5} />
        <line x1={x + 9} y1={y - 5} x2={x + 9} y2={y + 5} />
        <line x1={x + 1} y1={y + 5} x2={x + 9} y2={y + 5} strokeWidth={1} strokeDasharray="2 2" />
      </g>
    case 'rule':
      return <line x1={x} y1={y} x2={x + 10} y2={y} stroke={colour} strokeWidth={1.5} strokeDasharray="5 3" />
    case 'bit':
      return <polygon points={`${x},${y - 5} ${x},${y + 5} ${x + 9},${y}`} fill={colour} />
    case 'station':
      return <circle cx={x + 5} cy={y} r={3.6} fill={colour} />
    case 'ring':
      return <circle cx={x + 5} cy={y} r={3.8} fill="none" stroke={colour} strokeWidth={1.8} />
    case 'actual':
      return <line x1={x} y1={y} x2={x + 10} y2={y} stroke={colour} strokeWidth={2.6} />
    case 'planned':
      return <line x1={x} y1={y} x2={x + 10} y2={y} stroke={colour} strokeWidth={2.2} strokeDasharray="5 3" />
    default:
      return <line x1={x} y1={y} x2={x + 10} y2={y} stroke={colour} strokeWidth={1.2} strokeDasharray="2 3" />
  }
}

function LaneLabels({ labels, colors, maxText }: { labels: PlacedLabel[]; colors: ReturnType<typeof diagramColors>; maxText: number }) {
  return <g className="well-diagram-annotation">
    {labels.map(label => <g key={label.key}>
      <polyline
        points={`${label.anchorX},${label.anchorY} ${LANE_X - 20},${label.anchorY} ${LANE_X - 8},${label.y}`}
        fill="none"
        stroke={label.colour}
        strokeWidth={0.9}
        opacity={0.8}
      />
      <LaneGlyph kind={label.glyph} colour={label.colour} x={LANE_X} y={label.y} />
      <text x={LANE_X + 16} y={label.y + 4} fontSize={11.5} fill={colors.ink}>
        <tspan fill={colors.muted}>{fitName(label.name, label.value, maxText)}</tspan>
        <tspan dx={6} fontWeight={700}>{label.value}</tspan>
      </text>
    </g>)}
  </g>
}

type KeyEntry = { key: string; glyph: GlyphKind; colour: string; text: string }

/** A one-row symbol key with measured spacing, so its entries can never collide. */
function KeyRow({ entries, x, y, colors }: { entries: KeyEntry[]; x: number; y: number; colors: ReturnType<typeof diagramColors> }) {
  let cursor = x
  return <g fontSize={11} fill={colors.muted}>
    {entries.map(entry => {
      const node = <g key={entry.key} transform={`translate(${cursor}, ${y})`}>
        <LaneGlyph kind={entry.glyph} colour={entry.colour} x={0} y={0} />
        <text x={15} y={4}>{entry.text}</text>
      </g>
      cursor += 15 + labelWidth(entry.text, 11) + 18
      return node
    })}
  </g>
}

type LegendEntry = { key: string; glyph: GlyphKind; colour: string; label: string; value: string; note?: string }

/** The full-detail legend: a glyph in the element's own colour, then ink text. */
function DiagramLegend({ title, entries }: { title: string; entries: LegendEntry[] }) {
  if (!entries.length) return null
  return <Box sx={{ mt: 1.25 }}>
    <Typography sx={{ fontSize: 11, fontWeight: 700, letterSpacing: '.08em', textTransform: 'uppercase', color: 'text.secondary', mb: 0.6 }}>
      {title}
    </Typography>
    <Box sx={{ display: 'flex', flexWrap: 'wrap', columnGap: 2.5, rowGap: 0.9 }}>
      {entries.map(entry => <Stack key={entry.key} direction="row" spacing={0.8} alignItems="center" sx={{ minWidth: 0 }}>
        <Box component="svg" viewBox="-2 -8 16 16" aria-hidden sx={{ width: 20, height: 14, flex: '0 0 auto' }}>
          <LaneGlyph kind={entry.glyph} colour={entry.colour} x={0} y={0} />
        </Box>
        <Typography sx={{ fontSize: 12, lineHeight: 1.4 }}>
          <Box component="span" sx={{ fontWeight: 700 }}>{entry.label}</Box>{' '}
          <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums' }}>{entry.value}</Box>
          {entry.note ? <Box component="span" sx={{ color: 'text.secondary' }}>{` · ${entry.note}`}</Box> : null}
        </Typography>
      </Stack>)}
    </Box>
  </Box>
}

function Drawing({ children, label, width, height, annotations, minWidth = 480 }: {
  children: ReactNode
  label: string
  width: number
  height: number
  annotations: boolean
  minWidth?: number
}) {
  return <Box sx={{ overflowX: 'auto' }}>
    <Box
      component="svg"
      role="img"
      aria-label={label}
      // ``data-chart-precision`` marks the drawing as a capturable chart: the PDF
      // export finds it inside an exportable figure and rasterises this SVG
      // exactly as rendered, in both themes. It is inert in the browser.
      data-chart-precision="1"
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      preserveAspectRatio="xMidYMid meet"
      sx={{
        display: 'block',
        // Centred in the panel, and never wider than the drawing's own aspect
        // ratio: the box then scales with the column instead of letterboxing.
        mx: 'auto',
        width: '100%',
        height: 'auto',
        minWidth,
        maxWidth: width,
        ...(annotations ? {} : { '& .well-diagram-annotation': { display: 'none' } }),
      }}
    >
      {children}
    </Box>
  </Box>
}

export function WellConstructionDiagram({
  path,
  height = 520,
  selectedMd = null,
  mdWindow,
  annotations = true,
}: {
  path: OpsWellPath
  height?: number
  /** A station chosen in another view, highlighted here on the MD construction. */
  selectedMd?: number | null
  mdWindow?: DepthWindow
  /** Hide the lane labels and notes; the legend below still lists every value. */
  annotations?: boolean
}) {
  const { mode } = useColorMode()
  const hatchId = `well-open-hole-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  const colors = diagramColors(mode)
  const summary = path.summary
  const snapshot = path.snapshot
  const openHole = path.open_hole
  const holeDepth = snapshot?.hole_depth_m ?? summary.current_md_m
  const bitDepth = snapshot?.bit_depth_m ?? summary.bit_depth_m
  const curve = hasSeparatedSurveyRuns(path) ? [] : path.curve
  const lastStation = curve.length ? curve[curve.length - 1] : null
  const plotHeight = height - TOP - CONSTRUCTION_BOTTOM

  const mdAutoMax = useMemo(() => paddedMax([
    ...path.sections.map((row) => row.to_depth_m),
    holeDepth,
    bitDepth,
    openHole?.to_depth_m,
    curve.length ? curve[curve.length - 1].md_m : null,
    ...(selectedMd !== null ? [selectedMd] : []),
  ]), [path.sections, holeDepth, bitDepth, openHole, curve, selectedMd])

  const mdMin = mdWindow?.from ?? 0
  const mdMax = Math.max(mdWindow?.to ?? mdAutoMax, mdMin + 0.001)
  const inMd = (depth: number) => depth >= mdMin && depth <= mdMax
  const yMd = (depth: number) => TOP + ((Math.max(mdMin, Math.min(depth, mdMax)) - mdMin) / (mdMax - mdMin)) * plotHeight
  const visibleSections = path.sections
    .map((row, index) => ({ row, index }))
    .filter(({ row }) => row.from_depth_m < mdMax && row.to_depth_m >= mdMin)
  const openHoleVisible = Boolean(openHole && openHole.from_depth_m < mdMax && openHole.to_depth_m > mdMin)
  const sectionWidth = (row: OpsWellPathSection) => Math.max(6, Math.min(MAX_HALF_WIDTH * 2, 6 + (row.casing_size_in / 30) * 56))
  const pipeRight = CASING_CX + Math.max(10, ...visibleSections.map(({ row }) => sectionWidth(row) / 2)) + 4
  const mdTicks = axisTicks(mdMin, mdMax)
  const mdSpan = mdMax - mdMin
  const selectedStation = selectedMd === null
    ? null
    : curve.find((row) => Math.abs(row.md_m - selectedMd) <= 0.05) ?? null
  const deepest = path.sections.length ? path.sections[path.sections.length - 1] : null
  const coverageUnknown = !openHole && deepest !== null && inMd(deepest.to_depth_m) && holeDepth !== null && holeDepth > deepest.to_depth_m + 0.5

  const lane: LaneLabel[] = []
  for (const { row, index } of visibleSections) {
    lane.push({
      key: `seat-${index}`,
      name: row.casing_label,
      value: `shoe ${metres(row.to_depth_m)}`,
      colour: colors.casing[index % colors.casing.length],
      glyph: 'pipe',
      anchorX: CASING_CX + sectionWidth(row) / 2,
      anchorY: yMd(row.to_depth_m),
      priority: 3,
    })
  }
  if (openHole && openHoleVisible) {
    const from = yMd(openHole.from_depth_m)
    const to = yMd(openHole.to_depth_m)
    lane.push({
      key: 'open-hole',
      name: 'Open hole',
      value: `${fmtDepth(openHole.from_depth_m)}–${metres(openHole.to_depth_m)}`,
      colour: colors.openHole,
      glyph: 'open',
      anchorX: pipeRight,
      anchorY: Math.min(to - 8, Math.max(from + 8, (from + to) / 2)),
      priority: 2,
    })
  } else if (coverageUnknown && deepest) {
    lane.push({
      key: 'coverage',
      name: 'Below the last shoe',
      value: 'coverage unknown',
      colour: colors.muted,
      glyph: 'note',
      anchorX: pipeRight,
      anchorY: Math.min(yMd(deepest.to_depth_m) + 16, TOP + plotHeight - 6),
      priority: 1,
    })
  }
  if (holeDepth !== null && inMd(holeDepth)) {
    lane.push({
      key: 'hole',
      name: 'Hole',
      value: metres(holeDepth),
      colour: colors.holeDepth,
      glyph: 'rule',
      anchorX: GRID_RIGHT,
      anchorY: yMd(holeDepth),
      priority: 4,
    })
  }
  if (bitDepth != null && inMd(bitDepth)) {
    lane.push({
      key: 'bit',
      name: 'Bit / string',
      value: metres(bitDepth),
      colour: colors.bit,
      glyph: 'bit',
      anchorX: BIT_X + 10,
      anchorY: yMd(bitDepth),
      priority: 4,
    })
  }
  if (lastStation && inMd(lastStation.md_m)) {
    lane.push({
      key: 'last-station',
      name: 'Last station',
      value: metres(lastStation.md_m),
      colour: colors.station,
      glyph: 'station',
      anchorX: pipeRight,
      anchorY: yMd(lastStation.md_m),
      priority: 3,
    })
  }
  if (selectedStation && inMd(selectedStation.md_m)) {
    lane.push({
      key: 'selected-station',
      name: 'Selected station',
      value: metres(selectedStation.md_m),
      colour: colors.selected,
      glyph: 'ring',
      anchorX: pipeRight,
      anchorY: yMd(selectedStation.md_m),
      priority: 5,
    })
  }
  const placed = layoutLane(lane, TOP + 6, TOP + plotHeight - 4, 15)

  const legend: LegendEntry[] = [
    ...(path.sections.length ? [] : [{
      key: 'legend-no-seat',
      glyph: 'note' as const,
      colour: colors.muted,
      label: 'Casing',
      value: 'no seat recorded, so no cased hole is drawn',
    }]),
    ...path.sections.map((row, index) => ({
      key: `legend-seat-${index}`,
      glyph: 'pipe' as const,
      colour: colors.casing[index % colors.casing.length],
      label: `${row.casing_label} casing (cased hole)`,
      value: `${fmtDepth(row.from_depth_m)}–${metres(row.to_depth_m)} MD · shoe at ${metres(row.to_depth_m)}`,
      note: row.source || undefined,
    })),
    ...(openHole ? [{
      key: 'legend-open-hole',
      glyph: 'open' as const,
      colour: colors.openHole,
      label: 'Open hole (uncased)',
      value: `${fmtDepth(openHole.from_depth_m)}–${metres(openHole.to_depth_m)} MD`,
    }] : []),
    ...(coverageUnknown && deepest ? [{
      key: 'legend-coverage',
      glyph: 'note' as const,
      colour: colors.muted,
      label: 'Below the last shoe',
      value: 'casing coverage unknown',
      note: `hole depth ${metres(holeDepth)} is deeper than the ${deepest.casing_label} shoe at ${metres(deepest.to_depth_m)}`,
    }] : []),
    ...(holeDepth !== null ? [{
      key: 'legend-hole',
      glyph: 'rule' as const,
      colour: colors.holeDepth,
      label: 'Hole depth (report MD)',
      value: metres(holeDepth),
      note: [snapshot?.report_no ? `report ${snapshot.report_no}` : '', snapshot?.report_date ?? '', snapshot?.basis || summary.depth_basis || ''].filter(Boolean).join(' · ') || undefined,
    }] : []),
    ...(bitDepth != null ? [{
      key: 'legend-bit',
      glyph: 'bit' as const,
      colour: colors.bit,
      label: snapshot?.label || 'Bit / string depth',
      value: metres(bitDepth),
      note: snapshot?.off_bottom_m !== null && snapshot?.off_bottom_m !== undefined
        ? `${metres(snapshot.off_bottom_m)} off bottom`
        : snapshot?.off_bottom_note || undefined,
    }] : []),
    ...(lastStation ? [{
      key: 'legend-last-station',
      glyph: 'station' as const,
      colour: colors.station,
      label: 'Last survey station',
      value: metres(lastStation.md_m),
      note: `${summary.stations} station${summary.stations === 1 ? '' : 's'} recorded`,
    }] : []),
    ...(selectedStation ? [{
      key: 'legend-selected',
      glyph: 'ring' as const,
      colour: colors.selected,
      label: 'Selected station',
      value: metres(selectedStation.md_m),
    }] : []),
    {
      key: 'legend-axis',
      glyph: 'note' as const,
      colour: colors.muted,
      label: 'Axis',
      value: 'measured depth (MD, m), increasing downward',
    },
  ]

  if (!path.sections.length && holeDepth === null && bitDepth == null) {
    return (
      <Alert severity="info" sx={{ fontSize: 12.5 }}>
        No casing seat, hole depth or bit depth is recorded for {path.well_code} ({path.scope}), so a construction
        drawing would be invented. Enter the seats on the report&apos;s Depth tab.
      </Alert>
    )
  }

  return (
    <Box>
      <Drawing
        width={CONSTRUCTION_WIDTH}
        height={height}
        annotations={annotations}
        label={`Well diagram for ${path.well_code}: well construction on measured depth`}
      >
        <defs>
          <pattern id={hatchId} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke={colors.openHole} strokeWidth="1.3" opacity="0.55" />
          </pattern>
        </defs>

        {/* Headings name the axis the drawing uses */}
        <text x={MD_LABEL_X} y={14} textAnchor="end" fontSize={11} fontWeight={700} fill={colors.muted}>MD</text>
        <text x={CASING_CX} y={14} textAnchor="middle" fontSize={12} fontWeight={700} fill={colors.ink}>
          WELL CONSTRUCTION
        </text>
        <text x={CASING_CX} y={28} textAnchor="middle" fontSize={11} fill={colors.muted}>
          measured depth
        </text>

        {/* Measured-depth grid */}
        {mdTicks.map((tick) => (
          <g key={`md-${tick}`}>
            <line
              x1={GRID_LEFT}
              x2={GRID_RIGHT}
              y1={yMd(tick)}
              y2={yMd(tick)}
              stroke={colors.line}
              strokeWidth={0.7}
              strokeDasharray={tick === 0 ? '0' : '2 4'}
            />
            <text x={MD_LABEL_X} y={yMd(tick) + 4} textAnchor="end" fontSize={11} fill={colors.muted}>
              {tickText(tick, mdSpan)}
            </text>
          </g>
        ))}

        {/* Ground line at surface: a short hatched rule across the construction */}
        {inMd(0) && <g opacity={0.8}>
          <line x1={CASING_CX - 48} x2={CASING_CX + 48} y1={yMd(0)} y2={yMd(0)} stroke={colors.muted} strokeWidth={1.5} />
          {[-40, -28, -16, -4, 8, 20, 32].map((dx) => (
            <line key={dx} x1={CASING_CX + dx - 4} x2={CASING_CX + dx + 2} y1={yMd(0)} y2={yMd(0) + 6} stroke={colors.muted} strokeWidth={0.9} />
          ))}
          <text x={CASING_CX + 54} y={yMd(0) - 5} textAnchor="start" fontSize={10.5} fill={colors.muted}>surface</text>
        </g>}

        {/* Casing spine: the construction is drawn about a central axis */}
        <line x1={CASING_CX} x2={CASING_CX} y1={TOP} y2={TOP + plotHeight} stroke={colors.muted} strokeWidth={1} opacity={0.6} />
        {visibleSections.map(({ row, index }) => {
          const colour = colors.casing[index % colors.casing.length]
          const width = sectionWidth(row)
          const top = yMd(row.from_depth_m)
          const bottom = yMd(row.to_depth_m)
          const barHeight = Math.max(1.5, bottom - top)
          return (
            <g key={`${row.casing_label}-${row.from_depth_m}`}>
              <title>{`${row.casing_label} casing: ${row.from_depth_m.toLocaleString()} m MD → ${row.to_depth_m.toLocaleString()} m MD (${row.source}); shoe at ${row.to_depth_m.toLocaleString()} m MD`}</title>
              <rect x={CASING_CX - width / 2} y={top} width={width} height={barHeight} fill={colour} fillOpacity={0.16} stroke={colour} strokeWidth={1.8} />
              <rect x={CASING_CX - width / 2 + 1.4} y={top} width={Math.max(1.5, width * 0.22)} height={barHeight} fill={colour} opacity={0.32} />
              <rect x={CASING_CX + width / 2 - 1.4 - Math.max(1.5, width * 0.22)} y={top} width={Math.max(1.5, width * 0.22)} height={barHeight} fill={colour} opacity={0.32} />
              {/* The shoe, drawn as the standard angled wedge */}
              {inMd(row.to_depth_m) && <path d={`M ${CASING_CX - width / 2} ${bottom} L ${CASING_CX} ${bottom + 6} L ${CASING_CX + width / 2} ${bottom}`} fill="none" stroke={colour} strokeWidth={1.8} />}
            </g>
          )
        })}

        {/* Below the last shoe: open hole only when the record supports it. Two
            thin parallel walls with a hatch — never a casing-coloured pipe, so
            uncased hole cannot read as pipe. */}
        {openHole && openHoleVisible ? (
          <g>
            <title>{`Open hole (uncased) ${openHole.from_depth_m} → ${openHole.to_depth_m} m MD`}</title>
            <rect
              x={CASING_CX - 12}
              y={yMd(openHole.from_depth_m)}
              width={24}
              height={Math.max(1, yMd(openHole.to_depth_m) - yMd(openHole.from_depth_m))}
              fill={`url(#${hatchId})`}
            />
            <line x1={CASING_CX - 12} x2={CASING_CX - 12} y1={yMd(openHole.from_depth_m)} y2={yMd(openHole.to_depth_m)} stroke={colors.openHole} strokeWidth={1.7} />
            <line x1={CASING_CX + 12} x2={CASING_CX + 12} y1={yMd(openHole.from_depth_m)} y2={yMd(openHole.to_depth_m)} stroke={colors.openHole} strokeWidth={1.7} />
            {/* ragged wall ends at the current hole bottom */}
            {inMd(openHole.to_depth_m) && <line x1={CASING_CX - 12} x2={CASING_CX + 12} y1={yMd(openHole.to_depth_m)} y2={yMd(openHole.to_depth_m)} stroke={colors.openHole} strokeWidth={1.2} strokeDasharray="2 2" />}
          </g>
        ) : null}

        {/* Every mark label, stacked apart in its own lane. Drawn before the
            marks so a leader passes behind a mark rather than across it. */}
        <LaneLabels labels={placed} colors={colors} maxText={CONSTRUCTION_WIDTH - LANE_X - 28} />

        {/* Hole depth: the selected report's closing MD. A rule, not pipe. */}
        {holeDepth !== null && inMd(holeDepth) && (
          <g>
            <title>{`Hole depth ${holeDepth.toLocaleString()} m MD (${snapshot?.basis || summary.depth_basis || 'report'})`}</title>
            <line
              x1={RULE_LEFT}
              x2={GRID_RIGHT}
              y1={yMd(holeDepth)}
              y2={yMd(holeDepth)}
              stroke={colors.holeDepth}
              strokeWidth={1.5}
              strokeDasharray="6 3"
            />
          </g>
        )}

        {/* Bit / string: a distinctly shaped triangle at the reported depth, tied
            to the centreline by a tick so its depth reads against the axis. */}
        {bitDepth != null && inMd(bitDepth) && (
          <g>
            <title>{`${snapshot?.label || 'Reported bit / string depth'} ${bitDepth.toLocaleString()} m MD${snapshot?.off_bottom_m !== null && snapshot?.off_bottom_m !== undefined ? `; ${snapshot.off_bottom_m.toLocaleString()} m off bottom` : ''}`}</title>
            <line x1={CASING_CX} x2={BIT_X} y1={yMd(bitDepth)} y2={yMd(bitDepth)} stroke={colors.bit} strokeWidth={1.3} />
            <polygon
              points={`${BIT_X},${yMd(bitDepth) - 6} ${BIT_X},${yMd(bitDepth) + 6} ${BIT_X + 10},${yMd(bitDepth)}`}
              fill={colors.bit}
            />
          </g>
        )}

        {/* Last survey station, on the measured-depth construction */}
        {lastStation && inMd(lastStation.md_m) && (
          <g>
            <title>{`Last survey station ${lastStation.md_m.toLocaleString()} m MD`}</title>
            <line x1={CASING_CX - 7} x2={CASING_CX + 7} y1={yMd(lastStation.md_m)} y2={yMd(lastStation.md_m)} stroke={colors.station} strokeWidth={2.4} />
            <circle cx={CASING_CX} cy={yMd(lastStation.md_m)} r={3.4} fill={colors.station} stroke={colors.paper} strokeWidth={1} />
          </g>
        )}

        {/* Selected survey station */}
        {selectedStation && inMd(selectedStation.md_m) && (
          <g>
            <title>{`Selected station ${selectedStation.md_m.toLocaleString()} m MD`}</title>
            <line x1={CASING_CX - 9} x2={CASING_CX + 9} y1={yMd(selectedStation.md_m)} y2={yMd(selectedStation.md_m)} stroke={colors.selected} strokeWidth={2.4} />
            <circle cx={CASING_CX + 13} cy={yMd(selectedStation.md_m)} r={4.4} fill="none" stroke={colors.selected} strokeWidth={1.8} />
          </g>
        )}

        <text x={CASING_CX} y={TOP + plotHeight + 20} textAnchor="middle" fontSize={11} fill={colors.muted}>
          measured depth (m) ↓
        </text>

        {/* Compact symbol key: shape as well as colour, inside the drawing */}
        <KeyRow
          x={GRID_LEFT}
          y={height - 14}
          colors={colors}
          entries={[
            { key: 'casing', glyph: 'pipe', colour: colors.casing[0], text: 'casing' },
            { key: 'shoe', glyph: 'shoe', colour: colors.casing[0], text: 'shoe' },
            { key: 'open', glyph: 'open', colour: colors.openHole, text: 'open hole' },
            { key: 'hole', glyph: 'rule', colour: colors.holeDepth, text: 'hole depth' },
            { key: 'bit', glyph: 'bit', colour: colors.bit, text: 'bit' },
            { key: 'station', glyph: 'station', colour: colors.station, text: 'station' },
          ]}
        />
      </Drawing>
      <DiagramLegend title="Construction · measured depth" entries={legend} />
      {path.assumption && (
        <Typography variant="caption" display="block" mt={1} color="text.secondary">
          {path.assumption}
        </Typography>
      )}
    </Box>
  )
}

type TrajectoryDiagramProps = {
  path: OpsWellPath
  height?: number
  selectedMd?: number | null
  mdWindow?: DepthWindow
  tvdWindow?: DepthWindow
  annotations?: boolean
  tree?: PathTree | null
}

export function WellTrajectoryDiagram(props: TrajectoryDiagramProps) {
  return hasSeparatedSurveyRuns(props.path) ? <SurveyRunDiagram {...props} /> : <TrajectoryDiagram {...props} />
}

function SurveyRunDiagram({ path, tree, ...props }: TrajectoryDiagramProps) {
  const tracks = surveyTracks(path, tree)
  const [selected, setSelected] = useState('')
  const track = tracks.find(run => run.id === selected) ?? tracks.find(run => run.curve.length) ?? tracks[0]
  if (!track) return null
  const isolated = {
    ...path,
    curve: track.kind === 'actual' ? track.curve : [],
    planned_trajectory: track.kind === 'planned' && path.planned_trajectory ? { ...path.planned_trajectory, curve: track.curve } : null,
    // The API does not attach these well/report marks to a survey run.
    summary: { ...path.summary, current_md_m: null, current_tvd_m: null },
    snapshot: { ...path.snapshot, hole_depth_m: null },
  }
  return <Stack spacing={1}>
    <TextField select size="small" label="Diagram survey run" value={track.id} slotProps={{ select: { native: true } }}
      sx={{ minWidth: 0 }} onChange={event => setSelected(event.target.value)}>
      {tracks.map(run => <option key={run.id} value={run.id}>{run.label}</option>)}
    </TextField>
    <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{track.label} · {track.anchor_basis}</Typography>
    {track.curve.length ? <TrajectoryDiagram {...props} path={isolated} selectedMd={null} />
      : <Typography role="status">No geometry is available for this run.</Typography>}
  </Stack>
}

function TrajectoryDiagram({
  path,
  height = 520,
  selectedMd = null,
  mdWindow,
  tvdWindow,
  annotations = true,
}: {
  path: OpsWellPath
  height?: number
  /** A station chosen in another view, highlighted here on the section. */
  selectedMd?: number | null
  /** The page's measured-depth window: stations outside it are not drawn. */
  mdWindow?: DepthWindow
  /** Axis range on true vertical depth. */
  tvdWindow?: DepthWindow
  /** Hide the in-drawing notes; the legend below still lists every value. */
  annotations?: boolean
}) {
  const { mode } = useColorMode()
  const sectionClip = `well-section-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  const colors = diagramColors(mode)
  const summary = path.summary
  const plan = path.planned_trajectory
  const inMdWindow = (md: number) => (mdWindow?.from == null || md >= mdWindow.from) && (mdWindow?.to == null || md <= mdWindow.to)
  // With a planned curve to compare against, the actual line stops before the
  // first interval the record cannot support.
  const allPlanned = plan?.curve ?? []
  const curve = (allPlanned.length ? usableTrajectory(path.curve) : path.curve).filter((row) => inMdWindow(row.md_m))
  const plannedCurve = allPlanned.filter((row) => inMdWindow(row.md_m))
  const allPoints = [...curve, ...plannedCurve]
  const plotHeight = height - TOP - SECTION_BOTTOM

  const tvdAutoMax = useMemo(() => paddedMax([
    ...curve.map((row) => row.tvd_m),
    ...plannedCurve.map((row) => row.tvd_m),
    // With no survey there is nothing to convert, so the reported TVD sets the
    // scale and the legend says the axis is not a trajectory.
    curve.length ? null : summary.current_tvd_m,
  ]), [curve, plannedCurve, summary.current_tvd_m])

  const tvdMin = tvdWindow?.from ?? Math.min(0, ...allPoints.map((row) => row.tvd_m))
  const tvdMax = Math.max(tvdWindow?.to ?? tvdAutoMax, tvdMin + 0.001)
  const inTvd = (depth: number) => depth >= tvdMin && depth <= tvdMax
  const yTvd = (depth: number) => TOP + ((depth - tvdMin) / (tvdMax - tvdMin)) * plotHeight
  const maxDeparture = Math.max(...allPoints.map((row) => Math.abs(row.vsec_m)), 50) * 1.08
  const hasNegativeDeparture = allPoints.some((row) => row.vsec_m < 0)
  // A one-sided well uses the whole width; a well that crosses the plane is
  // centred so neither side is cropped.
  const sectionCentre = hasNegativeDeparture ? (SECTION_LEFT + SECTION_RIGHT) / 2 : SECTION_LEFT + 16
  const sectionHalf = hasNegativeDeparture ? (SECTION_RIGHT - SECTION_LEFT) / 2 - 16 : SECTION_RIGHT - SECTION_LEFT - 32
  const xSection = (vsec: number) => sectionCentre + (vsec / maxDeparture) * sectionHalf
  const points = (stations: typeof curve) => stations.map((row) => `${xSection(row.vsec_m).toFixed(2)},${yTvd(row.tvd_m).toFixed(2)}`).join(' ')
  const tvdTicks = axisTicks(tvdMin, tvdMax)
  const tvdSpan = tvdMax - tvdMin
  const vsecTicks = axisTicks(hasNegativeDeparture ? -maxDeparture : 0, maxDeparture)
  const lastStation = curve.length ? curve[curve.length - 1] : null
  const selectedStation = selectedMd === null
    ? null
    : curve.find((row) => Math.abs(row.md_m - selectedMd) <= 0.05) ?? null
  const holeDepth = path.snapshot?.hole_depth_m ?? summary.current_md_m
  const holeInsideWindow = mdWindow?.to == null || (holeDepth !== null && holeDepth <= mdWindow.to)
  const unsurveyedToHole = Boolean(path.position?.gap_m !== null && lastStation && holeDepth !== null && holeInsideWindow && holeDepth > lastStation.md_m + 0.5)
  // The "last station" note goes on the side the path did not arrive from, and
  // below the mark when there is no room above it, so it never sits on the line.
  const beforeLast = curve.length > 1 ? curve[curve.length - 2] : null
  const lastX = lastStation ? xSection(lastStation.vsec_m) : 0
  const lastY = lastStation ? yTvd(lastStation.tvd_m) : 0
  const lastLabelOnLeft = lastX > SECTION_RIGHT - 96 || (Boolean(beforeLast && lastStation && beforeLast.vsec_m > lastStation.vsec_m) && lastX > SECTION_LEFT + 96)
  const lastLabelBelow = lastY < TOP + 16

  const legend: LegendEntry[] = [
    ...(curve.length ? [{
      key: 'legend-actual',
      glyph: 'actual' as const,
      colour: colors.actual,
      label: 'Surveyed trajectory',
      value: `${curve.length} station${curve.length === 1 ? '' : 's'} · ${fmtDepth(curve[0].md_m)}–${metres(curve[curve.length - 1].md_m)} MD`,
      note: `TVD ${metres(curve[curve.length - 1].tvd_m)} at the last station`,
    }] : []),
    ...(plannedCurve.length ? [{
      key: 'legend-planned',
      glyph: 'planned' as const,
      colour: colors.planned,
      label: 'Planned trajectory',
      value: `${plannedCurve.length} station${plannedCurve.length === 1 ? '' : 's'} · ${fmtDepth(plannedCurve[0].md_m)}–${metres(plannedCurve[plannedCurve.length - 1].md_m)} MD`,
      note: plan ? `v${plan.version_no} · ${plan.status}` : undefined,
    }] : []),
    ...(lastStation ? [{
      key: 'legend-last-station',
      glyph: 'station' as const,
      colour: colors.actual,
      label: 'Last survey station',
      value: `${metres(lastStation.md_m)} MD · ${metres(lastStation.tvd_m)} TVD`,
      note: `${fmtDepth(lastStation.vsec_m)} m along the section`,
    }] : []),
    ...(selectedStation ? [{
      key: 'legend-selected',
      glyph: 'ring' as const,
      colour: colors.selected,
      label: 'Selected station',
      value: `${metres(selectedStation.md_m)} MD · ${metres(selectedStation.tvd_m)} TVD`,
    }] : []),
    ...(unsurveyedToHole && lastStation && holeDepth !== null ? [{
      key: 'legend-unsurveyed',
      glyph: 'note' as const,
      colour: colors.muted,
      label: 'Unsurveyed below the last station',
      value: `${metres(holeDepth - lastStation.md_m)} of hole has no TVD`,
    }] : []),
    {
      key: 'legend-axis',
      glyph: 'note' as const,
      colour: colors.muted,
      label: 'Axes',
      value: `true vertical depth (TVD, m) downward · projected distance along the ${path.vertical_section_azimuth_deg.toFixed(1)}° vertical-section plane (m)`,
    },
  ]

  if (!curve.length && !plannedCurve.length) {
    return (
      <Alert severity="info" sx={{ fontSize: 12.5 }}>
        {path.curve.length || allPlanned.length
          ? 'No trajectory station falls inside the current measured-depth window, so there is nothing to project here. Widen the window or reset the view.'
          : `No survey stations are recorded for ${path.well_code} (${path.scope}), so there is no path to project. With no survey, no trajectory is drawn.`}
      </Alert>
    )
  }

  return (
    <Box>
      <Drawing
        width={SECTION_WIDTH}
        height={height}
        annotations={annotations}
        label={`Well trajectory for ${path.well_code}: vertical section on true vertical depth`}
      >
        <defs><clipPath id={sectionClip}><rect x={SECTION_LEFT} y={TOP} width={SECTION_RIGHT - SECTION_LEFT} height={plotHeight} /></clipPath></defs>

        {/* Headings name the axis the drawing uses */}
        <text x={SECTION_LEFT - 8} y={14} textAnchor="end" fontSize={11} fontWeight={700} fill={colors.muted}>
          TVD (m)
        </text>
        <text x={(SECTION_LEFT + SECTION_RIGHT) / 2} y={14} textAnchor="middle" fontSize={12} fontWeight={700} fill={colors.ink}>
          VERTICAL SECTION
        </text>
        <text x={(SECTION_LEFT + SECTION_RIGHT) / 2} y={28} textAnchor="middle" fontSize={11} fill={colors.muted}>
          {`true vertical depth · facing ${path.vertical_section_azimuth_deg.toFixed(1)}°`}
        </text>

        {/* True vertical depth grid */}
        {tvdTicks.map((tick) => (
          <g key={`tvd-${tick}`}>
            <line
              x1={SECTION_LEFT}
              x2={SECTION_RIGHT}
              y1={yTvd(tick)}
              y2={yTvd(tick)}
              stroke={colors.line}
              strokeWidth={0.7}
              strokeDasharray={tick === 0 ? '0' : '2 4'}
            />
            <text x={SECTION_LEFT - 8} y={yTvd(tick) + 4} textAnchor="end" fontSize={11} fill={colors.muted}>
              {tickText(tick, tvdSpan)}
            </text>
          </g>
        ))}

        {/* Projected distance along the section */}
        <line x1={SECTION_LEFT} x2={SECTION_RIGHT} y1={TOP + plotHeight} y2={TOP + plotHeight} stroke={colors.muted} strokeWidth={1} />
        {vsecTicks.map((tick) => (
          <g key={`vsec-${tick}`}>
            <line x1={xSection(tick)} x2={xSection(tick)} y1={TOP} y2={TOP + plotHeight} stroke={colors.line} strokeWidth={0.7} strokeDasharray="2 4" />
            <line x1={xSection(tick)} x2={xSection(tick)} y1={TOP + plotHeight} y2={TOP + plotHeight + 4} stroke={colors.muted} strokeWidth={1} />
            <text x={xSection(tick)} y={TOP + plotHeight + 16} textAnchor="middle" fontSize={11} fill={colors.muted}>
              {tickText(tick, maxDeparture * 2)}
            </text>
          </g>
        ))}

        {inTvd(0) && <line x1={SECTION_LEFT} x2={SECTION_RIGHT} y1={yTvd(0)} y2={yTvd(0)} stroke={colors.muted} strokeWidth={1.2} />}

        <g clipPath={`url(#${sectionClip})`}>
          {curve.length > 1 ? (
            <g>
              <title>{`Integrated trajectory from ${curve[0].md_m.toLocaleString()} m to ${curve[curve.length - 1].md_m.toLocaleString()} m MD`}</title>
              <polyline points={points(curve)} fill="none" stroke={colors.actual} strokeWidth={2.8} strokeLinejoin="round" strokeLinecap="round" />
            </g>
          ) : null}

          {plannedCurve.length > 1 ? <polyline points={points(plannedCurve)} fill="none" stroke={colors.planned} strokeWidth={2.6} strokeDasharray="6 4">
            <title>{`Planned survey · v${plan?.version_no} (${plan?.status})`}</title>
          </polyline> : plannedCurve.length === 1 ? <circle cx={xSection(plannedCurve[0].vsec_m)} cy={yTvd(plannedCurve[0].tvd_m)}
            r={3.6} fill="none" stroke={colors.planned} strokeWidth={2} /> : null}

          {/* Every recorded station, so a station is a mark and not only a bend */}
          {curve.map((station) => (
            <circle key={`station-${station.md_m}`} cx={xSection(station.vsec_m)} cy={yTvd(station.tvd_m)} r={2.4} fill={colors.actual}>
              <title>{`${fmtDepth(station.md_m, 2)} m MD · ${fmtDepth(station.tvd_m, 2)} m TVD`}</title>
            </circle>
          ))}
          {lastStation && (
            <circle cx={xSection(lastStation.vsec_m)} cy={yTvd(lastStation.tvd_m)} r={4} fill={colors.actual} stroke={colors.paper} strokeWidth={1.2} />
          )}
          {selectedStation && (
            <circle cx={xSection(selectedStation.vsec_m)} cy={yTvd(selectedStation.tvd_m)} r={6} fill="none" stroke={colors.selected} strokeWidth={2} />
          )}
        </g>

        {lastStation && (
          <text
            className="well-diagram-annotation"
            x={lastLabelOnLeft ? lastX - 9 : lastX + 9}
            y={lastLabelBelow ? lastY + 16 : lastY - 7}
            textAnchor={lastLabelOnLeft ? 'end' : 'start'}
            fontSize={11}
            fill={colors.ink}
          >
            last station
          </text>
        )}

        {/* Unsurveyed depth is an annotation, never a continuation of the line */}
        {unsurveyedToHole && lastStation && holeDepth !== null && (
          <text className="well-diagram-annotation" x={(SECTION_LEFT + SECTION_RIGHT) / 2} y={TOP + plotHeight + 46} textAnchor="middle" fontSize={11} fill={colors.ink}>
            {`unsurveyed below ${fmtDepth(lastStation.md_m, 2)} m MD — no TVD for the remaining ${fmtDepth(holeDepth - lastStation.md_m, 2)} m`}
          </text>
        )}

        <text x={(SECTION_LEFT + SECTION_RIGHT) / 2} y={TOP + plotHeight + 31} textAnchor="middle" fontSize={11} fill={colors.muted}>
          projected distance along the section (m) · TVD (m) ↓
        </text>

        {/* Compact symbol key: shape as well as colour, inside the drawing */}
        <KeyRow
          x={SECTION_LEFT}
          y={height - 14}
          colors={colors}
          entries={[
            { key: 'actual', glyph: 'actual', colour: colors.actual, text: 'surveyed' },
            { key: 'planned', glyph: 'planned', colour: colors.planned, text: 'planned' },
            { key: 'station', glyph: 'station', colour: colors.actual, text: 'station' },
            { key: 'selected', glyph: 'ring', colour: colors.selected, text: 'selected' },
          ]}
        />
      </Drawing>
      <DiagramLegend title="Trajectory · true vertical depth" entries={legend} />
      {path.planned_trajectory?.curve.length ? (
        <Typography variant="caption" display="block" mt={1} color="text.secondary">
          {path.comparison_basis}
        </Typography>
      ) : null}
    </Box>
  )
}
