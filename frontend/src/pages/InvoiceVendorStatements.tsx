import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FileDownloadOutlined, Refresh } from '@mui/icons-material'
import { Alert, Button, Grid, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { Caution } from '../components/ui/Caution'
import { SectionCard } from '../components/ui/SectionCard'
import { StatCard } from '../components/ui/StatCard'
import { StageTag, StatusDimensionTag, formatMoneyCcy } from '../components/invoice/InvoiceStatusTags'
import { useAuth } from '../context/AuthContext'
import { recordInvoiceExport } from '../lib/invoiceExport'
import { useExportReceipt } from '../lib/exportReceipt'
import { api } from '../lib/api'
import { exportCsv, exportXlsx, type ExportColumn } from '../lib/export'
import { formatAmount, formatDate } from '../lib/invoiceCalculations'
import { buildQuery, humanize, type VendorStatement, type VendorStatementLine } from '../lib/invoiceManagement'
import type { InvoiceReference } from '../lib/invoiceProcessing'

export default function InvoiceVendorStatements() {
  const receipt = useExportReceipt()
  const navigate = useNavigate()
  const { can } = useAuth()
  const [refData, setRefData] = useState<InvoiceReference | null>(null)
  const [vendorId, setVendorId] = useState('')
  const [currency, setCurrency] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [stmt, setStmt] = useState<VendorStatement | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    void api<InvoiceReference>('/invoice-processing/reference').then(r => {
      setRefData(r)
      if (r.vendors.length) setVendorId(r.vendors[0].id)
    }).catch(c => setError((c as Error).message))
  }, [])

  const load = useCallback(async () => {
    if (!vendorId) return
    setLoading(true); setError('')
    try {
      const data = await api<VendorStatement>(`/invoice-processing/statements/${vendorId}${buildQuery({ currency_code: currency, date_from: dateFrom, date_to: dateTo })}`)
      setStmt(data)
      if (!currency && data.currency_code) setCurrency(data.currency_code)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [vendorId, currency, dateFrom, dateTo])

  useEffect(() => { void load() }, [load])

  const doExport = async (fmt: 'csv' | 'xlsx') => {
    if (!stmt) return
    const cols: ExportColumn<VendorStatementLine>[] = [
      { header: 'Tracking #', value: r => r.tracking_number },
      { header: 'Invoice #', value: r => r.invoice_number },
      { header: 'Invoice Date', value: r => r.invoice_date ?? '' },
      { header: 'IDVS #', value: r => r.idvs_number },
      { header: 'Epicor AP Ref', value: r => r.epicor_ap_ref },
      { header: 'Currency', value: r => r.currency_code },
      { header: 'Obligation', value: r => r.obligation_amount },
      { header: 'Adjustments', value: r => r.approved_adjustments },
      { header: 'Verified Paid', value: r => r.verified_paid_amount },
      { header: 'Outstanding', value: r => r.outstanding_amount },
      { header: 'Due Date', value: r => r.due_date ?? '' },
      { header: 'Due Status', value: r => humanize(r.due_status) },
      { header: 'Stage', value: r => humanize(r.lifecycle_stage) },
    ]
    const base = `vendor-statement-${stmt.vendor_code}-${stmt.currency_code || 'ALL'}`
    setError('')
    try {
      if (fmt === 'csv') exportCsv(`${base}.csv`, stmt.lines, cols)
      else await exportXlsx(`${base}.xlsx`, stmt.lines, cols)
    } catch (caught) {
      setError((caught as Error).message)
      return
    }
    await receipt.send(() => recordInvoiceExport('vendor_statements', fmt, stmt.lines.length, `${stmt.vendor_code} ${stmt.currency_code}`))
  }

  const cols = useMemo<ColDef<VendorStatementLine>[]>(() => [
    {
      headerName: 'Tracking #', field: 'tracking_number', width: 145,
      cellRenderer: (p: ICellRendererParams<VendorStatementLine>) => p.data ? <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.canonical_invoice_id}`)} sx={{ fontSize: 12, textTransform: 'none', p: 0 }}>{p.data.tracking_number}</Button> : null,
    },
    { headerName: 'Invoice #', field: 'invoice_number', width: 140 },
    { headerName: 'Invoice Date', field: 'invoice_date', width: 112, valueFormatter: p => formatDate(p.value) },
    { headerName: 'IDVS #', field: 'idvs_number', width: 130, valueFormatter: p => p.value || '—' },
    { headerName: 'Epicor Ref', field: 'epicor_ap_ref', width: 125, valueFormatter: p => p.value || '—' },
    { headerName: 'Obligation', width: 125, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.obligation_amount) },
    { headerName: 'Adjustments', width: 120, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.approved_adjustments) },
    { headerName: 'Verified Paid', width: 125, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.verified_paid_amount) },
    { headerName: 'Outstanding', width: 130, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.outstanding_amount) },
    { headerName: 'Due Date', field: 'due_date', width: 112, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Due Status', field: 'due_status', width: 130, cellRenderer: (p: ICellRendererParams<VendorStatementLine>) => p.data ? <StatusDimensionTag dimension="due" value={p.data.due_status} /> : null },
    { headerName: 'Stage', field: 'lifecycle_stage', width: 140, cellRenderer: (p: ICellRendererParams<VendorStatementLine>) => p.data ? <StageTag value={p.data.lifecycle_stage} /> : null },
    {
      headerName: 'Flags', width: 110,
      cellRenderer: (p: ICellRendererParams<VendorStatementLine>) => p.data ? (
        <Stack direction="row" spacing={0.5}>
          {p.data.is_on_hold && <Tag tone="error">Hold</Tag>}
          {p.data.legacy_paid_unreconciled && <Tag tone="warning">Legacy</Tag>}
        </Stack>
      ) : null,
    },
  ], [navigate])

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Vendor Statements"
        subtitle="Native-currency departmental tracking statement — never combines distinct currencies and never fabricates opening balances."
        action={
          <Stack direction="row" spacing={1}>
            {stmt && can('invoice-processing:export') && (
              <>
                <Button size="small" variant="outlined" startIcon={<FileDownloadOutlined />} onClick={() => void doExport('csv')}>CSV</Button>
                <Button size="small" variant="outlined" startIcon={<FileDownloadOutlined />} onClick={() => void doExport('xlsx')}>XLSX</Button>
              </>
            )}
            <Button size="small" variant="outlined" startIcon={<Refresh />} onClick={() => void load()} disabled={loading}>Refresh</Button>
          </Stack>
        }
      />

      {receipt.notice}
      {error && <ErrorMessage message={error} />}

      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '8px', borderColor: 'divider' }}>
        <Grid container spacing={1.5}>
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField select fullWidth size="small" label="Vendor" value={vendorId} onChange={e => { setVendorId(e.target.value); setCurrency('') }}>
              {(refData?.vendors ?? []).map(v => <MenuItem key={v.id} value={v.id}>{v.vendor_code} — {v.vendor_name}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Native Currency" value={currency} onChange={e => setCurrency(e.target.value)}>
              <MenuItem value="">Auto / First</MenuItem>
              {(stmt?.available_currencies ?? []).map(c => <MenuItem key={c} value={c}>{c}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 3 }}><TextField fullWidth size="small" type="date" label="From Date" slotProps={{ inputLabel: { shrink: true } }} value={dateFrom} onChange={e => setDateFrom(e.target.value)} /></Grid>
          <Grid size={{ xs: 6, md: 3 }}><TextField fullWidth size="small" type="date" label="To Date" slotProps={{ inputLabel: { shrink: true } }} value={dateTo} onChange={e => setDateTo(e.target.value)} /></Grid>
        </Grid>
      </Paper>

      {stmt && (
        <>
          <Alert severity="info"><Typography sx={{ fontSize: 12 }}>{stmt.disclaimer}</Typography></Alert>
          {!stmt.opening_balance_supported && (
            <Caution cautionKey={`stmt-ob-${stmt.vendor_id}-${stmt.currency_code}`} page="vendor-statements" severity="warning" signature={[stmt.opening_balance_note]}>
              Opening balance withheld: {stmt.opening_balance_note}
            </Caution>
          )}
          <Grid container spacing={1.5}>
            <Grid size={{ xs: 6, md: 2.4 }}><StatCard label="Opening Balance" value={stmt.opening_balance_supported ? formatMoneyCcy(stmt.opening_balance, stmt.currency_code) : 'Withheld'} hint={stmt.opening_balance_supported ? 'Supported cutoff' : 'Incomplete prior history'} /></Grid>
            <Grid size={{ xs: 6, md: 2.4 }}><StatCard label="Period Obligations" value={formatMoneyCcy(stmt.period_obligations, stmt.currency_code)} /></Grid>
            <Grid size={{ xs: 6, md: 2.4 }}><StatCard label="Approved Adjustments" value={formatMoneyCcy(stmt.period_adjustments, stmt.currency_code)} /></Grid>
            <Grid size={{ xs: 6, md: 2.4 }}><StatCard label="Verified Payments" value={formatMoneyCcy(stmt.period_payments, stmt.currency_code)} tone="positive" /></Grid>
            <Grid size={{ xs: 12, md: 2.4 }}><StatCard label="Closing Outstanding" value={formatMoneyCcy(stmt.closing_outstanding, stmt.currency_code)} tone={Number(stmt.closing_outstanding) > 0 ? 'warning' : 'positive'} /></Grid>
          </Grid>
          <SectionCard title={`${stmt.vendor_code} — ${stmt.vendor_name} (${stmt.currency_code || 'No currency'})`} subtitle={`${stmt.lines.length} statement line(s)`} bodyPadding={0}>
            <DataTable rows={stmt.lines} columns={cols} rowKey="canonical_invoice_id" canExport={false} rowHeight={40} />
          </SectionCard>
        </>
      )}
    </Stack>
  )
}
