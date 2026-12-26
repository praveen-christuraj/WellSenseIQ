import { Box, Stack, Typography } from '@mui/material'
import type { CompletionSnapshot } from '../../lib/operations'

export function CompletionProgress({ snapshot: p }: { snapshot: CompletionSnapshot }) {
  const gap = p.gap
  const cards = [
    ['Planned', `${p.planned.toFixed(1)}%`, `${p.total} h programme`],
    ['Verified', p.actual == null ? '—' : `${p.actual.toFixed(1)}%`, p.earned == null ? 'Awaiting evidence' : `${p.earned} h earned`],
    ['Progress gap', gap == null ? '—' : `${gap > 0 ? '+' : ''}${gap.toFixed(2)} pp`, 'Percentage points'],
    ['Remaining work', p.earned == null ? '—' : `${((p.total - p.earned) / 24).toFixed(3)} d`, 'At planned rates'],
    ['Fully credited', `${p.finished} / ${p.count}`, 'Programme activities'],
  ]
  return <Stack spacing={1}>
    <Box display="grid" gridTemplateColumns={{ xs: 'repeat(2, 1fr)', md: 'repeat(5, 1fr)' }} gap={1}>
      {cards.map(([label, value, detail]) => <Box key={label} sx={{ border: 1, borderColor: 'divider', bgcolor: 'background.paper', borderRadius: 1, p: 1.5 }}>
        <Typography color="text.secondary" variant="caption">{label}</Typography>
        <Typography variant="h6" fontWeight={700}>{value}</Typography>
        <Typography color="text.secondary" variant="caption">{detail}</Typography>
      </Box>)}
    </Box>
    <Typography variant="body2">Completion · {p.date} · Day {p.day} from {p.basis.toLowerCase()} · {p.latest ? `Last evidence · ${p.latest}` : 'No measured activity or verified closure yet'}</Typography>
  </Stack>
}
