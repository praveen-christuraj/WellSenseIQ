import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { ArrowForward, Refresh } from '@mui/icons-material'
import { Alert, Box, Button, IconButton, Paper, Stack, Tab, Tabs, Tooltip, Typography } from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { api } from '../lib/api'
import { formatAmount, formatDate } from '../lib/invoiceCalculations'
import {
  APPROVAL_STATUS_LABEL,
  INVOICE_STATUS_LABEL,
  SIGNATURE_LABELS,
  type ApprovalQueueItem,
  type InvoiceDisplayStatus,
} from '../lib/invoiceProcessing'

type Scope = 'pending' | 'completed' | 'all'
const SCOPES: { value: Scope; label: string; hint: string }[] = [
  { value: 'pending', label: 'Awaiting me', hint: 'The IDVS is at your assigned stage now.' },
  { value: 'completed', label: 'My completed', hint: 'Stages you have already signed.' },
  { value: 'all', label: 'All assigned', hint: 'Every digital sign-off stage assigned to you.' },
]

const approvalTone = (status: string): 'neutral' | 'success' | 'info' | 'warning' | 'error' =>
  status === 'approved' ? 'success' : status === 'returned' ? 'error' : status.startsWith('pending') ? 'warning' : 'neutral'
const milestoneTone = (status: string): 'neutral' | 'success' | 'info' | 'warning' =>
  status === 'paid' || status === 'approved' ? 'success' : status === 'submitted' || status === 'sent_to_accounts' ? 'info' : status === 'epicor_pending' ? 'warning' : 'neutral'

export default function InvoiceApprovals() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const requested = searchParams.get('scope')
  const initialScope: Scope = requested === 'completed' || requested === 'all' ? requested : 'pending'
  const [scope, setScope] = useState<Scope>(initialScope)
  const [rows, setRows] = useState<ApprovalQueueItem[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try { setRows(await api<ApprovalQueueItem[]>(`/invoice-processing/approvals?scope=${scope}`)) }
    catch (caught) { setError((caught as Error).message) }
    finally { setLoading(false) }
  }, [scope])
  useEffect(() => { void load() }, [load])

  const changeScope = (value: Scope) => {
    setScope(value)
    setSearchParams(value === 'pending' ? {} : { scope: value }, { replace: true })
  }

  const columns = useMemo<ColDef<ApprovalQueueItem>[]>(() => [
    {
      headerName: 'IDVS / INVOICE', field: 'idvs_number', minWidth: 175,
      cellRenderer: (p: ICellRendererParams<ApprovalQueueItem>) => <Box height="100%" display="flex" flexDirection="column" justifyContent="center"><Typography fontSize={12} fontWeight={750}>{p.data?.idvs_number}</Typography><Typography fontSize={10} color="text.secondary">{p.data?.invoice_number}</Typography></Box>,
    },
    { headerName: 'VENDOR', field: 'vendor_name', minWidth: 210, flex: 1 },
    {
      headerName: 'AMOUNT', field: 'invoice_total', minWidth: 135, type: 'rightAligned',
      valueFormatter: p => `${p.data?.currency_code ?? ''} ${formatAmount(p.value)}`,
    },
    {
      headerName: 'DIGITAL APPROVAL', field: 'approval_status', minWidth: 180,
      valueFormatter: p => APPROVAL_STATUS_LABEL[p.value as keyof typeof APPROVAL_STATUS_LABEL],
      cellRenderer: (p: ICellRendererParams<ApprovalQueueItem>) => <Tag tone={approvalTone(p.value)}>{APPROVAL_STATUS_LABEL[p.value as keyof typeof APPROVAL_STATUS_LABEL]}</Tag>,
    },
    {
      headerName: 'CURRENT STAGE / ASSIGNEE', minWidth: 205,
      valueGetter: p => p.data ? `${p.data.current_role ? SIGNATURE_LABELS[p.data.current_role] : 'Complete'}${p.data.current_assignee ? ` · ${p.data.current_assignee}` : ''}` : '',
      cellRenderer: (p: ICellRendererParams<ApprovalQueueItem>) => <Box height="100%" display="flex" flexDirection="column" justifyContent="center"><Typography fontSize={12}>{p.data?.current_role ? SIGNATURE_LABELS[p.data.current_role] : 'Digital approval complete'}</Typography><Typography fontSize={10} color="text.secondary">{p.data?.current_assignee || '—'}</Typography></Box>,
    },
    {
      headerName: 'YOUR STAGE', field: 'assignment_role', minWidth: 170,
      valueFormatter: p => SIGNATURE_LABELS[p.value as keyof typeof SIGNATURE_LABELS],
      cellRenderer: (p: ICellRendererParams<ApprovalQueueItem>) => <Stack direction="row" gap={.5} alignItems="center" height="100%"><Tag tone={p.data?.assignment_status === 'signed' ? 'success' : 'warning'}>{p.data?.assignment_status === 'signed' ? 'Signed' : 'Pending'}</Tag><Typography fontSize={11}>{SIGNATURE_LABELS[p.data!.assignment_role]}</Typography></Stack>,
    },
    {
      headerName: 'MILESTONE STATUS', field: 'display_status', minWidth: 190,
      valueFormatter: p => INVOICE_STATUS_LABEL[p.value as InvoiceDisplayStatus],
      cellRenderer: (p: ICellRendererParams<ApprovalQueueItem>) => <Tag tone={milestoneTone(p.value)}>{INVOICE_STATUS_LABEL[p.value as InvoiceDisplayStatus]}</Tag>,
    },
    {
      headerName: 'WAITING SINCE', field: 'created_at', minWidth: 135,
      valueFormatter: p => formatDate(p.value),
      cellRenderer: (p: ICellRendererParams<ApprovalQueueItem>) => <Typography fontSize={12}>{p.data?.is_current && p.data.assignment_status === 'pending' ? formatDate(p.data.created_at) : '—'}</Typography>,
    },
    { headerName: 'DUE DATE', field: 'due_date', minWidth: 125, valueFormatter: p => formatDate(p.value) },
    {
      headerName: 'OPEN', field: 'invoice_id', minWidth: 80, maxWidth: 90, sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<ApprovalQueueItem>) => <Tooltip title="Open IDVS"><IconButton size="small" color="primary" onClick={() => navigate(`/invoice-processing/idvs/${p.data!.invoice_id}/view`)}><ArrowForward fontSize="small"/></IconButton></Tooltip>,
    },
  ], [navigate])

  return <Box display="grid" gap={2}>
    <PageHeading eyebrow="Invoice Processing" title="My digital approvals" subtitle="IDVS records assigned to you for Prepared By, Checked By, Verified By or Approved By. Stage access never grants IDVS create/edit or milestone permissions." action={<Button variant="outlined" startIcon={<Refresh/>} onClick={() => void load()}>Refresh</Button>}/>
    {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
    <Paper variant="outlined" sx={{ px: 2 }}>
      <Tabs value={scope} onChange={(_event, value: Scope) => changeScope(value)} variant="scrollable">
        {SCOPES.map(item => <Tab key={item.value} value={item.value} label={item.label}/>)}
      </Tabs>
    </Paper>
    <Typography variant="body2" color="text.secondary">{SCOPES.find(item => item.value === scope)?.hint}</Typography>
    <DataTable
      rows={rows}
      columns={columns}
      rowKey={row => `${row.invoice_id}-${row.assignment_role}`}
      searchPlaceholder="Search IDVS, invoice, vendor, stage…"
      exportName={`invoice-approvals-${scope}`}
      canExport={false}
      fillHeight
      onRowClicked={row => navigate(`/invoice-processing/idvs/${row.invoice_id}/view`)}
    />
    {loading && <Typography color="text.secondary">Loading your digital approval assignments…</Typography>}
  </Box>
}
