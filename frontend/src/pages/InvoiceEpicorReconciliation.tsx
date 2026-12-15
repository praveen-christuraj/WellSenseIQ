import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Add, CheckCircleOutline, DeleteOutline, FileDownloadOutlined, Refresh,
  SyncOutlined, UploadFileOutlined,
} from '@mui/icons-material'
import {
  Alert, Box, Button, Checkbox, FormControlLabel, Grid, IconButton, MenuItem,
  Paper, Stack, Tab, Tabs, TextField, Typography,
} from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, FormDialog, PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { SectionCard } from '../components/ui/SectionCard'
import { StatCard } from '../components/ui/StatCard'
import { useAuth } from '../context/AuthContext'
import { api, body, downloadFile, uploadFiles } from '../lib/api'
import { formatDate } from '../lib/invoiceCalculations'
import {
  humanize,
  type ConnectorStatus, type ReconciliationBatch, type ReconciliationBatchDetail,
  type ReconciliationMapping, type ReconciliationRow,
} from '../lib/invoiceManagement'
import { formatWatDateTime } from '../lib/time'

const MAPPING_FIELDS: { key: keyof ReconciliationMapping; label: string }[] = [
  { key: 'col_ap_ref', label: 'Epicor AP Ref' },
  { key: 'col_invoice_number', label: 'Invoice Number' },
  { key: 'col_vendor_code', label: 'Vendor Code' },
  { key: 'col_vendor_name', label: 'Vendor Name' },
  { key: 'col_invoice_date', label: 'Invoice Date' },
  { key: 'col_currency', label: 'Currency' },
  { key: 'col_invoice_amount', label: 'Invoice Amount' },
  { key: 'col_status', label: 'Epicor Status' },
  { key: 'col_registered_date', label: 'Registered Date' },
  { key: 'col_approved_date', label: 'Approved Date' },
  { key: 'col_payment_ref', label: 'Payment Ref' },
  { key: 'col_payment_date', label: 'Payment Date' },
  { key: 'col_paid_amount', label: 'Paid Amount' },
  { key: 'col_payment_currency', label: 'Payment Currency' },
  { key: 'col_scheduled_date', label: 'Scheduled Pay Date' },
  { key: 'col_company', label: 'Company' },
  { key: 'col_remarks', label: 'Remarks' },
]

export default function InvoiceEpicorReconciliation() {
  const navigate = useNavigate()
  const { can } = useAuth()
  const [tab, setTab] = useState(0)
  const [connector, setConnector] = useState<ConnectorStatus | null>(null)
  const [mappings, setMappings] = useState<ReconciliationMapping[]>([])
  const [batches, setBatches] = useState<ReconciliationBatch[]>([])
  const [activeBatch, setActiveBatch] = useState<ReconciliationBatchDetail | null>(null)
  const [selectedMappingId, setSelectedMappingId] = useState('')
  const [uploadRemarks, setUploadRemarks] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Commit dialog
  const [commitOpen, setCommitOpen] = useState(false)
  const [createPayments, setCreatePayments] = useState(false)
  const [autoVerifyPayments, setAutoVerifyPayments] = useState(false)
  const [commitRemarks, setCommitRemarks] = useState('')

  // Mapping dialog
  const [mapOpen, setMapOpen] = useState(false)
  const [mapForm, setMapForm] = useState<Record<string, string | boolean>>({ name: '', description: '', is_default: false, epicor_company_default: '' })

  const load = useCallback(async () => {
    setError('')
    try {
      const [cRes, mRes, bRes] = await Promise.all([
        api<ConnectorStatus>('/invoice-processing/reconciliation/connector-status'),
        api<ReconciliationMapping[]>('/invoice-processing/reconciliation/mappings'),
        api<ReconciliationBatch[]>('/invoice-processing/reconciliation/batches'),
      ])
      setConnector(cRes); setMappings(mRes); setBatches(bRes)
      const def = mRes.find(m => m.is_default)
      if (def) setSelectedMappingId(prev => prev || def.id)
    } catch (caught) {
      setError((caught as Error).message)
    }
  }, [])

  useEffect(() => { void load() }, [load])

  const openBatch = async (batchId: string) => {
    setBusy(true); setError('')
    try {
      setActiveBatch(await api<ReconciliationBatchDetail>(`/invoice-processing/reconciliation/batches/${batchId}`))
      setTab(0)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const handleUpload = async (file: File | undefined) => {
    if (!file) return
    setBusy(true); setError('')
    try {
      const form: Record<string, string> = {}
      if (selectedMappingId) form.mapping_id = selectedMappingId
      if (uploadRemarks.trim()) form.remarks = uploadRemarks.trim()
      const detail = await uploadFiles<ReconciliationBatchDetail>('/invoice-processing/reconciliation/batches/upload', [file], form, 'file')
      setActiveBatch(detail)
      setUploadRemarks('')
      setNotice(`Preview ready for batch ${detail.batch_number}: ${detail.total_rows} row(s), ${detail.matched_rows} matched, ${detail.conflict_rows} conflict(s), ${detail.unmatched_rows} unmatched.`)
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const setRowDecision = async (row: ReconciliationRow, decision: 'apply' | 'skip') => {
    if (!activeBatch) return
    try {
      const updated = await api<ReconciliationBatchDetail>(`/invoice-processing/reconciliation/batches/${activeBatch.id}/review`, {
        method: 'POST',
        body: body({ decisions: [{ row_id: row.id, review_decision: decision, matched_invoice_id: row.matched_invoice_id }] }),
      })
      setActiveBatch(updated)
    } catch (caught) {
      setError((caught as Error).message)
    }
  }

  const handleCommit = async () => {
    if (!activeBatch) return
    setBusy(true); setError('')
    try {
      const updated = await api<ReconciliationBatchDetail>(`/invoice-processing/reconciliation/batches/${activeBatch.id}/commit`, {
        method: 'POST',
        body: body({
          create_payments_when_present: createPayments,
          auto_verify_imported_payments: autoVerifyPayments,
          remarks: commitRemarks.trim(),
        }),
      })
      setActiveBatch(updated)
      setCommitOpen(false)
      setNotice(`Committed batch ${updated.batch_number}: ${updated.committed_rows} row(s) applied, ${updated.skipped_rows} skipped.`)
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const saveMapping = async () => {
    setBusy(true); setError('')
    try {
      const payload: Record<string, string | boolean> = {
        name: String(mapForm.name ?? '').trim(),
        description: String(mapForm.description ?? '').trim(),
        is_default: Boolean(mapForm.is_default),
        epicor_company_default: String(mapForm.epicor_company_default ?? '').trim(),
      }
      for (const f of MAPPING_FIELDS) payload[f.key] = String(mapForm[f.key] ?? '').trim()
      await api('/invoice-processing/reconciliation/mappings', { method: 'POST', body: body(payload) })
      setMapOpen(false)
      setNotice('Reconciliation column mapping saved.')
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const batchCols = useMemo<ColDef<ReconciliationBatch>[]>(() => [
    {
      headerName: 'Batch #', field: 'batch_number', width: 145,
      cellRenderer: (p: ICellRendererParams<ReconciliationBatch>) => p.data ? (
        <Button size="small" variant="text" onClick={() => void openBatch(p.data!.id)} sx={{ fontSize: 12, fontWeight: 600, textTransform: 'none', p: 0 }}>{p.data.batch_number}</Button>
      ) : null,
    },
    { headerName: 'File Name', field: 'file_name', flex: 1, minWidth: 180 },
    { headerName: 'Status', field: 'status', width: 115, cellRenderer: (p: ICellRendererParams<ReconciliationBatch>) => p.data ? <Tag tone={p.data.status === 'committed' ? 'success' : p.data.status === 'failed' ? 'error' : 'info'}>{humanize(p.data.status)}</Tag> : null },
    { headerName: 'Rows', field: 'total_rows', width: 75, type: 'rightAligned' },
    { headerName: 'Matched', field: 'matched_rows', width: 85, type: 'rightAligned' },
    { headerName: 'Conflicts', field: 'conflict_rows', width: 85, type: 'rightAligned' },
    { headerName: 'Unmatched', field: 'unmatched_rows', width: 95, type: 'rightAligned' },
    { headerName: 'Committed', field: 'committed_rows', width: 95, type: 'rightAligned' },
    { headerName: 'Uploaded', field: 'created_at', width: 155, valueFormatter: p => formatWatDateTime(p.value) },
  ], [])

  const rowCols = useMemo<ColDef<ReconciliationRow>[]>(() => [
    { headerName: '#', field: 'row_number', width: 60, type: 'rightAligned' },
    { headerName: 'Match', field: 'match_status', width: 120, cellRenderer: (p: ICellRendererParams<ReconciliationRow>) => p.data ? <Tag tone={p.data.match_status === 'matched' ? 'success' : p.data.match_status === 'conflict' || p.data.match_status === 'ambiguous' || p.data.match_status === 'invalid' ? 'error' : 'warning'}>{humanize(p.data.match_status)}</Tag> : null },
    {
      headerName: 'Matched Invoice', width: 145,
      cellRenderer: (p: ICellRendererParams<ReconciliationRow>) => p.data?.matched_invoice_id ? (
        <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.matched_invoice_id}`)} sx={{ fontSize: 12, textTransform: 'none', p: 0 }}>{p.data.matched_tracking_number}</Button>
      ) : '—',
    },
    { headerName: 'Epicor AP Ref', field: 'raw_ap_ref', width: 125 },
    { headerName: 'Raw Inv #', field: 'raw_invoice_number', width: 125 },
    { headerName: 'Vendor', field: 'raw_vendor_code', width: 105 },
    { headerName: 'CCY', field: 'parsed_currency', width: 65 },
    { headerName: 'Amount', field: 'raw_invoice_amount', width: 110, type: 'rightAligned' },
    { headerName: 'Status', field: 'normalized_status', width: 125, valueFormatter: p => humanize(p.value) },
    { headerName: 'Paid Amt', field: 'raw_paid_amount', width: 105, type: 'rightAligned' },
    { headerName: 'Pay Date', field: 'parsed_payment_date', width: 105, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Issue / Conflict', flex: 1, minWidth: 180, valueGetter: p => p.data?.validation_error || p.data?.conflict_detail || '—' },
    { headerName: 'Decision', field: 'review_decision', width: 100, cellRenderer: (p: ICellRendererParams<ReconciliationRow>) => p.data ? <Tag tone={p.data.review_decision === 'apply' ? 'success' : p.data.review_decision === 'skip' ? 'neutral' : 'info'}>{humanize(p.data.review_decision)}</Tag> : null },
    {
      headerName: 'Review', width: 125, pinned: 'right', sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<ReconciliationRow>) => {
        const r = p.data
        if (!r || !activeBatch || activeBatch.status !== 'preview' || !can('invoice-processing:reconcile')) return null
        return (
          <Stack direction="row" spacing={0.5} alignItems="center" sx={{ height: '100%' }}>
            {r.matched_invoice_id && <Button size="small" onClick={() => void setRowDecision(r, 'apply')} sx={{ fontSize: 11, textTransform: 'none', minWidth: 0 }}>Apply</Button>}
            <Button size="small" color="inherit" onClick={() => void setRowDecision(r, 'skip')} sx={{ fontSize: 11, textTransform: 'none', minWidth: 0 }}>Skip</Button>
          </Stack>
        )
      },
    },
  ], [activeBatch, can, navigate])

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Epicor Reconciliation"
        subtitle="Upload Epicor CSV/XLSX exports, preview matches & conflicts, review decisions and commit verified ERP status updates idempotently."
        action={
          <Button size="small" variant="outlined" startIcon={<Refresh />} onClick={() => void load()} disabled={busy}>Refresh</Button>
        }
      />

      {connector && (
        <Alert severity="info" icon={<SyncOutlined />}>
          <strong>{connector.connector_name}</strong> ({connector.is_configured ? 'Configured' : 'Read-only boundary · Not connected'}) — {connector.note}
        </Alert>
      )}
      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <Paper variant="outlined" sx={{ borderRadius: '8px', borderColor: 'divider' }}>
        <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ borderBottom: '1px solid', borderColor: 'divider', px: 1 }}>
          <Tab label="Import & Preview" sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Batch History (${batches.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Column Mappings (${mappings.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
        </Tabs>

        <Box sx={{ p: 2 }}>
          {tab === 0 && (
            <Stack spacing={2}>
              {can('invoice-processing:reconcile') && (
                <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '6px' }}>
                  <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap>
                    <TextField select size="small" label="Column Mapping Profile" value={selectedMappingId} onChange={e => setSelectedMappingId(e.target.value)} sx={{ minWidth: 230 }}>
                      <MenuItem value="">Auto-detect standard headers</MenuItem>
                      {mappings.map(m => <MenuItem key={m.id} value={m.id}>{m.name}{m.is_default ? ' (Default)' : ''}</MenuItem>)}
                    </TextField>
                    <TextField size="small" label="Batch Remarks (optional)" value={uploadRemarks} onChange={e => setUploadRemarks(e.target.value)} sx={{ minWidth: 220 }} />
                    <Button variant="contained" size="small" component="label" startIcon={<UploadFileOutlined />} disabled={busy}>
                      Upload CSV / XLSX (Preview)
                      <input type="file" hidden accept=".csv,.xlsx" onChange={e => { void handleUpload(e.target.files?.[0]); e.target.value = '' }} />
                    </Button>
                  </Stack>
                </Paper>
              )}

              {activeBatch && (
                <Stack spacing={2}>
                  <Stack direction="row" justifyContent="space-between" alignItems="center" flexWrap="wrap" useFlexGap>
                    <Stack direction="row" spacing={1} alignItems="center">
                      <Typography sx={{ fontSize: 15, fontWeight: 700 }}>{activeBatch.batch_number}</Typography>
                      <Tag tone={activeBatch.status === 'committed' ? 'success' : 'info'}>{humanize(activeBatch.status)}</Tag>
                      {activeBatch.is_duplicate_file && <Tag tone="warning">Duplicate File SHA</Tag>}
                      <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{activeBatch.file_name} · {activeBatch.absent_invoice_count} submitted invoice(s) absent from file</Typography>
                    </Stack>
                    <Stack direction="row" spacing={1}>
                      {can('invoice-processing:export') && (
                        <>
                          <Button size="small" variant="outlined" startIcon={<FileDownloadOutlined />} onClick={() => void downloadFile(`/invoice-processing/reconciliation/batches/${activeBatch.id}/export`, `${activeBatch.batch_number}.csv`)}>Export All</Button>
                          <Button size="small" variant="outlined" startIcon={<FileDownloadOutlined />} onClick={() => void downloadFile(`/invoice-processing/reconciliation/batches/${activeBatch.id}/export?errors_only=true`, `${activeBatch.batch_number}-errors.csv`)}>Export Errors</Button>
                        </>
                      )}
                      {activeBatch.status === 'preview' && can('invoice-processing:reconcile-commit') && (
                        <Button size="small" variant="contained" color="success" startIcon={<CheckCircleOutline />} onClick={() => setCommitOpen(true)}>Commit Batch</Button>
                      )}
                    </Stack>
                  </Stack>
                  <Grid container spacing={1.25}>
                    <Grid size={{ xs: 6, md: 2 }}><StatCard label="Total Rows" value={activeBatch.total_rows} /></Grid>
                    <Grid size={{ xs: 6, md: 2 }}><StatCard label="Matched" value={activeBatch.matched_rows} tone="positive" /></Grid>
                    <Grid size={{ xs: 6, md: 2 }}><StatCard label="Conflicts" value={activeBatch.conflict_rows} tone={activeBatch.conflict_rows ? 'error' : 'default'} /></Grid>
                    <Grid size={{ xs: 6, md: 2 }}><StatCard label="Unmatched" value={activeBatch.unmatched_rows} tone={activeBatch.unmatched_rows ? 'warning' : 'default'} /></Grid>
                    <Grid size={{ xs: 6, md: 2 }}><StatCard label="Ambiguous" value={activeBatch.ambiguous_rows} tone={activeBatch.ambiguous_rows ? 'warning' : 'default'} /></Grid>
                    <Grid size={{ xs: 6, md: 2 }}><StatCard label="Committed" value={activeBatch.committed_rows} tone="info" /></Grid>
                  </Grid>
                  <DataTable rows={activeBatch.rows} columns={rowCols} columnsControl canExport={false} rowHeight={40} />
                </Stack>
              )}
            </Stack>
          )}

          {tab === 1 && (
            <DataTable rows={batches} columns={batchCols} columnsControl exportName="epicor-reconciliation-batches" canExport={can('invoice-processing:export')} rowHeight={40} />
          )}

          {tab === 2 && (
            <Stack spacing={1.5}>
              <Stack direction="row" justifyContent="flex-end">
                {can('invoice-processing:reconcile') && (
                  <Button size="small" variant="contained" startIcon={<Add />} onClick={() => { setMapForm({ name: '', description: '', is_default: false, epicor_company_default: '' }); setMapOpen(true) }}>New Mapping Profile</Button>
                )}
              </Stack>
              {mappings.length === 0 ? (
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>No saved column mappings yet. Standard Epicor column headers are auto-detected, or define a reusable profile here.</Typography>
              ) : mappings.map(m => (
                <SectionCard
                  key={m.id}
                  title={m.name}
                  subtitle={m.description || `Company default: ${m.epicor_company_default || 'None'}`}
                  action={can('invoice-processing:reconcile') ? (
                    <IconButton size="small" color="error" onClick={async () => {
                      await api(`/invoice-processing/reconciliation/mappings/${m.id}`, { method: 'DELETE' }); void load()
                    }}><DeleteOutline fontSize="small" /></IconButton>
                  ) : undefined}
                  bodyPadding={1.25}
                >
                  <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>
                    {MAPPING_FIELDS.filter(f => m[f.key]).map(f => `${f.label}: ${String(m[f.key])}`).join(' · ') || 'Uses default header aliases'}
                  </Typography>
                </SectionCard>
              ))}
            </Stack>
          )}
        </Box>
      </Paper>

      <FormDialog open={commitOpen} title={`Commit Batch ${activeBatch?.batch_number ?? ''}`} subtitle="Applies approved matched rows as verified ERP Epicor status updates. Idempotent — cannot be committed twice." onClose={() => setCommitOpen(false)} onSubmit={() => void handleCommit()} busy={busy} submitLabel="Commit Approved Rows" maxWidth="sm">
        <Stack spacing={1.5}>
          <FormControlLabel control={<Checkbox size="small" checked={createPayments} onChange={e => setCreatePayments(e.target.checked)} />} label={<Typography sx={{ fontSize: 12.5 }}>Create payment transactions & allocations when payment columns are present (deduplicated)</Typography>} />
          {createPayments && can('invoice-processing:payment-verify') && (
            <FormControlLabel control={<Checkbox size="small" checked={autoVerifyPayments} onChange={e => setAutoVerifyPayments(e.target.checked)} />} label={<Typography sx={{ fontSize: 12.5 }}>Auto-verify created payments immediately</Typography>} />
          )}
          <TextField fullWidth size="small" label="Commit Remarks" value={commitRemarks} onChange={e => setCommitRemarks(e.target.value)} />
        </Stack>
      </FormDialog>

      <FormDialog open={mapOpen} title="New Epicor Column Mapping" onClose={() => setMapOpen(false)} onSubmit={() => void saveMapping()} busy={busy} maxWidth="md">
        <Grid container spacing={1.25}>
          <Grid size={{ xs: 12, sm: 6 }}><TextField fullWidth size="small" required label="Profile Name" value={String(mapForm.name ?? '')} onChange={e => setMapForm({ ...mapForm, name: e.target.value })} /></Grid>
          <Grid size={{ xs: 12, sm: 6 }}><TextField fullWidth size="small" label="Default Epicor Company" value={String(mapForm.epicor_company_default ?? '')} onChange={e => setMapForm({ ...mapForm, epicor_company_default: e.target.value })} /></Grid>
          <Grid size={{ xs: 12 }}><TextField fullWidth size="small" label="Description" value={String(mapForm.description ?? '')} onChange={e => setMapForm({ ...mapForm, description: e.target.value })} /></Grid>
          {MAPPING_FIELDS.map(f => (
            <Grid key={f.key} size={{ xs: 6, sm: 4 }}>
              <TextField fullWidth size="small" label={`${f.label} Header`} value={String(mapForm[f.key] ?? '')} onChange={e => setMapForm({ ...mapForm, [f.key]: e.target.value })} />
            </Grid>
          ))}
        </Grid>
      </FormDialog>
    </Stack>
  )
}
