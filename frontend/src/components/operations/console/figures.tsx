/**
 * Operations console figures — the number vocabulary of the workbench.
 *
 * Every hour, day, depth and percentage on a console page renders through one
 * of these so the tabular mono face, the sign convention (+ lead / − lag) and
 * the trailing unit can never drift between pages (plan §5.2).
 */
import type { ReactNode } from 'react'
import { Box, Typography } from '@mui/material'

const mono = { fontFamily: 'var(--wcp-font-mono)', fontVariantNumeric: 'tabular-nums' } as const

/** Signed figure with an explicit unit: `+1.250 h`, `−0.375 d`. The sign is never implied. */
export function Figure({
  value,
  unit,
  signed = true,
  size = 9.6,
  tone,
}: {
  value: string | number | null | undefined
  unit?: string
  signed?: boolean
  size?: number
  tone?: 'ahead' | 'behind' | 'on' | 'muted'
}) {
  if (value === null || value === undefined || value === '') {
    return <Typography component="span" sx={{ ...mono, fontSize: size, color: 'text.disabled' }}>—</Typography>
  }
  const numeric = typeof value === 'number' ? value : Number(value)
  const known = Number.isFinite(numeric)
  const text = signed && known
    ? `${numeric > 0 ? '+' : numeric < 0 ? '−' : ''}${Math.abs(numeric).toFixed(3)}`
    : known
      ? numeric.toFixed(3)
      : String(value)
  const colour =
    tone === 'ahead' ? 'success.main'
    : tone === 'behind' ? 'error.main'
    : tone === 'muted' ? 'text.secondary'
    : known
      ? numeric > 0 ? 'success.main' : numeric < 0 ? 'error.main' : 'text.primary'
      : 'text.primary'
  return (
    <Box component="span" sx={{ ...mono, fontSize: size, color: colour, whiteSpace: 'nowrap' }}>
      {text}{unit ? ` ${unit}` : ''}
    </Box>
  )
}

/** Plain unsigned figure with unit: `8.000 h`, `23.750 / 24.000`. */
export function AmountFigure({
  value,
  unit,
  size = 9.6,
  muted = false,
}: {
  value: string | number | null | undefined
  unit?: string
  size?: number
  muted?: boolean
}) {
  const numeric = typeof value === 'number' ? value : Number(value ?? NaN)
  const text = Number.isFinite(numeric) ? numeric.toFixed(3) : '—'
  return (
    <Box component="span" sx={{ ...mono, fontSize: size, color: muted ? 'text.secondary' : 'text.primary', whiteSpace: 'nowrap' }}>
      {text}{unit ? ` ${unit}` : ''}
    </Box>
  )
}

/** Section eyebrow: 8.8 / 700 uppercase, never a page title. */
export function Eyebrow({ children, sx }: { children: ReactNode; sx?: object }) {
  return (
    <Typography
      component="div"
      sx={{
        fontSize: 'var(--wcp-ops-eyebrow)', fontWeight: 700, letterSpacing: '1.1px',
        textTransform: 'uppercase', color: 'text.secondary', lineHeight: 1.3, ...sx,
      }}
    >
      {children}
    </Typography>
  )
}

/** Hairline divider that sits on the panel rather than the page canvas. */
export function Hairline({ sx }: { sx?: object }) {
  return <Box sx={{ borderTop: '1px solid', borderColor: 'divider', ...sx }} aria-hidden="true" />
}
