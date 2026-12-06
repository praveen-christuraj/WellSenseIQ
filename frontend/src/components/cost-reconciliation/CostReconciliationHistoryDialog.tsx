import {
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material'
import { Tag } from '../Common'
import {
  deltaTone,
  fmtMoney,
  fmtSignedMoney,
  INVOICE_STAGE_LABELS,
  MODE_LABELS,
  type CostReconciliationOut,
} from '../../lib/costReconciliation'

function formatTs(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString()
}

const ACTION_TONE: Record<string, 'neutral' | 'info' | 'success' | 'warning' | 'error'> = {
  created: 'info',
  updated: 'info',
  proforma_to_actual: 'success',
  finalized: 'success',
  reopened: 'warning',
  mode_switched: 'warning',
  deleted: 'error',
  restored: 'info',
  imported: 'info',
}

export function CostReconciliationHistoryDialog({
  record,
  onClose,
}: {
  record: CostReconciliationOut | null
  onClose: () => void
}) {
  if (!record) return null
  return (
    <Dialog open={Boolean(record)} disableEscapeKeyDown fullWidth maxWidth="lg">
      <DialogTitle sx={{ px: 3, pt: 3, pb: 1 }}>
        <Box display="flex" alignItems="center" gap={1.25} flexWrap="wrap">
          <Typography component="span" sx={{ fontSize: 17, fontWeight: 800 }}>
            Revision history — {record.reconciliation_code}
          </Typography>
          <Tag tone={record.status === 'finalized' ? 'success' : 'warning'}>
            {record.status === 'finalized' ? 'Finalized' : 'Draft'} · rev {record.revision}
          </Tag>
        </Box>
      </DialogTitle>
      <DialogContent sx={{ px: 3, pt: 1 }}>
        <Typography fontSize={12.5} color="text.secondary" sx={{ mb: 2 }}>
          {record.well_code} · {record.afe_code} · {record.item_code ? `${record.item_code} — ` : ''}{record.item_name} ({record.cost_group} · {MODE_LABELS[record.reconciliation_mode] ?? record.reconciliation_mode})
        </Typography>

        <Paper variant="outlined" sx={{ p: 1.5, mb: 2, display: 'flex', gap: 3, flexWrap: 'wrap', bgcolor: 'background.default', borderRadius: 2 }}>
          <Box>
            <Typography fontSize={10.5} fontWeight={700} color="text.secondary">RECORDED DAILY</Typography>
            <Typography fontSize={13.5} fontWeight={700} sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
              {fmtMoney(record.live_recorded_standard, record.standard_currency)}
            </Typography>
          </Box>
          <Box>
            <Typography fontSize={10.5} fontWeight={700} color="text.secondary">RECONCILED TOTAL</Typography>
            <Typography fontSize={13.5} fontWeight={800} sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
              {fmtMoney(record.reconciled_standard_total, record.standard_currency)}
            </Typography>
          </Box>
          <Box>
            <Typography fontSize={10.5} fontWeight={700} color="text.secondary">NET ADJUSTMENT</Typography>
            <Typography fontSize={13.5} fontWeight={800} sx={{ fontFamily: 'var(--wcp-font-mono)', color: `var(--wcp-tone-${deltaTone(record.adjustment_standard)}-fg)` }}>
              {fmtSignedMoney(record.adjustment_standard, record.standard_currency)}
            </Typography>
          </Box>
          <Box>
            <Typography fontSize={10.5} fontWeight={700} color="text.secondary">STAGE / INVOICE</Typography>
            <Typography fontSize={13} fontWeight={600}>
              {INVOICE_STAGE_LABELS[record.invoice_stage] ?? record.invoice_stage}
              {record.invoice_number ? ` · ${record.invoice_number}` : ''}
              {record.proforma_reference ? ` (from PF ${record.proforma_reference})` : ''}
            </Typography>
          </Box>
        </Paper>

        {record.reconciliation_mode === 'date_wise' && record.date_lines.length > 0 && (
          <Box sx={{ mb: 2.5 }}>
            <Typography fontSize={11.5} fontWeight={800} letterSpacing=".06em" color="text.secondary" sx={{ mb: 1 }}>
              ACTIVE DATE-WISE OVERRIDES ({record.date_lines.length})
            </Typography>
            <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 200 }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell>Date</TableCell>
                    <TableCell>Line / Scope</TableCell>
                    <TableCell align="right">Recorded</TableCell>
                    <TableCell align="right">Reconciled</TableCell>
                    <TableCell align="right">Adjustment</TableCell>
                    <TableCell>Invoice / Remarks</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {record.date_lines.map(dl => (
                    <TableRow key={dl.id}>
                      <TableCell sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5 }}>{dl.cost_date}</TableCell>
                      <TableCell sx={{ fontSize: 12 }}>{dl.source_line_label || 'Whole date total'}</TableCell>
                      <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5 }}>
                        {fmtMoney(dl.live_recorded_standard)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, fontWeight: 700 }}>
                        {fmtMoney(dl.reconciled_standard_amount)}
                      </TableCell>
                      <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, color: `var(--wcp-tone-${deltaTone(dl.adjustment_standard)}-fg)` }}>
                        {fmtSignedMoney(dl.adjustment_standard)}
                      </TableCell>
                      <TableCell sx={{ fontSize: 12 }}>
                        {[dl.invoice_number, dl.remarks].filter(Boolean).join(' · ') || '—'}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </Box>
        )}

        <Typography fontSize={11.5} fontWeight={800} letterSpacing=".06em" color="text.secondary" sx={{ mb: 1 }}>
          IMMUTABLE AUDIT EVENTS ({record.events.length})
        </Typography>
        <TableContainer component={Paper} variant="outlined" sx={{ maxHeight: 300 }}>
          <Table size="small" stickyHeader>
            <TableHead>
              <TableRow>
                <TableCell>Rev</TableCell>
                <TableCell>Action</TableCell>
                <TableCell>Mode</TableCell>
                <TableCell align="right">Previous</TableCell>
                <TableCell align="right">New total</TableCell>
                <TableCell align="right">Δ change</TableCell>
                <TableCell>Stage / Invoice</TableCell>
                <TableCell>Remarks</TableCell>
                <TableCell>Actor &amp; Timestamp</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {record.events.map(ev => (
                <TableRow key={ev.id}>
                  <TableCell sx={{ fontFamily: 'var(--wcp-font-mono)', fontWeight: 700 }}>v{ev.revision}</TableCell>
                  <TableCell>
                    <Tag tone={ACTION_TONE[ev.action] ?? 'neutral'}>
                      {ev.action.replace(/_/g, ' ')}
                    </Tag>
                  </TableCell>
                  <TableCell sx={{ fontSize: 12 }}>{MODE_LABELS[ev.reconciliation_mode] ?? ev.reconciliation_mode}</TableCell>
                  <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5 }}>
                    {ev.previous_standard_total !== null ? fmtMoney(ev.previous_standard_total) : '—'}
                  </TableCell>
                  <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, fontWeight: 700 }}>
                    {fmtMoney(ev.new_standard_total)}
                  </TableCell>
                  <TableCell align="right" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5, color: `var(--wcp-tone-${deltaTone(ev.delta_standard)}-fg)` }}>
                    {fmtSignedMoney(ev.delta_standard)}
                  </TableCell>
                  <TableCell sx={{ fontSize: 11.5 }}>
                    {INVOICE_STAGE_LABELS[ev.invoice_stage] ?? ev.invoice_stage}
                    {ev.invoice_number ? ` · ${ev.invoice_number}` : ''}
                  </TableCell>
                  <TableCell sx={{ fontSize: 12, maxWidth: 240 }}>{ev.remarks || '—'}</TableCell>
                  <TableCell sx={{ fontSize: 11.5, whiteSpace: 'nowrap' }}>
                    <Box fontWeight={600}>{ev.actor_name || ev.actor_email || 'System'}</Box>
                    <Typography fontSize={10.5} color="text.secondary">{formatTs(ev.acted_at)}</Typography>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 1.75, borderTop: '1px solid', borderColor: 'divider', bgcolor: 'background.default' }}>
        <Button onClick={onClose} color="inherit">Close</Button>
      </DialogActions>
    </Dialog>
  )
}
