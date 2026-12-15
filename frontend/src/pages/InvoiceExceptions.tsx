import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CheckCircleOutline, Refresh } from '@mui/icons-material'
import { Alert, Button, Checkbox, FormControlLabel, Grid, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, FormDialog, PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { SectionCard } from '../components/ui/SectionCard'
import { useAuth } from '../context/AuthContext'
import { api, body } from '../lib/api'
import {
  EXCEPTION_CATEGORY_OPTIONS, buildQuery, humanize,
  type ExceptionStatus, type InvoiceException,
} from '../lib/invoiceManagement'
import { formatWatDateTime } from '../lib/time'

export default function InvoiceExceptions() {
  const navigate = useNavigate()
  const { can } = useAuth()
  const [status, setStatus] = useState('open')
  const [category, setCategory] = useState('')
  const [severity, setSeverity] = useState('')
  const [blockingOnly, setBlockingOnly] = useState(false)
  const [rows, setRows] = useState<InvoiceException[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const [editTarget, setEditTarget] = useState<InvoiceException | null>(null)
  const [nextStatus, setNextStatus] = useState<ExceptionStatus>('resolved')
  const [remarks, setRemarks] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      setRows(await api<InvoiceException[]>(`/invoice-processing/exceptions${buildQuery({ status, category, severity, blocking_only: blockingOnly || undefined })}`))
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [status, category, severity, blockingOnly])

  useEffect(() => { void load() }, [load])

  const saveUpdate = async () => {
    if (!editTarget) return
    setBusy(true); setError('')
    try {
      await api(`/invoice-processing/exceptions/${editTarget.id}`, {
        method: 'PATCH',
        body: body({ status: nextStatus, severity: null, assigned_user_id: null, resolution_remarks: remarks.trim() }),
      })
      setEditTarget(null); setRemarks('')
      setNotice(`Exception ${editTarget.exception_number} updated to ${humanize(nextStatus)}.`)
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const cols = useMemo<ColDef<InvoiceException>[]>(() => [
    { headerName: 'Exception #', field: 'exception_number', width: 135 },
    {
      headerName: 'Invoice', field: 'tracking_number', width: 145,
      cellRenderer: (p: ICellRendererParams<InvoiceException>) => p.data ? <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.canonical_invoice_id}`)} sx={{ fontSize: 12, textTransform: 'none', p: 0 }}>{p.data.tracking_number}</Button> : null,
    },
    { headerName: 'Vendor', field: 'vendor_name', width: 165 },
    { headerName: 'Category', field: 'category', width: 145, valueFormatter: p => humanize(p.value) },
    { headerName: 'Severity', field: 'severity', width: 95, cellRenderer: (p: ICellRendererParams<InvoiceException>) => p.data ? <Tag tone={p.data.severity === 'critical' || p.data.severity === 'high' ? 'error' : p.data.severity === 'medium' ? 'warning' : 'neutral'}>{humanize(p.data.severity)}</Tag> : null },
    {
      headerName: 'Controls', width: 135,
      cellRenderer: (p: ICellRendererParams<InvoiceException>) => p.data ? (
        <Stack direction="row" spacing={0.5}>
          {p.data.is_blocking && <Tag tone="error">Blocking</Tag>}
          {p.data.pauses_sla && <Tag tone="info">SLA Pause</Tag>}
        </Stack>
      ) : null,
    },
    { headerName: 'Title', field: 'title', flex: 1, minWidth: 200 },
    { headerName: 'Status', field: 'status', width: 135, cellRenderer: (p: ICellRendererParams<InvoiceException>) => p.data ? <Tag tone={p.data.status === 'resolved' ? 'success' : p.data.status === 'cancelled' ? 'neutral' : 'warning'}>{humanize(p.data.status)}</Tag> : null },
    { headerName: 'Raised', field: 'raised_at', width: 145, valueFormatter: p => formatWatDateTime(p.value) },
    {
      headerName: 'Action', width: 110, pinned: 'right', sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<InvoiceException>) => p.data && p.data.status !== 'resolved' && p.data.status !== 'cancelled' && can('invoice-processing:exception-manage') ? (
        <Button size="small" startIcon={<CheckCircleOutline sx={{ fontSize: 13 }} />} onClick={() => { setEditTarget(p.data!); setNextStatus('resolved'); setRemarks('') }} sx={{ fontSize: 11.5, textTransform: 'none' }}>Update</Button>
      ) : null,
    },
  ], [can, navigate])

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Exceptions, Disputes & Holds"
        subtitle="Track multiple blocking and non-blocking exceptions per invoice with optional SLA pause and audited resolution."
        action={<Button size="small" variant="outlined" startIcon={<Refresh />} onClick={() => void load()} disabled={loading}>Refresh</Button>}
      />

      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '8px', borderColor: 'divider' }}>
        <Grid container spacing={1.5} alignItems="center">
          <Grid size={{ xs: 6, md: 3 }}>
            <TextField select fullWidth size="small" label="Status" value={status} onChange={e => setStatus(e.target.value)}>
              <MenuItem value="">All</MenuItem>
              {(['open', 'under_investigation', 'resolved', 'cancelled'] as ExceptionStatus[]).map(s => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 3 }}>
            <TextField select fullWidth size="small" label="Category" value={category} onChange={e => setCategory(e.target.value)}>
              <MenuItem value="">All</MenuItem>
              {EXCEPTION_CATEGORY_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 3 }}>
            <TextField select fullWidth size="small" label="Severity" value={severity} onChange={e => setSeverity(e.target.value)}>
              <MenuItem value="">All</MenuItem>
              {['low', 'medium', 'high', 'critical'].map(s => <MenuItem key={s} value={s}>{s.toUpperCase()}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 3 }}>
            <FormControlLabel control={<Checkbox size="small" checked={blockingOnly} onChange={e => setBlockingOnly(e.target.checked)} />} label={<Typography sx={{ fontSize: 12 }}>Blocking only</Typography>} />
          </Grid>
        </Grid>
      </Paper>

      <SectionCard title={`Exceptions (${rows.length})`} bodyPadding={0}>
        <DataTable rows={rows} columns={cols} columnsControl exportName="invoice-exceptions" canExport={can('invoice-processing:export')} rowHeight={40} />
      </SectionCard>

      <FormDialog open={Boolean(editTarget)} title={`Update ${editTarget?.exception_number ?? ''}`} onClose={() => setEditTarget(null)} onSubmit={() => void saveUpdate()} busy={busy} maxWidth="xs">
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" label="New Status" value={nextStatus} onChange={e => setNextStatus(e.target.value as ExceptionStatus)}>
            {(['open', 'under_investigation', 'resolved', 'cancelled'] as ExceptionStatus[]).map(s => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
          </TextField>
          <TextField fullWidth size="small" required multiline minRows={2} label="Resolution / Investigation Remarks" value={remarks} onChange={e => setRemarks(e.target.value)} />
        </Stack>
      </FormDialog>
    </Stack>
  )
}
