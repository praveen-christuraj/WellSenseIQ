import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Box, Button, Paper, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Typography } from '@mui/material'
import { StatCard } from '../ui/StatCard'
import { SectionCard } from '../ui/SectionCard'
import { Tag } from '../Common'
import { api } from '../../lib/api'
import { formatAmount } from '../../lib/invoiceCalculations'
import type { ControlCentre } from '../../lib/invoiceManagement'

/** Enterprise Invoice Control Centre band layered onto the Invoice Processing Dashboard. */
export function InvoiceControlCentreBand({ refreshKey }: { refreshKey?: number }) {
  const navigate = useNavigate()
  const [cc, setCc] = useState<ControlCentre | null>(null)

  useEffect(() => {
    void api<ControlCentre>('/invoice-processing/control-centre', { silent: true })
      .then(setCc)
      .catch(() => undefined)
  }, [refreshKey])

  if (!cc) return null

  return (
    <Stack spacing={2} sx={{ mb: 2.5 }}>
      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '8px', borderColor: 'divider' }}>
        <Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" gap={1} sx={{ mb: 1.25 }}>
          <Box>
            <Typography sx={{ fontSize: 13.5, fontWeight: 700 }}>Enterprise Lifecycle Control Centre</Typography>
            <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>
              Distinct canonical invoice counts across Inbox, IDVS, Accounts, Epicor and Payment (no double-counting).
            </Typography>
          </Box>
          <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
            <Button size="small" variant="contained" onClick={() => navigate('/invoice-processing/inbox')}>Invoice Inbox ({cc.active_inbox})</Button>
            <Button size="small" variant="outlined" onClick={() => navigate('/invoice-processing/all-invoices')}>Unified Register</Button>
            <Button size="small" variant="outlined" onClick={() => navigate('/invoice-processing/workflow-tracker')}>Workflow Tracker</Button>
            <Button size="small" variant="outlined" onClick={() => navigate('/invoice-processing/payments')}>Payments</Button>
            <Button size="small" variant="outlined" onClick={() => navigate('/invoice-processing/reconciliation')}>Epicor Recon</Button>
          </Stack>
        </Stack>
        <Box display="grid" gridTemplateColumns="repeat(auto-fit,minmax(145px,1fr))" gap={1}>
          <StatCard label="Total Received" value={cc.total_received} hint="Distinct canonical invoices" onClick={() => navigate('/invoice-processing/all-invoices')} />
          <StatCard label="Active Inbox" value={cc.active_inbox} hint={`${cc.awaiting_screening} screening · ${cc.missing_documents} missing`} tone={cc.active_inbox ? 'info' : 'default'} onClick={() => navigate('/invoice-processing/inbox')} />
          <StatCard label="Ready for IDVS" value={cc.ready_for_idvs} hint="Awaiting IDVS creation" tone={cc.ready_for_idvs ? 'info' : 'default'} onClick={() => navigate('/invoice-processing/inbox?queue=ready_for_idvs')} />
          <StatCard label="IDVS Drafts" value={cc.idvs_drafts} hint={`${cc.idvs_awaiting_approval} in approval`} onClick={() => navigate('/invoice-processing/inbox?queue=idvs_draft_created')} />
          <StatCard label="IDVS Approved" value={cc.invoices_approved} hint="Ready for Accounts" tone="positive" onClick={() => navigate('/invoice-processing/all-invoices?lifecycle_stage=idvs_approved')} />
          <StatCard label="With Accounts" value={cc.with_accounts} hint={`${cc.pending_epicor_registration} pending Epicor`} onClick={() => navigate('/invoice-processing/all-invoices?lifecycle_stage=accounts_review')} />
          <StatCard label="Epicor Approval" value={cc.pending_epicor_approval} hint="Registered in Epicor" onClick={() => navigate('/invoice-processing/all-invoices?lifecycle_stage=epicor_processing')} />
          <StatCard label="Awaiting Payment" value={cc.awaiting_payment} hint={`${cc.partially_settled} partial`} tone={cc.awaiting_payment ? 'warning' : 'default'} onClick={() => navigate('/invoice-processing/all-invoices?lifecycle_stage=epicor_approved')} />
          <StatCard label="Settled / Closed" value={cc.fully_settled} hint={`${cc.closed_invoices} formally closed`} tone="positive" onClick={() => navigate('/invoice-processing/all-invoices?payment_status=fully_settled')} />
          <StatCard label="On Hold" value={cc.on_hold} hint={`${cc.open_disputes} open dispute(s)`} tone={cc.on_hold || cc.open_disputes ? 'error' : 'default'} onClick={() => navigate('/invoice-processing/all-invoices?on_hold=true')} />
          <StatCard label="Recon Mismatches" value={cc.reconciliation_mismatches} hint="Needs review" tone={cc.reconciliation_mismatches ? 'warning' : 'default'} onClick={() => navigate('/invoice-processing/all-invoices?reconciliation_status=mismatch')} />
          <StatCard label={`Stale (>${cc.stale_update_days}d)`} value={cc.stale_without_update} hint={`${cc.requiring_followup} follow-up(s) due`} tone={cc.stale_without_update ? 'warning' : 'default'} onClick={() => navigate('/invoice-processing/workflow-tracker')} />
        </Box>
      </Paper>

      {cc.currency_exposure.length > 0 && (
        <SectionCard
          title="Confirmed Settlement Exposure by Native Currency"
          subtitle={cc.fx_policy_note}
          meta={cc.legacy_paid_unreconciled > 0 ? <Tag tone="warning">{cc.legacy_paid_unreconciled} legacy paid unreconciled</Tag> : undefined}
          bodyPadding={0}
        >
          <TableContainer>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Currency</TableCell>
                  <TableCell align="right">Invoices</TableCell>
                  <TableCell align="right">Obligations</TableCell>
                  <TableCell align="right">Adjustments</TableCell>
                  <TableCell align="right">Verified Paid</TableCell>
                  <TableCell align="right">Outstanding</TableCell>
                  <TableCell align="right">Overdue ({'>'} due date)</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {cc.currency_exposure.map(row => (
                  <TableRow key={row.currency_code} hover sx={{ cursor: 'pointer' }} onClick={() => navigate(`/invoice-processing/all-invoices?currency_code=${row.currency_code}`)}>
                    <TableCell sx={{ fontWeight: 700 }}>{row.currency_code}</TableCell>
                    <TableCell align="right">{row.invoice_count}</TableCell>
                    <TableCell align="right">{formatAmount(row.total_obligation)}</TableCell>
                    <TableCell align="right">{formatAmount(row.total_adjustments)}</TableCell>
                    <TableCell align="right">{formatAmount(row.total_paid)}</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>{formatAmount(row.total_outstanding)}</TableCell>
                    <TableCell align="right" sx={{ color: Number(row.total_overdue) > 0 ? 'error.main' : 'text.secondary', fontWeight: Number(row.total_overdue) > 0 ? 600 : 400 }}>
                      {formatAmount(row.total_overdue)} ({row.overdue_count})
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableContainer>
        </SectionCard>
      )}
    </Stack>
  )
}
