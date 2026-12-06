/**
 * Budget / spend bar — the one piece of chrome that shows a sequence's budget.
 *
 * The bar always draws the same three layers on a track sized to the larger of
 * plan and logged: brass = logged inside plan, red = over plan, petrol = this
 * line's proposed share. A skipped sequence draws the hatch, never a fill
 * (plan §5.2; figures 12/13/14/17).
 */
import { Box, Tooltip } from '@mui/material'

export function BudgetBar({
  planned,
  logged,
  thisLine,
  released = false,
  height = 8,
  title,
}: {
  /** Planned hours — the track's nominal size. */
  planned: number | null | undefined
  /** Logged hours — brass inside plan, red beyond it. */
  logged: number | null | undefined
  /** Hours in flight (this line / this selection) — petrol segment appended to logged. */
  thisLine?: number | null
  /** Skipped: draw the hatch and no fill. */
  released?: boolean
  height?: number
  title?: string
}) {
  const plan = Math.max(0, Number(planned ?? 0))
  const done = Math.max(0, Number(logged ?? 0))
  const line = Math.max(0, Number(thisLine ?? 0))
  // The track is the larger of plan and (logged + line); an empty programme
  // renders an empty track, never NaN.
  const span = Math.max(plan, done + line, 0.001)
  const fill = Math.min(done, plan) / span
  const over = Math.max(0, done - plan) / span
  const lineShare = Math.min(line, span) / span
  const pct = (part: number) => `${(part * 100).toFixed(2)}%`

  const bar = (
    <Box
      role="img"
      aria-label={
        title ??
        (released
          ? 'Skipped — hours released to the curve'
          : `Logged ${done.toFixed(3)} h of ${plan.toFixed(3)} h planned` +
            (line ? ` · this line ${line.toFixed(3)} h` : ''))
      }
      sx={{
        position: 'relative', width: '100%', height, borderRadius: 999,
        overflow: 'hidden', background: 'var(--wcp-ops-spend-track)',
      }}
    >
      {released ? (
        <Box className="ops-skip-hatch" sx={{ position: 'absolute', inset: 0 }} />
      ) : (
        <>
          {fill > 0 && (
            <Box className="ops-spend-logged" sx={{ position: 'absolute', left: 0, top: 0, bottom: 0, width: pct(fill) }} />
          )}
          {over > 0 && (
            <Box
              className="ops-spend-over"
              sx={{ position: 'absolute', top: 0, bottom: 0, left: pct(fill), width: pct(over) }}
            />
          )}
          {lineShare > 0 && (
            <Box
              className="ops-spend-line"
              sx={{ position: 'absolute', top: 0, bottom: 0, left: pct(Math.min(done, span) / span), width: pct(lineShare) }}
            />
          )}
        </>
      )}
    </Box>
  )
  return title ? <Tooltip title={title} placement="top">{bar}</Tooltip> : bar
}

/** The small caption printed under a spend bar: `88% logged`, `12% over`. */
export function SpendCaption({
  planned,
  logged,
  align = 'right',
}: {
  planned: number | null | undefined
  logged: number | null | undefined
  align?: 'left' | 'right'
}) {
  const plan = Number(planned ?? 0)
  const done = Number(logged ?? 0)
  const text =
    plan <= 0
      ? done > 0 ? 'logged · no plan' : 'not started'
      : done > plan
        ? `${((done / plan - 1) * 100).toFixed(0)}% over plan`
        : `${Math.min(999, (done / plan) * 100).toFixed(0)}% logged`
  return (
    <Box
      component="span"
      sx={{
        fontSize: 10.5, color: done > plan && plan > 0 ? 'error.main' : 'text.secondary',
        fontFamily: 'var(--wcp-font-mono)', fontVariantNumeric: 'tabular-nums',
        display: 'block', textAlign: align,
      }}
    >
      {text}
    </Box>
  )
}
