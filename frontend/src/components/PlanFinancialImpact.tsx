import { useEffect, useState } from 'react'
import { Alert, Box, Button, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material'
import { amountText } from '../lib/afe'
import { api } from '../lib/api'
import { formatDays } from '../lib/rigWell'

type Impact = {
  revision: number
  previous_revision: number | null
  status: string
  warnings: string[]
  phases: {
    section: string, phase: string, change: string, previous_days: string, proposed_days: string, coverage: string[]
  }[]
  afes: {
    funded_days: string, funded_occurrences: string[]
    afe_code: string, sow_revision: number | null, currency: string, delta: string | null
    services: {
      service: string, currency: string, previous_amount: string, proposed_amount: string, delta: string, review: string[]
    }[]
  }[]
}

type Props = { wellId: string, scope: string, planId?: string, afeId?: string }

export function PlanFinancialImpact({ wellId, scope, planId, afeId }: Props) {
  const [expanded, setExpanded] = useState(Boolean(afeId))
  const [impact, setImpact] = useState<Impact | null>()
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    if (!expanded) return
    let current = true
    const params = new URLSearchParams({ scope })
    if (planId) params.set('plan_id', planId)
    if (afeId) params.set('afe_id', afeId)
    setImpact(undefined)
    setError('')
    api<Impact | null>(`/rig-well/wells/${wellId}/plan-financial-impact?${params}`, { silent: true })
      .then(data => { if (current) setImpact(data) })
      .catch(reason => { if (current) setError(reason instanceof Error ? reason.message : 'Could not assess plan changes') })
    return () => { current = false }
  }, [wellId, scope, planId, afeId, expanded, refresh])

  if (expanded && impact === null && !error) return null
  return <Box display="grid" gap={1}>
    <Box>
      <Button size="small" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>
        {expanded ? 'Hide financial impact' : 'Review financial impact'}
      </Button>
      {expanded && <Button size="small" onClick={() => setRefresh(value => value + 1)}>Refresh</Button>}
    </Box>
    {expanded && (error ? <Alert severity="error">{error}</Alert> : !impact
      ? <Typography role="status">Checking affected services…</Typography>
      : <>
        <Alert severity="info">
          {impact.previous_revision ? `Plan Rev ${impact.previous_revision}` : 'Configured plan'} → {impact.status} Rev {impact.revision}.
          {' '}Estimated service changes use the same authorized rates on both plans. Review quantities in the SOW draft.
          This preview does not change the budget or draft.
        </Alert>
        {impact.warnings.map(message => <Alert key={message} severity="warning">{message}</Alert>)}
        {impact.phases.length > 0 && <TableContainer>
          <Table size="small" aria-label="Changes in planned days">
            <TableHead><TableRow>
              {['Section / phase', 'Change', 'Previous days', 'Revised days', 'Day-rate coverage to review'].map(label =>
                <TableCell key={label}>{label}</TableCell>)}
            </TableRow></TableHead>
            <TableBody>{impact.phases.map((row, i) => <TableRow key={i}>
              <TableCell>{row.section} / {row.phase}</TableCell><TableCell>{row.change}</TableCell>
              <TableCell>{formatDays(row.previous_days)}</TableCell><TableCell>{formatDays(row.proposed_days)}</TableCell>
              <TableCell>{row.coverage.length ? row.coverage.join(', ') :
                <Typography color="warning.main" variant="body2">No matching day rate. Check coverage.</Typography>}</TableCell>
            </TableRow>)}</TableBody>
          </Table>
        </TableContainer>}
        {impact.afes.map(afe => <Box key={afe.afe_code}>
          <Typography fontWeight={700}>{afe.afe_code} · {afe.sow_revision ? `SOW Rev ${afe.sow_revision}` : 'Original AFE'} ·
            {' '}Estimated service change {afe.delta == null ? 'unavailable — check conversion' : amountText(afe.delta, afe.currency)}
          </Typography>
          <Typography variant="body2">
            {afe.funded_occurrences.length ? 'Assigned to this AFE' : 'Plan duration'} · {formatDays(afe.funded_days)}
            {afe.funded_occurrences.length > 0 && ` (${afe.funded_occurrences.join(', ')})`}
          </Typography>
          {afe.services.length === 0 ? <Typography variant="body2">No affected day-rate lines found.</Typography> :
            <TableContainer><Table size="small" aria-label={`Affected services for ${afe.afe_code}`}>
              <TableHead><TableRow>
                {['Service', 'Previous plan', 'Revised plan', 'Difference', 'Review'].map(label =>
                  <TableCell key={label}>{label}</TableCell>)}
              </TableRow></TableHead>
              <TableBody>{afe.services.map((line, i) => <TableRow key={i}>
                <TableCell>{line.service}</TableCell>
                <TableCell>{amountText(line.previous_amount, line.currency)}</TableCell>
                <TableCell>{amountText(line.proposed_amount, line.currency)}</TableCell>
                <TableCell>{amountText(line.delta, line.currency)}</TableCell>
                <TableCell>{line.review.join(' · ') || 'Plan-linked days'}</TableCell>
              </TableRow>)}</TableBody>
            </Table></TableContainer>}
        </Box>)}
      </>)}
  </Box>
}
