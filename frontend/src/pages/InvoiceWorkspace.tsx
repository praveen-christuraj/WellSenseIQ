import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Add, ArrowBack, CancelOutlined, CheckCircleOutline, DeleteOutline, DownloadOutlined,
  EditOutlined, LockOutlined, OpenInNewOutlined, PauseCircleOutline, PlayCircleOutline,
  PostAddOutlined, PreviewOutlined, Refresh, SendOutlined, UploadFileOutlined, VerifiedUserOutlined,
} from '@mui/icons-material'
import {
  Alert, Box, Button, Checkbox, Divider, FormControlLabel, Grid, IconButton, MenuItem,
  Paper, Stack, Tab, Table, TableBody, TableCell, TableContainer, TableHead, TableRow,
  Tabs, TextField, Tooltip, Typography,
} from '@mui/material'
import { ErrorMessage, FormDialog, PageHeading, Tag } from '../components/Common'
import { Caution } from '../components/ui/Caution'
import { SectionCard } from '../components/ui/SectionCard'
import { StatCard } from '../components/ui/StatCard'
import { StageTag, StatusDimensionTag, formatMoneyCcy } from '../components/invoice/InvoiceStatusTags'
import { useAuth } from '../context/AuthContext'
import { api, body, downloadFile, previewFile, uploadFiles } from '../lib/api'
import { formatAmount, formatDate } from '../lib/invoiceCalculations'
import {
  ADJUSTMENT_TYPE_OPTIONS, DOCUMENT_TYPE_OPTIONS, EXCEPTION_CATEGORY_OPTIONS,
  INTAKE_TRANSITION_OPTIONS, humanize, makeIdempotencyKey,
  type AccountsEventType, type AdjustmentType, type CanonicalInvoiceDetail,
  type ChecklistStatus, type CreateIdvsResult, type EpicorProvenance, type EpicorStatus,
  type ExceptionCategory, type ExceptionSeverity, type FollowupType, type IntakeStatus,
  type ObligationBasis, type OperationalAllocationInput, type Priority,
} from '../lib/invoiceManagement'
import { formatFileSize, type InvoiceReference } from '../lib/invoiceProcessing'
import { formatWatDateTime, watTodayIso } from '../lib/time'

export default function InvoiceWorkspace() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { can } = useAuth()

  const [tab, setTab] = useState(0)
  const [detail, setDetail] = useState<CanonicalInvoiceDetail | null>(null)
  const [refData, setRefData] = useState<InvoiceReference | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)

  // Dialog states
  const [transOpen, setTransOpen] = useState(false)
  const [transStatus, setTransStatus] = useState<Exclude<IntakeStatus, 'received' | 'handed_over'>>('screening_pending')
  const [transRemarks, setTransRemarks] = useState('')

  const [editOpen, setEditOpen] = useState(false)
  const [editForm, setEditForm] = useState<Record<string, string | boolean>>({})

  const [idvsOpen, setIdvsOpen] = useState(false)
  const [idvsLocation, setIdvsLocation] = useState('')
  const [idvsDate, setIdvsDate] = useState(watTodayIso())
  const [idvsRemarks, setIdvsRemarks] = useState('')
  const idvsKeyRef = useRef('')

  const [cancelIdvsOpen, setCancelIdvsOpen] = useState(false)
  const [cancelIdvsReason, setCancelIdvsReason] = useState('')

  const [holdOpen, setHoldOpen] = useState(false)
  const [holdReason, setHoldReason] = useState('')
  const [holdPauseSla, setHoldPauseSla] = useState(true)

  const [closeOpen, setCloseOpen] = useState(false)
  const [closeRemarks, setCloseRemarks] = useState('')

  const [acctOpen, setAcctOpen] = useState(false)
  const [acctForm, setAcctForm] = useState<{ event_type: AccountsEventType; event_date: string; submitted_to: string; submission_reference: string; submission_method: string; return_reason: string; remarks: string }>({
    event_type: 'submitted', event_date: watTodayIso(), submitted_to: 'Accounts Payable', submission_reference: '', submission_method: 'email', return_reason: '', remarks: '',
  })

  const [epOpen, setEpOpen] = useState(false)
  const [epForm, setEpForm] = useState<{ epicor_status: EpicorStatus; provenance: EpicorProvenance; epicor_company: string; epicor_ap_ref: string; registered_date: string; approved_date: string; payment_ref: string; source_description: string; remarks: string }>({
    epicor_status: 'registered', provenance: 'reported', epicor_company: '', epicor_ap_ref: '', registered_date: '', approved_date: '', payment_ref: '', source_description: '', remarks: '',
  })

  const [obOpen, setObOpen] = useState(false)
  const [obForm, setObForm] = useState<{ currency_code: string; obligation_amount: string; obligation_basis: ObligationBasis; confirm_now: boolean; remarks: string }>({
    currency_code: '', obligation_amount: '', obligation_basis: 'net_payable', confirm_now: false, remarks: '',
  })

  const [adjOpen, setAdjOpen] = useState(false)
  const [adjForm, setAdjForm] = useState<{ adjustment_type: AdjustmentType; currency_code: string; signed_amount: string; adjustment_date: string; reference_number: string; reason: string }>({
    adjustment_type: 'credit_note', currency_code: '', signed_amount: '', adjustment_date: watTodayIso(), reference_number: '', reason: '',
  })

  const [excOpen, setExcOpen] = useState(false)
  const [excForm, setExcForm] = useState<{ category: ExceptionCategory; severity: ExceptionSeverity; title: string; description: string; is_blocking: boolean; pauses_sla: boolean; assigned_user_id: string }>({
    category: 'missing_documents', severity: 'medium', title: '', description: '', is_blocking: false, pauses_sla: false, assigned_user_id: '',
  })

  const [fuOpen, setFuOpen] = useState(false)
  const [fuForm, setFuForm] = useState<{ followup_type: FollowupType; title: string; notes: string; priority: Priority; assigned_user_id: string; due_date: string }>({
    followup_type: 'general', title: '', notes: '', priority: 'normal', assigned_user_id: '', due_date: watTodayIso(),
  })

  const [uploadDocType, setUploadDocType] = useState('original_invoice')
  const [uploadLabel, setUploadLabel] = useState('')
  const [allocDraft, setAllocDraft] = useState<OperationalAllocationInput[]>([])

  const load = useCallback(async () => {
    if (!id) return
    setLoading(true); setError('')
    try {
      const d = await api<CanonicalInvoiceDetail>(`/invoice-processing/canonical/${id}`)
      setDetail(d)
      setAllocDraft(d.operational_allocations.map(a => ({
        block_id: a.block_id, rig_id: a.rig_id, well_id: a.well_id, afe_id: a.afe_id,
        cost_centre: a.cost_centre, project: a.project,
        allocation_percent: a.allocation_percent, allocated_amount: a.allocated_amount,
        currency_code: a.currency_code || d.currency_code, notes: a.notes,
      })))
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [id])

  useEffect(() => {
    void load()
    void api<InvoiceReference>('/invoice-processing/reference').then(setRefData).catch(() => undefined)
  }, [load])

  const runAction = async (fn: () => Promise<void>, successMsg: string) => {
    setBusy(true); setError('')
    try {
      await fn()
      setNotice(successMsg)
      await load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const openEdit = () => {
    if (!detail) return
    setEditForm({
      invoice_number: detail.invoice_number,
      invoice_date: detail.invoice_date ?? '',
      receipt_date: detail.receipt_date ?? '',
      vendor_id: detail.vendor_id ?? '',
      order_id: detail.order_id ?? '',
      location_id: detail.location_id ?? '',
      block_id: detail.block_id ?? '',
      rig_id: detail.rig_id ?? '',
      well_id: detail.well_id ?? '',
      currency_code: detail.currency_code,
      original_amount: detail.original_amount ?? '',
      payment_term_id: detail.payment_term_id ?? '',
      due_date: detail.due_date ?? '',
      due_date_confirmed: detail.due_date_confirmed,
      assigned_user_id: detail.assigned_user_id ?? '',
      priority: detail.priority,
      service_category: detail.service_category,
      service_description: detail.service_description,
      missing_doc_notes: detail.missing_doc_notes,
      remarks: detail.remarks,
    })
    setEditOpen(true)
  }

  const saveEdit = () => {
    if (!detail) return
    void runAction(async () => {
      await api(`/invoice-processing/canonical/${detail.id}`, {
        method: 'PATCH',
        body: body({
          invoice_number: String(editForm.invoice_number ?? '').trim(),
          invoice_date: editForm.invoice_date || null,
          receipt_date: editForm.receipt_date || null,
          vendor_id: editForm.vendor_id || null,
          order_id: editForm.order_id || null,
          location_id: editForm.location_id || null,
          block_id: editForm.block_id || null,
          rig_id: editForm.rig_id || null,
          well_id: editForm.well_id || null,
          currency_code: String(editForm.currency_code ?? ''),
          original_amount: String(editForm.original_amount ?? '').trim() || null,
          payment_term_id: editForm.payment_term_id || null,
          due_date: editForm.due_date || null,
          due_date_confirmed: Boolean(editForm.due_date_confirmed && editForm.due_date),
          due_date_source: editForm.due_date_confirmed && editForm.due_date ? 'manual_confirmed' : '',
          assigned_user_id: editForm.assigned_user_id || null,
          priority: String(editForm.priority ?? 'normal'),
          service_category: String(editForm.service_category ?? '').trim(),
          service_description: String(editForm.service_description ?? '').trim(),
          missing_doc_notes: String(editForm.missing_doc_notes ?? '').trim(),
          remarks: String(editForm.remarks ?? '').trim(),
          expected_revision: detail.revision,
        }),
      })
      setEditOpen(false)
    }, 'Invoice details updated.')
  }

  const handleCreateIdvs = async () => {
    if (!detail || busy) return
    setBusy(true); setError('')
    try {
      const res = await api<CreateIdvsResult>(`/invoice-processing/canonical/${detail.id}/create-idvs`, {
        method: 'POST',
        body: body({
          location_id: idvsLocation || null,
          idvs_date: idvsDate || null,
          payment_term_id: detail.payment_term_id || null,
          payment_tenure_days: detail.payment_tenure_days,
          remarks: idvsRemarks.trim(),
          idempotency_key: idvsKeyRef.current || makeIdempotencyKey(`idvs-${detail.id}`),
        }),
      })
      setIdvsOpen(false)
      navigate(res.editor_route)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const handleUpload = async (files: FileList | null) => {
    if (!detail || !files?.length) return
    await runAction(async () => {
      await uploadFiles(`/invoice-processing/canonical/${detail.id}/attachments`, Array.from(files), {
        document_type: uploadDocType,
        label: uploadLabel.trim(),
      })
      setUploadLabel('')
    }, `Uploaded ${files.length} document(s).`)
  }

  const allocSum = useMemo(() => allocDraft.reduce((s, a) => s + (Number(a.allocation_percent) || 0), 0), [allocDraft])

  if (loading && !detail) {
    return <Typography sx={{ fontSize: 13, color: 'text.secondary', p: 2 }}>Loading canonical invoice workspace...</Typography>
  }
  if (!detail) {
    return (
      <Stack spacing={2}>
        {error && <ErrorMessage message={error} />}
        <Button startIcon={<ArrowBack />} onClick={() => navigate('/invoice-processing/inbox')}>Back to Invoice Inbox</Button>
      </Stack>
    )
  }

  const activeIdvs = detail.linked_idvs.find(x => x.is_active_idvs) ?? null
  const terminal = detail.intake_status === 'rejected' || detail.intake_status === 'cancelled' || detail.is_closed

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow={`Canonical Invoice · ${detail.tracking_number}`}
        title={detail.invoice_number ? `Invoice ${detail.invoice_number}` : `Incoming Invoice ${detail.tracking_number}`}
        subtitle={`${detail.vendor_name || 'Vendor unassigned'}${detail.order_number ? ` · PO/SO ${detail.order_number}` : ''} · Received ${formatDate(detail.receipt_date)} via ${humanize(detail.receipt_method)}`}
        meta={<StageTag value={detail.lifecycle_stage} />}
        action={
          <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
            <Button size="small" variant="outlined" startIcon={<ArrowBack />} onClick={() => navigate(-1)}>Back</Button>
            <Button size="small" variant="outlined" startIcon={<Refresh />} onClick={() => void load()} disabled={loading}>Refresh</Button>
            {can('invoice-processing:inbox-register') && !terminal && (
              <Button size="small" variant="outlined" startIcon={<EditOutlined />} onClick={openEdit}>Edit</Button>
            )}
            {can('invoice-processing:inbox-screen') && !terminal && detail.is_in_active_inbox && (
              <Button size="small" variant="outlined" onClick={() => { setTransStatus('ready_for_idvs'); setTransRemarks(''); setTransOpen(true) }}>Update Intake Status</Button>
            )}
            {can('invoice-processing:exception-manage') && !detail.is_closed && (
              detail.is_on_hold ? (
                <Button size="small" variant="outlined" color="success" startIcon={<PlayCircleOutline />} onClick={() => void runAction(async () => {
                  await api(`/invoice-processing/canonical/${detail.id}/release-hold`, { method: 'POST', body: body({ remarks: 'Hold released from workspace' }) })
                }, 'Hold released.')}>Release Hold</Button>
              ) : (
                <Button size="small" variant="outlined" color="warning" startIcon={<PauseCircleOutline />} onClick={() => { setHoldReason(''); setHoldOpen(true) }}>Place on Hold</Button>
              )
            )}
            {activeIdvs ? (
              <Button size="small" variant="contained" startIcon={<OpenInNewOutlined />} onClick={() => navigate(activeIdvs.status === 'draft' || activeIdvs.approval_status === 'returned' ? activeIdvs.editor_route : activeIdvs.view_route)}>
                {activeIdvs.status === 'draft' || activeIdvs.approval_status === 'returned' ? `Continue ${activeIdvs.idvs_number}` : `Open ${activeIdvs.idvs_number}`}
              </Button>
            ) : !terminal && !detail.idvs_exempt && can('invoice-processing:create') ? (
              <Button
                size="small" variant="contained" startIcon={<PostAddOutlined />}
                onClick={() => {
                  idvsKeyRef.current = makeIdempotencyKey(`idvs-${detail.id}`)
                  setIdvsLocation(detail.location_id ?? refData?.locations.find(l => l.is_active)?.id ?? '')
                  setIdvsDate(watTodayIso()); setIdvsRemarks(''); setIdvsOpen(true)
                }}
              >
                Create IDVS
              </Button>
            ) : null}
            {can('invoice-processing:close') && !detail.is_closed && detail.payment_status === 'fully_settled' && (
              <Button size="small" variant="contained" color="success" startIcon={<CheckCircleOutline />} onClick={() => { setCloseRemarks(''); setCloseOpen(true) }}>Close Invoice</Button>
            )}
          </Stack>
        }
      />

      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      {detail.is_on_hold && (
        <Caution cautionKey={`hold-${detail.id}`} page="invoice-workspace" severity="warning" signature={[detail.hold_reason, detail.hold_since]}>
          This invoice is currently <strong>ON HOLD</strong>: {detail.hold_reason} (placed by {detail.hold_by}).
        </Caution>
      )}
      {detail.legacy_paid_unreconciled && (
        <Caution cautionKey={`legacy-paid-${detail.id}`} page="invoice-workspace" severity="info" signature={[detail.legacy_paid_date]}>
          Legacy IDVS records a paid date of <strong>{formatDate(detail.legacy_paid_date)}</strong> without a verified payment allocation in the new ledger. Record and verify a payment allocation (or close with override) to reconcile.
        </Caution>
      )}
      {!activeIdvs && detail.create_idvs_blockers.length > 0 && !detail.idvs_exempt && !terminal && (
        <Alert severity="info">
          <Typography sx={{ fontSize: 12, fontWeight: 600 }}>Before creating an IDVS:</Typography>
          <Typography sx={{ fontSize: 12 }}>{detail.create_idvs_blockers.join(' · ')}</Typography>
        </Alert>
      )}

      {/* 8 Independent Status Dimensions */}
      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '8px', borderColor: 'divider' }}>
        <Grid container spacing={1.5}>
          {[
            { label: 'Intake', dim: 'intake' as const, val: detail.intake_status },
            { label: 'IDVS', dim: 'idvs' as const, val: detail.idvs_status },
            { label: 'Accounts', dim: 'accounts' as const, val: detail.accounts_status },
            { label: 'Epicor', dim: 'epicor' as const, val: detail.epicor_status },
            { label: 'Payment', dim: 'payment' as const, val: detail.payment_status },
            { label: 'Due Status', dim: 'due' as const, val: detail.due_status },
            { label: 'Exception', dim: 'exception' as const, val: detail.exception_status },
            { label: 'Reconciliation', dim: 'recon' as const, val: detail.reconciliation_status },
          ].map(item => (
            <Grid key={item.label} size={{ xs: 6, sm: 3, md: 1.5 }}>
              <Typography sx={{ fontSize: 11, color: 'text.secondary', mb: 0.4, textTransform: 'uppercase', letterSpacing: 0.4 }}>{item.label}</Typography>
              <StatusDimensionTag dimension={item.dim} value={item.val} />
            </Grid>
          ))}
        </Grid>
      </Paper>

      {/* Summary KPIs */}
      <Grid container spacing={1.5}>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard label="Original Invoice" value={formatMoneyCcy(detail.original_amount, detail.currency_code)} hint={`Invoice date: ${formatDate(detail.invoice_date)}`} />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard label="IDVS Net Payable" value={formatMoneyCcy(detail.net_payable_amount, detail.currency_code)} hint={activeIdvs ? `Active: ${activeIdvs.idvs_number}` : 'No active IDVS yet'} tone={activeIdvs ? 'info' : 'default'} />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard
            label="Outstanding Balance"
            value={detail.balances.length ? detail.balances.map(b => formatMoneyCcy(b.outstanding_amount, b.currency_code)).join(' · ') : 'Unconfirmed'}
            hint={detail.balances.length ? `Verified paid: ${detail.balances.map(b => formatMoneyCcy(b.verified_paid_amount, b.currency_code)).join(' · ')}` : 'Confirmed on IDVS approval or manually'}
            tone={detail.payment_status === 'fully_settled' ? 'positive' : detail.due_status === 'overdue' ? 'error' : 'default'}
          />
        </Grid>
        <Grid size={{ xs: 6, md: 3 }}>
          <StatCard
            label="Age & SLA"
            value={detail.days_since_receipt !== null ? `${detail.days_since_receipt}d since receipt` : `${detail.days_in_stage}d in stage`}
            hint={`In current stage: ${detail.days_in_stage}d · Due: ${detail.due_date_confirmed ? formatDate(detail.due_date) : 'Unconfirmed'}`}
            tone={detail.sla_state === 'breached' || detail.sla_state === 'escalated' ? 'error' : detail.sla_state === 'warning' ? 'warning' : 'default'}
          />
        </Grid>
      </Grid>

      <Paper variant="outlined" sx={{ borderRadius: '8px', borderColor: 'divider' }}>
        <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto" sx={{ borderBottom: '1px solid', borderColor: 'divider', px: 1 }}>
          <Tab label="Overview" sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`IDVS (${detail.linked_idvs.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Documents (${detail.attachments.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Allocations (${detail.operational_allocations.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Accounts & Epicor (${detail.accounts_events.length + detail.epicor_events.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Payments & Obligations (${detail.obligations.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Exceptions & Follow-ups (${detail.exceptions.length + detail.followups.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`Timeline (${detail.events.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
        </Tabs>

        <Box sx={{ p: 2 }}>
          {/* Tab 0: Overview */}
          {tab === 0 && (
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, md: 6 }}>
                <SectionCard title="Commercial & Vendor Details" bodyPadding={1.5}>
                  <Stack spacing={1}>
                    {[
                      ['Tracking Number', detail.tracking_number],
                      ['Vendor', detail.vendor_code ? `${detail.vendor_code} — ${detail.vendor_name}` : (detail.vendor_name || 'Unassigned')],
                      ['Invoice Number', detail.invoice_number || 'Pending'],
                      ['Invoice Date', formatDate(detail.invoice_date)],
                      ['Receipt Date / Channel', `${formatDate(detail.receipt_date)} · ${humanize(detail.receipt_method)}`],
                      ['PO / SO Order', detail.order_number || '—'],
                      ['Contract Reference', detail.contract_reference || '—'],
                      ['Due Date', detail.due_date ? `${formatDate(detail.due_date)} (${detail.due_date_confirmed ? 'Confirmed' : 'Unconfirmed'})` : 'Unknown'],
                      ['Priority', humanize(detail.priority)],
                      ['Assigned Owner', detail.assigned_user_name || 'Unassigned'],
                      ['Source Reference', detail.source_reference || '—'],
                    ].map(([k, v]) => (
                      <Stack key={k} direction="row" justifyContent="space-between" spacing={2}>
                        <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{k}</Typography>
                        <Typography sx={{ fontSize: 12, fontWeight: 500, textAlign: 'right' }}>{v}</Typography>
                      </Stack>
                    ))}
                  </Stack>
                </SectionCard>
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <SectionCard title="Operational Coding & Tracking" bodyPadding={1.5}>
                  <Stack spacing={1}>
                    {[
                      ['Block / Rig / Well', [detail.block_name, detail.rig_name, detail.well_name].filter(Boolean).join(' / ') || '—'],
                      ['AFE', detail.afe_code || '—'],
                      ['Service Category', detail.service_category || '—'],
                      ['Department / Project', [detail.department, detail.project].filter(Boolean).join(' / ') || '—'],
                      ['Epicor AP Reference', detail.epicor_ap_ref ? `${detail.epicor_ap_ref} (${humanize(detail.epicor_provenance)})` : '—'],
                      ['Epicor Company', detail.epicor_company || '—'],
                      ['Accounts First Submitted', formatDate(detail.accounts_first_submitted_date)],
                      ['Epicor Registered / Approved', `${formatDate(detail.epicor_registered_date)} / ${formatDate(detail.epicor_approved_date)}`],
                      ['Duplicate Status', humanize(detail.duplicate_status)],
                      ['Backfilled from Legacy IDVS', detail.backfilled_from_idvs ? 'Yes' : 'No'],
                      ['Last Activity', formatWatDateTime(detail.last_activity_at)],
                    ].map(([k, v]) => (
                      <Stack key={k} direction="row" justifyContent="space-between" spacing={2}>
                        <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{k}</Typography>
                        <Typography sx={{ fontSize: 12, fontWeight: 500, textAlign: 'right' }}>{v}</Typography>
                      </Stack>
                    ))}
                  </Stack>
                </SectionCard>
              </Grid>
              {(detail.service_description || detail.missing_doc_notes || detail.remarks) && (
                <Grid size={{ xs: 12 }}>
                  <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '6px' }}>
                    {detail.service_description && <Typography sx={{ fontSize: 12.5, mb: 0.75 }}><strong>Service Description:</strong> {detail.service_description}</Typography>}
                    {detail.missing_doc_notes && <Typography sx={{ fontSize: 12.5, mb: 0.75, color: 'warning.main' }}><strong>Missing Document Notes:</strong> {detail.missing_doc_notes}</Typography>}
                    {detail.remarks && <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}><strong>Remarks:</strong> {detail.remarks}</Typography>}
                  </Paper>
                </Grid>
              )}
            </Grid>
          )}

          {/* Tab 1: IDVS Link */}
          {tab === 1 && (
            <Stack spacing={2}>
              <Stack direction="row" spacing={1} justifyContent="flex-end">
                {activeIdvs && activeIdvs.status === 'draft' && can('invoice-processing:idvs-cancel') && (
                  <Button size="small" color="error" variant="outlined" startIcon={<CancelOutlined />} onClick={() => { setCancelIdvsReason(''); setCancelIdvsOpen(true) }}>
                    Cancel Draft IDVS
                  </Button>
                )}
              </Stack>
              <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: '6px' }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>IDVS #</TableCell>
                      <TableCell>State</TableCell>
                      <TableCell>Approval</TableCell>
                      <TableCell>Milestone</TableCell>
                      <TableCell align="right">Verified</TableCell>
                      <TableCell align="right">Net Payable</TableCell>
                      <TableCell>Created</TableCell>
                      <TableCell align="right">Open</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {detail.linked_idvs.length === 0 ? (
                      <TableRow><TableCell colSpan={8}><Typography sx={{ fontSize: 12.5, color: 'text.secondary', py: 2, textAlign: 'center' }}>No IDVS created yet. Use "Create IDVS" above to hand over this canonical invoice.</Typography></TableCell></TableRow>
                    ) : detail.linked_idvs.map(item => (
                      <TableRow key={item.id}>
                        <TableCell sx={{ fontWeight: 600 }}>{item.idvs_number}</TableCell>
                        <TableCell><Tag tone={item.is_active_idvs ? 'success' : 'neutral'}>{item.is_active_idvs ? 'Active' : 'Cancelled'}</Tag></TableCell>
                        <TableCell>{humanize(item.approval_status)}</TableCell>
                        <TableCell>{humanize(item.status)}</TableCell>
                        <TableCell align="right">{formatMoneyCcy(item.verified_total, item.currency_code)}</TableCell>
                        <TableCell align="right">{formatMoneyCcy(item.net_payable_amount, item.currency_code)}</TableCell>
                        <TableCell>{formatWatDateTime(item.created_at)}</TableCell>
                        <TableCell align="right">
                          <Button size="small" variant="text" onClick={() => navigate(item.is_active_idvs && (item.status === 'draft' || item.approval_status === 'returned') ? item.editor_route : item.view_route)}>Open</Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            </Stack>
          )}

          {/* Tab 2: Documents & Checklist */}
          {tab === 2 && (
            <Stack spacing={2}>
              {can('invoice-processing:document-upload') && (
                <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap" useFlexGap>
                  <TextField select size="small" label="Document Type" value={uploadDocType} onChange={e => setUploadDocType(e.target.value)} sx={{ minWidth: 210 }}>
                    {DOCUMENT_TYPE_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
                  </TextField>
                  <TextField size="small" label="Label (optional)" value={uploadLabel} onChange={e => setUploadLabel(e.target.value)} />
                  <Button variant="contained" size="small" component="label" startIcon={<UploadFileOutlined />} disabled={busy}>
                    Upload Document(s)
                    <input type="file" hidden multiple onChange={e => { void handleUpload(e.target.files); e.target.value = '' }} />
                  </Button>
                </Stack>
              )}
              <TableContainer component={Paper} variant="outlined" sx={{ borderRadius: '6px' }}>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>File Name</TableCell>
                      <TableCell>Type</TableCell>
                      <TableCell>Ver</TableCell>
                      <TableCell>Size</TableCell>
                      <TableCell>Uploaded By</TableCell>
                      <TableCell>Evidence</TableCell>
                      <TableCell align="right">Actions</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {detail.attachments.length === 0 ? (
                      <TableRow><TableCell colSpan={7}><Typography sx={{ fontSize: 12.5, color: 'text.secondary', py: 2, textAlign: 'center' }}>No supporting documents uploaded yet. Files are shared with the linked IDVS without duplicating bytes.</Typography></TableCell></TableRow>
                    ) : detail.attachments.map(a => (
                      <TableRow key={a.id}>
                        <TableCell sx={{ fontWeight: 500 }}>{a.file_name}{a.label ? ` — ${a.label}` : ''}</TableCell>
                        <TableCell>{humanize(a.document_type)}</TableCell>
                        <TableCell>v{a.version_number}</TableCell>
                        <TableCell>{formatFileSize(a.size_bytes)}</TableCell>
                        <TableCell>{a.uploaded_by_name} · {formatWatDateTime(a.created_at)}</TableCell>
                        <TableCell>{a.is_locked_evidence ? <Tag tone="info"><LockOutlined sx={{ fontSize: 12, mr: 0.25 }} />Locked</Tag> : <Tag tone="neutral">Active</Tag>}</TableCell>
                        <TableCell align="right">
                          {a.can_inline && can('invoice-processing:document-download') && (
                            <Tooltip title="Preview PDF"><IconButton size="small" onClick={() => void previewFile(`/invoice-processing/attachments/${a.id}?inline=true`)}><PreviewOutlined sx={{ fontSize: 16 }} /></IconButton></Tooltip>
                          )}
                          {can('invoice-processing:document-download') && (
                            <Tooltip title="Download"><IconButton size="small" onClick={() => void downloadFile(`/invoice-processing/attachments/${a.id}`, a.file_name)}><DownloadOutlined sx={{ fontSize: 16 }} /></IconButton></Tooltip>
                          )}
                          {can('invoice-processing:document-delete') && !a.is_locked_evidence && (
                            <Tooltip title="Remove"><IconButton size="small" color="error" onClick={() => void runAction(() => api(`/invoice-processing/attachments/${a.id}`, { method: 'DELETE' }), 'Document removed.')}><DeleteOutline fontSize="small" /></IconButton></Tooltip>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>

              <Divider />
              <Typography sx={{ fontSize: 13, fontWeight: 600 }}>Document Completeness Checklist</Typography>
              <Grid container spacing={1}>
                {detail.checklist.map((item, idx) => (
                  <Grid key={item.id || item.document_type} size={{ xs: 12, sm: 6, md: 4 }}>
                    <Paper variant="outlined" sx={{ p: 1, borderRadius: '6px' }}>
                      <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
                        <Box>
                          <Typography sx={{ fontSize: 12, fontWeight: 600 }}>{humanize(item.document_type)}</Typography>
                          <Typography sx={{ fontSize: 11, color: 'text.secondary' }}>{item.is_required ? 'Required' : 'Optional'}</Typography>
                        </Box>
                        <TextField
                          select size="small" value={item.status} sx={{ minWidth: 125 }}
                          disabled={!can('invoice-processing:inbox-screen') || busy}
                          onChange={e => {
                            const next = detail.checklist.map((c, i) => i === idx ? {
                              document_type: c.document_type, is_required: c.is_required,
                              status: e.target.value as ChecklistStatus, attachment_id: c.attachment_id, remarks: c.remarks,
                            } : {
                              document_type: c.document_type, is_required: c.is_required,
                              status: c.status as ChecklistStatus, attachment_id: c.attachment_id, remarks: c.remarks,
                            })
                            void runAction(() => api(`/invoice-processing/canonical/${detail.id}/checklist`, { method: 'PUT', body: body(next) }), 'Checklist updated.')
                          }}
                        >
                          {['pending', 'received', 'missing', 'not_applicable', 'verified'].map(s => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
                        </TextField>
                      </Stack>
                    </Paper>
                  </Grid>
                ))}
              </Grid>
            </Stack>
          )}

          {/* Tab 3: Operational Allocations */}
          {tab === 3 && (
            <Stack spacing={1.5}>
              <Stack direction="row" justifyContent="space-between" alignItems="center">
                <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>
                  Split multi-well / multi-rig / multi-block invoices so analytics allocate accurately without double-counting (must total 100.000% when used; current total: <strong>{allocSum.toFixed(3)}%</strong>).
                </Typography>
                {can('invoice-processing:inbox-register') && (
                  <Stack direction="row" spacing={1}>
                    <Button size="small" variant="outlined" startIcon={<Add />} onClick={() => setAllocDraft(prev => [...prev, { block_id: detail.block_id, rig_id: detail.rig_id, well_id: detail.well_id, afe_id: null, cost_centre: '', project: '', allocation_percent: prev.length ? '0' : '100', allocated_amount: null, currency_code: detail.currency_code, notes: '' }])}>Add Split</Button>
                    <Button size="small" variant="contained" disabled={busy || (allocDraft.length > 0 && Math.abs(allocSum - 100) > 0.001)} onClick={() => void runAction(() => api(`/invoice-processing/canonical/${detail.id}/allocations`, { method: 'PUT', body: body(allocDraft) }), 'Operational allocations saved.')}>Save Splits</Button>
                  </Stack>
                )}
              </Stack>
              {allocDraft.map((row, idx) => (
                <Grid key={idx} container spacing={1} alignItems="center">
                  <Grid size={{ xs: 6, md: 2.5 }}>
                    <TextField select fullWidth size="small" label="Block" value={row.block_id ?? ''} onChange={e => setAllocDraft(p => p.map((x, i) => i === idx ? { ...x, block_id: e.target.value || null } : x))}>
                      <MenuItem value="">—</MenuItem>
                      {(refData?.blocks ?? []).map(b => <MenuItem key={b.id} value={b.id}>{b.label}</MenuItem>)}
                    </TextField>
                  </Grid>
                  <Grid size={{ xs: 6, md: 2.5 }}>
                    <TextField select fullWidth size="small" label="Rig" value={row.rig_id ?? ''} onChange={e => setAllocDraft(p => p.map((x, i) => i === idx ? { ...x, rig_id: e.target.value || null } : x))}>
                      <MenuItem value="">—</MenuItem>
                      {(refData?.rigs ?? []).map(r => <MenuItem key={r.id} value={r.id}>{r.label}</MenuItem>)}
                    </TextField>
                  </Grid>
                  <Grid size={{ xs: 6, md: 2.5 }}>
                    <TextField select fullWidth size="small" label="Well" value={row.well_id ?? ''} onChange={e => setAllocDraft(p => p.map((x, i) => i === idx ? { ...x, well_id: e.target.value || null } : x))}>
                      <MenuItem value="">—</MenuItem>
                      {(refData?.wells ?? []).map(w => <MenuItem key={w.id} value={w.id}>{w.label}</MenuItem>)}
                    </TextField>
                  </Grid>
                  <Grid size={{ xs: 4, md: 1.5 }}>
                    <TextField fullWidth size="small" label="Share %" value={row.allocation_percent} onChange={e => setAllocDraft(p => p.map((x, i) => i === idx ? { ...x, allocation_percent: e.target.value } : x))} />
                  </Grid>
                  <Grid size={{ xs: 6, md: 2.2 }}>
                    <TextField fullWidth size="small" label="Cost Centre" value={row.cost_centre} onChange={e => setAllocDraft(p => p.map((x, i) => i === idx ? { ...x, cost_centre: e.target.value } : x))} />
                  </Grid>
                  <Grid size={{ xs: 2, md: 0.8 }}>
                    <IconButton size="small" color="error" onClick={() => setAllocDraft(p => p.filter((_, i) => i !== idx))}><DeleteOutline fontSize="small" /></IconButton>
                  </Grid>
                </Grid>
              ))}
            </Stack>
          )}

          {/* Tab 4: Accounts & Epicor */}
          {tab === 4 && (
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, md: 6 }}>
                <SectionCard
                  title="Accounts Submission History"
                  action={can('invoice-processing:accounts-track') ? <Button size="small" variant="outlined" startIcon={<SendOutlined />} onClick={() => setAcctOpen(true)}>Record Event</Button> : undefined}
                  bodyPadding={1.5}
                >
                  <Stack spacing={1}>
                    {detail.accounts_events.length === 0 ? <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>No Accounts handover events recorded.</Typography> : detail.accounts_events.map(ev => (
                      <Paper key={ev.id} variant="outlined" sx={{ p: 1, borderRadius: '6px' }}>
                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                          <StatusDimensionTag dimension="accounts" value={ev.event_type === 'completed' ? 'processing_completed' : ev.event_type} />
                          <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>{formatDate(ev.event_date)} · {ev.actor_name}</Typography>
                        </Stack>
                        <Typography sx={{ fontSize: 12, mt: 0.5 }}>{ev.submitted_to}{ev.submission_reference ? ` · Ref: ${ev.submission_reference}` : ''}</Typography>
                        {ev.return_reason && <Typography sx={{ fontSize: 12, color: 'error.main' }}>Return reason: {ev.return_reason}</Typography>}
                        {ev.remarks && <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>{ev.remarks}</Typography>}
                      </Paper>
                    ))}
                  </Stack>
                </SectionCard>
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <SectionCard
                  title="Epicor ERP Tracking"
                  action={can('invoice-processing:epicor-track') ? <Button size="small" variant="outlined" startIcon={<Add />} onClick={() => {
                    setEpForm({
                      epicor_status: (detail.epicor_status as EpicorStatus) || 'registered',
                      provenance: 'reported',
                      epicor_company: detail.epicor_company,
                      epicor_ap_ref: detail.epicor_ap_ref,
                      registered_date: detail.epicor_registered_date ?? '',
                      approved_date: detail.epicor_approved_date ?? '',
                      payment_ref: detail.epicor_payment_ref,
                      source_description: '', remarks: '',
                    })
                    setEpOpen(true)
                  }}>Record Update</Button> : undefined}
                  bodyPadding={1.5}
                >
                  <Stack spacing={1}>
                    {detail.epicor_events.length === 0 ? <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>No Epicor status events recorded. Manual updates are labeled Reported unless backed by verified ERP import.</Typography> : detail.epicor_events.map(ev => (
                      <Paper key={ev.id} variant="outlined" sx={{ p: 1, borderRadius: '6px' }}>
                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                          <Stack direction="row" spacing={0.5}>
                            <StatusDimensionTag dimension="epicor" value={ev.external_status || 'not_registered'} />
                            <Tag tone={ev.provenance === 'verified_erp' ? 'success' : 'neutral'}>{humanize(ev.provenance)}</Tag>
                          </Stack>
                          <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>{formatDate(ev.event_date)} · {ev.actor_name}</Typography>
                        </Stack>
                        {ev.epicor_ap_ref && <Typography sx={{ fontSize: 12, mt: 0.5 }}>AP Ref: <strong>{ev.epicor_ap_ref}</strong>{ev.epicor_company ? ` · ${ev.epicor_company}` : ''}</Typography>}
                        {ev.remarks && <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>{ev.remarks}</Typography>}
                      </Paper>
                    ))}
                  </Stack>
                </SectionCard>
              </Grid>
            </Grid>
          )}

          {/* Tab 5: Payments, Obligations & Adjustments */}
          {tab === 5 && (
            <Stack spacing={2}>
              <SectionCard
                title="Settlement Obligations (per currency)"
                action={
                  <Stack direction="row" spacing={1}>
                    {(can('invoice-processing:payment-record') || can('invoice-processing:payment-verify')) && (
                      <Button size="small" variant="outlined" startIcon={<Add />} onClick={() => { setObForm({ currency_code: detail.currency_code, obligation_amount: detail.net_payable_amount ?? detail.original_amount ?? '', obligation_basis: 'net_payable', confirm_now: false, remarks: '' }); setObOpen(true) }}>Add / Edit Obligation</Button>
                    )}
                    {can('invoice-processing:adjustment-manage') && (
                      <Button size="small" variant="outlined" startIcon={<Add />} onClick={() => { setAdjForm({ adjustment_type: 'credit_note', currency_code: detail.currency_code, signed_amount: '', adjustment_date: watTodayIso(), reference_number: '', reason: '' }); setAdjOpen(true) }}>Add Adjustment</Button>
                    )}
                    <Button size="small" variant="contained" onClick={() => navigate('/invoice-processing/payments')}>Open Payment Register</Button>
                  </Stack>
                }
                bodyPadding={0}
              >
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Currency</TableCell><TableCell>Basis</TableCell><TableCell>Status</TableCell>
                      <TableCell align="right">Obligation</TableCell><TableCell align="right">Adjustments</TableCell>
                      <TableCell align="right">Verified Paid</TableCell><TableCell align="right">Outstanding</TableCell>
                      <TableCell align="right">Action</TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {detail.obligations.length === 0 ? (
                      <TableRow><TableCell colSpan={8}><Typography sx={{ fontSize: 12, color: 'text.secondary', py: 1.5, textAlign: 'center' }}>No settlement obligation created yet.</Typography></TableCell></TableRow>
                    ) : detail.obligations.map(o => (
                      <TableRow key={o.id}>
                        <TableCell sx={{ fontWeight: 600 }}>{o.currency_code}</TableCell>
                        <TableCell>{humanize(o.obligation_basis)}</TableCell>
                        <TableCell><Tag tone={o.status === 'confirmed' ? 'success' : 'warning'}>{humanize(o.status)}</Tag></TableCell>
                        <TableCell align="right">{formatAmount(o.obligation_amount)}</TableCell>
                        <TableCell align="right">{formatAmount(o.approved_adjustments)}</TableCell>
                        <TableCell align="right">{formatAmount(o.verified_paid_amount)}</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>{formatAmount(o.outstanding_amount)}</TableCell>
                        <TableCell align="right">
                          {o.status === 'draft' && can('invoice-processing:payment-verify') && (
                            <Button size="small" startIcon={<VerifiedUserOutlined />} onClick={() => void runAction(() => api(`/invoice-processing/obligations/${o.id}/confirm`, { method: 'POST' }), 'Obligation confirmed.')}>Confirm</Button>
                          )}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </SectionCard>

              <Grid container spacing={2}>
                <Grid size={{ xs: 12, md: 6 }}>
                  <SectionCard title="Payment Allocations" bodyPadding={0}>
                    <Table size="small">
                      <TableHead><TableRow><TableCell>Payment #</TableCell><TableCell>Date</TableCell><TableCell align="right">Allocated</TableCell><TableCell>Verification</TableCell></TableRow></TableHead>
                      <TableBody>
                        {detail.allocations.length === 0 ? <TableRow><TableCell colSpan={4}><Typography sx={{ fontSize: 12, color: 'text.secondary', py: 1 }}>No payments allocated yet.</Typography></TableCell></TableRow> : detail.allocations.map(a => (
                          <TableRow key={a.id}>
                            <TableCell>{a.payment_number}{a.status === 'reversed' ? ' (Reversed)' : ''}</TableCell>
                            <TableCell>{formatDate(a.payment_date)}</TableCell>
                            <TableCell align="right">{formatMoneyCcy(a.allocated_amount, a.currency_code)}</TableCell>
                            <TableCell><Tag tone={a.payment_verification_status === 'verified' ? 'success' : 'warning'}>{humanize(a.payment_verification_status)}</Tag></TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </SectionCard>
                </Grid>
                <Grid size={{ xs: 12, md: 6 }}>
                  <SectionCard title="Adjustments / Credit Notes" bodyPadding={0}>
                    <Table size="small">
                      <TableHead><TableRow><TableCell>#</TableCell><TableCell>Type</TableCell><TableCell align="right">Signed Amount</TableCell><TableCell>Status</TableCell><TableCell align="right">Action</TableCell></TableRow></TableHead>
                      <TableBody>
                        {detail.adjustments.length === 0 ? <TableRow><TableCell colSpan={5}><Typography sx={{ fontSize: 12, color: 'text.secondary', py: 1 }}>No adjustments recorded.</Typography></TableCell></TableRow> : detail.adjustments.map(a => (
                          <TableRow key={a.id}>
                            <TableCell>{a.adjustment_number}</TableCell>
                            <TableCell>{humanize(a.adjustment_type)}</TableCell>
                            <TableCell align="right">{formatMoneyCcy(a.signed_amount, a.currency_code)}</TableCell>
                            <TableCell><Tag tone={a.status === 'approved' ? 'success' : a.status === 'rejected' || a.status === 'reversed' ? 'error' : 'warning'}>{humanize(a.status)}</Tag></TableCell>
                            <TableCell align="right">
                              {a.status === 'pending' && can('invoice-processing:adjustment-manage') && (
                                <Button size="small" onClick={() => void runAction(() => api(`/invoice-processing/adjustments/${a.id}/decide`, { method: 'POST', body: body({ decision: 'approved', remarks: 'Approved' }) }), 'Adjustment approved.')}>Approve</Button>
                              )}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </SectionCard>
                </Grid>
              </Grid>
            </Stack>
          )}

          {/* Tab 6: Exceptions & Follow-ups */}
          {tab === 6 && (
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, md: 6 }}>
                <SectionCard
                  title="Exceptions & Disputes"
                  action={can('invoice-processing:exception-manage') ? <Button size="small" variant="outlined" startIcon={<Add />} onClick={() => setExcOpen(true)}>Raise Exception</Button> : undefined}
                  bodyPadding={1.5}
                >
                  <Stack spacing={1}>
                    {detail.exceptions.length === 0 ? <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>No exceptions raised.</Typography> : detail.exceptions.map(e => (
                      <Paper key={e.id} variant="outlined" sx={{ p: 1, borderRadius: '6px' }}>
                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                          <Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>{e.exception_number} — {e.title}</Typography>
                          <Tag tone={e.status === 'resolved' ? 'success' : e.is_blocking ? 'error' : 'warning'}>{humanize(e.status)}</Tag>
                        </Stack>
                        <Typography sx={{ fontSize: 11.5, color: 'text.secondary', mt: 0.25 }}>{humanize(e.category)} · {humanize(e.severity)}{e.is_blocking ? ' · Blocking' : ''}{e.pauses_sla ? ' · Pauses SLA' : ''}</Typography>
                        {e.status !== 'resolved' && e.status !== 'cancelled' && can('invoice-processing:exception-manage') && (
                          <Button size="small" sx={{ mt: 0.5 }} onClick={() => void runAction(() => api(`/invoice-processing/exceptions/${e.id}`, { method: 'PATCH', body: body({ status: 'resolved', resolution_remarks: 'Resolved from workspace' }) }), 'Exception resolved.')}>Mark Resolved</Button>
                        )}
                      </Paper>
                    ))}
                  </Stack>
                </SectionCard>
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <SectionCard
                  title="Follow-up Tasks"
                  action={can('invoice-processing:followup-manage') ? <Button size="small" variant="outlined" startIcon={<Add />} onClick={() => setFuOpen(true)}>Add Follow-up</Button> : undefined}
                  bodyPadding={1.5}
                >
                  <Stack spacing={1}>
                    {detail.followups.length === 0 ? <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>No follow-up tasks.</Typography> : detail.followups.map(f => (
                      <Paper key={f.id} variant="outlined" sx={{ p: 1, borderRadius: '6px' }}>
                        <Stack direction="row" justifyContent="space-between" alignItems="center">
                          <Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>{f.followup_number} — {f.title}</Typography>
                          <Tag tone={f.status === 'completed' ? 'success' : 'info'}>{humanize(f.status)}</Tag>
                        </Stack>
                        <Typography sx={{ fontSize: 11.5, color: 'text.secondary', mt: 0.25 }}>{f.assigned_user_name || 'Unassigned'} · Due {formatDate(f.due_date)}</Typography>
                        {(f.status === 'open' || f.status === 'in_progress') && can('invoice-processing:followup-manage') && (
                          <Button size="small" sx={{ mt: 0.5 }} onClick={() => void runAction(() => api(`/invoice-processing/followups/${f.id}`, { method: 'PATCH', body: body({ status: 'completed', completion_evidence: 'Completed' }) }), 'Follow-up completed.')}>Complete</Button>
                        )}
                      </Paper>
                    ))}
                  </Stack>
                </SectionCard>
              </Grid>
            </Grid>
          )}

          {/* Tab 7: Timeline */}
          {tab === 7 && (
            <Stack spacing={1}>
              {detail.events.map(ev => (
                <Paper key={ev.id} variant="outlined" sx={{ p: 1.25, borderRadius: '6px' }}>
                  <Stack direction="row" justifyContent="space-between" alignItems="center">
                    <Stack direction="row" spacing={1} alignItems="center">
                      <Tag tone="info">{humanize(ev.category)}</Tag>
                      <Typography sx={{ fontSize: 12.5, fontWeight: 600 }}>{ev.summary}</Typography>
                    </Stack>
                    <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>{ev.actor_name} · {formatWatDateTime(ev.created_at)}</Typography>
                  </Stack>
                  {ev.details && <Typography sx={{ fontSize: 12, color: 'text.secondary', mt: 0.5 }}>{ev.details}</Typography>}
                </Paper>
              ))}
            </Stack>
          )}
        </Box>
      </Paper>

      {/* Dialogs */}
      <FormDialog open={transOpen} title="Update Intake Status" onClose={() => setTransOpen(false)} onSubmit={() => void runAction(async () => {
        await api(`/invoice-processing/canonical/${detail.id}/intake-transition`, { method: 'POST', body: body({ target_status: transStatus, remarks: transRemarks.trim(), missing_doc_notes: null }) })
        setTransOpen(false)
      }, 'Intake status updated.')} busy={busy} maxWidth="xs">
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" label="Target Status" value={transStatus} onChange={e => setTransStatus(e.target.value as Exclude<IntakeStatus, 'received' | 'handed_over'>)}>
            {INTAKE_TRANSITION_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
          </TextField>
          <TextField fullWidth size="small" multiline minRows={2} label="Remarks" value={transRemarks} onChange={e => setTransRemarks(e.target.value)} />
        </Stack>
      </FormDialog>

      <FormDialog open={editOpen} title="Edit Canonical Invoice" onClose={() => setEditOpen(false)} onSubmit={saveEdit} busy={busy} maxWidth="md">
        <Grid container spacing={1.5}>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField select fullWidth size="small" label="Vendor" value={String(editForm.vendor_id ?? '')} onChange={e => setEditForm({ ...editForm, vendor_id: e.target.value })}>
              <MenuItem value="">—</MenuItem>
              {(refData?.vendors ?? []).map(v => <MenuItem key={v.id} value={v.id}>{v.vendor_code} — {v.vendor_name}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}>
            <TextField fullWidth size="small" label="Invoice Number" value={String(editForm.invoice_number ?? '')} onChange={e => setEditForm({ ...editForm, invoice_number: e.target.value })} />
          </Grid>
          <Grid size={{ xs: 12, sm: 4 }}><TextField fullWidth size="small" type="date" label="Invoice Date" slotProps={{ inputLabel: { shrink: true } }} value={String(editForm.invoice_date ?? '')} onChange={e => setEditForm({ ...editForm, invoice_date: e.target.value })} /></Grid>
          <Grid size={{ xs: 12, sm: 4 }}><TextField fullWidth size="small" type="date" label="Receipt Date" slotProps={{ inputLabel: { shrink: true } }} value={String(editForm.receipt_date ?? '')} onChange={e => setEditForm({ ...editForm, receipt_date: e.target.value })} /></Grid>
          <Grid size={{ xs: 12, sm: 4 }}>
            <TextField select fullWidth size="small" label="Location" value={String(editForm.location_id ?? '')} onChange={e => setEditForm({ ...editForm, location_id: e.target.value })}>
              <MenuItem value="">—</MenuItem>
              {(refData?.locations ?? []).filter(l => l.is_active).map(l => <MenuItem key={l.id} value={l.id}>{l.name}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 4 }}>
            <TextField select fullWidth size="small" label="Currency" value={String(editForm.currency_code ?? '')} onChange={e => setEditForm({ ...editForm, currency_code: e.target.value })}>
              <MenuItem value="">—</MenuItem>
              {(refData?.currencies ?? []).map(c => <MenuItem key={c.currency_code} value={c.currency_code}>{c.currency_code}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 4 }}><TextField fullWidth size="small" label="Original Amount" value={String(editForm.original_amount ?? '')} onChange={e => setEditForm({ ...editForm, original_amount: e.target.value })} /></Grid>
          <Grid size={{ xs: 12, sm: 4 }}>
            <TextField select fullWidth size="small" label="Assigned Owner" value={String(editForm.assigned_user_id ?? '')} onChange={e => setEditForm({ ...editForm, assigned_user_id: e.target.value })}>
              <MenuItem value="">— Unassigned —</MenuItem>
              {(refData?.users ?? []).map(u => <MenuItem key={u.id} value={u.id}>{u.label}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 12, sm: 6 }}><TextField fullWidth size="small" type="date" label="Due Date" slotProps={{ inputLabel: { shrink: true } }} value={String(editForm.due_date ?? '')} onChange={e => setEditForm({ ...editForm, due_date: e.target.value })} /></Grid>
          <Grid size={{ xs: 12, sm: 6 }} sx={{ display: 'flex', alignItems: 'center' }}>
            <FormControlLabel control={<Checkbox size="small" checked={Boolean(editForm.due_date_confirmed)} onChange={e => setEditForm({ ...editForm, due_date_confirmed: e.target.checked })} />} label={<Typography sx={{ fontSize: 12 }}>Due date confirmed</Typography>} />
          </Grid>
          <Grid size={{ xs: 12 }}><TextField fullWidth size="small" label="Service Description" value={String(editForm.service_description ?? '')} onChange={e => setEditForm({ ...editForm, service_description: e.target.value })} /></Grid>
          <Grid size={{ xs: 12 }}><TextField fullWidth size="small" multiline minRows={2} label="Remarks" value={String(editForm.remarks ?? '')} onChange={e => setEditForm({ ...editForm, remarks: e.target.value })} /></Grid>
        </Grid>
      </FormDialog>

      <FormDialog open={idvsOpen} title={`Create IDVS — ${detail.tracking_number}`} onClose={() => setIdvsOpen(false)} onSubmit={() => void handleCreateIdvs()} busy={busy} submitLabel="Create & Open Editor" maxWidth="sm">
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" required label="Location" value={idvsLocation} onChange={e => setIdvsLocation(e.target.value)}>
            {(refData?.locations ?? []).filter(l => l.is_active).map(l => <MenuItem key={l.id} value={l.id}>{l.name}</MenuItem>)}
          </TextField>
          <TextField fullWidth size="small" type="date" label="IDVS Date" slotProps={{ inputLabel: { shrink: true } }} value={idvsDate} onChange={e => setIdvsDate(e.target.value)} />
          <TextField fullWidth size="small" label="Remarks" value={idvsRemarks} onChange={e => setIdvsRemarks(e.target.value)} />
        </Stack>
      </FormDialog>

      <FormDialog open={cancelIdvsOpen} title="Cancel Draft IDVS" danger onClose={() => setCancelIdvsOpen(false)} onSubmit={() => void runAction(async () => {
        await api(`/invoice-processing/canonical/${detail.id}/cancel-idvs-draft`, { method: 'POST', body: body({ idvs_id: activeIdvs?.id ?? null, reason: cancelIdvsReason.trim() }) })
        setCancelIdvsOpen(false)
      }, 'Draft IDVS cancelled.')} busy={busy} submitLabel="Cancel Draft IDVS" maxWidth="xs">
        <TextField fullWidth size="small" required multiline minRows={2} label="Cancellation Reason" value={cancelIdvsReason} onChange={e => setCancelIdvsReason(e.target.value)} />
      </FormDialog>

      <FormDialog open={holdOpen} title="Place Invoice on Hold" onClose={() => setHoldOpen(false)} onSubmit={() => void runAction(async () => {
        await api(`/invoice-processing/canonical/${detail.id}/hold`, { method: 'POST', body: body({ reason: holdReason.trim(), pauses_sla: holdPauseSla, blocks_idvs_create: true, blocks_accounts_submit: true, blocks_payment: true }) })
        setHoldOpen(false)
      }, 'Invoice placed on hold.')} busy={busy} maxWidth="xs">
        <Stack spacing={1.5}>
          <TextField fullWidth size="small" required multiline minRows={2} label="Hold Reason" value={holdReason} onChange={e => setHoldReason(e.target.value)} />
          <FormControlLabel control={<Checkbox size="small" checked={holdPauseSla} onChange={e => setHoldPauseSla(e.target.checked)} />} label={<Typography sx={{ fontSize: 12 }}>Pause SLA timer while on hold</Typography>} />
        </Stack>
      </FormDialog>

      <FormDialog open={closeOpen} title="Close Invoice" onClose={() => setCloseOpen(false)} onSubmit={() => void runAction(async () => {
        await api(`/invoice-processing/canonical/${detail.id}/close`, { method: 'POST', body: body({ remarks: closeRemarks.trim(), allow_legacy_reconciled_override: false }) })
        setCloseOpen(false)
      }, 'Invoice closed.')} busy={busy} maxWidth="xs">
        <TextField fullWidth size="small" multiline minRows={2} label="Closure Remarks" value={closeRemarks} onChange={e => setCloseRemarks(e.target.value)} />
      </FormDialog>

      <FormDialog open={acctOpen} title="Record Accounts Event" onClose={() => setAcctOpen(false)} onSubmit={() => void runAction(async () => {
        await api(`/invoice-processing/canonical/${detail.id}/accounts-events`, { method: 'POST', body: body({ ...acctForm, submitted_by: '', current_responsibility: '', next_follow_up_date: null, attachment_id: null }) })
        setAcctOpen(false)
      }, 'Accounts event recorded.')} busy={busy} maxWidth="sm">
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" label="Event Type" value={acctForm.event_type} onChange={e => setAcctForm({ ...acctForm, event_type: e.target.value as AccountsEventType })}>
            {(['submitted', 'acknowledged', 'returned', 'resubmitted', 'completed'] as AccountsEventType[]).map(t => <MenuItem key={t} value={t}>{humanize(t)}</MenuItem>)}
          </TextField>
          <TextField fullWidth size="small" type="date" label="Event Date" slotProps={{ inputLabel: { shrink: true } }} value={acctForm.event_date} onChange={e => setAcctForm({ ...acctForm, event_date: e.target.value })} />
          <TextField fullWidth size="small" label="Submitted To" value={acctForm.submitted_to} onChange={e => setAcctForm({ ...acctForm, submitted_to: e.target.value })} />
          <TextField fullWidth size="small" label="Submission / Transmittal Ref" value={acctForm.submission_reference} onChange={e => setAcctForm({ ...acctForm, submission_reference: e.target.value })} />
          {acctForm.event_type === 'returned' && <TextField fullWidth size="small" required label="Return Reason" value={acctForm.return_reason} onChange={e => setAcctForm({ ...acctForm, return_reason: e.target.value })} />}
          <TextField fullWidth size="small" label="Remarks" value={acctForm.remarks} onChange={e => setAcctForm({ ...acctForm, remarks: e.target.value })} />
        </Stack>
      </FormDialog>

      <FormDialog open={epOpen} title="Record Manual Epicor Update" onClose={() => setEpOpen(false)} onSubmit={() => void runAction(async () => {
        await api(`/invoice-processing/canonical/${detail.id}/epicor-events`, { method: 'POST', body: body({ ...epForm, epicor_supplier_code: '', registered_date: epForm.registered_date || null, approved_date: epForm.approved_date || null, payment_scheduled_date: null, external_amount: null, external_currency: '', attachment_id: null }) })
        setEpOpen(false)
      }, 'Epicor update recorded.')} busy={busy} maxWidth="sm">
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" label="Epicor Status" value={epForm.epicor_status} onChange={e => setEpForm({ ...epForm, epicor_status: e.target.value as EpicorStatus })}>
            {(['not_registered', 'registered', 'pending_approval', 'approved', 'rejected', 'cancelled'] as EpicorStatus[]).map(t => <MenuItem key={t} value={t}>{humanize(t)}</MenuItem>)}
          </TextField>
          <TextField select fullWidth size="small" label="Provenance" value={epForm.provenance} onChange={e => setEpForm({ ...epForm, provenance: e.target.value as EpicorProvenance })}>
            <MenuItem value="reported">Reported (Manual / Unverified)</MenuItem>
            {can('invoice-processing:reconcile-commit') && <MenuItem value="verified_erp">Verified ERP</MenuItem>}
          </TextField>
          <TextField fullWidth size="small" label="Epicor AP Reference" value={epForm.epicor_ap_ref} onChange={e => setEpForm({ ...epForm, epicor_ap_ref: e.target.value })} />
          <TextField fullWidth size="small" label="Epicor Company" value={epForm.epicor_company} onChange={e => setEpForm({ ...epForm, epicor_company: e.target.value })} />
          <Stack direction="row" spacing={1.5}>
            <TextField fullWidth size="small" type="date" label="Registered Date" slotProps={{ inputLabel: { shrink: true } }} value={epForm.registered_date} onChange={e => setEpForm({ ...epForm, registered_date: e.target.value })} />
            <TextField fullWidth size="small" type="date" label="Approved Date" slotProps={{ inputLabel: { shrink: true } }} value={epForm.approved_date} onChange={e => setEpForm({ ...epForm, approved_date: e.target.value })} />
          </Stack>
          <TextField fullWidth size="small" label="Source Description (email, screenshot, etc.)" value={epForm.source_description} onChange={e => setEpForm({ ...epForm, source_description: e.target.value })} />
          <TextField fullWidth size="small" label="Remarks" value={epForm.remarks} onChange={e => setEpForm({ ...epForm, remarks: e.target.value })} />
        </Stack>
      </FormDialog>

      <FormDialog open={obOpen} title="Set Settlement Obligation" onClose={() => setObOpen(false)} onSubmit={() => void runAction(async () => {
        await api('/invoice-processing/obligations', { method: 'POST', body: body({ canonical_invoice_id: detail.id, ...obForm, fx_rate_to_invoice: null }) })
        setObOpen(false)
      }, 'Settlement obligation saved.')} busy={busy} maxWidth="xs">
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" label="Currency" value={obForm.currency_code} onChange={e => setObForm({ ...obForm, currency_code: e.target.value })}>
            {(refData?.currencies ?? []).map(c => <MenuItem key={c.currency_code} value={c.currency_code}>{c.currency_code}</MenuItem>)}
          </TextField>
          <TextField fullWidth size="small" required label="Obligation Amount" value={obForm.obligation_amount} onChange={e => setObForm({ ...obForm, obligation_amount: e.target.value })} />
          <TextField select fullWidth size="small" label="Basis" value={obForm.obligation_basis} onChange={e => setObForm({ ...obForm, obligation_basis: e.target.value as ObligationBasis })}>
            {(['net_payable', 'adjusted_verified', 'payment_split', 'original_invoice', 'manual_confirmed'] as ObligationBasis[]).map(b => <MenuItem key={b} value={b}>{humanize(b)}</MenuItem>)}
          </TextField>
          {can('invoice-processing:payment-verify') && (
            <FormControlLabel control={<Checkbox size="small" checked={obForm.confirm_now} onChange={e => setObForm({ ...obForm, confirm_now: e.target.checked })} />} label={<Typography sx={{ fontSize: 12 }}>Confirm obligation immediately</Typography>} />
          )}
          <TextField fullWidth size="small" label="Remarks" value={obForm.remarks} onChange={e => setObForm({ ...obForm, remarks: e.target.value })} />
        </Stack>
      </FormDialog>

      <FormDialog open={adjOpen} title="Record Signed Adjustment" subtitle="Use a negative amount for credit notes / retentions that reduce payable, and positive for debit notes." onClose={() => setAdjOpen(false)} onSubmit={() => void runAction(async () => {
        await api('/invoice-processing/adjustments', { method: 'POST', body: body({ canonical_invoice_id: detail.id, obligation_id: null, ...adjForm, attachment_id: null }) })
        setAdjOpen(false)
      }, 'Adjustment recorded.')} busy={busy} maxWidth="xs">
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" label="Type" value={adjForm.adjustment_type} onChange={e => setAdjForm({ ...adjForm, adjustment_type: e.target.value as AdjustmentType })}>
            {ADJUSTMENT_TYPE_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
          </TextField>
          <TextField select fullWidth size="small" label="Currency" value={adjForm.currency_code} onChange={e => setAdjForm({ ...adjForm, currency_code: e.target.value })}>
            {(refData?.currencies ?? []).map(c => <MenuItem key={c.currency_code} value={c.currency_code}>{c.currency_code}</MenuItem>)}
          </TextField>
          <TextField fullWidth size="small" required label="Signed Amount (e.g. -5000.000)" value={adjForm.signed_amount} onChange={e => setAdjForm({ ...adjForm, signed_amount: e.target.value })} />
          <TextField fullWidth size="small" type="date" label="Date" slotProps={{ inputLabel: { shrink: true } }} value={adjForm.adjustment_date} onChange={e => setAdjForm({ ...adjForm, adjustment_date: e.target.value })} />
          <TextField fullWidth size="small" label="Reference #" value={adjForm.reference_number} onChange={e => setAdjForm({ ...adjForm, reference_number: e.target.value })} />
          <TextField fullWidth size="small" required label="Reason" value={adjForm.reason} onChange={e => setAdjForm({ ...adjForm, reason: e.target.value })} />
        </Stack>
      </FormDialog>

      <FormDialog open={excOpen} title="Raise Exception / Dispute" onClose={() => setExcOpen(false)} onSubmit={() => void runAction(async () => {
        await api('/invoice-processing/exceptions', { method: 'POST', body: body({ canonical_invoice_id: detail.id, ...excForm, assigned_user_id: excForm.assigned_user_id || null, blocks_idvs_create: excForm.is_blocking, blocks_accounts_submit: excForm.is_blocking, blocks_payment: false, blocks_closure: excForm.is_blocking, target_resolution_date: null, attachment_id: null }) })
        setExcOpen(false)
      }, 'Exception raised.')} busy={busy} maxWidth="sm">
        <Stack spacing={1.5}>
          <TextField select fullWidth size="small" label="Category" value={excForm.category} onChange={e => setExcForm({ ...excForm, category: e.target.value as ExceptionCategory })}>
            {EXCEPTION_CATEGORY_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
          </TextField>
          <TextField select fullWidth size="small" label="Severity" value={excForm.severity} onChange={e => setExcForm({ ...excForm, severity: e.target.value as ExceptionSeverity })}>
            {(['low', 'medium', 'high', 'critical'] as ExceptionSeverity[]).map(s => <MenuItem key={s} value={s}>{s.toUpperCase()}</MenuItem>)}
          </TextField>
          <TextField fullWidth size="small" required label="Title" value={excForm.title} onChange={e => setExcForm({ ...excForm, title: e.target.value })} />
          <TextField fullWidth size="small" multiline minRows={2} label="Description" value={excForm.description} onChange={e => setExcForm({ ...excForm, description: e.target.value })} />
          <Stack direction="row" spacing={2}>
            <FormControlLabel control={<Checkbox size="small" checked={excForm.is_blocking} onChange={e => setExcForm({ ...excForm, is_blocking: e.target.checked })} />} label={<Typography sx={{ fontSize: 12 }}>Blocking exception</Typography>} />
            <FormControlLabel control={<Checkbox size="small" checked={excForm.pauses_sla} onChange={e => setExcForm({ ...excForm, pauses_sla: e.target.checked })} />} label={<Typography sx={{ fontSize: 12 }}>Pause SLA timer</Typography>} />
          </Stack>
        </Stack>
      </FormDialog>

      <FormDialog open={fuOpen} title="Create Follow-up Task" onClose={() => setFuOpen(false)} onSubmit={() => void runAction(async () => {
        await api('/invoice-processing/followups', { method: 'POST', body: body({ canonical_invoice_id: detail.id, ...fuForm, assigned_user_id: fuForm.assigned_user_id || null, assigned_team: '', due_date: fuForm.due_date || null }) })
        setFuOpen(false)
      }, 'Follow-up task created.')} busy={busy} maxWidth="sm">
        <Stack spacing={1.5}>
          <TextField fullWidth size="small" required label="Title" value={fuForm.title} onChange={e => setFuForm({ ...fuForm, title: e.target.value })} />
          <Stack direction="row" spacing={1.5}>
            <TextField select fullWidth size="small" label="Type" value={fuForm.followup_type} onChange={e => setFuForm({ ...fuForm, followup_type: e.target.value as FollowupType })}>
              {(['screening', 'missing_docs', 'idvs', 'accounts', 'epicor', 'payment', 'dispute', 'general'] as FollowupType[]).map(t => <MenuItem key={t} value={t}>{humanize(t)}</MenuItem>)}
            </TextField>
            <TextField select fullWidth size="small" label="Priority" value={fuForm.priority} onChange={e => setFuForm({ ...fuForm, priority: e.target.value as Priority })}>
              {(['low', 'normal', 'high', 'critical'] as Priority[]).map(p => <MenuItem key={p} value={p}>{p.toUpperCase()}</MenuItem>)}
            </TextField>
          </Stack>
          <Stack direction="row" spacing={1.5}>
            <TextField select fullWidth size="small" label="Assignee" value={fuForm.assigned_user_id} onChange={e => setFuForm({ ...fuForm, assigned_user_id: e.target.value })}>
              <MenuItem value="">— Me —</MenuItem>
              {(refData?.users ?? []).map(u => <MenuItem key={u.id} value={u.id}>{u.label}</MenuItem>)}
            </TextField>
            <TextField fullWidth size="small" type="date" label="Due Date" slotProps={{ inputLabel: { shrink: true } }} value={fuForm.due_date} onChange={e => setFuForm({ ...fuForm, due_date: e.target.value })} />
          </Stack>
          <TextField fullWidth size="small" multiline minRows={2} label="Notes" value={fuForm.notes} onChange={e => setFuForm({ ...fuForm, notes: e.target.value })} />
        </Stack>
      </FormDialog>
    </Stack>
  )
}
