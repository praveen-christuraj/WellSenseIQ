/**
 * Question-shaped KPI card for the command centre (figure 11).
 *
 * The label is the question's own name ("Sequence outcome", "Schedule position"),
 * the figure carries its unit and its comparison in words, and the foot line
 * says how many sequences the answer covers. Sparkline is decorative support,
 * never the answer.
 */
import type { ReactNode } from 'react'
import { Box, Chip, Paper, Typography } from '@mui/material'
import { Eyebrow } from './figures'

export type KpiTone = 'neutral' | 'success' | 'warning' | 'error' | 'info'

const TONE_TEXT: Record<KpiTone, string> = {
  neutral: 'text.primary',
  success: 'success.main',
  warning: 'warning.main',
  error: 'error.main',
  info: 'primary.main',
}

function Sparkline({ points, tone }: { points: number[]; tone: KpiTone }) {
  if (points.length < 2) return null
  const width = 96,
    height = 30,
    min = Math.min(...points),
    max = Math.max(...points),
    span = max - min || 1
  const coords = points
    .map((value, index) => {
      const x = (index / (points.length - 1)) * (width - 4) + 2
      const y = height - 3 - ((value - min) / span) * (height - 8)
      return `${x.toFixed(1)},${y.toFixed(1)}`
    })
    .join(' ')
  const stroke =
    tone === 'success' ? 'var(--wcp-success, #1B6B46)'
    : tone === 'error' ? 'var(--wcp-error, #A3211A)'
    : 'var(--wcp-primary, #0F5C64)'
  return (
    <Box component="svg" viewBox={`0 0 ${width} ${height}`} width={width} height={height} aria-hidden="true" sx={{ flexShrink: 0, opacity: 0.9 }}>
      <polyline points={coords} fill="none" stroke={stroke} strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" />
    </Box>
  )
}

export function KpiCard({
  label,
  value,
  unit,
  caption,
  tone = 'neutral',
  spark,
  foot,
  onClick,
}: {
  label: string
  value: string
  unit?: string
  /** The comparison in words, e.g. `+0.052 d · lead` rendered as a chip. */
  caption?: ReactNode
  tone?: KpiTone
  spark?: number[]
  /** Bottom-right note, e.g. `7 of 118 finished`. */
  foot?: ReactNode
  onClick?: () => void
}) {
  return (
    <Paper
      variant="outlined"
      tabIndex={onClick ? 0 : undefined}
      role={onClick ? 'button' : undefined}
      onClick={onClick}
      onKeyDown={onClick ? (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); onClick() } } : undefined}
      sx={{
        p: '10px 14px 8px', display: 'flex', flexDirection: 'column', gap: 0.25, minWidth: 0,
        cursor: onClick ? 'pointer' : 'default',
        transition: 'border-color 120ms, box-shadow 120ms',
        '&:hover': onClick ? { borderColor: 'primary.main' } : undefined,
      }}
    >
      <Eyebrow>{label}</Eyebrow>
      <Box display="flex" alignItems="flex-end" justifyContent="space-between" gap={1} mt={0.25}>
        <Box display="flex" alignItems="baseline" gap={0.75} minWidth={0}>
          <Typography
            component="span"
            sx={{
              fontSize: 'var(--wcp-ops-kpi)', fontWeight: 800, letterSpacing: '-0.02em',
              lineHeight: 1.05, color: TONE_TEXT[tone], fontVariantNumeric: 'tabular-nums',
            }}
          >
            {value}
          </Typography>
          {unit && <Typography component="span" sx={{ fontSize: 11, fontWeight: 700, color: 'text.secondary' }}>{unit}</Typography>}
        </Box>
        {spark && <Sparkline points={spark} tone={tone} />}
      </Box>
      <Box display="flex" alignItems="center" justifyContent="space-between" gap={1} mt={0.25} minHeight={20}>
        <Box sx={{ minWidth: 0 }}>{caption}</Box>
        {foot && <Box sx={{ fontSize: 8.8, color: 'text.secondary', whiteSpace: 'nowrap' }}>{foot}</Box>}
      </Box>
    </Paper>
  )
}

/** The small print chip under a KPI figure: `+0.052 d · lead`. */
export function KpiDelta({ children, tone }: { children: ReactNode; tone: 'ahead' | 'behind' | 'on' | 'neutral' }) {
  const palette =
    tone === 'ahead' ? { bg: 'var(--wcp-tone-success-bg)', fg: 'var(--wcp-tone-success-fg)', border: 'var(--wcp-tone-success-border)' }
    : tone === 'behind' ? { bg: 'var(--wcp-tone-error-bg)', fg: 'var(--wcp-tone-error-fg)', border: 'var(--wcp-tone-error-border)' }
    : tone === 'on' ? { bg: 'var(--wcp-tone-neutral-bg)', fg: 'var(--wcp-tone-neutral-fg)', border: 'var(--wcp-tone-neutral-border)' }
    : { bg: 'var(--wcp-tone-info-bg)', fg: 'var(--wcp-tone-info-fg)', border: 'var(--wcp-tone-info-border)' }
  return (
    <Chip
      size="small"
      label={children}
      sx={{
        height: 18, fontSize: 8.6, fontWeight: 700, borderRadius: '4px',
        background: palette.bg, color: palette.fg, border: `1px solid ${palette.border}`,
        '& .MuiChip-label': { px: 0.75 },
      }}
    />
  )
}
