import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  Add, AssignmentIndOutlined, CheckCircleOutline, ErrorOutline, InboxOutlined,
  LaunchOutlined, OpenInNewOutlined, PostAddOutlined, Refresh, SearchOutlined, WarningAmberOutlined,
} from '@mui/icons-material'
import {
  Alert, Button, Checkbox, Chip, FormControlLabel, Grid, IconButton,
  InputAdornment, MenuItem, Pagination, Paper, Stack, TextField, Tooltip, Typography,
} from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, FormDialog, PageHeading, Tag, useFormDirty } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { SectionCard } from '../components/ui/SectionCard'
import { CurrencyBalancesSummary, StageTag, StatusDimensionTag, formatMoneyCcy } from '../components/invoice/InvoiceStatusTags'
import { useAuth } from '../context/AuthContext'
import { api, body, uploadFiles } from '../lib/api'
import { formatDate } from '../lib/invoiceCalculations'
import {
  DOCUMENT_TYPE_OPTIONS, RECEIPT_METHOD_OPTIONS, buildQuery, makeIdempotencyKey,
  type CanonicalInvoiceDetail, type CanonicalInvoiceSummary, type CreateIdvsResult,
  type DuplicateCheckResult, type InboxQueueCounts, type PaginatedInvoices,
  type Priority, type ReceiptMethod,
} from '../lib/invoiceManagement'
import type { InvoiceReference } from '../lib/invoiceProcessing'
import { watTodayIso } from '../lib/time'

type QueueKey = keyof InboxQueueCounts

const QUEUE_ITEMS: { key: QueueKey; label: string; group: 'active' | 'other' }[] = [
  { key: 'all_incoming', label: 'All Active Inbox', group: 'active' },
  { key: 'newly_received', label: 'Newly Received', group: 'active' },
  { key: 'awaiting_screening', label: 'Awaiting Screening', group: 'active' },
  { key: 'missing_documents', label: 'Missing Info / Docs', group: 'active' },
  { key: 'awaiting_clarification', label: 'Awaiting Clarification', group: 'active' },
  { key: 'duplicate_review', label: 'Duplicate Review', group: 'active' },
  { key: 'ready_for_idvs', label: 'Ready for IDVS', group: 'active' },
  { key: 'idvs_draft_created', label: 'IDVS Draft Created', group: 'active' },
  { key: 'returned_for_correction', label: 'Returned for Correction', group: 'active' },
  { key: 'on_hold', label: 'On Hold', group: 'active' },
  { key: 'my_assigned', label: 'My Assigned', group: 'active' },
  { key: 'transferred_to_processing', label: 'Handed Over', group: 'other' },
  { key: 'rejected_or_cancelled', label: 'Rejected / Cancelled', group: 'other' },
  { key: 'inbox_history', label: 'All History', group: 'other' },
]

type RegisterForm = {
  invoice_number: string
  invoice_date: string
  receipt_date: string
  receipt_method: ReceiptMethod
  vendor_id: string
  vendor_name_fallback: string
  order_id: string
  contract_reference: string
  department: string
  project: string
  service_category: string
  block_id: string
  rig_id: string
  well_id: string
  location_id: string
  service_description: string
  currency_code: string
  original_amount: string
  payment_term_id: string
  due_date: string
  due_date_confirmed: boolean
  priority: Priority
  assigned_user_id: string
  assigned_team: string
  source_reference: string
  missing_doc_notes: string
  remarks: string
  override_duplicate: boolean
  duplicate_override_reason: string
}

const emptyForm = (defaultCurrency = ''): RegisterForm => ({
  invoice_number: '',
  invoice_date: '',
  receipt_date: watTodayIso(),
  receipt_method: 'email',
  vendor_id: '',
  vendor_name_fallback: '',
  order_id: '',
  contract_reference: '',
  department: '',
  project: '',
  service_category: '',
  block_id: '',
  rig_id: '',
  well_id: '',
  location_id: '',
  service_description: '',
  currency_code: defaultCurrency,
  original_amount: '',
  payment_term_id: '',
  due_date: '',
  due_date_confirmed: false,
  priority: 'normal',
  assigned_user_id: '',
  assigned_team: '',
  source_reference: '',
  missing_doc_notes: '',
  remarks: '',
  override_duplicate: false,
  duplicate_override_reason: '',
})

export default function InvoiceInbox() {
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const { can } = useAuth()

  const initialQueue = (searchParams.get('queue') as QueueKey) || 'all_incoming'
  const [queue, setQueue] = useState<QueueKey>(initialQueue)
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)

  const [refData, setRefData] = useState<InvoiceReference | null>(null)
  const [queues, setQueues] = useState<InboxQueueCounts | null>(null)
  const [result, setResult] = useState<PaginatedInvoices | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [selected, setSelected] = useState<CanonicalInvoiceSummary[]>([])

  // Register dialog
  const defaultCcy = useMemo(() => refData?.currencies.find(c => c.is_default)?.currency_code ?? '', [refData])
  const [regOpen, setRegOpen] = useState(searchParams.get('register') === '1')
  const [regForm, setRegForm] = useState<RegisterForm>(() => emptyForm(''))
  const [regFiles, setRegFiles] = useState<File[]>([])
  const [regDocType, setRegDocType] = useState('original_invoice')
  const [regBusy, setRegBusy] = useState(false)
  const [regError, setRegError] = useState('')
  const [dupResult, setDupResult] = useState<DuplicateCheckResult | null>(null)
  const regDirty = useFormDirty(regForm, regOpen)

  // Create IDVS dialog
  const [idvsTarget, setIdvsTarget] = useState<CanonicalInvoiceSummary | null>(null)
  const [idvsLocation, setIdvsLocation] = useState('')
  const [idvsTerm, setIdvsTerm] = useState('')
  const [idvsDate, setIdvsDate] = useState(watTodayIso())
  const [idvsRemarks, setIdvsRemarks] = useState('')
  const [idvsBusy, setIdvsBusy] = useState(false)
  const [idvsError, setIdvsError] = useState('')
  const idvsKeyRef = useRef<string>('')

  // Bulk assign dialog
  const [assignOpen, setAssignOpen] = useState(false)
  const [assignUser, setAssignUser] = useState('')
  const [assignTeam, setAssignTeam] = useState('')
  const [assignBusy, setAssignBusy] = useState(false)

  const loadRef = useCallback(async () => {
    try {
      const r = await api<InvoiceReference>('/invoice-processing/reference')
      setRefData(r)
      const def = r.currencies.find(c => c.is_default)?.currency_code ?? ''
      if (def) setRegForm(prev => (prev.currency_code ? prev : { ...prev, currency_code: def }))
    } catch {
      // Handled by main load error surface if backend unreachable
    }
  }, [])

  const loadData = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [qRes, listRes] = await Promise.all([
        api<InboxQueueCounts>('/invoice-processing/inbox/queues'),
        api<PaginatedInvoices>(`/invoice-processing/canonical${buildQuery({
          queue, search: search.trim(), page, page_size: pageSize, sort_by: 'receipt_date', sort_dir: 'desc',
        })}`),
      ])
      setQueues(qRes)
      setResult(listRes)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [queue, search, page, pageSize])

  useEffect(() => { void loadRef() }, [loadRef])
  useEffect(() => { void loadData() }, [loadData])

  const selectQueue = (q: QueueKey) => {
    setQueue(q)
    setPage(1)
    setSearchParams(q === 'all_incoming' ? {} : { queue: q }, { replace: true })
  }

  // Live duplicate check while registering
  useEffect(() => {
    if (!regOpen) return
    if (!regForm.invoice_number.trim() && !regForm.original_amount.trim()) {
      setDupResult(null)
      return
    }
    const timer = window.setTimeout(async () => {
      try {
        const res = await api<DuplicateCheckResult>('/invoice-processing/inbox/check-duplicates', {
          method: 'POST',
          silent: true,
          body: body({
            vendor_id: regForm.vendor_id || null,
            invoice_number: regForm.invoice_number.trim(),
            invoice_date: regForm.invoice_date || null,
            original_amount: regForm.original_amount.trim() || null,
            currency_code: regForm.currency_code || '',
            order_id: regForm.order_id || null,
            file_sha256: '',
            exclude_invoice_id: null,
          }),
        })
        setDupResult(res)
      } catch {
        setDupResult(null)
      }
    }, 350)
    return () => window.clearTimeout(timer)
  }, [regOpen, regForm.vendor_id, regForm.invoice_number, regForm.invoice_date, regForm.original_amount, regForm.currency_code, regForm.order_id])

  const openRegister = () => {
    setRegForm(emptyForm(defaultCcy))
    setRegFiles([])
    setRegDocType('original_invoice')
    setRegError('')
    setDupResult(null)
    setRegOpen(true)
  }

  const handleRegister = async (goToWorkspace = false) => {
    setRegBusy(true)
    setRegError('')
    try {
      const created = await api<CanonicalInvoiceDetail>('/invoice-processing/canonical', {
        method: 'POST',
        body: body({
          invoice_number: regForm.invoice_number.trim(),
          invoice_date: regForm.invoice_date || null,
          receipt_date: regForm.receipt_date || null,
          receipt_time: '',
          receipt_method: regForm.receipt_method,
          received_by: '',
          vendor_id: regForm.vendor_id || null,
          vendor_name_fallback: regForm.vendor_name_fallback.trim(),
          order_id: regForm.order_id || null,
          contract_reference: regForm.contract_reference.trim(),
          company_name: '',
          department: regForm.department.trim(),
          project: regForm.project.trim(),
          cost_centre: '',
          service_category: regForm.service_category.trim(),
          block_id: regForm.block_id || null,
          rig_id: regForm.rig_id || null,
          well_id: regForm.well_id || null,
          afe_id: null,
          location_id: regForm.location_id || null,
          description_category_id: null,
          service_description: regForm.service_description.trim(),
          service_from: null,
          service_to: null,
          currency_code: regForm.currency_code || '',
          original_amount: regForm.original_amount.trim() || null,
          estimated_tax_amount: null,
          payment_term_id: regForm.payment_term_id || null,
          payment_tenure_days: null,
          due_date: regForm.due_date || null,
          due_date_confirmed: regForm.due_date_confirmed && Boolean(regForm.due_date),
          due_date_source: regForm.due_date_confirmed && regForm.due_date ? 'manual_confirmed' : '',
          priority: regForm.priority,
          assigned_user_id: regForm.assigned_user_id || null,
          assigned_team: regForm.assigned_team.trim(),
          coordinator_user_id: null,
          source_reference: regForm.source_reference.trim(),
          missing_doc_notes: regForm.missing_doc_notes.trim(),
          remarks: regForm.remarks.trim(),
          next_follow_up_date: null,
          pending_action: '',
          override_duplicate: regForm.override_duplicate,
          duplicate_override_reason: regForm.duplicate_override_reason.trim(),
          idempotency_key: makeIdempotencyKey('reg'),
          initial_checklist: [],
          operational_allocations: [],
        }),
      })
      if (regFiles.length > 0 && can('invoice-processing:document-upload')) {
        await uploadFiles(`/invoice-processing/canonical/${created.id}/attachments`, regFiles, { document_type: regDocType })
      }
      setRegOpen(false)
      setNotice(`Registered ${created.tracking_number}${created.invoice_number ? ` (${created.invoice_number})` : ''}.`)
      if (goToWorkspace) {
        navigate(`/invoice-processing/canonical/${created.id}`)
      } else {
        void loadData()
      }
    } catch (caught) {
      setRegError((caught as Error).message)
    } finally {
      setRegBusy(false)
    }
  }

  const openCreateIdvs = (row: CanonicalInvoiceSummary) => {
    if (row.active_idvs_id) {
      navigate(row.idvs_status === 'draft' || row.idvs_status === 'returned'
        ? `/invoice-processing/idvs/${row.active_idvs_id}`
        : `/invoice-processing/idvs/${row.active_idvs_id}/view`)
      return
    }
    idvsKeyRef.current = makeIdempotencyKey(`idvs-${row.id}`)
    setIdvsTarget(row)
    setIdvsLocation(row.location_id ?? refData?.locations.find(l => l.is_active)?.id ?? '')
    setIdvsTerm('')
    setIdvsDate(watTodayIso())
    setIdvsRemarks('')
    setIdvsError('')
  }

  const handleCreateIdvs = async () => {
    if (!idvsTarget || idvsBusy) return
    setIdvsBusy(true)
    setIdvsError('')
    try {
      const res = await api<CreateIdvsResult>(`/invoice-processing/canonical/${idvsTarget.id}/create-idvs`, {
        method: 'POST',
        body: body({
          location_id: idvsLocation || null,
          idvs_date: idvsDate || null,
          payment_term_id: idvsTerm || null,
          payment_tenure_days: null,
          remarks: idvsRemarks.trim(),
          idempotency_key: idvsKeyRef.current || makeIdempotencyKey(`idvs-${idvsTarget.id}`),
        }),
      })
      setIdvsTarget(null)
      navigate(res.editor_route)
    } catch (caught) {
      setIdvsError((caught as Error).message)
    } finally {
      setIdvsBusy(false)
    }
  }

  const handleBulkAssign = async () => {
    if (!selected.length) return
    setAssignBusy(true)
    try {
      const res = await api<{ affected_count: number }>('/invoice-processing/canonical/bulk-assign', {
        method: 'POST',
        body: body({ ids: selected.map(s => s.id), assigned_user_id: assignUser || null, assigned_team: assignTeam.trim() }),
      })
      setAssignOpen(false)
      setSelected([])
      setNotice(`Updated assignment on ${res.affected_count} invoice(s).`)
      void loadData()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setAssignBusy(false)
    }
  }

  const vendorOrders = useMemo(
    () => (refData?.orders ?? []).filter(o => !regForm.vendor_id || o.vendor_id === regForm.vendor_id),
    [refData, regForm.vendor_id],
  )
  const filteredWells = useMemo(
    () => (refData?.wells ?? []).filter(w => (!regForm.rig_id || w.rig_id === regForm.rig_id) && (!regForm.block_id || w.block_id === regForm.block_id)),
    [refData, regForm.rig_id, regForm.block_id],
  )

  const columns = useMemo<ColDef<CanonicalInvoiceSummary>[]>(() => [
    {
      headerName: 'Tracking #', field: 'tracking_number', width: 150, pinned: 'left',
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? (
        <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.id}`)} sx={{ fontSize: 12, fontWeight: 600, textTransform: 'none', p: 0, minWidth: 0 }}>
          {p.data.tracking_number}
        </Button>
      ) : null,
    },
    { headerName: 'Invoice #', field: 'invoice_number', width: 145, valueFormatter: p => p.value || 'Pending' },
    { headerName: 'Vendor', field: 'vendor_name', flex: 1, minWidth: 180, valueFormatter: p => p.value || 'Unassigned' },
    { headerName: 'PO / SO', field: 'order_number', width: 120, valueFormatter: p => p.value || '—' },
    { headerName: 'Received', field: 'receipt_date', width: 112, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Invoice Date', field: 'invoice_date', width: 112, valueFormatter: p => formatDate(p.value) },
    {
      headerName: 'Original Amount', width: 145, type: 'rightAligned',
      valueGetter: p => formatMoneyCcy(p.data?.original_amount, p.data?.currency_code),
    },
    {
      headerName: 'Intake Status', field: 'intake_status', width: 155,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="intake" value={p.data.intake_status} /> : null,
    },
    {
      headerName: 'IDVS', field: 'idvs_status', width: 150,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? (
        <Stack direction="row" spacing={0.5} alignItems="center">
          <StatusDimensionTag dimension="idvs" value={p.data.idvs_status} />
          {p.data.active_idvs_number && <Typography sx={{ fontSize: 11, color: 'text.secondary' }}>{p.data.active_idvs_number}</Typography>}
        </Stack>
      ) : null,
    },
    {
      headerName: 'Flags', width: 125, sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? (
        <Stack direction="row" spacing={0.5} alignItems="center">
          {p.data.is_on_hold && <Tag tone="error">Hold</Tag>}
          {p.data.duplicate_status === 'potential' && <Tag tone="warning">Dup?</Tag>}
          {p.data.duplicate_status === 'confirmed_duplicate' && <Tag tone="error">Dup</Tag>}
          {p.data.open_exception_count > 0 && <Tag tone={p.data.blocking_exception_count > 0 ? 'error' : 'warning'}>{p.data.open_exception_count} exc</Tag>}
        </Stack>
      ) : null,
    },
    { headerName: 'Docs', field: 'attachment_count', width: 70, type: 'rightAligned' },
    { headerName: 'Assigned To', field: 'assigned_user_name', width: 135, valueFormatter: p => p.value || 'Unassigned' },
    {
      headerName: 'Due', field: 'due_status', width: 135,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="due" value={p.data.due_status} /> : null,
    },
    {
      headerName: 'Stage', field: 'lifecycle_stage', width: 145, hide: true,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StageTag value={p.data.lifecycle_stage} /> : null,
    },
    {
      headerName: 'Outstanding', width: 145, hide: true,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <CurrencyBalancesSummary balances={p.data.balances} fallbackAmount={p.data.original_amount} fallbackCurrency={p.data.currency_code} /> : null,
    },
    {
      headerName: 'Action', width: 185, pinned: 'right', sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => {
        const row = p.data
        if (!row) return null
        const hasIdvs = Boolean(row.active_idvs_id)
        const terminal = row.intake_status === 'rejected' || row.intake_status === 'cancelled' || row.idvs_exempt
        return (
          <Stack direction="row" spacing={0.5} alignItems="center" sx={{ height: '100%' }}>
            {hasIdvs ? (
              <Button size="small" variant="outlined" startIcon={<OpenInNewOutlined sx={{ fontSize: 14 }} />} onClick={() => openCreateIdvs(row)} sx={{ fontSize: 11.5, textTransform: 'none', py: 0.25 }}>
                {row.idvs_status === 'draft' || row.idvs_status === 'returned' ? 'Continue IDVS' : 'Open IDVS'}
              </Button>
            ) : !terminal && can('invoice-processing:create') ? (
              <Button size="small" variant="contained" startIcon={<PostAddOutlined sx={{ fontSize: 14 }} />} onClick={() => openCreateIdvs(row)} sx={{ fontSize: 11.5, textTransform: 'none', py: 0.25 }}>
                Create IDVS
              </Button>
            ) : null}
            <Tooltip title="Open Invoice Workspace">
              <IconButton size="small" onClick={() => navigate(`/invoice-processing/canonical/${row.id}`)}>
                <LaunchOutlined sx={{ fontSize: 15 }} />
              </IconButton>
            </Tooltip>
          </Stack>
        )
      },
    },
  ], [can, navigate, refData])

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Invoice Inbox"
        subtitle="Central receipt, screening, document capture, duplicate control and direct one-click handover to IDVS — one canonical identity per vendor invoice."
        action={
          <Stack direction="row" spacing={1}>
            <Button variant="outlined" size="small" startIcon={<Refresh />} onClick={() => void loadData()} disabled={loading}>Refresh</Button>
            {selected.length > 0 && can('invoice-processing:inbox-register') && (
              <Button variant="outlined" size="small" startIcon={<AssignmentIndOutlined />} onClick={() => setAssignOpen(true)}>
                Assign ({selected.length})
              </Button>
            )}
            {can('invoice-processing:inbox-register') && (
              <Button variant="contained" size="small" startIcon={<Add />} onClick={openRegister}>
                Register Invoice
              </Button>
            )}
          </Stack>
        }
      />

      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '8px', borderColor: 'divider' }}>
        <Stack spacing={1}>
          <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap alignItems="center">
            <InboxOutlined sx={{ fontSize: 16, color: 'text.secondary', mr: 0.5 }} />
            {QUEUE_ITEMS.filter(q => q.group === 'active').map(item => {
              const count = queues ? queues[item.key] : 0
              const active = queue === item.key
              return (
                <Chip
                  key={item.key}
                  size="small"
                  clickable
                  color={active ? 'primary' : 'default'}
                  variant={active ? 'filled' : 'outlined'}
                  label={`${item.label} (${count})`}
                  onClick={() => selectQueue(item.key)}
                  sx={{ fontSize: 12, fontWeight: active ? 600 : 500, borderRadius: '6px' }}
                />
              )
            })}
          </Stack>
          <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap alignItems="center" justifyContent="space-between">
            <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
              {QUEUE_ITEMS.filter(q => q.group === 'other').map(item => {
                const count = queues ? queues[item.key] : 0
                const active = queue === item.key
                return (
                  <Chip
                    key={item.key}
                    size="small"
                    clickable
                    color={active ? 'primary' : 'default'}
                    variant={active ? 'filled' : 'outlined'}
                    label={`${item.label} (${count})`}
                    onClick={() => selectQueue(item.key)}
                    sx={{ fontSize: 11.5, borderRadius: '6px' }}
                  />
                )
              })}
            </Stack>
            <TextField
              size="small"
              placeholder="Search tracking #, invoice #, vendor, PO, IDVS..."
              value={search}
              onChange={e => { setSearch(e.target.value); setPage(1) }}
              sx={{ minWidth: 290 }}
              slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchOutlined sx={{ fontSize: 16 }} /></InputAdornment> } }}
            />
          </Stack>
        </Stack>
      </Paper>

      <SectionCard
        title={QUEUE_ITEMS.find(q => q.key === queue)?.label ?? 'Invoice Inbox'}
        subtitle={result ? `${result.total} invoice(s) matching current queue and search filter.` : 'Loading queue...'}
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
        <DataTable
          rows={result?.items ?? []}
          columns={columns}
          selectable={can('invoice-processing:inbox-register')}
          onSelectionChange={setSelected}
          columnsControl
          exportName={`invoice-inbox-${queue}`}
          canExport={can('invoice-processing:export')}
          rowHeight={42}
        />
      </SectionCard>

      {/* Register Incoming Invoice Dialog */}
      <FormDialog
        open={regOpen}
        title="Register Incoming Vendor Invoice"
        subtitle="Partial registration is supported when some fields are not yet available. An authoritative canonical tracking ID is issued immediately and reused across IDVS, Accounts, Epicor and Payment."
        onClose={() => setRegOpen(false)}
        onSubmit={() => void handleRegister(false)}
        busy={regBusy}
        busyLabel="Registering..."
        submitLabel="Register to Inbox"
        submitDisabled={Boolean(dupResult?.has_exact && (!can('invoice-processing:duplicate-override') || !regForm.override_duplicate || regForm.duplicate_override_reason.trim().length < 5))}
        maxWidth="md"
        dirty={regDirty}
      >
        <Stack spacing={2}>
          {regError && <ErrorMessage message={regError} />}
          {dupResult && (dupResult.has_exact || dupResult.has_potential) && (
            <Alert severity={dupResult.has_exact ? 'error' : 'warning'} icon={dupResult.has_exact ? <ErrorOutline /> : <WarningAmberOutlined />}>
              <Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>
                {dupResult.has_exact ? 'Exact duplicate invoice detected' : 'Potential duplicate invoice match(es) detected'}
              </Typography>
              <Stack spacing={0.5} sx={{ mt: 0.5 }}>
                {dupResult.matches.map(m => (
                  <Typography key={m.invoice_id} sx={{ fontSize: 12 }}>
                    <strong>{m.tracking_number}</strong> — {m.vendor_name} · Inv {m.invoice_number} · {formatMoneyCcy(m.original_amount, m.currency_code)} ({m.reasons.join(', ')})
                  </Typography>
                ))}
              </Stack>
              {dupResult.has_exact && can('invoice-processing:duplicate-override') && (
                <Stack spacing={1} sx={{ mt: 1 }}>
                  <FormControlLabel
                    control={<Checkbox size="small" checked={regForm.override_duplicate} onChange={e => setRegForm({ ...regForm, override_duplicate: e.target.checked })} />}
                    label={<Typography sx={{ fontSize: 12 }}>Authorize duplicate override (audited)</Typography>}
                  />
                  {regForm.override_duplicate && (
                    <TextField
                      size="small" fullWidth required label="Duplicate Override Justification"
                      value={regForm.duplicate_override_reason}
                      onChange={e => setRegForm({ ...regForm, duplicate_override_reason: e.target.value })}
                      helperText="Minimum 5 characters. Recorded permanently in the audit log."
                    />
                  )}
                </Stack>
              )}
              {dupResult.has_exact && !can('invoice-processing:duplicate-override') && (
                <Typography sx={{ fontSize: 12, mt: 0.5 }}>
                  You do not have duplicate-override permission. Open the existing record or request authorization.
                </Typography>
              )}
            </Alert>
          )}

          <Grid container spacing={1.5}>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField select fullWidth size="small" label="Vendor" value={regForm.vendor_id} onChange={e => setRegForm({ ...regForm, vendor_id: e.target.value, order_id: '' })}>
                <MenuItem value="">— Not yet identified —</MenuItem>
                {(refData?.vendors ?? []).map(v => <MenuItem key={v.id} value={v.id}>{v.vendor_code} — {v.vendor_name}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField fullWidth size="small" label="Vendor Invoice Number" value={regForm.invoice_number} onChange={e => setRegForm({ ...regForm, invoice_number: e.target.value })} />
            </Grid>
            {!regForm.vendor_id && (
              <Grid size={{ xs: 12 }}>
                <TextField fullWidth size="small" label="Vendor Name (temporary if not in Vendor Master)" value={regForm.vendor_name_fallback} onChange={e => setRegForm({ ...regForm, vendor_name_fallback: e.target.value })} />
              </Grid>
            )}
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField fullWidth size="small" type="date" label="Invoice Date" slotProps={{ inputLabel: { shrink: true } }} value={regForm.invoice_date} onChange={e => setRegForm({ ...regForm, invoice_date: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField fullWidth size="small" type="date" label="Receipt Date" slotProps={{ inputLabel: { shrink: true } }} value={regForm.receipt_date} onChange={e => setRegForm({ ...regForm, receipt_date: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Receipt Channel" value={regForm.receipt_method} onChange={e => setRegForm({ ...regForm, receipt_method: e.target.value as ReceiptMethod })}>
                {RECEIPT_METHOD_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Currency" value={regForm.currency_code} onChange={e => setRegForm({ ...regForm, currency_code: e.target.value })}>
                <MenuItem value="">— Select —</MenuItem>
                {(refData?.currencies ?? []).map(c => <MenuItem key={c.currency_code} value={c.currency_code}>{c.currency_code} — {c.currency_name}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField fullWidth size="small" label="Original Invoice Amount" value={regForm.original_amount} onChange={e => setRegForm({ ...regForm, original_amount: e.target.value })} placeholder="e.g. 125000.000" />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Priority" value={regForm.priority} onChange={e => setRegForm({ ...regForm, priority: e.target.value as Priority })}>
                {(['low', 'normal', 'high', 'critical'] as Priority[]).map(p => <MenuItem key={p} value={p}>{p.toUpperCase()}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="PO / SO Order" value={regForm.order_id} onChange={e => setRegForm({ ...regForm, order_id: e.target.value })}>
                <MenuItem value="">— None —</MenuItem>
                {vendorOrders.map(o => <MenuItem key={o.id} value={o.id}>{o.order_number} ({o.order_type})</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField fullWidth size="small" label="Contract Reference" value={regForm.contract_reference} onChange={e => setRegForm({ ...regForm, contract_reference: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Location" value={regForm.location_id} onChange={e => setRegForm({ ...regForm, location_id: e.target.value })}>
                <MenuItem value="">— Select —</MenuItem>
                {(refData?.locations ?? []).filter(l => l.is_active).map(l => <MenuItem key={l.id} value={l.id}>{l.name}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Block" value={regForm.block_id} onChange={e => setRegForm({ ...regForm, block_id: e.target.value, well_id: '' })}>
                <MenuItem value="">— None —</MenuItem>
                {(refData?.blocks ?? []).map(b => <MenuItem key={b.id} value={b.id}>{b.label}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Rig" value={regForm.rig_id} onChange={e => setRegForm({ ...regForm, rig_id: e.target.value, well_id: '' })}>
                <MenuItem value="">— None —</MenuItem>
                {(refData?.rigs ?? []).map(r => <MenuItem key={r.id} value={r.id}>{r.label}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Well" value={regForm.well_id} onChange={e => setRegForm({ ...regForm, well_id: e.target.value })}>
                <MenuItem value="">— None —</MenuItem>
                {filteredWells.map(w => <MenuItem key={w.id} value={w.id}>{w.label}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField select fullWidth size="small" label="Payment Term" value={regForm.payment_term_id} onChange={e => setRegForm({ ...regForm, payment_term_id: e.target.value })}>
                <MenuItem value="">— None —</MenuItem>
                {(refData?.payment_terms ?? []).map(t => <MenuItem key={t.id} value={t.id}>{t.term_name} ({t.payment_days}d)</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }}>
              <TextField fullWidth size="small" type="date" label="Contractual Due Date" slotProps={{ inputLabel: { shrink: true } }} value={regForm.due_date} onChange={e => setRegForm({ ...regForm, due_date: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12, sm: 4 }} sx={{ display: 'flex', alignItems: 'center' }}>
              <FormControlLabel
                control={<Checkbox size="small" checked={regForm.due_date_confirmed} onChange={e => setRegForm({ ...regForm, due_date_confirmed: e.target.checked })} disabled={!regForm.due_date} />}
                label={<Typography sx={{ fontSize: 12 }}>Due date confirmed</Typography>}
              />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField select fullWidth size="small" label="Assigned Owner" value={regForm.assigned_user_id} onChange={e => setRegForm({ ...regForm, assigned_user_id: e.target.value })}>
                <MenuItem value="">— Unassigned —</MenuItem>
                {(refData?.users ?? []).map(u => <MenuItem key={u.id} value={u.id}>{u.label}</MenuItem>)}
              </TextField>
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField fullWidth size="small" label="Service Category / Department" value={regForm.service_category} onChange={e => setRegForm({ ...regForm, service_category: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12 }}>
              <TextField fullWidth size="small" label="Service Description" value={regForm.service_description} onChange={e => setRegForm({ ...regForm, service_description: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField fullWidth size="small" label="Email / Courier / Portal Reference" value={regForm.source_reference} onChange={e => setRegForm({ ...regForm, source_reference: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12, sm: 6 }}>
              <TextField fullWidth size="small" label="Missing Document Notes" value={regForm.missing_doc_notes} onChange={e => setRegForm({ ...regForm, missing_doc_notes: e.target.value })} />
            </Grid>
            <Grid size={{ xs: 12 }}>
              <TextField fullWidth size="small" multiline minRows={2} label="Remarks" value={regForm.remarks} onChange={e => setRegForm({ ...regForm, remarks: e.target.value })} />
            </Grid>
            {can('invoice-processing:document-upload') && (
              <Grid size={{ xs: 12 }}>
                <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap>
                  <TextField select size="small" label="Attachment Type" value={regDocType} onChange={e => setRegDocType(e.target.value)} sx={{ minWidth: 210 }}>
                    {DOCUMENT_TYPE_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
                  </TextField>
                  <Button variant="outlined" component="label" size="small">
                    Attach Files (PDF / Office / Image)
                    <input type="file" hidden multiple onChange={e => setRegFiles(Array.from(e.target.files ?? []))} />
                  </Button>
                  {regFiles.length > 0 && (
                    <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>
                      {regFiles.length} file(s) queued: {regFiles.map(f => f.name).join(', ')}
                    </Typography>
                  )}
                </Stack>
              </Grid>
            )}
          </Grid>

          <Stack direction="row" justifyContent="flex-end">
            <Button size="small" variant="text" startIcon={<CheckCircleOutline />} disabled={regBusy} onClick={() => void handleRegister(true)}>
              Register & Open Workspace
            </Button>
          </Stack>
        </Stack>
      </FormDialog>

      {/* Create IDVS from Canonical Invoice Dialog */}
      <FormDialog
        open={Boolean(idvsTarget)}
        title={`Create IDVS — ${idvsTarget?.tracking_number ?? ''}`}
        subtitle="Atomically creates one active linked Draft IDVS prepopulated from this canonical invoice, linking all existing supporting documents without duplicating file bytes."
        onClose={() => setIdvsTarget(null)}
        onSubmit={() => void handleCreateIdvs()}
        busy={idvsBusy}
        busyLabel="Creating IDVS..."
        submitLabel="Create & Open IDVS Editor"
        maxWidth="sm"
      >
        {idvsTarget && (
          <Stack spacing={1.5}>
            {idvsError && <ErrorMessage message={idvsError} />}
            <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '6px', bgcolor: 'background.default' }}>
              <Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>{idvsTarget.vendor_name || 'Vendor not set'} · Inv {idvsTarget.invoice_number || 'Pending'}</Typography>
              <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>
                Amount: {formatMoneyCcy(idvsTarget.original_amount, idvsTarget.currency_code)} · Received: {formatDate(idvsTarget.receipt_date)} · Docs: {idvsTarget.attachment_count}
              </Typography>
            </Paper>
            <TextField select fullWidth size="small" required label="IDVS Location" value={idvsLocation} onChange={e => setIdvsLocation(e.target.value)}>
              {(refData?.locations ?? []).filter(l => l.is_active).map(l => <MenuItem key={l.id} value={l.id}>{l.name}</MenuItem>)}
            </TextField>
            <TextField fullWidth size="small" type="date" label="IDVS Date" slotProps={{ inputLabel: { shrink: true } }} value={idvsDate} onChange={e => setIdvsDate(e.target.value)} />
            <TextField select fullWidth size="small" label="Payment Term Override (optional)" value={idvsTerm} onChange={e => setIdvsTerm(e.target.value)}>
              <MenuItem value="">— Use invoice / vendor default —</MenuItem>
              {(refData?.payment_terms ?? []).map(t => <MenuItem key={t.id} value={t.id}>{t.term_name} ({t.payment_days}d)</MenuItem>)}
            </TextField>
            <TextField fullWidth size="small" label="Handover Remarks (optional)" value={idvsRemarks} onChange={e => setIdvsRemarks(e.target.value)} />
          </Stack>
        )}
      </FormDialog>

      {/* Bulk Assign Dialog */}
      <FormDialog
        open={assignOpen}
        title={`Bulk Assign (${selected.length} invoices)`}
        onClose={() => setAssignOpen(false)}
        onSubmit={() => void handleBulkAssign()}
        busy={assignBusy}
        submitLabel="Apply Assignment"
        maxWidth="sm"
      >
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" label="Assigned Owner" value={assignUser} onChange={e => setAssignUser(e.target.value)}>
            <MenuItem value="">— Unassigned —</MenuItem>
            {(refData?.users ?? []).map(u => <MenuItem key={u.id} value={u.id}>{u.label}</MenuItem>)}
          </TextField>
          <TextField fullWidth size="small" label="Assigned Team" value={assignTeam} onChange={e => setAssignTeam(e.target.value)} />
        </Stack>
      </FormDialog>
    </Stack>
  )
}
