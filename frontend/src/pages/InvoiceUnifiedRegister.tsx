import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  BookmarkAddOutlined, DeleteOutline, FileDownloadOutlined, FilterAltOffOutlined,
  LaunchOutlined, OpenInNewOutlined, Refresh, SearchOutlined,
} from '@mui/icons-material'
import {
  Alert, Button, Checkbox, Chip, FormControlLabel, Grid, IconButton, InputAdornment,
  MenuItem, Pagination, Paper, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, FormDialog, PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { SectionCard } from '../components/ui/SectionCard'
import { CurrencyBalancesSummary, StageTag, StatusDimensionTag, formatMoneyCcy } from '../components/invoice/InvoiceStatusTags'
import { useAuth } from '../context/AuthContext'
import { recordInvoiceExport } from '../lib/invoiceExport'
import { useExportReceipt } from '../lib/exportReceipt'
import { api, body } from '../lib/api'
import { exportCsv, exportXlsx, type ExportColumn } from '../lib/export'
import { formatDate } from '../lib/invoiceCalculations'
import {
  STAGE_LABELS, buildQuery, humanize,
  type CanonicalInvoiceSummary, type PaginatedInvoices, type SavedView,
} from '../lib/invoiceManagement'
import type { InvoiceReference } from '../lib/invoiceProcessing'

type Filters = {
  search: string
  lifecycle_stage: string
  intake_status: string
  idvs_status: string
  accounts_status: string
  epicor_status: string
  payment_status: string
  exception_status: string
  reconciliation_status: string
  due_status: string
  vendor_id: string
  currency_code: string
  block_id: string
  rig_id: string
  well_id: string
  assigned_user_id: string
  on_hold: string
  overdue: string
  legacy_unreconciled: string
  date_field: string
  date_from: string
  date_to: string
  sort_by: string
  sort_dir: 'asc' | 'desc'
}

const emptyFilters: Filters = {
  search: '', lifecycle_stage: '', intake_status: '', idvs_status: '', accounts_status: '',
  epicor_status: '', payment_status: '', exception_status: '', reconciliation_status: '',
  due_status: '', vendor_id: '', currency_code: '', block_id: '', rig_id: '', well_id: '',
  assigned_user_id: '', on_hold: '', overdue: '', legacy_unreconciled: '',
  date_field: 'receipt_date', date_from: '', date_to: '', sort_by: 'created_at', sort_dir: 'desc',
}

export default function InvoiceUnifiedRegister() {
  const receipt = useExportReceipt()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { can } = useAuth()

  const [filters, setFilters] = useState<Filters>(() => ({
    ...emptyFilters,
    lifecycle_stage: searchParams.get('lifecycle_stage') ?? '',
    intake_status: searchParams.get('intake_status') ?? '',
    idvs_status: searchParams.get('idvs_status') ?? '',
    accounts_status: searchParams.get('accounts_status') ?? '',
    epicor_status: searchParams.get('epicor_status') ?? '',
    payment_status: searchParams.get('payment_status') ?? '',
    exception_status: searchParams.get('exception_status') ?? '',
    reconciliation_status: searchParams.get('reconciliation_status') ?? '',
    due_status: searchParams.get('due_status') ?? '',
    vendor_id: searchParams.get('vendor_id') ?? '',
    currency_code: searchParams.get('currency_code') ?? '',
    on_hold: searchParams.get('on_hold') ?? '',
    overdue: searchParams.get('overdue') ?? '',
    legacy_unreconciled: searchParams.get('legacy_unreconciled') ?? '',
  }))
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const [refData, setRefData] = useState<InvoiceReference | null>(null)
  const [views, setViews] = useState<SavedView[]>([])
  const [result, setResult] = useState<PaginatedInvoices | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [saveOpen, setSaveOpen] = useState(false)
  const [viewName, setViewName] = useState('')
  const [viewShared, setViewShared] = useState(false)
  const [saveBusy, setSaveBusy] = useState(false)

  useEffect(() => {
    void api<InvoiceReference>('/invoice-processing/reference').then(setRefData).catch(() => undefined)
    void api<SavedView[]>('/invoice-processing/saved-views?scope=register').then(setViews).catch(() => undefined)
  }, [])

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const qs = buildQuery({
        ...filters,
        on_hold: filters.on_hold === 'true' ? true : undefined,
        overdue: filters.overdue === 'true' ? true : undefined,
        legacy_unreconciled: filters.legacy_unreconciled === 'true' ? true : undefined,
        page, page_size: pageSize,
      })
      setResult(await api<PaginatedInvoices>(`/invoice-processing/canonical${qs}`))
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [filters, page, pageSize])

  useEffect(() => { void load() }, [load])

  const setF = <K extends keyof Filters>(k: K, v: Filters[K]) => {
    setFilters(prev => ({ ...prev, [k]: v }))
    setPage(1)
  }

  const applyView = (v: SavedView) => {
    setFilters({
      search: v.filter_search,
      lifecycle_stage: v.filter_lifecycle_stage,
      intake_status: v.filter_intake_status,
      idvs_status: v.filter_idvs_status,
      accounts_status: v.filter_accounts_status,
      epicor_status: v.filter_epicor_status,
      payment_status: v.filter_payment_status,
      exception_status: v.filter_exception_status,
      reconciliation_status: v.filter_reconciliation_status,
      due_status: v.filter_due_status,
      vendor_id: v.filter_vendor_id,
      currency_code: v.filter_currency,
      block_id: v.filter_block_id,
      rig_id: v.filter_rig_id,
      well_id: v.filter_well_id,
      assigned_user_id: v.filter_assigned_user_id,
      on_hold: v.filter_on_hold ? 'true' : '',
      overdue: v.filter_overdue ? 'true' : '',
      legacy_unreconciled: '',
      date_field: v.filter_date_field || 'receipt_date',
      date_from: v.filter_date_from ?? '',
      date_to: v.filter_date_to ?? '',
      sort_by: v.sort_by || 'created_at',
      sort_dir: v.sort_dir || 'desc',
    })
    setPage(1)
  }

  const saveCurrentView = async () => {
    if (!viewName.trim()) return
    setSaveBusy(true)
    try {
      const created = await api<SavedView>('/invoice-processing/saved-views', {
        method: 'POST',
        body: body({
          scope: 'register', name: viewName.trim(), is_shared: viewShared,
          filter_search: filters.search, filter_lifecycle_stage: filters.lifecycle_stage,
          filter_intake_status: filters.intake_status, filter_idvs_status: filters.idvs_status,
          filter_accounts_status: filters.accounts_status, filter_epicor_status: filters.epicor_status,
          filter_payment_status: filters.payment_status, filter_exception_status: filters.exception_status,
          filter_reconciliation_status: filters.reconciliation_status, filter_due_status: filters.due_status,
          filter_vendor_id: filters.vendor_id, filter_currency: filters.currency_code,
          filter_block_id: filters.block_id, filter_rig_id: filters.rig_id,
          filter_well_id: filters.well_id, filter_assigned_user_id: filters.assigned_user_id,
          filter_date_field: filters.date_field, filter_date_from: filters.date_from || null,
          filter_date_to: filters.date_to || null,
          filter_on_hold: filters.on_hold === 'true' ? true : null,
          filter_overdue: filters.overdue === 'true' ? true : null,
          sort_by: filters.sort_by, sort_dir: filters.sort_dir,
          hidden_columns: '', pinned_columns: '', is_default: false,
        }),
      })
      setViews(prev => [...prev, created])
      setSaveOpen(false); setViewName(''); setViewShared(false)
      setNotice(`Saved view "${created.name}".`)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setSaveBusy(false)
    }
  }

  const deleteView = async (id: string) => {
    try {
      await api(`/invoice-processing/saved-views/${id}`, { method: 'DELETE' })
      setViews(prev => prev.filter(v => v.id !== id))
    } catch (caught) {
      setError((caught as Error).message)
    }
  }

  const handleExport = async (fmt: 'csv' | 'xlsx') => {
    const items = result?.items ?? []
    const cols: ExportColumn<CanonicalInvoiceSummary>[] = [
      { header: 'Tracking #', value: r => r.tracking_number },
      { header: 'Invoice #', value: r => r.invoice_number },
      { header: 'Vendor Code', value: r => r.vendor_code },
      { header: 'Vendor Name', value: r => r.vendor_name },
      { header: 'PO/SO', value: r => r.order_number },
      { header: 'Receipt Date', value: r => r.receipt_date ?? '' },
      { header: 'Invoice Date', value: r => r.invoice_date ?? '' },
      { header: 'Due Date', value: r => r.due_date ?? '' },
      { header: 'Due Status', value: r => humanize(r.due_status) },
      { header: 'Currency', value: r => r.currency_code },
      { header: 'Original Amount', value: r => r.original_amount ?? '' },
      { header: 'Verified Amount', value: r => r.verified_amount ?? '' },
      { header: 'Net Payable', value: r => r.net_payable_amount ?? '' },
      { header: 'Outstanding', value: r => r.balances.map(b => `${b.currency_code} ${b.outstanding_amount}`).join(' | ') },
      { header: 'Lifecycle Stage', value: r => humanize(r.lifecycle_stage) },
      { header: 'Intake Status', value: r => humanize(r.intake_status) },
      { header: 'IDVS #', value: r => r.active_idvs_number },
      { header: 'IDVS Status', value: r => humanize(r.idvs_status) },
      { header: 'Accounts Status', value: r => humanize(r.accounts_status) },
      { header: 'Epicor AP Ref', value: r => r.epicor_ap_ref },
      { header: 'Epicor Status', value: r => humanize(r.epicor_status) },
      { header: 'Payment Status', value: r => humanize(r.payment_status) },
      { header: 'Reconciliation', value: r => humanize(r.reconciliation_status) },
      { header: 'On Hold', value: r => r.is_on_hold ? 'Yes' : 'No' },
      { header: 'Assigned To', value: r => r.assigned_user_name },
    ]
    setError('')
    try {
      if (fmt === 'csv') exportCsv('unified-invoice-register.csv', items, cols)
      else await exportXlsx('unified-invoice-register.xlsx', items, cols)
    } catch (caught) {
      setError((caught as Error).message)
      return
    }
    await receipt.send(() => recordInvoiceExport('unified_register', fmt, items.length, filters.lifecycle_stage || filters.search || 'all'))
  }

  const columns = useMemo<ColDef<CanonicalInvoiceSummary>[]>(() => [
    {
      headerName: 'Tracking #', field: 'tracking_number', width: 150, pinned: 'left',
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? (
        <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.id}`)} sx={{ fontSize: 12, fontWeight: 600, textTransform: 'none', p: 0, minWidth: 0 }}>
          {p.data.tracking_number}
        </Button>
      ) : null,
    },
    { headerName: 'Invoice #', field: 'invoice_number', width: 140, valueFormatter: p => p.value || 'Pending' },
    { headerName: 'Vendor', field: 'vendor_name', minWidth: 180, flex: 1, valueFormatter: p => p.value || 'Unassigned' },
    { headerName: 'Stage', field: 'lifecycle_stage', width: 145, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StageTag value={p.data.lifecycle_stage} /> : null },
    { headerName: 'Intake', field: 'intake_status', width: 135, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="intake" value={p.data.intake_status} /> : null },
    { headerName: 'IDVS #', field: 'active_idvs_number', width: 135, valueFormatter: p => p.value || '—' },
    { headerName: 'IDVS Status', field: 'idvs_status', width: 135, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="idvs" value={p.data.idvs_status} /> : null },
    { headerName: 'Accounts', field: 'accounts_status', width: 135, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="accounts" value={p.data.accounts_status} /> : null },
    { headerName: 'Epicor', field: 'epicor_status', width: 135, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="epicor" value={p.data.epicor_status} /> : null },
    { headerName: 'Epicor Ref', field: 'epicor_ap_ref', width: 130, valueFormatter: p => p.value || '—' },
    { headerName: 'Payment', field: 'payment_status', width: 140, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="payment" value={p.data.payment_status} /> : null },
    { headerName: 'Original', width: 135, type: 'rightAligned', valueGetter: p => formatMoneyCcy(p.data?.original_amount, p.data?.currency_code) },
    { headerName: 'Net Payable', width: 135, type: 'rightAligned', valueGetter: p => formatMoneyCcy(p.data?.net_payable_amount, p.data?.currency_code) },
    { headerName: 'Outstanding', width: 150, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <CurrencyBalancesSummary balances={p.data.balances} fallbackAmount={p.data.original_amount} fallbackCurrency={p.data.currency_code} /> : null },
    { headerName: 'Due Date', field: 'due_date', width: 112, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Due Status', field: 'due_status', width: 135, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="due" value={p.data.due_status} /> : null },
    { headerName: 'Reconciliation', field: 'reconciliation_status', width: 130, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="recon" value={p.data.reconciliation_status} /> : null },
    { headerName: 'Exception', field: 'exception_status', width: 115, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="exception" value={p.data.exception_status} /> : null },
    { headerName: 'SLA', field: 'sla_state', width: 105, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="sla" value={p.data.sla_state} /> : null },
    { headerName: 'PO / SO', field: 'order_number', width: 120, hide: true },
    { headerName: 'Block', field: 'block_name', width: 120, hide: true },
    { headerName: 'Rig', field: 'rig_name', width: 120, hide: true },
    { headerName: 'Well', field: 'well_name', width: 120, hide: true },
    { headerName: 'Receipt Date', field: 'receipt_date', width: 112, hide: true, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Invoice Date', field: 'invoice_date', width: 112, hide: true, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Assigned', field: 'assigned_user_name', width: 130, hide: true },
    {
      headerName: 'Open', width: 88, pinned: 'right', sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? (
        <Stack direction="row" spacing={0.25} alignItems="center" sx={{ height: '100%' }}>
          <Tooltip title="Invoice Workspace">
            <IconButton size="small" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.id}`)}><LaunchOutlined sx={{ fontSize: 15 }} /></IconButton>
          </Tooltip>
          {p.data.active_idvs_id && (
            <Tooltip title="Open IDVS">
              <IconButton size="small" onClick={() => navigate(`/invoice-processing/idvs/${p.data!.active_idvs_id}/view`)}><OpenInNewOutlined sx={{ fontSize: 15 }} /></IconButton>
            </Tooltip>
          )}
        </Stack>
      ) : null,
    },
  ], [navigate])

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Unified Invoice Register"
        subtitle="Single authoritative row per canonical invoice showing all 8 independent status dimensions, linked IDVS, Epicor reference and native-currency outstanding balance."
        action={
          <Stack direction="row" spacing={1}>
            <Button variant="outlined" size="small" startIcon={<BookmarkAddOutlined />} onClick={() => setSaveOpen(true)}>Save View</Button>
            {can('invoice-processing:export') && (
              <>
                <Button variant="outlined" size="small" startIcon={<FileDownloadOutlined />} onClick={() => void handleExport('csv')}>CSV</Button>
                <Button variant="outlined" size="small" startIcon={<FileDownloadOutlined />} onClick={() => void handleExport('xlsx')}>XLSX</Button>
              </>
            )}
            <Button variant="outlined" size="small" startIcon={<Refresh />} onClick={() => void load()} disabled={loading}>Refresh</Button>
          </Stack>
        }
      />

      {receipt.notice}
      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      {views.length > 0 && (
        <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap alignItems="center">
          <Typography sx={{ fontSize: 12, color: 'text.secondary', mr: 0.5 }}>Saved views:</Typography>
          {views.map(v => (
            <Chip
              key={v.id} size="small" variant="outlined" clickable
              label={v.is_shared ? `${v.name} (Shared)` : v.name}
              onClick={() => applyView(v)}
              onDelete={() => void deleteView(v.id)}
              deleteIcon={<DeleteOutline sx={{ fontSize: 14 }} />}
              sx={{ fontSize: 11.5, borderRadius: '6px' }}
            />
          ))}
        </Stack>
      )}

      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '8px', borderColor: 'divider' }}>
        <Grid container spacing={1.25} alignItems="center">
          <Grid size={{ xs: 12, md: 3 }}>
            <TextField
              fullWidth size="small" placeholder="Search tracking, inv #, vendor, PO, IDVS, Epicor..."
              value={filters.search} onChange={e => setF('search', e.target.value)}
              slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchOutlined sx={{ fontSize: 16 }} /></InputAdornment> } }}
            />
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Lifecycle Stage" value={filters.lifecycle_stage} onChange={e => setF('lifecycle_stage', e.target.value)}>
              <MenuItem value="">All stages</MenuItem>
              {Object.entries(STAGE_LABELS).map(([k, v]) => <MenuItem key={k} value={k}>{v}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Payment" value={filters.payment_status} onChange={e => setF('payment_status', e.target.value)}>
              <MenuItem value="">All</MenuItem>
              {['unpaid', 'unverified_only', 'partially_settled', 'fully_settled', 'over_allocated', 'unknown_unreconciled'].map(s => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Due Status" value={filters.due_status} onChange={e => setF('due_status', e.target.value)}>
              <MenuItem value="">All</MenuItem>
              {['overdue', 'due_soon', 'not_due', 'due_date_unknown', 'settled'].map(s => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Vendor" value={filters.vendor_id} onChange={e => setF('vendor_id', e.target.value)}>
              <MenuItem value="">All vendors</MenuItem>
              {(refData?.vendors ?? []).map(v => <MenuItem key={v.id} value={v.id}>{v.vendor_code} — {v.vendor_name}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 1 }}>
            <TextField select fullWidth size="small" label="CCY" value={filters.currency_code} onChange={e => setF('currency_code', e.target.value)}>
              <MenuItem value="">All</MenuItem>
              {(refData?.currencies ?? []).map(c => <MenuItem key={c.currency_code} value={c.currency_code}>{c.currency_code}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Epicor" value={filters.epicor_status} onChange={e => setF('epicor_status', e.target.value)}>
              <MenuItem value="">All</MenuItem>
              {['not_registered', 'registered', 'pending_approval', 'approved', 'rejected', 'cancelled'].map(s => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Reconciliation" value={filters.reconciliation_status} onChange={e => setF('reconciliation_status', e.target.value)}>
              <MenuItem value="">All</MenuItem>
              {['not_reconciled', 'matched', 'mismatch', 'requires_review'].map(s => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Sort By" value={filters.sort_by} onChange={e => setF('sort_by', e.target.value)}>
              <MenuItem value="created_at">Created Date</MenuItem>
              <MenuItem value="receipt_date">Receipt Date</MenuItem>
              <MenuItem value="invoice_date">Invoice Date</MenuItem>
              <MenuItem value="due_date">Due Date</MenuItem>
              <MenuItem value="tracking_number">Tracking #</MenuItem>
              <MenuItem value="vendor_name">Vendor</MenuItem>
              <MenuItem value="last_activity_at">Last Activity</MenuItem>
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 1.5 }}>
            <TextField select fullWidth size="small" label="Order" value={filters.sort_dir} onChange={e => setF('sort_dir', e.target.value as 'asc' | 'desc')}>
              <MenuItem value="desc">Newest</MenuItem>
              <MenuItem value="asc">Oldest</MenuItem>
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, md: 4.5 }}>
            <Stack direction="row" spacing={0.5} flexWrap="wrap" alignItems="center" justifyContent="flex-end">
              <Chip size="small" label="On Hold" variant={filters.on_hold === 'true' ? 'filled' : 'outlined'} color={filters.on_hold === 'true' ? 'error' : 'default'} onClick={() => setF('on_hold', filters.on_hold === 'true' ? '' : 'true')} sx={{ fontSize: 11.5 }} />
              <Chip size="small" label="Overdue" variant={filters.overdue === 'true' ? 'filled' : 'outlined'} color={filters.overdue === 'true' ? 'error' : 'default'} onClick={() => setF('overdue', filters.overdue === 'true' ? '' : 'true')} sx={{ fontSize: 11.5 }} />
              <Chip size="small" label="Legacy Unreconciled" variant={filters.legacy_unreconciled === 'true' ? 'filled' : 'outlined'} color={filters.legacy_unreconciled === 'true' ? 'warning' : 'default'} onClick={() => setF('legacy_unreconciled', filters.legacy_unreconciled === 'true' ? '' : 'true')} sx={{ fontSize: 11.5 }} />
              <Button size="small" variant="text" startIcon={<FilterAltOffOutlined />} onClick={() => { setFilters(emptyFilters); setPage(1) }}>Reset</Button>
            </Stack>
          </Grid>
        </Grid>
      </Paper>

      <SectionCard
        title="Canonical Invoices"
        subtitle={result ? `Showing page ${result.page} of ${Math.max(1, result.total_pages)} (${result.total} distinct invoice records).` : 'Loading...'}
        meta={<Tag tone="info">No double-counting · Native currency</Tag>}
        bodyPadding={0}
        footer={result && result.total > 0 ? (
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ px: 2, py: 1 }}>
            <Stack direction="row" spacing={1} alignItems="center">
              <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>Rows per page:</Typography>
              <TextField select size="small" value={pageSize} onChange={e => { setPageSize(Number(e.target.value)); setPage(1) }} sx={{ width: 82 }}>
                {[20, 50, 100].map(n => <MenuItem key={n} value={n}>{n}</MenuItem>)}
              </TextField>
            </Stack>
            <Pagination count={Math.max(1, result.total_pages)} page={page} onChange={(_, p) => setPage(p)} size="small" color="primary" />
          </Stack>
        ) : undefined}
      >
        <DataTable rows={result?.items ?? []} columns={columns} columnsControl canExport={false} rowHeight={42} />
      </SectionCard>

      <FormDialog open={saveOpen} title="Save Register View" onClose={() => setSaveOpen(false)} onSubmit={() => void saveCurrentView()} busy={saveBusy} submitLabel="Save View" maxWidth="xs">
        <Stack spacing={1.5}>
          <TextField fullWidth size="small" required label="View Name" value={viewName} onChange={e => setViewName(e.target.value)} />
          {can('invoice-processing:configure') && (
            <FormControlLabel
              control={<Checkbox size="small" checked={viewShared} onChange={e => setViewShared(e.target.checked)} />}
              label={<Typography sx={{ fontSize: 12.5 }}>Share with entire workspace</Typography>}
            />
          )}
        </Stack>
      </FormDialog>
    </Stack>
  )
}
