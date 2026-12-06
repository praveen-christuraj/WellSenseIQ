import type { ReactNode } from 'react'
import { Box, Paper, Typography } from '@mui/material'
import { chartPalette, surface } from '../../designSystem'
import { useColorMode } from '../../context/ThemeContext'

export type StatTone = 'default' | 'positive' | 'warning' | 'error' | 'info'

const TONE_COLOUR: Record<StatTone, string> = {
  default: 'text.primary',
  positive: 'success.main',
  warning: 'warning.main',
  error: 'error.main',
  info: 'primary.main',
}
const TONE_ICON_SURFACE: Record<StatTone, { background: string; foreground: string }> = {
  default: { background: 'primary.light', foreground: 'primary.main' },
  positive: { background: 'success.light', foreground: 'success.main' },
  warning: { background: 'warning.light', foreground: 'warning.main' },
  error: { background: 'error.light', foreground: 'error.main' },
  info: { background: 'info.light', foreground: 'info.main' },
}

/**
 * A single measured figure. Used for KPI strips and module summaries.
 *
 * The value is the loudest element, the label says what it is and the hint says
 * how to read it (source, denominator, comparison). Never use a stat card for a
 * figure whose provenance the reader cannot recover from the hint or a tooltip.
 */
export function StatCard({ label, value, hint, icon, tone = 'default', onClick, title, badge, share }: {
  label: string
  value: ReactNode
  hint?: ReactNode
  icon?: ReactNode
  tone?: StatTone
  onClick?: () => void
  title?: string
  badge?: ReactNode
  /**
   * Share of a whole, 0–100. Draws a 3px rule under the value — the second channel
   * for how much of the allowance a figure represents. Omit it where a share would
   * be meaningless (a count of wells, a set of hours): a bar that always reads 0 or
   * 100 is decoration.
   */
  share?: number
}) {
  const { mode } = useColorMode()
  const s = surface(mode)
  const palette = chartPalette(mode)
  // The spine is the only colour a resting card carries: a severity rule, drawn in
  // the tone's *ink* so it clears AA against the card and never becomes a stripe.
  const spine = tone === 'default' ? s.dividerStrong : tone === 'info' ? s.focus : TONE_COLOUR[tone]
  return <Paper
    variant="outlined"
    className="stat-card"
    onClick={onClick}
    role={onClick ? 'button' : undefined}
    tabIndex={onClick ? 0 : undefined}
    onKeyDown={onClick ? event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onClick() } } : undefined}
    title={title}
    sx={{
      minWidth: 0,
      cursor: onClick ? 'pointer' : 'default',
      '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main', outlineOffset: 2 },
      ...(tone !== 'default' ? { '&::before': { content: '""', position: 'absolute', left: 0, top: 10, bottom: 10, width: 3, borderRadius: '0 2px 2px 0', bgcolor: spine, pointerEvents: 'none' } } : {}),
    }}
  >
    <Box display="flex" alignItems="flex-start" justifyContent="space-between" gap={1}>
      <Typography className="stat-label" sx={{ color: 'text.secondary', fontSize: 11.5, fontWeight: 700, letterSpacing: '.08em', textTransform: 'uppercase', lineHeight: 1.35 }}>
        {label}
      </Typography>
      {icon ? <Box className="stat-icon" aria-hidden="true" sx={{ bgcolor: TONE_ICON_SURFACE[tone].background, color: TONE_ICON_SURFACE[tone].foreground }}>{icon}</Box> : null}
    </Box>
    <Typography className="stat-value" sx={{ color: 'text.primary', overflowWrap: 'anywhere' }}>{value}</Typography>
    {share ? <Box aria-hidden="true" sx={{ mt: 1, height: 3, borderRadius: 2, bgcolor: s.divider, overflow: 'hidden' }}>
      <Box sx={{ width: `${Math.min(100, Math.max(0, share))}%`, height: '100%', borderRadius: 2, bgcolor: palette.planned }}/>
    </Box> : null}
    {hint ? <Typography className="stat-hint">{hint}</Typography> : null}
    {badge ? <Box sx={{ mt: 1 }}>{badge}</Box> : null}
  </Paper>
}
