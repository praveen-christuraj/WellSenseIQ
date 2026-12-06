import { useMemo } from 'react'
import { Box, Stack, Tooltip, Typography } from '@mui/material'
import type { OpsBlock } from '../../../lib/operations'
import { formatWatClock, formatWatInterval, parseInstant } from '../../../lib/time'

type Segment = {
  key: string
  kind: 'block' | 'gap'
  startMs: number
  endMs: number
  leftPct: number
  widthPct: number
  allocation: string
  block?: OpsBlock
  label: string
}

const ALLOC_COLOR: Record<string, string> = {
  PT: 'var(--ops-cyan)',
  SP: 'var(--ops-amber)',
  NPT: 'var(--ops-crimson)',
  UPA: 'var(--ops-violet)',
}

/**
 * Interactive proportional 24-hour WAT Tour Timeline Strip.
 * Plots every logged block across its true WAT window (`06:00 → 06:00 WAT`)
 * and renders clickable hatched Gap segments wherever hours remain unlogged.
 */
export function TourTimelineBar({
  blocks,
  periodStart,
  periodEnd,
  reportDate,
  dayBoundaryHour = 6,
  selectedBlockId,
  onSelectBlock,
  onSelectGap,
}: {
  blocks: OpsBlock[]
  periodStart?: string | null
  periodEnd?: string | null
  reportDate?: string | null
  dayBoundaryHour?: number
  selectedBlockId?: string | null
  onSelectBlock?: (block: OpsBlock) => void
  onSelectGap?: (startIso: string, endIso: string) => void
}) {
  const { windowStart, windowEnd, segments, ticks, totalLoggedHours, totalGapHours } = useMemo(() => {
    let start = parseInstant(periodStart)
    let end = parseInstant(periodEnd)

    if ((!start || !end) && reportDate && /^\d{4}-\d{2}-\d{2}$/.test(reportDate)) {
      const hh = String(Math.max(0, Math.min(23, dayBoundaryHour))).padStart(2, '0')
      start = parseInstant(`${reportDate}T${hh}:00:00+01:00`)
      if (start) end = new Date(start.getTime() + 86_400_000)
    }

    const parsedBlocks = blocks
      .map((b) => {
        const bs = parseInstant(b.started_at)?.getTime() ?? null
        const be = parseInstant(b.ended_at)?.getTime() ?? null
        return bs !== null && be !== null && be > bs ? { block: b, startMs: bs, endMs: be } : null
      })
      .filter((x): x is { block: OpsBlock; startMs: number; endMs: number } => x !== null)
      .sort((a, b) => a.startMs - b.startMs)

    if (!start || !end) {
      if (parsedBlocks.length > 0) {
        start = new Date(parsedBlocks[0].startMs)
        end = new Date(Math.max(parsedBlocks[0].startMs + 86_400_000, parsedBlocks[parsedBlocks.length - 1].endMs))
      } else {
        const now = new Date()
        start = now
        end = new Date(now.getTime() + 86_400_000)
      }
    }

    const ws = start.getTime()
    const we = Math.max(ws + 3_600_000, end.getTime())
    const span = we - ws

    const out: Segment[] = []
    let cursor = ws
    let loggedMs = 0
    let gapMs = 0

    for (const item of parsedBlocks) {
      const s = Math.max(ws, Math.min(we, item.startMs))
      const e = Math.max(s, Math.min(we, item.endMs))
      if (s > cursor + 60_000) {
        const gStart = cursor
        const gEnd = s
        gapMs += gEnd - gStart
        const iv = formatWatInterval(new Date(gStart).toISOString(), new Date(gEnd).toISOString())
        out.push({
          key: `gap-${gStart}`,
          kind: 'gap',
          startMs: gStart,
          endMs: gEnd,
          leftPct: ((gStart - ws) / span) * 100,
          widthPct: ((gEnd - gStart) / span) * 100,
          allocation: 'GAP',
          label: `Unlogged gap · ${iv.fullLabel} (${iv.hoursLabel})`,
        })
      }
      if (e > s) {
        loggedMs += e - s
        const iv = formatWatInterval(item.block.started_at, item.block.ended_at, item.block.duration_minutes)
        out.push({
          key: item.block.id,
          kind: 'block',
          startMs: s,
          endMs: e,
          leftPct: ((s - ws) / span) * 100,
          widthPct: ((e - s) / span) * 100,
          allocation: item.block.allocation || 'PT',
          block: item.block,
          label: `#${item.block.sequence_no ?? ''} ${item.block.activity_label || item.block.operation_name || item.block.narrative || 'Activity'} · ${iv.fullLabel} (${iv.hoursLabel})`,
        })
      }
      if (e > cursor) cursor = e
    }

    if (cursor + 60_000 < we) {
      gapMs += we - cursor
      const iv = formatWatInterval(new Date(cursor).toISOString(), new Date(we).toISOString())
      out.push({
        key: `gap-tail-${cursor}`,
        kind: 'gap',
        startMs: cursor,
        endMs: we,
        leftPct: ((cursor - ws) / span) * 100,
        widthPct: ((we - cursor) / span) * 100,
        allocation: 'GAP',
        label: `Unlogged gap · ${iv.fullLabel} (${iv.hoursLabel})`,
      })
    }

    const quarterTicks = [0, 0.25, 0.5, 0.75, 1].map((frac) => ({
      pct: frac * 100,
      label: formatWatClock(new Date(ws + span * frac)),
    }))

    return {
      windowStart: ws,
      windowEnd: we,
      segments: out,
      ticks: quarterTicks,
      totalLoggedHours: loggedMs / 3_600_000,
      totalGapHours: gapMs / 3_600_000,
    }
  }, [blocks, periodStart, periodEnd, reportDate, dayBoundaryHour])

  const spanHours = ((windowEnd - windowStart) / 3_600_000).toFixed(1)

  return (
    <Box
      sx={{
        p: 1.5,
        borderRadius: '8px',
        bgcolor: 'var(--ops-surface-1)',
        border: '1px solid var(--ops-border)',
      }}
    >
      <Box display="flex" alignItems="center" justifyContent="space-between" flexWrap="wrap" gap={1} mb={1}>
        <Stack direction="row" spacing={1.25} alignItems="center" flexWrap="wrap" useFlexGap>
          <Typography className="ops2-eyebrow">24h Tour Telemetry ({spanHours} h WAT)</Typography>
          <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700, color: 'var(--ops-text)' }}>
            Logged {totalLoggedHours.toFixed(2)} h
          </Typography>
          {totalGapHours > 0.02 ? (
            <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700, color: 'var(--ops-crimson)' }}>
              Gap {totalGapHours.toFixed(2)} h
            </Typography>
          ) : (
            <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700, color: 'var(--ops-emerald)' }}>
              Tour closed · 0.00 h gap
            </Typography>
          )}
        </Stack>

        <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap>
          {[
            { label: 'PT', color: 'var(--ops-cyan)' },
            { label: 'SP', color: 'var(--ops-amber)' },
            { label: 'NPT', color: 'var(--ops-crimson)' },
            { label: 'UPA', color: 'var(--ops-violet)' },
          ].map((item) => (
            <Stack key={item.label} direction="row" spacing={0.5} alignItems="center">
              <Box sx={{ width: 9, height: 9, borderRadius: '2px', bgcolor: item.color }} />
              <Typography sx={{ fontSize: 11.5, fontWeight: 700, color: 'var(--ops-text-secondary)' }}>
                {item.label}
              </Typography>
            </Stack>
          ))}
          <Stack direction="row" spacing={0.5} alignItems="center">
            <Box
              sx={{
                width: 11,
                height: 9,
                borderRadius: '2px',
                border: '1px dashed var(--ops-crimson)',
                background: 'var(--ops-gap-hatch)',
              }}
            />
            <Typography sx={{ fontSize: 11.5, fontWeight: 700, color: 'var(--ops-text-secondary)' }}>
              Gap
            </Typography>
          </Stack>
        </Stack>
      </Box>

      {/* Track */}
      <Box
        sx={{
          position: 'relative',
          height: 30,
          borderRadius: '6px',
          overflow: 'hidden',
          bgcolor: 'var(--ops-surface-3)',
          border: '1px solid var(--ops-border)',
        }}
      >
        {segments.map((seg) => {
          const isSelected = seg.block && seg.block.id === selectedBlockId
          return (
            <Tooltip key={seg.key} title={seg.label} arrow>
              <Box
                onClick={() => {
                  if (seg.kind === 'block' && seg.block) onSelectBlock?.(seg.block)
                  if (seg.kind === 'gap') {
                    onSelectGap?.(new Date(seg.startMs).toISOString(), new Date(seg.endMs).toISOString())
                  }
                }}
                sx={{
                  position: 'absolute',
                  top: 0,
                  bottom: 0,
                  left: `${seg.leftPct}%`,
                  width: `${Math.max(seg.widthPct, 0.7)}%`,
                  cursor: (seg.kind === 'block' && onSelectBlock) || (seg.kind === 'gap' && onSelectGap) ? 'pointer' : 'default',
                  bgcolor: seg.kind === 'block' ? ALLOC_COLOR[seg.allocation] ?? 'var(--ops-cyan)' : undefined,
                  background: seg.kind === 'gap' ? 'var(--ops-gap-hatch)' : undefined,
                  borderRight: '1px solid var(--ops-canvas)',
                  outline: isSelected ? '2px solid var(--ops-text)' : 'none',
                  outlineOffset: -2,
                  opacity: selectedBlockId && seg.block && !isSelected ? 0.68 : 0.94,
                  transition: 'opacity 120ms ease',
                  '&:hover': { opacity: 1 },
                }}
              />
            </Tooltip>
          )
        })}
      </Box>

      {/* WAT Tick Labels */}
      <Box display="flex" justifyContent="space-between" mt={0.65}>
        {ticks.map((t, idx) => (
          <Typography
            key={`${t.label}-${idx}`}
            className="ops2-mono"
            sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)' }}
          >
            {t.label}
          </Typography>
        ))}
      </Box>
    </Box>
  )
}
