import { Chip } from '@mui/material'

const ALLOC_STYLE: Record<string, { bg: string; color: string; border: string; label: string }> = {
  PT: { bg: 'var(--ops-cyan-soft)', color: 'var(--ops-cyan)', border: 'var(--ops-cyan)', label: 'PT · Productive' },
  SP: { bg: 'var(--ops-amber-soft)', color: 'var(--ops-amber)', border: 'var(--ops-amber)', label: 'SP · Slow Progress' },
  NPT: { bg: 'var(--ops-crimson-soft)', color: 'var(--ops-crimson)', border: 'var(--ops-crimson)', label: 'NPT · Non-Productive' },
  UPA: { bg: 'var(--ops-violet-soft)', color: 'var(--ops-violet)', border: 'var(--ops-violet)', label: 'UPA · Unplanned' },
}

export function OpsAllocationBadge({ allocation, compact = true }: { allocation: string; compact?: boolean }) {
  const key = (allocation || 'PT').toUpperCase()
  const style = ALLOC_STYLE[key] ?? {
    bg: 'var(--ops-surface-3)',
    color: 'var(--ops-text-secondary)',
    border: 'var(--ops-border-strong)',
    label: key,
  }
  return (
    <Chip
      size="small"
      label={compact ? key : style.label}
      sx={{
        bgcolor: style.bg,
        color: style.color,
        border: `1px solid ${style.border}`,
        fontWeight: 800,
        fontSize: 11.5,
        height: 22,
      }}
    />
  )
}

const STATUS_STYLE: Record<string, { bg: string; color: string; border: string }> = {
  approved: { bg: 'var(--ops-emerald-soft)', color: 'var(--ops-emerald)', border: 'var(--ops-emerald)' },
  active: { bg: 'var(--ops-emerald-soft)', color: 'var(--ops-emerald)', border: 'var(--ops-emerald)' },
  complete: { bg: 'var(--ops-emerald-soft)', color: 'var(--ops-emerald)', border: 'var(--ops-emerald)' },
  submitted: { bg: 'var(--ops-cyan-soft)', color: 'var(--ops-cyan)', border: 'var(--ops-cyan)' },
  draft: { bg: 'var(--ops-surface-3)', color: 'var(--ops-text-secondary)', border: 'var(--ops-border-strong)' },
  pending_review: { bg: 'var(--ops-amber-soft)', color: 'var(--ops-amber)', border: 'var(--ops-amber)' },
  reopened: { bg: 'var(--ops-amber-soft)', color: 'var(--ops-amber)', border: 'var(--ops-amber)' },
  rejected: { bg: 'var(--ops-crimson-soft)', color: 'var(--ops-crimson)', border: 'var(--ops-crimson)' },
  superseded: { bg: 'var(--ops-surface-3)', color: 'var(--ops-text-muted)', border: 'var(--ops-border)' },
}

export function OpsStatusBadge({ status, label }: { status: string; label?: string }) {
  const key = (status || '').toLowerCase()
  const st = STATUS_STYLE[key] ?? STATUS_STYLE.draft
  return (
    <Chip
      size="small"
      label={label || status.replace(/_/g, ' ')}
      sx={{
        bgcolor: st.bg,
        color: st.color,
        border: `1px solid ${st.border}`,
        fontWeight: 700,
        fontSize: 11.5,
        height: 22,
        textTransform: 'capitalize',
      }}
    />
  )
}
