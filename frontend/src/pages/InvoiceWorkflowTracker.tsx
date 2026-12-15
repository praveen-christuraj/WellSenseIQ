import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CheckCircleOutline, LaunchOutlined, PlayArrowOutlined, Refresh } from '@mui/icons-material'
import { Alert, Box, Button, Grid, IconButton, Paper, Stack, Tab, Tabs, Tooltip, Typography } from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { SectionCard } from '../components/ui/SectionCard'
import { StageTag, StatusDimensionTag } from '../components/invoice/InvoiceStatusTags'
import { useAuth } from '../context/AuthContext'
import { api, body } from '../lib/api'
import { formatDate } from '../lib/invoiceCalculations'
import {
  buildQuery, humanize,
  type CanonicalInvoiceSummary, type ControlCentre, type InvoiceFollowup,
  type MyPendingActions, type PaginatedInvoices, type SlaSweepResult,
} from '../lib/invoiceManagement'

const PIPELINE_STAGES = [
  'received', 'screening', 'missing_info', 'ready_for_idvs', 'idvs_draft', 'idvs_approval',
  'idvs_returned', 'idvs_approved', 'accounts_review', 'accounts_returned',
  'epicor_processing', 'epicor_approved', 'partially_settled',
]

export default function InvoiceWorkflowTracker() {
  const navigate = useNavigate()
  const { can } = useAuth()
  const [tab, setTab] = useState(0)
  const [cc, setCc] = useState<ControlCentre | null>(null)
  const [stageFilter, setStageFilter] = useState('')
  const [items, setItems] = useState<CanonicalInvoiceSummary[]>([])
  const [followups, setFollowups] = useState<InvoiceFollowup[]>([])
  const [mine, setMine] = useState<MyPendingActions | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [sweeping, setSweeping] = useState(false)

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [ccRes, listRes, fuRes, mineRes] = await Promise.all([
        api<ControlCentre>('/invoice-processing/control-centre'),
        api<PaginatedInvoices>(`/invoice-processing/canonical${buildQuery({ lifecycle_stage: stageFilter, page_size: 200, sort_by: 'last_activity_at', sort_dir: 'asc' })}`),
        api<InvoiceFollowup[]>('/invoice-processing/followups'),
        api<MyPendingActions>('/invoice-processing/my-pending-actions'),
      ])
      setCc(ccRes); setItems(listRes.items); setFollowups(fuRes); setMine(mineRes)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [stageFilter])

  useEffect(() => { void load() }, [load])

  const runSweep = async () => {
    setSweeping(true); setError('')
    try {
      const res = await api<SlaSweepResult>('/invoice-processing/sla/sweep', { method: 'POST' })
      setNotice(`SLA sweep evaluated ${res.evaluated_invoices} open invoice(s): ${res.warnings} warning, ${res.breaches} breached, ${res.escalations} escalated. Created ${res.reminders_created} new reminder(s), skipped ${res.reminders_skipped_dedupe} duplicate(s).`)
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setSweeping(false)
    }
  }

  const completeFollowup = async (fid: string) => {
    try {
      await api(`/invoice-processing/followups/${fid}`, { method: 'PATCH', body: body({ status: 'completed', completion_evidence: 'Completed from tracker' }) })
      setNotice('Follow-up marked completed.')
      void load()
    } catch (caught) {
      setError((caught as Error).message)
    }
  }

  const stageCounts = useMemo(() => new Map((cc?.by_stage ?? []).map(s => [s.stage, s])), [cc])

  const invCols = useMemo<ColDef<CanonicalInvoiceSummary>[]>(() => [
    {
      headerName: 'Tracking #', field: 'tracking_number', width: 145,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? (
        <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.id}`)} sx={{ fontSize: 12, fontWeight: 600, textTransform: 'none', p: 0 }}>{p.data.tracking_number}</Button>
      ) : null,
    },
    { headerName: 'Invoice #', field: 'invoice_number', width: 135, valueFormatter: p => p.value || 'Pending' },
    { headerName: 'Vendor', field: 'vendor_name', flex: 1, minWidth: 160 },
    { headerName: 'Stage', field: 'lifecycle_stage', width: 145, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StageTag value={p.data.lifecycle_stage} /> : null },
    { headerName: 'Days in Stage', field: 'days_in_stage', width: 115, type: 'rightAligned' },
    { headerName: 'Days Stale', field: 'days_since_update', width: 100, type: 'rightAligned' },
    { headerName: 'SLA', field: 'sla_state', width: 105, cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? <StatusDimensionTag dimension="sla" value={p.data.sla_state} /> : null },
    { headerName: 'Owner', field: 'assigned_user_name', width: 135, valueFormatter: p => p.value || 'Unassigned' },
    { headerName: 'Next Follow-up', field: 'next_follow_up_date', width: 120, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Pending Action', field: 'pending_action', minWidth: 160, valueFormatter: p => p.value || '—' },
    {
      headerName: '', width: 52, sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<CanonicalInvoiceSummary>) => p.data ? (
        <Tooltip title="Open Workspace"><IconButton size="small" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.id}`)}><LaunchOutlined sx={{ fontSize: 15 }} /></IconButton></Tooltip>
      ) : null,
    },
  ], [navigate])

  const fuCols = useMemo<ColDef<InvoiceFollowup>[]>(() => [
    { headerName: 'Task #', field: 'followup_number', width: 130 },
    {
      headerName: 'Invoice', field: 'tracking_number', width: 145,
      cellRenderer: (p: ICellRendererParams<InvoiceFollowup>) => p.data ? (
        <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.canonical_invoice_id}`)} sx={{ fontSize: 12, textTransform: 'none', p: 0 }}>{p.data.tracking_number}</Button>
      ) : null,
    },
    { headerName: 'Title', field: 'title', flex: 1, minWidth: 200 },
    { headerName: 'Type', field: 'followup_type', width: 120, valueFormatter: p => humanize(p.value) },
    { headerName: 'Priority', field: 'priority', width: 95, cellRenderer: (p: ICellRendererParams<InvoiceFollowup>) => p.data ? <StatusDimensionTag dimension="priority" value={p.data.priority} /> : null },
    { headerName: 'Assignee', field: 'assigned_user_name', width: 135, valueFormatter: p => p.value || 'Unassigned' },
    { headerName: 'Due', field: 'due_date', width: 112, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Status', field: 'status', width: 110, cellRenderer: (p: ICellRendererParams<InvoiceFollowup>) => p.data ? <Tag tone={p.data.status === 'completed' ? 'success' : 'info'}>{humanize(p.data.status)}</Tag> : null },
    {
      headerName: '', width: 95, sortable: false, filter: false,
      cellRenderer: (p: ICellRendererParams<InvoiceFollowup>) => p.data && (p.data.status === 'open' || p.data.status === 'in_progress') && can('invoice-processing:followup-manage') ? (
        <Button size="small" startIcon={<CheckCircleOutline sx={{ fontSize: 14 }} />} onClick={() => void completeFollowup(p.data!.id)} sx={{ fontSize: 11.5, textTransform: 'none' }}>Done</Button>
      ) : null,
    },
  ], [can, navigate])

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Workflow Tracker & Follow-ups"
        subtitle="Stage-by-stage bottleneck monitor, configurable SLA sweep, follow-up queue and your pending actions."
        action={
          <Stack direction="row" spacing={1}>
            {can('invoice-processing:followup-manage') && (
              <Button size="small" variant="contained" startIcon={<PlayArrowOutlined />} onClick={() => void runSweep()} disabled={sweeping}>
                {sweeping ? 'Evaluating...' : 'Run SLA Sweep'}
              </Button>
            )}
            <Button size="small" variant="outlined" startIcon={<Refresh />} onClick={() => void load()} disabled={loading}>Refresh</Button>
          </Stack>
        }
      />

      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      <Paper variant="outlined" sx={{ borderRadius: '8px', borderColor: 'divider' }}>
        <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ borderBottom: '1px solid', borderColor: 'divider', px: 1 }}>
          <Tab label="Lifecycle Pipeline" sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`My Pending Actions (${(mine?.assigned_invoices.length ?? 0) + (mine?.open_followups.length ?? 0)})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
          <Tab label={`All Follow-ups (${followups.length})`} sx={{ textTransform: 'none', fontSize: 12.5 }} />
        </Tabs>
        <Box sx={{ p: 2 }}>
          {tab === 0 && (
            <Stack spacing={2}>
              <Grid container spacing={1}>
                <Grid size={{ xs: 6, sm: 4, md: 2 }}>
                  <Paper variant="outlined" onClick={() => setStageFilter('')} sx={{ p: 1.25, borderRadius: '6px', cursor: 'pointer', borderColor: stageFilter === '' ? 'primary.main' : 'divider' }}>
                    <Typography sx={{ fontSize: 11, color: 'text.secondary' }}>All Stages</Typography>
                    <Typography sx={{ fontSize: 17, fontWeight: 700 }}>{cc?.total_received ?? 0}</Typography>
                  </Paper>
                </Grid>
                {PIPELINE_STAGES.map(st => {
                  const info = stageCounts.get(st)
                  const active = stageFilter === st
                  return (
                    <Grid key={st} size={{ xs: 6, sm: 4, md: 2 }}>
                      <Paper variant="outlined" onClick={() => setStageFilter(active ? '' : st)} sx={{ p: 1.25, borderRadius: '6px', cursor: 'pointer', borderColor: active ? 'primary.main' : 'divider' }}>
                        <Typography noWrap sx={{ fontSize: 11, color: 'text.secondary' }}>{humanize(st)}</Typography>
                        <Stack direction="row" justifyContent="space-between" alignItems="baseline">
                          <Typography sx={{ fontSize: 17, fontWeight: 700 }}>{info?.count ?? 0}</Typography>
                          <Typography sx={{ fontSize: 11, color: 'text.secondary' }}>avg {info ? Number(info.avg_days_in_stage).toFixed(1) : '0'}d</Typography>
                        </Stack>
                      </Paper>
                    </Grid>
                  )
                })}
              </Grid>
              <DataTable rows={items} columns={invCols} columnsControl exportName="workflow-tracker" canExport={can('invoice-processing:export')} rowHeight={40} />
            </Stack>
          )}
          {tab === 1 && mine && (
            <Stack spacing={2}>
              <SectionCard title={`My Open Follow-ups (${mine.open_followups.length})`} bodyPadding={0}>
                <DataTable rows={mine.open_followups} columns={fuCols} canExport={false} rowHeight={40} />
              </SectionCard>
              <SectionCard title={`My Assigned Open Invoices (${mine.assigned_invoices.length})`} bodyPadding={0}>
                <DataTable rows={mine.assigned_invoices} columns={invCols} canExport={false} rowHeight={40} />
              </SectionCard>
            </Stack>
          )}
          {tab === 2 && (
            <DataTable rows={followups} columns={fuCols} columnsControl exportName="invoice-followups" canExport={can('invoice-processing:export')} rowHeight={40} />
          )}
        </Box>
      </Paper>
    </Stack>
  )
}
