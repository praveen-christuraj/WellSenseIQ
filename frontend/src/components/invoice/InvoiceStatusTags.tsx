import { Stack, Typography } from '@mui/material'
import { Tag, type Tone } from '../Common'
import { formatAmount } from '../../lib/invoiceCalculations'
import { humanize, type CurrencyBalance } from '../../lib/invoiceManagement'

export function stageTone(stage: string): Tone {
  if (stage === 'closed' || stage === 'settled' || stage === 'epicor_approved' || stage === 'idvs_approved') return 'success'
  if (stage === 'rejected' || stage === 'cancelled' || stage === 'epicor_rejected') return 'error'
  if (stage === 'missing_info' || stage === 'idvs_returned' || stage === 'accounts_returned' || stage === 'partially_settled') return 'warning'
  if (stage === 'ready_for_idvs' || stage === 'idvs_approval' || stage === 'accounts_review' || stage === 'epicor_processing') return 'info'
  return 'neutral'
}

export function intakeTone(status: string): Tone {
  if (status === 'ready_for_idvs' || status === 'validated' || status === 'handed_over') return 'success'
  if (status === 'missing_documents' || status === 'missing_information' || status === 'under_clarification') return 'warning'
  if (status === 'rejected' || status === 'cancelled') return 'error'
  if (status === 'screening_pending') return 'info'
  return 'neutral'
}

export function idvsTone(status: string): Tone {
  if (status === 'approved') return 'success'
  if (status === 'under_checking' || status === 'under_verification' || status === 'under_approval') return 'info'
  if (status === 'returned' || status === 'draft') return 'warning'
  if (status === 'cancelled') return 'error'
  return 'neutral'
}

export function accountsTone(status: string): Tone {
  if (status === 'processing_completed' || status === 'acknowledged') return 'success'
  if (status === 'submitted' || status === 'resubmitted') return 'info'
  if (status === 'returned') return 'warning'
  return 'neutral'
}

export function epicorTone(status: string): Tone {
  if (status === 'approved') return 'success'
  if (status === 'registered' || status === 'pending_approval') return 'info'
  if (status === 'rejected' || status === 'cancelled') return 'error'
  return 'neutral'
}

export function paymentTone(status: string): Tone {
  if (status === 'fully_settled') return 'success'
  if (status === 'partially_settled' || status === 'over_allocated' || status === 'unverified_only') return 'warning'
  if (status === 'unknown_unreconciled') return 'error'
  return 'neutral'
}

export function dueTone(status: string): Tone {
  if (status === 'settled' || status === 'not_due') return 'success'
  if (status === 'due_soon') return 'warning'
  if (status === 'overdue') return 'error'
  return 'neutral'
}

export function exceptionTone(status: string): Tone {
  if (status === 'blocking') return 'error'
  if (status === 'open') return 'warning'
  if (status === 'resolved') return 'success'
  return 'neutral'
}

export function reconTone(status: string): Tone {
  if (status === 'matched') return 'success'
  if (status === 'mismatch' || status === 'requires_review') return 'warning'
  return 'neutral'
}

export function slaTone(state: string): Tone {
  if (state === 'on_track') return 'success'
  if (state === 'warning') return 'warning'
  if (state === 'breached' || state === 'escalated') return 'error'
  if (state === 'paused') return 'info'
  return 'neutral'
}

export function priorityTone(priority: string): Tone {
  if (priority === 'critical') return 'error'
  if (priority === 'high') return 'warning'
  if (priority === 'normal') return 'info'
  return 'neutral'
}

export function StageTag({ value }: { value: string }) {
  return <Tag tone={stageTone(value)}>{humanize(value)}</Tag>
}

export function StatusDimensionTag({ dimension, value }: {
  dimension: 'intake' | 'idvs' | 'accounts' | 'epicor' | 'payment' | 'due' | 'exception' | 'recon' | 'sla' | 'priority'
  value: string
}) {
  const tone: Tone =
    dimension === 'intake' ? intakeTone(value)
      : dimension === 'idvs' ? idvsTone(value)
        : dimension === 'accounts' ? accountsTone(value)
          : dimension === 'epicor' ? epicorTone(value)
            : dimension === 'payment' ? paymentTone(value)
              : dimension === 'due' ? dueTone(value)
                : dimension === 'exception' ? exceptionTone(value)
                  : dimension === 'recon' ? reconTone(value)
                    : dimension === 'sla' ? slaTone(value)
                      : priorityTone(value)
  return <Tag tone={tone}>{humanize(value)}</Tag>
}

export function formatMoneyCcy(amount: string | number | null | undefined, currency: string | null | undefined): string {
  if (amount === null || amount === undefined || amount === '') return '—'
  const ccy = (currency ?? '').trim().toUpperCase()
  return ccy ? `${ccy} ${formatAmount(amount)}` : formatAmount(amount)
}

export function CurrencyBalancesSummary({ balances, fallbackAmount, fallbackCurrency }: {
  balances: CurrencyBalance[]
  fallbackAmount?: string | null
  fallbackCurrency?: string | null
}) {
  if (!balances.length) {
    return (
      <Typography sx={{ fontSize: 12, color: 'text.secondary', fontVariantNumeric: 'tabular-nums' }}>
        {fallbackAmount ? `${formatMoneyCcy(fallbackAmount, fallbackCurrency)} (unconfirmed)` : '—'}
      </Typography>
    )
  }
  return (
    <Stack spacing={0.25}>
      {balances.map(b => (
        <Typography key={b.currency_code} sx={{ fontSize: 12, fontWeight: 600, fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
          {formatMoneyCcy(b.outstanding_amount, b.currency_code)}
        </Typography>
      ))}
    </Stack>
  )
}
