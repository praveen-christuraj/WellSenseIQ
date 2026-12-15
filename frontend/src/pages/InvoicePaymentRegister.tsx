import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Add, CheckCircleOutline, Refresh, UndoOutlined, VerifiedUserOutlined } from '@mui/icons-material'
import { Alert, Box, Button, Checkbox, FormControlLabel, Grid, IconButton, MenuItem, Paper, Stack, Tab, Tabs, TextField, Tooltip, Typography } from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, FormDialog, PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { formatMoneyCcy } from '../components/invoice/InvoiceStatusTags'
import { useAuth } from '../context/AuthContext'
import { api, body } from '../lib/api'
import { formatAmount, formatDate } from '../lib/invoiceCalculations'
import {
  humanize,
  type Adjustment, type Obligation, type Payment, type PaymentSource,
} from '../lib/invoiceManagement'
import type { InvoiceReference } from '../lib/invoiceProcessing'
import { watTodayIso } from '../lib/time'

export default function InvoicePaymentRegister() {
  const navigate = useNavigate()
  const { can } = useAuth()
  const [tab, setTab] = useState(0)
  const [refData, setRefData] = useState<InvoiceReference | null>(null)
  const [payments, setPayments] = useState<Payment[]>([])
  const [obligations, setObligations] = useState<Obligation[]>([])
  const [adjustments, setAdjustments] = useState<Adjustment[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  // New payment dialog
  const [payOpen, setPayOpen] = useState(false)
  const [payForm, setPayForm] = useState<{ vendor_id: string; payment_reference: string; epicor_payment_reference: string; payment_date: string; currency_code: string; gross_amount: string; source: PaymentSource; auto_verify: boolean; remarks: string }>({
    vendor_id: '', payment_reference: '', epicor_payment_reference: '', payment_date: watTodayIso(),
    currency_code: '', gross_amount: '', source: 'manual', auto_verify: false, remarks: '',
  })
  const [payAllocLines, setPayAllocLines] = useState<{ canonical_invoice_id: string; allocated_amount: string }[]>([])

  // Allocate existing payment dialog
  const [allocTarget, setAllocTarget] = useState<Payment | null>(null)
  const [allocInvId, setAllocInvId] = useState('')
  const [allocAmt, setAllocAmt] = useState('')

  // Reverse dialog
  const [revTarget, setRevTarget] = useState<{ kind: 'payment' | 'adjustment'; id: string; label: string } | null>(null)
  const [revReason, setRevReason] = useState('')

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [pRes, oRes, aRes] = await Promise.all([
        api<Payment[]>('/invoice-processing/payments?include_reversed=true'),
        api<Obligation[]>('/invoice-processing/obligations'),
        api<Adjustment[]>('/invoice-processing/adjustments'),
      ])
      setPayments(pRes); setObligations(oRes); setAdjustments(aRes)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
    void api<InvoiceReference>('/invoice-processing/reference').then(r => {
      setRefData(r)
      const def = r.currencies.find(c => c.is_default)?.currency_code ?? ''
      if (def) setPayForm(p => (p.currency_code ? p : { ...p, currency_code: def }))
    }).catch(() => undefined)
  }, [load])

  const openObligationsFor = useMemo(() => {
    const map = new Map<string, Obligation[]>()
    for (const o of obligations) {
      if (Number(o.outstanding_amount) > 0 && o.status === 'confirmed') {
        const key = `${o.vendor_name}::${o.currency_code}`
        const list = map.get(key) ?? []
        list.push(o)
        map.set(key, list)
      }
    }
    return map
  }, [obligations])

  const confirmedOpenObs = useMemo(() => obligations.filter(o => o.status === 'confirmed' && Number(o.outstanding_amount) > 0), [obligations])

  const createPayment = async () => {
    setBusy(true); setError('')
    try {
      const { auto_verify, ...rest } = payForm
      const allocs = payAllocLines.filter(l => l.canonical_invoice_id && Number(l.allocated_amount) > 0).map(l => ({
        canonical_invoice_id: l.canonical_invoice_id, obligation_id: null,
        allocated_amount: l.allocated_amount, fx_rate_applied: null, override_overallocation: false, remarks: '',
      }))
      const created = await api<Payment>(`/invoice-processing/payments${auto_verify ? '?auto_verify=true' : ''}`, {
        method: 'POST',
        body: body({ ...rest, company_name: '', exchange_rate_to_base: null, attachment_id: null, allocations: allocs }),
      })
      setPayOpen(false); setPayAllocLines([])
      setNotice(`Recorded payment ${created.payment_number} (${formatMoneyCcy(created.gross_amount, created.currency_code)}).`)
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const verifyPayment = async (p: Payment) => {
    try {
      await api(`/invoice-processing/payments/${p.id}/verify`, { method: 'POST', body: body({ decision: 'verified', remarks: 'Verified' }) })
      setNotice(`Verified payment ${p.payment_number}. Outstanding balances recomputed.`)
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    }
  }

  const submitAlloc = async () => {
    if (!allocTarget) return
    setBusy(true); setError('')
    try {
      await api(`/invoice-processing/payments/${allocTarget.id}/allocate`, {
        method: 'POST',
        body: body({ allocations: [{ canonical_invoice_id: allocInvId, obligation_id: null, allocated_amount: allocAmt, fx_rate_applied: null, override_overallocation: false, remarks: '' }] }),
      })
      setAllocTarget(null); setAllocInvId(''); setAllocAmt('')
      setNotice('Allocation saved and invoice balance recomputed.')
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const submitReverse = async () => {
    if (!revTarget) return
    setBusy(true); setError('')
    try {
      const path = revTarget.kind === 'payment' ? `/invoice-processing/payments/${revTarget.id}/reverse` : `/invoice-processing/adjustments/${revTarget.id}/reverse`
      await api(path, { method: 'POST', body: body({ reason: revReason.trim() }) })
      setRevTarget(null); setRevReason('')
      setNotice(`${revTarget.label} reversed cleanly.`)
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const payCols = useMemo<ColDef<Payment>[]>(() => [
    { headerName: 'Payment #', field: 'payment_number', width: 135 },
    { headerName: 'Vendor', field: 'vendor_name', flex: 1, minWidth: 170 },
    { headerName: 'Reference', field: 'payment_reference', width: 145 },
    { headerName: 'Date', field: 'payment_date', width: 112, valueFormatter: p => formatDate(p.value) },
    { headerName: 'CCY', field: 'currency_code', width: 70 },
    { headerName: 'Gross', width: 125, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.gross_amount) },
    { headerName: 'Allocated', width: 120, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.allocated_amount) },
    { headerName: 'Unallocated', width: 120, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.unallocated_amount) },
    { headerName: 'Source', field: 'source', width: 115, valueFormatter: p => humanize(p.value) },
    {
      headerName: 'Status', width: 120,
      cellRenderer: (p: ICellRendererParams<Payment>) => p.data ? (
        p.data.is_reversed ? <Tag tone="error">Reversed</Tag>
          : <Tag tone={p.data.verification_status === 'verified' ? 'success' : p.data.verification_status === 'rejected' ? 'error' : 'warning'}>{humanize(p.data.verification_status)}</Tag>
      ) : null,
    },
    {
      headerName: 'Actions', width: 195, pinned: 'right', sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<Payment>) => {
        const row = p.data
        if (!row || row.is_reversed) return null
        return (
          <Stack direction="row" spacing={0.5} alignItems="center" sx={{ height: '100%' }}>
            {row.verification_status === 'unverified' && can('invoice-processing:payment-verify') && (
              <Button size="small" variant="outlined" color="success" startIcon={<VerifiedUserOutlined sx={{ fontSize: 13 }} />} onClick={() => void verifyPayment(row)} sx={{ fontSize: 11, textTransform: 'none', py: 0.2 }}>Verify</Button>
            )}
            {Number(row.unallocated_amount) > 0 && can('invoice-processing:payment-record') && (
              <Button size="small" variant="text" onClick={() => { setAllocTarget(row); setAllocInvId(''); setAllocAmt(row.unallocated_amount) }} sx={{ fontSize: 11, textTransform: 'none' }}>Allocate</Button>
            )}
            {can('invoice-processing:payment-reverse') && (
              <Tooltip title="Reverse Payment"><IconButton size="small" color="error" onClick={() => { setRevTarget({ kind: 'payment', id: row.id, label: row.payment_number }); setRevReason('') }}><UndoOutlined sx={{ fontSize: 15 }} /></IconButton></Tooltip>
            )}
          </Stack>
        )
      },
    },
  ], [can])

  const obCols = useMemo<ColDef<Obligation>[]>(() => [
    {
      headerName: 'Tracking #', field: 'tracking_number', width: 145,
      cellRenderer: (p: ICellRendererParams<Obligation>) => p.data ? <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.canonical_invoice_id}`)} sx={{ fontSize: 12, textTransform: 'none', p: 0 }}>{p.data.tracking_number}</Button> : null,
    },
    { headerName: 'Invoice #', field: 'invoice_number', width: 135 },
    { headerName: 'Vendor', field: 'vendor_name', flex: 1, minWidth: 160 },
    { headerName: 'CCY', field: 'currency_code', width: 70 },
    { headerName: 'Basis', field: 'obligation_basis', width: 130, valueFormatter: p => humanize(p.value) },
    { headerName: 'Status', field: 'status', width: 105, cellRenderer: (p: ICellRendererParams<Obligation>) => p.data ? <Tag tone={p.data.status === 'confirmed' ? 'success' : 'warning'}>{humanize(p.data.status)}</Tag> : null },
    { headerName: 'Obligation', width: 125, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.obligation_amount) },
    { headerName: 'Adjustments', width: 120, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.approved_adjustments) },
    { headerName: 'Verified Paid', width: 125, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.verified_paid_amount) },
    { headerName: 'Outstanding', width: 125, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.outstanding_amount) },
    {
      headerName: '', width: 100, sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<Obligation>) => p.data?.status === 'draft' && can('invoice-processing:payment-verify') ? (
        <Button size="small" startIcon={<CheckCircleOutline sx={{ fontSize: 13 }} />} onClick={async () => {
          try { await api(`/invoice-processing/obligations/${p.data!.id}/confirm`, { method: 'POST' }); setNotice('Obligation confirmed.'); void load() }
          catch (c) { setError((c as Error).message) }
        }} sx={{ fontSize: 11, textTransform: 'none' }}>Confirm</Button>
      ) : null,
    },
  ], [can, load, navigate])

  const adjCols = useMemo<ColDef<Adjustment>[]>(() => [
    { headerName: 'Adjustment #', field: 'adjustment_number', width: 135 },
    { headerName: 'Tracking #', field: 'tracking_number', width: 140 },
    { headerName: 'Type', field: 'adjustment_type', width: 140, valueFormatter: p => humanize(p.value) },
    { headerName: 'CCY', field: 'currency_code', width: 70 },
    { headerName: 'Signed Amount', width: 135, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.signed_amount) },
    { headerName: 'Date', field: 'adjustment_date', width: 112, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Reason', field: 'reason', flex: 1, minWidth: 160 },
    { headerName: 'Status', field: 'status', width: 105, cellRenderer: (p: ICellRendererParams<Adjustment>) => p.data ? <Tag tone={p.data.status === 'approved' ? 'success' : p.data.status === 'pending' ? 'warning' : 'error'}>{humanize(p.data.status)}</Tag> : null },
    {
      headerName: '', width: 115, sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<Adjustment>) => {
        const r = p.data
        if (!r) return null
        if (r.status === 'pending' && can('invoice-processing:adjustment-manage')) {
          return <Button size="small" onClick={async () => {
            try { await api(`/invoice-processing/adjustments/${r.id}/decide`, { method: 'POST', body: body({ decision: 'approved', remarks: 'Approved' }) }); setNotice('Approved.'); void load() }
            catch (c) { setError((c as Error).message) }
          }} sx={{ fontSize: 11, textTransform: 'none' }}>Approve</Button>
        }
        if (r.status === 'approved' && can('invoice-processing:payment-reverse')) {
          return <Tooltip title="Reverse"><IconButton size="small" color="error" onClick={() => { setRevTarget({ kind: 'adjustment', id: r.id, label: r.adjustment_number }); setRevReason('') }}><UndoOutlined sx={{ fontSize: 15 }} /></IconButton></Tooltip>
        }
        return null
      },
    },
  ], [can, load])

  void openObligationsFor

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Payment Register & Obligations"
        subtitle="Departmental payment tracking & allocation ledger (not bank payment execution). Outstanding = Confirmed Obligation + Approved Signed Adjustments − Verified Allocations."
        action={
          <Stack direction="row" spacing={1}>
            <Button size="small" variant="outlined" startIcon={<Refresh />} onClick={() => void load()} disabled={loading}>Refresh</Button>
            {can('invoice-processing:payment-record') && (
              <Button size="small" variant="contained" startIcon={<Add />} onClick={() => setPayOpen(true)}>Record Payment</Button>
            )}
          </Stack>
        }
      />

      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <Paper variant="outlined" sx={{ borderRadius: '8px', borderColor: 'divider' }}>
        <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ borderBottom: '1px solid', borderColor: 'divider', px: 1 }}>
          <Tab label={`Payments (${payments.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Settlement Obligations (${obligations.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Adjustments / Credit Notes (${adjustments.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
        </Tabs>
        <Box sx={{ p: 0 }}>
          {tab === 0 && <DataTable rows={payments} columns={payCols} columnsControl exportName="payment-register" canExport={can('invoice-processing:export')} rowHeight={40} />}
          {tab === 1 && <DataTable rows={obligations} columns={obCols} columnsControl exportName="settlement-obligations" canExport={can('invoice-processing:export')} rowHeight={40} />}
          {tab === 2 && <DataTable rows={adjustments} columns={adjCols} columnsControl exportName="invoice-adjustments" canExport={can('invoice-processing:export')} rowHeight={40} />}
        </Box>
      </Paper>

      <FormDialog open={payOpen} title="Record Vendor Payment Transaction" subtitle="Only verified payments reduce outstanding invoice balances. Allocate across one or more invoices in the same currency." onClose={() => setPayOpen(false)} onSubmit={() => void createPayment()} busy={busy} submitLabel="Record Payment" maxWidth="md">
        <Stack spacing={1.5}>
          <Grid container spacing={1.5}>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField select fullWidth size="small" required label="Vendor" value={payForm.vendor_id} onChange={e => setPayForm({ ...payForm, vendor_id: e.target.value })}>
                {(refData?.vendors ?? []).map(v => <MenuItem key={v.id} value={v.id}>{v.vendor_code} — {v.vendor_name}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField fullWidth size="small" required label="Payment Reference / Remittance #" value={payForm.payment_reference} onChange={e => setPayForm({ ...payForm, payment_reference: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}><TextField fullWidth size="small" type="date" label="Payment Date" slotProps={{ inputLabel: { shrink: true } }} value={payForm.payment_date} onChange={e => setPayForm({ ...payForm, payment_date: e.target.value })} /></Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" required label="Currency" value={payForm.currency_code} onChange={e => setPayForm({ ...payForm, currency_code: e.target.value })}>
                {(refData?.currencies ?? []).map(c => <MenuItem key={c.currency_code} value={c.currency_code}>{c.currency_code}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}><TextField fullWidth size="small" required label="Gross Amount" value={payForm.gross_amount} onChange={e => setPayForm({ ...payForm, gross_amount: e.target.value })} /></Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField select fullWidth size="small" label="Source" value={payForm.source} onChange={e => setPayForm({ ...payForm, source: e.target.value as PaymentSource })}>
                {(['manual', 'bank_advice', 'vendor_advice', 'epicor_import'] as PaymentSource[]).map(s => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}><TextField fullWidth size="small" label="Epicor Payment Ref (optional)" value={payForm.epicor_payment_reference} onChange={e => setPayForm({ ...payForm, epicor_payment_reference: e.target.value })} /></Grid>
          </Grid>
          {can('invoice-processing:payment-verify') && (
            <FormControlLabel control={<Checkbox size="small" checked={payForm.auto_verify} onChange={e => setPayForm({ ...payForm, auto_verify: e.target.checked })} />} label={<Typography sx={{ fontSize: 12 }}>Verify immediately on save</Typography>} />
          )}
          <Stack direction="row" justifyContent="space-between" alignItems="center">
            <Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>Optional Immediate Allocations</Typography>
            <Button size="small" variant="outlined" startIcon={<Add />} onClick={() => setPayAllocLines(p => [...p, { canonical_invoice_id: '', allocated_amount: '' }])}>Add Invoice Line</Button>
          </Stack>
          {payAllocLines.map((line, idx) => (
            <Stack key={idx} direction="row" spacing={1}>
              <TextField select fullWidth size="small" label="Open Obligation" value={line.canonical_invoice_id} onChange={e => setPayAllocLines(p => p.map((x, i) => i === idx ? { ...x, canonical_invoice_id: e.target.value } : x))}>
                {confirmedOpenObs.filter(o => !payForm.currency_code || o.currency_code === payForm.currency_code).map(o => (
                  <MenuItem key={o.id} value={o.canonical_invoice_id}>{o.tracking_number} · {o.invoice_number} ({o.vendor_name}) — Out: {o.currency_code} {formatAmount(o.outstanding_amount)}</MenuItem>
                ))}
              </TextField>
              <TextField size="small" label="Amount" sx={{ width: 160 }} value={line.allocated_amount} onChange={e => setPayAllocLines(p => p.map((x, i) => i === idx ? { ...x, allocated_amount: e.target.value } : x))} />
            </Stack>
          ))}
          <TextField fullWidth size="small" label="Remarks" value={payForm.remarks} onChange={e => setPayForm({ ...payForm, remarks: e.target.value })} />
        </Stack>
      </FormDialog>

      <FormDialog open={Boolean(allocTarget)} title={`Allocate ${allocTarget?.payment_number ?? ''}`} onClose={() => setAllocTarget(null)} onSubmit={() => void submitAlloc()} busy={busy} maxWidth="sm">
        {allocTarget && (
          <Stack spacing={1.5}>
            <Typography sx={{ fontSize: 12.5 }}>Unallocated balance: <strong>{formatMoneyCcy(allocTarget.unallocated_amount, allocTarget.currency_code)}</strong></Typography>
            <TextField select fullWidth size="small" required label="Invoice Obligation" value={allocInvId} onChange={e => setAllocInvId(e.target.value)}>
              {confirmedOpenObs.filter(o => o.currency_code === allocTarget.currency_code && o.vendor_name === allocTarget.vendor_name).map(o => (
                <MenuItem key={o.id} value={o.canonical_invoice_id}>{o.tracking_number} · {o.invoice_number} — Outstanding {o.currency_code} {formatAmount(o.outstanding_amount)}</MenuItem>
              ))}
            </TextField>
            <TextField fullWidth size="small" required label="Allocated Amount" value={allocAmt} onChange={e => setAllocAmt(e.target.value)} />
          </Stack>
        )}
      </FormDialog>

      <FormDialog open={Boolean(revTarget)} title={`Reverse ${revTarget?.label ?? ''}`} danger onClose={() => setRevTarget(null)} onSubmit={() => void submitReverse()} busy={busy} submitLabel="Confirm Reversal" maxWidth="xs">
        <TextField fullWidth size="small" required multiline minRows={2} label="Reversal Reason (audited)" value={revReason} onChange={e => setRevReason(e.target.value)} />
      </FormDialog>
    </Stack>
  )
}
