import { Box, Paper, Typography } from '@mui/material'
import { operationsLogTotals, type OpsSummaryActivity } from '../../../lib/operations'

/**
 * KPI strip above the Operations Log table (Operation summary → By day → Operations Log).
 * Totals are for the rows loaded for this well and filter. Days only (D6): minutes ÷ 1440.
 */
export function OperationsLogKpis({ rows }: { rows: OpsSummaryActivity[] }) {
  const t = operationsLogTotals(rows)
  const days = (minutes: number) => (minutes / 1440).toFixed(3)
  const share = (minutes: number) => (t.totalMinutes ? `${((minutes / t.totalMinutes) * 100).toFixed(1)}%` : '0%')
  const cards: { label: string; value: string; note: string }[] = [
    { label: 'Log rows', value: String(t.rows), note: `${t.holeSections} hole section(s) · ${t.phases} phase(s)` },
    { label: 'Elapsed days', value: days(t.totalMinutes), note: 'PT + UPA + NPT' },
    { label: 'PT days', value: days(t.ptMinutes), note: share(t.ptMinutes) },
    { label: 'UPA days', value: days(t.upaMinutes), note: share(t.upaMinutes) },
    { label: 'NPT days', value: days(t.nptMinutes), note: share(t.nptMinutes) },
  ]
  return (
    <Box
      data-testid="ops-log-kpis"
      sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(5, 1fr)' }, mb: 1.5 }}
    >
      {cards.map((card) => (
        <Paper key={card.label} variant="outlined" sx={{ p: 1.4, borderRadius: 1.5, minWidth: 0 }}>
          <Typography color="text.secondary" fontSize={10.5} fontWeight={800} letterSpacing={0.7} textTransform="uppercase">
            {card.label}
          </Typography>
          <Typography fontSize={20} fontWeight={800} my={0.4} className="tnum">{card.value}</Typography>
          <Typography color="text.secondary" fontSize={11.5}>{card.note}</Typography>
        </Paper>
      ))}
    </Box>
  )
}
