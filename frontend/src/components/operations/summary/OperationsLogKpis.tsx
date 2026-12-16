import { Box, Paper, Typography } from '@mui/material'
import { operationsLogTotals, type OpsSummaryActivity } from '../../../lib/operations'

/**
 * KPI strip above the Operations Log table (Operation summary → By day → Operations Log).
 * Shows exact hours alongside Hamilton-reconciled 3-decimal days on the allocation axis
 * (PT + UPA + NPT == elapsed; legacy SP is folded into PT).
 */
export function OperationsLogKpis({ rows, unitLabel = 'd' }: { rows: OpsSummaryActivity[]; unitLabel?: string }) {
  const t = operationsLogTotals(rows)
  const f3 = (n: number) => n.toFixed(3)
  const share = (minutes: number) => (t.totalMinutes ? `${((minutes / t.totalMinutes) * 100).toFixed(1)}%` : '0.0%')
  const cards: { label: string; value: string; note: string }[] = [
    { label: 'Log rows', value: String(t.rows), note: `${t.holeSections} hole section(s) · ${t.phases} phase(s)` },
    {
      label: 'Elapsed time',
      value: `${f3(t.totalHours)} h`,
      note: `${f3(t.totalDays)} ${unitLabel} · PT + UPA + NPT`,
    },
    {
      label: 'PT (allocation)',
      value: `${f3(t.ptHours)} h`,
      note: `${f3(t.ptDays)} ${unitLabel} · ${share(t.ptMinutes)}${t.legacySpMinutes > 0 ? ` · incl. ${f3(t.legacySpMinutes / 60)} h legacy SP` : ''}`,
    },
    {
      label: 'UPA (allocation)',
      value: `${f3(t.upaHours)} h`,
      note: `${f3(t.upaDays)} ${unitLabel} · ${share(t.upaMinutes)}`,
    },
    {
      label: 'NPT (allocation)',
      value: `${f3(t.nptHours)} h`,
      note: `${f3(t.nptDays)} ${unitLabel} · ${share(t.nptMinutes)}`,
    },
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
