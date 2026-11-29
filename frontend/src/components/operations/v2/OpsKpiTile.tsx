import type { ReactNode } from 'react'
import { Box, Typography } from '@mui/material'

export type OpsAccent = 'cyan' | 'amber' | 'emerald' | 'crimson' | 'violet' | 'neutral'

const ACCENT_MAP: Record<OpsAccent, string> = {
  cyan: 'var(--ops-cyan)',
  amber: 'var(--ops-amber)',
  emerald: 'var(--ops-emerald)',
  crimson: 'var(--ops-crimson)',
  violet: 'var(--ops-violet)',
  neutral: 'var(--ops-border-strong)',
}

const SOFT_MAP: Record<OpsAccent, string> = {
  cyan: 'var(--ops-cyan-soft)',
  amber: 'var(--ops-amber-soft)',
  emerald: 'var(--ops-emerald-soft)',
  crimson: 'var(--ops-crimson-soft)',
  violet: 'var(--ops-violet-soft)',
  neutral: 'var(--ops-surface-3)',
}

export function OpsKpiTile({
  label,
  value,
  unit,
  detail,
  badge,
  accent = 'neutral',
  sparkValues,
  onClick,
}: {
  label: ReactNode
  value: ReactNode
  unit?: ReactNode
  detail?: ReactNode
  badge?: ReactNode
  accent?: OpsAccent
  sparkValues?: number[]
  onClick?: () => void
}) {
  const accentColor = ACCENT_MAP[accent]
  const softBg = SOFT_MAP[accent]

  const sparkPath = (() => {
    if (!sparkValues || sparkValues.length < 2) return null
    const min = Math.min(...sparkValues)
    const max = Math.max(...sparkValues)
    const span = max - min || 1
    const width = 92
    const height = 26
    return sparkValues
      .map((v, i) => {
        const x = (i / (sparkValues.length - 1)) * width
        const y = height - ((v - min) / span) * (height - 4) - 2
        return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`
      })
      .join(' ')
  })()

  return (
    <Box
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={
        onClick
          ? (e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                onClick()
              }
            }
          : undefined
      }
      sx={{
        position: 'relative',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'space-between',
        gap: 0.75,
        p: 1.75,
        borderRadius: '8px',
        bgcolor: 'var(--ops-surface-1)',
        border: '1px solid var(--ops-border)',
        borderTop: `3px solid ${accentColor}`,
        minWidth: 0,
        cursor: onClick ? 'pointer' : 'default',
        transition: 'border-color 140ms ease, background-color 140ms ease',
        '&:hover': onClick ? { bgcolor: 'var(--ops-hover)', borderColor: accentColor } : undefined,
      }}
    >
      <Box display="flex" alignItems="center" justifyContent="space-between" gap={1}>
        <Typography className="ops2-eyebrow" sx={{ color: 'var(--ops-text-secondary)' }}>
          {label}
        </Typography>
        {badge && (
          <Box
            sx={{
              px: 0.8,
              py: 0.2,
              borderRadius: '4px',
              bgcolor: softBg,
              color: accent === 'neutral' ? 'var(--ops-text-secondary)' : accentColor,
              fontSize: 11.5,
              fontWeight: 700,
              whiteSpace: 'nowrap',
            }}
          >
            {badge}
          </Box>
        )}
      </Box>

      <Box display="flex" alignItems="flex-end" justifyContent="space-between" gap={1.5}>
        <Box display="flex" alignItems="baseline" gap={0.65} minWidth={0}>
          <Typography
            className="ops2-mono"
            sx={{
              fontSize: { xs: 22, sm: 25 },
              fontWeight: 800,
              letterSpacing: '-0.02em',
              lineHeight: 1.15,
              color: 'var(--ops-text)',
            }}
          >
            {value}
          </Typography>
          {unit && (
            <Typography sx={{ fontSize: 12.5, fontWeight: 600, color: 'var(--ops-text-muted)' }}>
              {unit}
            </Typography>
          )}
        </Box>
        {sparkPath && (
          <svg width="92" height="26" viewBox="0 0 92 26" aria-hidden="true" style={{ flexShrink: 0 }}>
            <path d={sparkPath} fill="none" stroke={accentColor} strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        )}
      </Box>

      {detail && (
        <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)', lineHeight: 1.35 }}>
          {detail}
        </Typography>
      )}
    </Box>
  )
}
