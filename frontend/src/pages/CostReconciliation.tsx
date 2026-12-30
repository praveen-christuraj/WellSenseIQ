import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link as RouterLink, useSearchParams } from 'react-router-dom'
import {
  AccountBalanceWalletOutlined,
  AddRounded,
  BalanceOutlined,
  CheckCircleOutlineRounded,
  DeleteForeverOutlined,
  DeleteOutlineRounded,
  EditOutlined,
  FactCheckOutlined,
  HistoryRounded,
  LockOpenRounded,
  OpenInNewRounded,
  PrintOutlined,
  ReceiptLongOutlined,
  RefreshRounded,
  RestoreRounded,
  SwapHorizRounded,
  UploadFileOutlined,
  WaterDropOutlined,
} from '@mui/icons-material'
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  FormControlLabel,
  IconButton,
  MenuItem,
  Paper,
  Switch,
  Tab,
  Tabs,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { DataTable } from '../components/DataTable'
import { FormDialog, PageHeading, Tag } from '../components/Common'
import { ImportDialog } from '../components/ImportDialog'
import { Caution, RestoreCautions } from '../components/ui/Caution'
import { KpiMoney } from '../components/ui/KpiMoney'
import { StatCard } from '../components/ui/StatCard'
import { CostReconciliationDialog } from '../components/cost-reconciliation/CostReconciliationDialog'
import { CostReconciliationHistoryDialog } from '../components/cost-reconciliation/CostReconciliationHistoryDialog'
import { useCostReconciliationPrint } from '../components/cost-reconciliation/CostReconciliationPrintSheet'
import { useAuth } from '../context/AuthContext'
import { readActiveScope, requestedScope, resolveRequestedScope, writeActiveScope } from '../lib/activeScope'
import {
  COST_RECON_IMPORT_HEADERS,
  COST_RECON_IMPORT_OPTIONAL_HEADERS,
  COST_RECON_IMPORT_SAMPLE,
  costReconciliationApi,
  deltaTone,
  fmtMoney,
  fmtSignedMoney,
  INVOICE_STAGE_LABELS,
  MODE_LABELS,
  num,
  type CostReconciliationLedgerRow,
  type CostReconciliationOut,
  type CostReconciliationReference,
  type CostReconciliationWorkspaceOut,
  type WorkspaceItemOut,
} from '../lib/costReconciliation'
import type { ImportRow } from '../lib/export'

export const CAUTION_PAGE = 'cost-reconciliation'

type ActiveTab = 'workspace' | 'proforma' | 'saved' | 'ledger' | 'deleted'
type QuickFilter =
  | 'all'
  | 'services'
  | 'cement'
  | 'fuel'
  | 'mud'
  | 'bits'
  | 'unplanned'
  | 'unbudgeted'
  | 'reconciled'
  | 'unreconciled'

const QUICK_FILTERS: { key: QuickFilter; label: string }[] = [
  { key: 'all', label: 'All items' },
  { key: 'services', label: 'Services' },
  { key: 'cement', label: 'Cement Additives' },
  { key: 'fuel', label: 'Fuel' },
  { key: 'mud', label: 'Mud Chemicals' },
  { key: 'bits', label: 'Drill Bits' },
  { key: 'unplanned', label: 'Unplanned sections' },
  { key: 'unbudgeted', label: 'Unbudgeted' },
  { key: 'reconciled', label: 'Reconciled' },
  { key: 'unreconciled', label: 'Unreconciled' },
]

function shortDate(value: string | null | undefined): string {
  return value || '—'
}

export default function CostReconciliation() {
  const { can } = useAuth()
  const [searchParams, setSearchParams] = useSearchParams()
  const canReconcile = can('daily-cost:reconcile')
  const canFinalize = can('daily-cost:reconcile-finalize')
  const canImport = can('daily-cost:import') && canReconcile
  const canExport = can('daily-cost:export')
  const canRestore = can('daily-cost:restore')
  const canPermanentDelete = can('daily-cost:permanent-delete')

  const [reference, setReference] = useState<CostReconciliationReference | null>(null)
  const [refLoading, setRefLoading] = useState(true)
  const [rigId, setRigId] = useState('')
  const [wellId, setWellId] = useState('')
  const [scope, setScope] = useState<'' | 'drilling' | 'completion'>('')
  const [afeId, setAfeId] = useState('')
  const [includeDraft, setIncludeDraft] = useState(true)
  const [tab, setTab] = useState<ActiveTab>(() => {
    const t = searchParams.get('tab')
    return t === 'proforma' || t === 'saved' || t === 'ledger' || t === 'deleted' ? t : 'workspace'
  })
  const [quickFilter, setQuickFilter] = useState<QuickFilter>('all')

  const [workspace, setWorkspace] = useState<CostReconciliationWorkspaceOut | null>(null)
  const [wsLoading, setWsLoading] = useState(false)
  const [savedRows, setSavedRows] = useState<CostReconciliationOut[]>([])
  const [proformaRows, setProformaRows] = useState<CostReconciliationOut[]>([])
  const [ledgerRows, setLedgerRows] = useState<CostReconciliationLedgerRow[]>([])
  const [deletedRows, setDeletedRows] = useState<CostReconciliationOut[]>([])
  const [tabLoading, setTabLoading] = useState(false)
  const [banner, setBanner] = useState<{ severity: 'success' | 'error' | 'info'; message: string } | null>(null)

  // Selection for bulk operations
  const [selectedSaved, setSelectedSaved] = useState<CostReconciliationOut[]>([])
  const [selectedDeleted, setSelectedDeleted] = useState<CostReconciliationOut[]>([])
  const [selectionKey, setSelectionKey] = useState(0)

  // Dialogs
  const [editorState, setEditorState] = useState<{
    open: boolean
    item: WorkspaceItemOut | null
    existingRecord: CostReconciliationOut | null
    upgradeProforma: boolean
  }>({ open: false, item: null, existingRecord: null, upgradeProforma: false })
  const [historyRecord, setHistoryRecord] = useState<CostReconciliationOut | null>(null)
  const [reopenTarget, setReopenTarget] = useState<CostReconciliationOut | null>(null)
  const [reopenRemarks, setReopenRemarks] = useState('')
  const [reopenBusy, setReopenBusy] = useState(false)
  const [confirmAction, setConfirmAction] = useState<{
    kind: 'finalize' | 'bulk-finalize' | 'delete' | 'bulk-delete' | 'purge' | 'bulk-purge'
    records: CostReconciliationOut[]
  } | null>(null)
  const [confirmBusy, setConfirmBusy] = useState(false)
  const [importOpen, setImportOpen] = useState(false)

  const { print, printSheet } = useCostReconciliationPrint()

  // 1. Load reference & resolve initial Rig/Well scope
  const loadReference = useCallback(async (preserveSelection = false) => {
    setRefLoading(true)
    try {
      const ref = await costReconciliationApi.reference()
      setReference(ref)
      if (!preserveSelection) {
        const req = requestedScope(searchParams)
        const directWellId = searchParams.get('wellId') || req.wellId
        const scopeWells = ref.wells.map(w => ({ id: w.id, rig_id: w.rig_id ?? '' }))
        const scopeRigs = ref.rigs.map(r => ({ id: r.id }))
        const fromLink = resolveRequestedScope({ rigId: req.rigId, wellId: directWellId }, scopeWells, scopeRigs)
        const stored = readActiveScope()
        const resolved = fromLink.wellId
          ? fromLink
          : resolveRequestedScope(stored, scopeWells, scopeRigs)
        const fallbackWell =
          ref.wells.find(w => w.id === resolved.wellId) ??
          ref.wells.find(w => w.has_daily_entries || w.reconciliation_count > 0) ??
          ref.wells[0] ??
          null
        if (fallbackWell) {
          setWellId(fallbackWell.id)
          setRigId(fallbackWell.rig_id ?? '')
          const reqAfe = searchParams.get('afeId') || ''
          if (reqAfe && ref.afes.some(a => a.id === reqAfe && a.well_id === fallbackWell.id)) {
            setAfeId(reqAfe)
          }
        }
      }
    } catch {
      // Global api() error toast handles display
    } finally {
      setRefLoading(false)
    }
  }, [searchParams])

  useEffect(() => {
    void loadReference(false)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const visibleWells = useMemo(() => {
    if (!reference) return []
    return rigId ? reference.wells.filter(w => w.rig_id === rigId) : reference.wells
  }, [reference, rigId])

  const wellAfes = useMemo(() => {
    if (!reference || !wellId) return []
    return reference.afes.filter(
      a => a.well_id === wellId && (!scope || a.configuration_scope === scope),
    )
  }, [reference, wellId, scope])

  // Keep activeScope + URL params synchronized
  useEffect(() => {
    if (!wellId) return
    writeActiveScope({ rigId, wellId })
    const next = new URLSearchParams(searchParams)
    next.set('wellId', wellId)
    if (afeId) next.set('afeId', afeId)
    else next.delete('afeId')
    if (tab !== 'workspace') next.set('tab', tab)
    else next.delete('tab')
    if (next.toString() !== searchParams.toString()) {
      setSearchParams(next, { replace: true })
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wellId, rigId, afeId, tab])

  // 2. Load selected well's reconciliation workspace
  const loadWorkspace = useCallback(async () => {
    if (!wellId) {
      setWorkspace(null)
      return
    }
    setWsLoading(true)
    try {
      const ws = await costReconciliationApi.workspace({
        well_id: wellId,
        afe_id: afeId || null,
        scope: scope || null,
        include_draft: includeDraft,
        include_mud_notice: true,
      })
      setWorkspace(ws)
    } catch {
      setWorkspace(null)
    } finally {
      setWsLoading(false)
    }
  }, [wellId, afeId, scope, includeDraft])

  useEffect(() => {
    void loadWorkspace()
  }, [loadWorkspace])

  // 3. Load secondary tabs on demand
  const loadTabData = useCallback(async () => {
    if (tab === 'workspace') return
    setTabLoading(true)
    try {
      if (tab === 'proforma') {
        const rows = await costReconciliationApi.listEntries({
          well_id: wellId || undefined,
          afe_id: afeId || undefined,
          proforma_only: true,
        })
        setProformaRows(rows)
      } else if (tab === 'saved') {
        const rows = await costReconciliationApi.listEntries({
          well_id: wellId || undefined,
          afe_id: afeId || undefined,
          scope: scope || undefined,
        })
        setSavedRows(rows)
        setSelectedSaved([])
        setSelectionKey(k => k + 1)
      } else if (tab === 'ledger') {
        const rows = await costReconciliationApi.ledger({
          well_id: wellId || undefined,
          afe_id: afeId || undefined,
        })
        setLedgerRows(rows)
      } else if (tab === 'deleted') {
        const rows = await costReconciliationApi.listDeleted(wellId || undefined)
        setDeletedRows(rows)
        setSelectedDeleted([])
        setSelectionKey(k => k + 1)
      }
    } finally {
      setTabLoading(false)
    }
  }, [tab, wellId, afeId, scope])

  useEffect(() => {
    void loadTabData()
  }, [loadTabData])

  const refreshAll = async () => {
    await Promise.all([loadReference(true), loadWorkspace(), loadTabData()])
  }

  const openHistory = async (id: string) => {
    try {
      const full = await costReconciliationApi.getEntry(id)
      setHistoryRecord(full)
    } catch {
      // handled by api()
    }
  }

  const openEditRecord = async (record: CostReconciliationOut, upgradeProforma = false) => {
    try {
      const full = await costReconciliationApi.getEntry(record.id)
      setEditorState({ open: true, item: null, existingRecord: full, upgradeProforma })
    } catch {
      // handled by api()
    }
  }

  const handleSaved = async (saved: CostReconciliationOut) => {
    setEditorState({ open: false, item: null, existingRecord: null, upgradeProforma: false })
    setBanner({
      severity: 'success',
      message: `${saved.reconciliation_code} saved (${saved.status === 'finalized' ? 'Finalized' : 'Draft'} · ${fmtSignedMoney(saved.adjustment_standard, saved.standard_currency)}). Reconciled totals refreshed across reports and dashboards.`,
    })
    await refreshAll()
  }

  const handleReopenSubmit = async () => {
    if (!reopenTarget || !reopenRemarks.trim()) return
    setReopenBusy(true)
    try {
      const res = await costReconciliationApi.reopen(
        reopenTarget.id,
        reopenRemarks.trim(),
        reopenTarget.revision,
      )
      setReopenTarget(null)
      setReopenRemarks('')
      setBanner({
        severity: 'info',
        message: `${res.reconciliation_code} reopened as draft (rev ${res.revision}). You may now edit or upgrade it.`,
      })
      await refreshAll()
    } finally {
      setReopenBusy(false)
    }
  }

  const handleConfirmExecute = async () => {
    if (!confirmAction) return
    const ids = confirmAction.records.map(r => r.id)
    setConfirmBusy(true)
    try {
      if (confirmAction.kind === 'finalize') {
        await costReconciliationApi.finalize(ids[0], '', confirmAction.records[0].revision)
        setBanner({ severity: 'success', message: `${confirmAction.records[0].reconciliation_code} finalized.` })
      } else if (confirmAction.kind === 'bulk-finalize') {
        const res = await costReconciliationApi.bulkFinalize(ids)
        setBanner({ severity: 'success', message: `${res.processed} reconciliation(s) finalized.` })
      } else if (confirmAction.kind === 'delete') {
        await costReconciliationApi.softDelete(ids[0])
        setBanner({ severity: 'info', message: `${confirmAction.records[0].reconciliation_code} moved to Deleted Entries.` })
      } else if (confirmAction.kind === 'bulk-delete') {
        const res = await costReconciliationApi.bulkDelete(ids)
        setBanner({ severity: 'info', message: `${res.processed} reconciliation(s) moved to Deleted Entries.` })
      } else if (confirmAction.kind === 'purge') {
        await costReconciliationApi.permanentDelete(ids[0])
        setBanner({ severity: 'info', message: `${confirmAction.records[0].reconciliation_code} permanently deleted.` })
      } else if (confirmAction.kind === 'bulk-purge') {
        const res = await costReconciliationApi.bulkPermanentDelete(ids)
        setBanner({ severity: 'info', message: `${res.processed} reconciliation(s) permanently deleted.` })
      }
      setConfirmAction(null)
      await refreshAll()
    } finally {
      setConfirmBusy(false)
    }
  }

  const handleRestore = async (records: CostReconciliationOut[]) => {
    if (records.length === 1) {
      await costReconciliationApi.restore(records[0].id)
      setBanner({ severity: 'success', message: `${records[0].reconciliation_code} restored.` })
    } else {
      const res = await costReconciliationApi.bulkRestore(records.map(r => r.id))
      setBanner({ severity: 'success', message: `${res.processed} reconciliation(s) restored.` })
    }
    await refreshAll()
  }

  const handleImportRows = async (rows: ImportRow[]): Promise<string[]> => {
    const cleaned = rows.map(r => {
      const obj: Record<string, unknown> = { ...r }
      for (const optDate of ['effective_date', 'cost_date', 'invoice_date']) {
        if (!obj[optDate]) obj[optDate] = null
      }
      for (const optNum of ['exchange_rate', 'usd_exchange_rate', 'proforma_amount']) {
        if (obj[optNum] === '' || obj[optNum] === undefined) obj[optNum] = null
      }
      return obj
    })
    const res = await costReconciliationApi.importRows(cleaned, false)
    if (res.errors.length > 0) {
      return res.errors.map(e => `Row ${e.row}${e.field ? ` (${e.field})` : ''}: ${e.message}`)
    }
    setBanner({
      severity: 'success',
      message: `Imported ${res.imported} row(s): ${res.created_records} created, ${res.updated_records} updated (${res.date_lines_imported} date override line(s)).`,
    })
    await refreshAll()
    return []
  }

  const handleExportAudit = (view: string) => (format: 'csv' | 'xlsx' | 'pdf', count: number) => {
    void costReconciliationApi.exportAudit({
      format,
      view,
      row_count: count,
      well_id: wellId || null,
      afe_id: afeId || null,
      summary: `${workspace?.well_code || 'All wells'} · ${view}`,
    })
  }

  const handlePrint = () => {
    if (!workspace) return
    void costReconciliationApi.exportAudit({
      format: 'print',
      view: 'workspace',
      row_count: workspace.items.filter(i => !i.mud_managed).length,
      well_id: workspace.well_id,
      afe_id: workspace.afe_id,
      summary: `Printed reconciliation sheet for ${workspace.well_code}`,
    })
    print(workspace)
  }

  // Filtered workspace rows
  const filteredItems = useMemo(() => {
    const items = workspace?.items ?? []
    switch (quickFilter) {
      case 'services':
        return items.filter(i => i.cost_group === 'Services')
      case 'cement':
        return items.filter(i => i.consumable_category === 'Cement Additives')
      case 'fuel':
        return items.filter(i => i.consumable_category === 'Fuel')
      case 'mud':
        return items.filter(i => i.item_kind === 'mud_section')
      case 'bits':
        return items.filter(i => i.consumable_category === 'Drill Bits')
      case 'unplanned':
        return items.filter(i => i.is_unplanned_section)
      case 'unbudgeted':
        return items.filter(i => !i.is_afe_planned && !i.mud_managed)
      case 'reconciled':
        return items.filter(i => Boolean(i.reconciliation))
      case 'unreconciled':
        return items.filter(i => !i.reconciliation && !i.mud_managed)
      default:
        return items
    }
  }, [workspace?.items, quickFilter])

  const mudTotals = useMemo(() => {
    const totals = new Map<string, { currency: string; raw: number; technical: number; final: number }>()
    for (const row of workspace?.items ?? []) {
      if (row.item_kind !== 'mud_section') continue
      for (const label of [row.section_label, row.item_code, 'All mud']) {
        const key = `${row.standard_currency} · ${label}`
        const group = totals.get(key) ?? { currency: row.standard_currency, raw: 0, technical: 0, final: 0 }
        group.raw += num(row.raw_mud_amount ?? '0')
        group.technical += num(row.recorded_amount)
        group.final += num(row.reconciliation?.status === 'finalized' ? row.effective_amount : row.recorded_amount)
        totals.set(key, group)
      }
    }
    return [...totals]
  }, [workspace?.items])

  const stdCur = workspace?.kpis.standard_currency || reference?.default_currency || 'USD'
  const writable = Boolean(workspace && !workspace.is_frozen && !workspace.blocker_message)
  const canEditWell = canReconcile && writable
  const canReviewWell = canFinalize && writable

  // ── Column definitions ────────────────────────────────────────────────────

  const workspaceColumns = useMemo<ColDef<WorkspaceItemOut>[]>(() => [
    {
      headerName: 'Group / Category',
      field: 'cost_group',
      width: 155,
      valueGetter: p =>
        p.data?.mud_managed
          ? 'Mud Chemicals'
          : p.data?.cost_group === 'Services'
            ? p.data.service_group || 'Services'
            : p.data?.consumable_category || 'Consumables',
      cellRenderer: (p: ICellRendererParams<WorkspaceItemOut>) => {
        const row = p.data
        if (!row) return null
        if (row.mud_managed) {
          return <Tag tone="info">Mud Chemicals</Tag>
        }
        return (
          <Box sx={{ lineHeight: 1.25 }}>
            <Typography fontSize={12} fontWeight={700}>{row.cost_group}</Typography>
            <Typography fontSize={11} color="text.secondary" noWrap>
              {row.cost_group === 'Services' ? (row.service_group || 'Service') : row.consumable_category}
            </Typography>
          </Box>
        )
      },
    },
    {
      headerName: 'Service / Consumable',
      field: 'item_name',
      minWidth: 230,
      flex: 1.4,
      valueGetter: p => p.data ? `${p.data.item_code ? `${p.data.item_code} — ` : ''}${p.data.item_name}` : '',
      cellRenderer: (p: ICellRendererParams<WorkspaceItemOut>) => {
        const row = p.data
        if (!row) return null
        return (
          <Box sx={{ lineHeight: 1.25 }}>
            <Box display="flex" alignItems="center" gap={0.75}>
              <Typography fontSize={12.5} fontWeight={700} noWrap>{row.item_name}</Typography>
              {row.is_invoice_only && <Chip size="small" label="Invoice-only" sx={{ height: 17, fontSize: 10.5 }} />}
              {row.reconciliation?.recorded_changed && (
                <Tooltip title={`Daily recorded cost drifted by ${fmtSignedMoney(row.reconciliation.recorded_drift, row.standard_currency)}`}>
                  <Chip size="small" label="Drift" color="warning" sx={{ height: 17, fontSize: 10.5, fontWeight: 700 }} />
                </Tooltip>
              )}
            </Box>
            <Typography fontSize={11} color="text.secondary" noWrap>
              {[row.item_code, row.afe_code, row.vendor_name].filter(Boolean).join(' · ') || '—'}
            </Typography>
          </Box>
        )
      },
    },
    {
      headerName: 'Bucket / Section',
      field: 'section_label',
      width: 175,
      valueGetter: p =>
        p.data
          ? `${p.data.section_label || (p.data.is_unplanned_section ? 'Unplanned section' : 'Planned sections')}${!p.data.is_afe_planned ? ' · Unbudgeted' : ''}`
          : '',
      cellRenderer: (p: ICellRendererParams<WorkspaceItemOut>) => {
        const row = p.data
        if (!row) return null
        return (
          <Box display="flex" gap={0.5} alignItems="center" flexWrap="wrap">
            {row.is_unplanned_section ? (
              <Tag tone="warning">{row.section_code || 'Unplanned'}</Tag>
            ) : (
              <Typography fontSize={12} color="text.secondary" noWrap>
                {row.section_label || 'Whole AFE'}
              </Typography>
            )}
            {!row.is_afe_planned && !row.mud_managed && (
              <Chip size="small" label="Unbudgeted" variant="outlined" sx={{ height: 18, fontSize: 10.5 }} />
            )}
          </Box>
        )
      },
    },
    {
      headerName: `AFE Plan (${stdCur})`,
      field: 'planned_amount',
      width: 135,
      type: 'rightAligned',
      valueFormatter: p => fmtMoney(p.value),
      cellStyle: { fontFamily: 'var(--wcp-font-mono)', fontSize: 12.5 },
    },
    {
      headerName: `Actual (${stdCur})`,
      headerTooltip: 'For mud, the technical section cost appears above the raw expenditure.',
      field: 'recorded_amount',
      width: 140,
      type: 'rightAligned',
      valueFormatter: p => fmtMoney(p.value),
      cellRenderer: (p: ICellRendererParams<WorkspaceItemOut>) => {
        const row = p.data
        if (!row) return null
        return (
          <Box textAlign="right" sx={{ lineHeight: 1.2 }}>
            <Typography fontSize={12.5} sx={{ fontFamily: 'var(--wcp-font-mono)' }}>
              {fmtMoney(row.recorded_amount)}
            </Typography>
            <Typography fontSize={10.5} color="text.secondary">
              {row.raw_mud_amount != null ? `Raw ${fmtMoney(row.raw_mud_amount)}` : `${row.recorded_days_count} day(s)`}
            </Typography>
          </Box>
        )
      },
    },
    {
      headerName: `Reconciled (${stdCur})`,
      field: 'effective_amount',
      width: 145,
      type: 'rightAligned',
      valueFormatter: p => fmtMoney(p.value),
      cellStyle: p => ({
        fontFamily: 'var(--wcp-font-mono)',
        fontSize: 12.5,
        fontWeight: p.data?.reconciliation ? 800 : 500,
      }),
    },
    {
      headerName: `Adjustment (${stdCur})`,
      field: 'adjustment_amount',
      width: 140,
      type: 'rightAligned',
      valueGetter: p => (p.data?.reconciliation || p.data?.mud_managed ? p.data.adjustment_amount : ''),
      valueFormatter: p => (p.value === '' ? '—' : fmtSignedMoney(p.value)),
      cellStyle: p => {
        if (!p.data?.reconciliation && !(p.data?.mud_managed && num(p.data.adjustment_amount) !== 0)) {
          return { color: 'var(--wcp-text-muted)', fontFamily: 'var(--wcp-font-mono)', fontWeight: 400 }
        }
        return {
          fontFamily: 'var(--wcp-font-mono)',
          fontWeight: 700,
          color: `var(--wcp-tone-${deltaTone(p.data.adjustment_amount)}-fg)`,
        }
      },
    },
    {
      headerName: 'Mode / Stage',
      width: 165,
      valueGetter: p => {
        const r = p.data?.reconciliation
        if (p.data?.mud_managed) return 'Mud Cost Analysis'
        if (!r) return 'Recorded'
        return `${MODE_LABELS[r.reconciliation_mode] ?? r.reconciliation_mode} · ${INVOICE_STAGE_LABELS[r.invoice_stage] ?? r.invoice_stage}`
      },
      cellRenderer: (p: ICellRendererParams<WorkspaceItemOut>) => {
        const row = p.data
        if (!row) return null
        if (row.mud_managed) {
          return <Typography fontSize={11.5} color="text.secondary">Assign mud type</Typography>
        }
        const r = row.reconciliation
        if (!r) return <Typography fontSize={11.5} color="text.disabled">No override</Typography>
        return (
          <Box sx={{ lineHeight: 1.25 }}>
            <Typography fontSize={11.5} fontWeight={700}>
              {MODE_LABELS[r.reconciliation_mode] ?? r.reconciliation_mode}
              {r.reconciliation_mode === 'date_wise' ? ` (${r.date_line_count}d)` : ''}
            </Typography>
            <Typography fontSize={10.5} color={r.invoice_stage === 'proforma' ? 'warning.main' : 'text.secondary'} noWrap>
              {INVOICE_STAGE_LABELS[r.invoice_stage] ?? r.invoice_stage}
              {r.invoice_number ? ` · ${r.invoice_number}` : ''}
            </Typography>
          </Box>
        )
      },
    },
    {
      headerName: 'Status',
      width: 118,
      valueGetter: p =>
        p.data?.mud_managed
          ? 'Mud Analysis'
          : p.data?.reconciliation
            ? p.data.reconciliation.status
            : 'unreconciled',
      cellRenderer: (p: ICellRendererParams<WorkspaceItemOut>) => {
        const row = p.data
        if (!row) return null
        if (row.mud_managed) return <Tag tone="info">Separate</Tag>
        if (!row.reconciliation) return <Tag tone="neutral">Recorded</Tag>
        return (
          <Tag tone={row.reconciliation.status === 'finalized' ? 'success' : 'warning'}>
            {row.reconciliation.status === 'finalized' ? 'Finalized' : 'Draft'}
          </Tag>
        )
      },
    },
    {
      headerName: 'ACTIONS',
      width: 205,
      sortable: false,
      filter: false,
      cellRenderer: (p: ICellRendererParams<WorkspaceItemOut>) => {
        const row = p.data
        if (!row) return null
        if (row.mud_managed) {
          return (
            <Button
              size="small"
              component={RouterLink}
              to={`/daily-cost/mud-cost-analysis?wellId=${workspace?.well_id ?? ''}`}
              endIcon={<OpenInNewRounded fontSize="inherit" />}
              sx={{ fontSize: 11.5 }}
            >
              Mud Analysis
            </Button>
          )
        }
        const rec = row.reconciliation
        if (!rec) {
          if (row.blocked_by_reason) {
            return (
              <Tooltip title={row.blocked_by_reason}>
                <span>
                  <Button size="small" disabled sx={{ fontSize: 11.5 }}>
                    Blocked ({row.blocked_by_code})
                  </Button>
                </span>
              </Tooltip>
            )
          }
          return (
            <Button
              size="small"
              variant="outlined"
              disabled={!canEditWell}
              startIcon={<BalanceOutlined fontSize="small" />}
              onClick={() =>
                setEditorState({ open: true, item: row, existingRecord: null, upgradeProforma: false })
              }
            >
              Reconcile
            </Button>
          )
        }
        return (
          <Box display="flex" alignItems="center" gap={0.25}>
            {rec.status === 'draft' && canEditWell && (
              <>
                <Tooltip title="Edit reconciliation">
                  <IconButton
                    size="small"
                    onClick={() => void openEditRecord(rec, false)}
                  >
                    <EditOutlined fontSize="small" />
                  </IconButton>
                </Tooltip>
                {rec.invoice_stage === 'proforma' && (
                  <Tooltip title="Upgrade proforma to actual invoice">
                    <IconButton
                      size="small"
                      color="primary"
                      onClick={() => void openEditRecord(rec, true)}
                    >
                      <SwapHorizRounded fontSize="small" />
                    </IconButton>
                  </Tooltip>
                )}
              </>
            )}
            {rec.status === 'draft' && canReviewWell && (
              <Tooltip title={rec.review_blocker || 'Finalize'}>
                <span>
                  <IconButton size="small" color="success" disabled={Boolean(rec.review_blocker)}
                    aria-label="Finalize" onClick={() => setConfirmAction({ kind: 'finalize', records: [rec] })}>
                    <CheckCircleOutlineRounded fontSize="small" />
                  </IconButton>
                </span>
              </Tooltip>
            )}
            {rec.status === 'finalized' && canReviewWell && (
              <Tooltip title="Reopen for editing (reason required)">
                <IconButton size="small" color="warning" onClick={() => { setReopenTarget(rec); setReopenRemarks('') }}>
                  <LockOpenRounded fontSize="small" />
                </IconButton>
              </Tooltip>
            )}
            <Tooltip title="Revision history">
              <IconButton size="small" onClick={() => void openHistory(rec.id)}>
                <HistoryRounded fontSize="small" />
              </IconButton>
            </Tooltip>
            {canEditWell && (
              <Tooltip title="Delete (soft-delete to Deleted Entries)">
                <IconButton
                  size="small"
                  color="error"
                  onClick={() => setConfirmAction({ kind: 'delete', records: [rec] })}
                >
                  <DeleteOutlineRounded fontSize="small" />
                </IconButton>
              </Tooltip>
            )}
          </Box>
        )
      },
    },
  ], [stdCur, workspace?.well_id, canEditWell, canReviewWell])

  const entryColumns = useMemo<ColDef<CostReconciliationOut>[]>(() => [
    { headerName: 'Code', field: 'reconciliation_code', width: 140, cellStyle: { fontFamily: 'var(--wcp-font-mono)', fontWeight: 700, fontSize: 12.5 } },
    { headerName: 'Well / AFE', valueGetter: p => p.data ? `${p.data.well_code} · ${p.data.afe_code}` : '', width: 170 },
    { headerName: 'Group', field: 'cost_group', width: 115 },
    {
      headerName: 'Item',
      field: 'item_name',
      minWidth: 200,
      flex: 1,
      valueGetter: p => p.data ? `${p.data.item_code ? `${p.data.item_code} — ` : ''}${p.data.item_name}` : '',
    },
    { headerName: 'Mode', field: 'reconciliation_mode', width: 115, valueFormatter: p => MODE_LABELS[String(p.value)] ?? String(p.value ?? '') },
    { headerName: 'Stage', field: 'invoice_stage', width: 145, valueFormatter: p => INVOICE_STAGE_LABELS[String(p.value)] ?? String(p.value ?? '') },
    { headerName: 'Invoice #', field: 'invoice_number', width: 130, valueFormatter: p => p.value || '—' },
    { headerName: 'Effective', field: 'effective_date', width: 115, filter: 'agDateColumnFilter' },
    { headerName: 'Recorded', field: 'live_recorded_standard', width: 130, type: 'rightAligned', valueFormatter: p => fmtMoney(p.value, p.data?.standard_currency), cellStyle: { fontFamily: 'var(--wcp-font-mono)', fontWeight: 400, fontSize: 12.5 } },
    { headerName: 'Reconciled', field: 'reconciled_standard_total', width: 135, type: 'rightAligned', valueFormatter: p => fmtMoney(p.value, p.data?.standard_currency), cellStyle: { fontFamily: 'var(--wcp-font-mono)', fontWeight: 700, fontSize: 12.5 } },
    {
      headerName: 'Adjustment',
      field: 'adjustment_standard',
      width: 135,
      type: 'rightAligned',
      valueFormatter: p => fmtSignedMoney(p.value, p.data?.standard_currency),
      cellStyle: p => ({ fontFamily: 'var(--wcp-font-mono)', fontWeight: 700, color: `var(--wcp-tone-${deltaTone(p.value)}-fg)` }),
    },
    {
      headerName: 'Status',
      field: 'status',
      width: 110,
      cellRenderer: (p: ICellRendererParams<CostReconciliationOut>) =>
        p.data ? <Tag tone={p.data.status === 'finalized' ? 'success' : 'warning'}>{p.data.status === 'finalized' ? 'Finalized' : 'Draft'}</Tag> : null,
    },
    {
      headerName: 'ACTIONS',
      width: 215,
      sortable: false,
      filter: false,
      cellRenderer: (p: ICellRendererParams<CostReconciliationOut>) => {
        const rec = p.data
        if (!rec) return null
        if (tab === 'deleted') {
          return (
            <Box display="flex" gap={0.5}>
              {canRestore && (
                <Button size="small" startIcon={<RestoreRounded fontSize="small" />} onClick={() => void handleRestore([rec])}>
                  Restore
                </Button>
              )}
              {canPermanentDelete && (
                <IconButton size="small" color="error" onClick={() => setConfirmAction({ kind: 'purge', records: [rec] })}>
                  <DeleteForeverOutlined fontSize="small" />
                </IconButton>
              )}
            </Box>
          )
        }
        return (
          <Box display="flex" alignItems="center" gap={0.25}>
            {tab === 'proforma' && rec.status === 'draft' && canEditWell && (
              <Button
                size="small"
                variant="contained"
                onClick={() => void openEditRecord(rec, true)}
                sx={{ fontSize: 11.5, px: 1.1, py: 0.25, mr: 0.5 }}
              >
                Post actual
              </Button>
            )}
            {rec.status === 'draft' && canEditWell && (
              <Tooltip title="Edit">
                <IconButton size="small" onClick={() => void openEditRecord(rec, false)}>
                  <EditOutlined fontSize="small" />
                </IconButton>
              </Tooltip>
            )}
            {rec.status === 'draft' && canReviewWell && (
              <Tooltip title={rec.review_blocker || 'Finalize'}>
                <span>
                  <IconButton size="small" color="success" disabled={Boolean(rec.review_blocker)}
                    aria-label="Finalize" onClick={() => setConfirmAction({ kind: 'finalize', records: [rec] })}>
                    <CheckCircleOutlineRounded fontSize="small" />
                  </IconButton>
                </span>
              </Tooltip>
            )}
            {rec.status === 'finalized' && canReviewWell && (
              <Tooltip title="Reopen">
                <IconButton size="small" color="warning" onClick={() => { setReopenTarget(rec); setReopenRemarks('') }}>
                  <LockOpenRounded fontSize="small" />
                </IconButton>
              </Tooltip>
            )}
            <Tooltip title="History">
              <IconButton size="small" onClick={() => void openHistory(rec.id)}>
                <HistoryRounded fontSize="small" />
              </IconButton>
            </Tooltip>
            {canEditWell && (
              <Tooltip title="Delete">
                <IconButton size="small" color="error" onClick={() => setConfirmAction({ kind: 'delete', records: [rec] })}>
                  <DeleteOutlineRounded fontSize="small" />
                </IconButton>
              </Tooltip>
            )}
          </Box>
        )
      },
    },
  ], [tab, canEditWell, canReviewWell, canRestore, canPermanentDelete])

  const ledgerColumns = useMemo<ColDef<CostReconciliationLedgerRow>[]>(() => [
    { headerName: 'Date', field: 'cost_date', width: 115, filter: 'agDateColumnFilter', cellStyle: { fontFamily: 'var(--wcp-font-mono)', fontWeight: 700, fontSize: 12.5 } },
    { headerName: 'Code', field: 'reconciliation_code', width: 135, cellStyle: { fontFamily: 'var(--wcp-font-mono)', fontWeight: 400, fontSize: 12.5 } },
    { headerName: 'Well / AFE', valueGetter: p => p.data ? `${p.data.well_code} · ${p.data.afe_code}` : '', width: 165 },
    { headerName: 'Group', field: 'cost_group', width: 110 },
    { headerName: 'Item', field: 'item_name', minWidth: 190, flex: 1 },
    { headerName: 'Line / Scope', field: 'source_line_label', width: 165, valueFormatter: p => p.value || 'Whole date total' },
    { headerName: 'Class', field: 'classification', width: 95, valueFormatter: p => p.value || 'Planned' },
    { headerName: 'Recorded', field: 'recorded_standard', width: 130, type: 'rightAligned', valueFormatter: p => fmtMoney(p.value, p.data?.standard_currency), cellStyle: { fontFamily: 'var(--wcp-font-mono)', fontWeight: 400, fontSize: 12.5 } },
    { headerName: 'Reconciled', field: 'reconciled_standard', width: 130, type: 'rightAligned', valueFormatter: p => fmtMoney(p.value, p.data?.standard_currency), cellStyle: { fontFamily: 'var(--wcp-font-mono)', fontWeight: 700, fontSize: 12.5 } },
    {
      headerName: 'Adjustment',
      field: 'adjustment_standard',
      width: 130,
      type: 'rightAligned',
      valueFormatter: p => fmtSignedMoney(p.value, p.data?.standard_currency),
      cellStyle: p => ({ fontFamily: 'var(--wcp-font-mono)', fontWeight: 700, color: `var(--wcp-tone-${deltaTone(p.value)}-fg)` }),
    },
    { headerName: 'Invoice #', field: 'invoice_number', width: 125, valueFormatter: p => p.value || '—' },
    { headerName: 'Remarks', field: 'remarks', minWidth: 160, flex: 0.8, valueFormatter: p => p.value || '—' },
  ], [])

  const k = workspace?.kpis
  const hasAnyRecon = Boolean(
    k && (k.has_mud_reconciliation || k.reconciled_items > 0 || num(k.total_reconciliation_adjustment) !== 0),
  )

  return (
    <Box>
      <PageHeading
        eyebrow="Daily Cost Management"
        title="Cost Reconciliation"
        subtitle="Reconcile services and consumables by AFE with lump-sum or date-wise invoice overlays without altering submitted daily cost sheets."
        action={
          <>
            <RestoreCautions page={CAUTION_PAGE} />
            <Button
              size="small"
              variant="outlined"
              startIcon={<RefreshRounded />}
              onClick={() => void refreshAll()}
              disabled={wsLoading || refLoading}
            >
              Refresh
            </Button>
            {canImport && (
              <Button
                size="small"
                variant="outlined"
                startIcon={<UploadFileOutlined />}
                onClick={() => setImportOpen(true)}
              >
                Import
              </Button>
            )}
            {canExport && workspace && (
              <Button
                size="small"
                variant="outlined"
                startIcon={<PrintOutlined />}
                onClick={handlePrint}
              >
                Print
              </Button>
            )}
            {canReconcile && workspace && (
              <Button
                size="small"
                variant="contained"
                startIcon={<AddRounded />}
                disabled={!canEditWell || workspace.afes.length === 0}
                onClick={() =>
                  setEditorState({ open: true, item: null, existingRecord: null, upgradeProforma: false })
                }
              >
                Add invoice-only item
              </Button>
            )}
          </>
        }
        meta={
          workspace ? (
            <>
              <Tag tone={workspace.is_frozen ? 'neutral' : workspace.scope_status === 'final_review' ? 'warning' : 'info'}>
                {workspace.scope} · {workspace.scope_status.replace(/_/g, ' ')}
              </Tag>
              <Tag tone="neutral">{stdCur}</Tag>
              {k && k.proforma_pending_items > 0 && (
                <Tag tone="warning">{k.proforma_pending_items} proforma pending</Tag>
              )}
              {k && k.drift_items > 0 && (
                <Tag tone="error">{k.drift_items} recorded drift</Tag>
              )}
            </>
          ) : undefined
        }
      />

      {banner && (
        <Alert
          severity={banner.severity}
          onClose={() => setBanner(null)}
          sx={{ mb: 2, borderRadius: 2 }}
        >
          {banner.message}
        </Alert>
      )}

      {/* Mud settlement guidance */}
      <Box display="flex" flexDirection="column" gap={1.25} sx={{ mb: 2.25 }}>
        <Caution
          cautionKey="mud-chemicals-boundary"
          page={CAUTION_PAGE}
          severity="info"
          action={
            <Button
              size="small"
              component={RouterLink}
              to={`/daily-cost/mud-cost-analysis${wellId ? `?wellId=${wellId}` : ''}`}
              startIcon={<WaterDropOutlined fontSize="small" />}
            >
              Open Mud Cost Analysis
            </Button>
          }
        >
          For <strong>Mud Chemicals</strong>, select a submitted section and fluid below. The adjustment is measured against the technical amount from Mud Cost Analysis. Only finalized agreements change reports.
        </Caution>

        {workspace?.blocker_message && (
          <Caution
            cautionKey="lifecycle-blocker"
            page={CAUTION_PAGE}
            severity={workspace.is_frozen ? 'info' : 'warning'}
            signature={[workspace.well_id, workspace.scope, workspace.scope_status, workspace.blocker_message]}
          >
            {workspace.blocker_message}
          </Caution>
        )}

        {workspace && workspace.scope_status === 'final_review' && !workspace.progress_completed_at && (
          <Caution
            cautionKey="missing-completion-date"
            page={CAUTION_PAGE}
            severity="warning"
            signature={[workspace.well_id, workspace.scope]}
          >
            This well scope is in <strong>Final review</strong> without a recorded operational completion timestamp. Finalize all draft reconciliations before marking the well <strong>Completed</strong>.
          </Caution>
        )}

        {k && k.drift_items > 0 && (
          <Caution
            cautionKey="recorded-drift"
            page={CAUTION_PAGE}
            severity="warning"
            signature={[workspace?.well_id, k.drift_items]}
          >
            <strong>{k.drift_items}</strong> reconciled item{k.drift_items === 1 ? '' : 's'} changed in recorded daily cost sheets after reconciliation was saved. Open and re-save flagged rows to confirm final figures.
          </Caution>
        )}

        {workspace?.warnings.map((w, idx) => (
          <Caution
            key={idx}
            cautionKey={`ws-warn-${idx}`}
            page={CAUTION_PAGE}
            severity="warning"
            signature={[workspace.well_id, w]}
          >
            {w}
          </Caution>
        ))}
      </Box>

      {/* Context / Filter bar */}
      <Paper
        variant="outlined"
        sx={{ p: 1.75, mb: 2.5, borderRadius: 2.5, display: 'flex', flexWrap: 'wrap', gap: 1.5, alignItems: 'center' }}
      >
        <TextField
          select
          size="small"
          label="Rig"
          value={rigId}
          onChange={e => {
            const nextRig = e.target.value
            setRigId(nextRig)
            const matching = (reference?.wells ?? []).filter(w => !nextRig || w.rig_id === nextRig)
            if (matching.length && !matching.some(w => w.id === wellId)) {
              setWellId(matching[0].id)
              setAfeId('')
            }
          }}
          sx={{ minWidth: 170 }}
        >
          <MenuItem value="">All rigs</MenuItem>
          {(reference?.rigs ?? []).map(r => (
            <MenuItem key={r.id} value={r.id}>{r.rig_code} — {r.rig_name}</MenuItem>
          ))}
        </TextField>

        <TextField
          select
          size="small"
          label="Well"
          value={wellId}
          onChange={e => {
            setWellId(e.target.value)
            setAfeId('')
          }}
          sx={{ minWidth: 230 }}
        >
          {visibleWells.map(w => (
            <MenuItem key={w.id} value={w.id}>
              {w.well_code} — {w.well_name}
              {w.reconciliation_count > 0 ? ` (${w.reconciliation_count})` : ''}
            </MenuItem>
          ))}
        </TextField>

        <TextField
          select
          size="small"
          label="Scope"
          value={scope}
          onChange={e => {
            setScope(e.target.value as '' | 'drilling' | 'completion')
            setAfeId('')
          }}
          sx={{ minWidth: 145 }}
        >
          <MenuItem value="">All scopes</MenuItem>
          <MenuItem value="drilling">Drilling</MenuItem>
          <MenuItem value="completion">Completion</MenuItem>
        </TextField>

        <TextField
          select
          size="small"
          label="AFE"
          value={afeId}
          onChange={e => setAfeId(e.target.value)}
          sx={{ minWidth: 210 }}
        >
          <MenuItem value="">All AFEs ({wellAfes.length})</MenuItem>
          {wellAfes.map(a => (
            <MenuItem key={a.id} value={a.id}>
              {a.afe_code} — {a.afe_name} ({a.standard_currency})
            </MenuItem>
          ))}
        </TextField>

        <Box sx={{ ml: 'auto' }}>
          <FormControlLabel
            control={
              <Switch
                size="small"
                checked={includeDraft}
                onChange={e => setIncludeDraft(e.target.checked)}
              />
            }
            label={<Typography fontSize={12.5} fontWeight={600}>Include drafts</Typography>}
          />
        </Box>
      </Paper>

      {/* KPI Strip — Actual cost right next to Reconciled cost */}
      {k && (
        <Box
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(3, minmax(0, 1fr))', xl: 'repeat(6, minmax(0, 1fr))' },
            gap: 1.75,
            mb: 2.75,
          }}
        >
          <StatCard
            label="Effective AFE"
            value={<KpiMoney value={k.effective_afe_total} currency={stdCur} />}
            hint="Locked budget baseline"
            icon={<AccountBalanceWalletOutlined fontSize="small" />}
          />
          <StatCard
            label="Actual cost"
            value={<KpiMoney value={k.recorded_total} currency={stdCur} />}
            hint="Pure recorded daily sheets"
            icon={<ReceiptLongOutlined fontSize="small" />}
          />
          <StatCard
            label="Reconciled cost"
            tone={hasAnyRecon ? (num(k.total_reconciliation_adjustment) > 0 ? 'warning' : num(k.total_reconciliation_adjustment) < 0 ? 'positive' : 'info') : 'default'}
            value={<KpiMoney value={k.final_reconciled_total} currency={stdCur} />}
            hint={
              hasAnyRecon
                ? `Net ${fmtSignedMoney(k.total_reconciliation_adjustment, stdCur)} applied`
                : 'No reconciliations applied'
            }
            icon={<FactCheckOutlined fontSize="small" />}
          />
          <StatCard
            label="Mud reconciliation Δ"
            tone={num(k.mud_reconciliation_adjustment) === 0 ? 'default' : num(k.mud_reconciliation_adjustment) > 0 ? 'warning' : 'positive'}
            value={fmtSignedMoney(k.mud_reconciliation_adjustment, stdCur)}
            hint={`Recorded mud: ${fmtMoney(k.recorded_mud_total, stdCur)}`}
            icon={<WaterDropOutlined fontSize="small" />}
          />
          <StatCard
            label="S&C reconciliation Δ"
            tone={num(k.cost_reconciliation_adjustment) === 0 ? 'default' : num(k.cost_reconciliation_adjustment) > 0 ? 'warning' : 'positive'}
            value={fmtSignedMoney(k.cost_reconciliation_adjustment, stdCur)}
            hint={`Svc ${fmtSignedMoney(k.service_reconciliation_adjustment)} · Con ${fmtSignedMoney(k.consumable_reconciliation_adjustment)}`}
            icon={<BalanceOutlined fontSize="small" />}
          />
          <StatCard
            label="Remaining AFE"
            tone={num(k.afe_balance_reconciled) < 0 ? 'error' : 'positive'}
            value={<KpiMoney value={k.afe_balance_reconciled} currency={stdCur} />}
            hint={`${k.reconciled_items}/${k.total_items} items reconciled (${k.finalized_items} finalized)`}
            icon={<CheckCircleOutlineRounded fontSize="small" />}
          />
        </Box>
      )}

      {/* Tabs */}
      <Paper variant="outlined" sx={{ borderRadius: 2.5, overflow: 'hidden' }}>
        <Box sx={{ borderBottom: 1, borderColor: 'divider', px: 2, bgcolor: 'background.default', display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 1 }}>
          <Tabs value={tab} onChange={(_e, v) => setTab(v as ActiveTab)} variant="scrollable" scrollButtons="auto">
            <Tab value="workspace" label={`Well items (${k?.total_items ?? 0})`} />
            <Tab
              value="proforma"
              label={
                <Box display="flex" alignItems="center" gap={0.75}>
                  <span>Proforma → Actual Queue</span>
                  {(k?.proforma_pending_items ?? 0) > 0 && (
                    <Chip size="small" color="warning" label={k?.proforma_pending_items} sx={{ height: 18, fontSize: 10.5, fontWeight: 700 }} />
                  )}
                </Box>
              }
            />
            <Tab value="saved" label={`Saved records (${k?.reconciled_items ?? 0})`} />
            <Tab value="ledger" label="Date-wise ledger" />
            <Tab
              value="deleted"
              label={`Deleted entries${(reference?.deleted_count ?? 0) > 0 ? ` (${reference?.deleted_count})` : ''}`}
            />
          </Tabs>

          {/* Bulk action buttons */}
          {tab === 'saved' && selectedSaved.length > 0 && (
            <Box display="flex" gap={1} py={0.75}>
              {canReviewWell && (
                <Button
                  size="small"
                  variant="contained"
                  color="success"
                  disabled={!selectedSaved.some(r => r.status === 'draft') || selectedSaved.some(r => r.status === 'draft' && r.review_blocker)}
                  onClick={() =>
                    setConfirmAction({
                      kind: 'bulk-finalize',
                      records: selectedSaved.filter(r => r.status === 'draft'),
                    })
                  }
                >
                  Finalize ({selectedSaved.filter(r => r.status === 'draft').length})
                </Button>
              )}
              {canEditWell && (
                <Button
                  size="small"
                  variant="outlined"
                  color="error"
                  onClick={() => setConfirmAction({ kind: 'bulk-delete', records: selectedSaved })}
                >
                  Delete ({selectedSaved.length})
                </Button>
              )}
            </Box>
          )}
          {tab === 'deleted' && selectedDeleted.length > 0 && (
            <Box display="flex" gap={1} py={0.75}>
              {canRestore && (
                <Button size="small" variant="outlined" onClick={() => void handleRestore(selectedDeleted)}>
                  Restore ({selectedDeleted.length})
                </Button>
              )}
              {canPermanentDelete && (
                <Button
                  size="small"
                  variant="contained"
                  color="error"
                  onClick={() => setConfirmAction({ kind: 'bulk-purge', records: selectedDeleted })}
                >
                  Permanent delete ({selectedDeleted.length})
                </Button>
              )}
            </Box>
          )}
        </Box>

        <Box sx={{ p: 2 }}>
          {refLoading || wsLoading || tabLoading ? (
            <Box display="flex" justifyContent="center" alignItems="center" py={6} gap={1.5}>
              <CircularProgress size={22} />
              <Typography color="text.secondary" fontSize={13.5}>Loading cost reconciliation...</Typography>
            </Box>
          ) : !wellId ? (
            <Alert severity="info">Select a well above to review and reconcile Services &amp; Consumables.</Alert>
          ) : tab === 'workspace' ? (
            <>
              <Box display="flex" gap={0.75} flexWrap="wrap" sx={{ mb: 1.5 }}>
                {quickFilter === 'mud' && mudTotals.length > 0 && (
                  <Box width="100%" sx={{ mb: 1 }}>
                    {mudTotals.map(([label, group]) => <Typography key={label} variant="body2">
                      <strong>{label}</strong> · Recorded {fmtMoney(group.raw)} · Technical {fmtMoney(group.technical)}
                      {' · '}Final {fmtMoney(group.final)} · Adjustment {fmtSignedMoney(group.final - group.technical, group.currency)}
                    </Typography>)}
                  </Box>
                )}
                {QUICK_FILTERS.map(f => (
                  <Chip
                    key={f.key}
                    size="small"
                    clickable
                    label={f.label}
                    color={quickFilter === f.key ? 'primary' : 'default'}
                    variant={quickFilter === f.key ? 'filled' : 'outlined'}
                    onClick={() => setQuickFilter(f.key)}
                  />
                ))}
              </Box>
              <DataTable<WorkspaceItemOut>
                rows={filteredItems}
                columns={workspaceColumns}
                rowKey="target_signature"
                rowHeight={48}
                fillHeight
                columnsControl
                canExport={canExport}
                exportName={`cost-reconciliation-${workspace?.well_code || 'well'}`}
                onExport={handleExportAudit('workspace')}
                onImport={canImport ? () => setImportOpen(true) : undefined}
                searchPlaceholder="Search services, consumables, codes, invoices, sections..."
              />
            </>
          ) : tab === 'proforma' ? (
            <>
              {proformaRows.length === 0 ? (
                <Alert severity="success" icon={<CheckCircleOutlineRounded />}>
                  No pending proforma reconciliations for this well selection. All saved reconciliations are posted as actual invoices, settlements, or credit/debit notes.
                </Alert>
              ) : (
                <DataTable<CostReconciliationOut>
                  rows={proformaRows}
                  columns={entryColumns}
                  rowKey="id"
                  fillHeight
                  canExport={canExport}
                  exportName={`cost-reconciliation-proforma-queue-${workspace?.well_code || 'well'}`}
                  onExport={handleExportAudit('proforma_queue')}
                  searchPlaceholder="Search proforma references, vendors, items..."
                />
              )}
            </>
          ) : tab === 'saved' ? (
            <DataTable<CostReconciliationOut>
              rows={savedRows}
              columns={entryColumns}
              rowKey="id"
              selectable
              onSelectionChange={setSelectedSaved}
              selectionResetKey={selectionKey}
              fillHeight
              columnsControl
              canExport={canExport}
              exportName={`cost-reconciliation-records-${workspace?.well_code || 'well'}`}
              onExport={handleExportAudit('saved_records')}
              onImport={canImport ? () => setImportOpen(true) : undefined}
              searchPlaceholder="Search reconciliation codes, invoices, remarks..."
            />
          ) : tab === 'ledger' ? (
            <DataTable<CostReconciliationLedgerRow>
              rows={ledgerRows}
              columns={ledgerColumns}
              rowKey="id"
              fillHeight
              columnsControl
              canExport={canExport}
              exportName={`cost-reconciliation-date-ledger-${workspace?.well_code || 'well'}`}
              onExport={handleExportAudit('date_ledger')}
              searchPlaceholder="Search override dates, items, invoices, remarks..."
            />
          ) : (
            <DataTable<CostReconciliationOut>
              rows={deletedRows}
              columns={entryColumns}
              rowKey="id"
              selectable={canRestore || canPermanentDelete}
              onSelectionChange={setSelectedDeleted}
              selectionResetKey={selectionKey}
              fillHeight
              canExport={canExport}
              exportName={`cost-reconciliation-deleted-${workspace?.well_code || 'well'}`}
              onExport={handleExportAudit('deleted')}
              searchPlaceholder="Search deleted reconciliations..."
            />
          )}
        </Box>
      </Paper>

      {/* Main Create / Edit / Upgrade Proforma Dialog */}
      {reference && workspace && (
        <CostReconciliationDialog
          open={editorState.open}
          onClose={() =>
            setEditorState({ open: false, item: null, existingRecord: null, upgradeProforma: false })
          }
          onSaved={record => void handleSaved(record)}
          reference={reference}
          workspace={workspace}
          item={editorState.item}
          existingRecord={editorState.existingRecord}
          upgradeProforma={editorState.upgradeProforma}
        />
      )}

      {/* Immutable Revision History Dialog */}
      <CostReconciliationHistoryDialog
        record={historyRecord}
        onClose={() => setHistoryRecord(null)}
      />

      {/* Reopen Dialog (remarks required per D4) */}
      <FormDialog
        open={Boolean(reopenTarget)}
        title={`Reopen ${reopenTarget?.reconciliation_code ?? ''}`}
        subtitle="Reopening returns a finalized reconciliation to Draft so it can be edited or upgraded from proforma to actual invoice. The reason is permanently logged in revision history."
        onClose={() => { setReopenTarget(null); setReopenRemarks('') }}
        onSubmit={() => void handleReopenSubmit()}
        busy={reopenBusy}
        busyLabel="Reopening..."
        submitLabel="Reopen as draft"
        submitDisabled={!reopenRemarks.trim()}
        maxWidth="sm"
        dirty={reopenRemarks.trim().length > 0}
      >
        <TextField
          fullWidth
          multiline
          minRows={3}
          required
          label="Reason for reopening"
          value={reopenRemarks}
          onChange={e => setReopenRemarks(e.target.value)}
          placeholder="e.g. Received final vendor invoice replacing proforma estimate"
        />
      </FormDialog>

      {/* Confirm Finalize / Delete / Permanent Delete Dialog */}
      <FormDialog
        open={Boolean(confirmAction)}
        title={
          confirmAction?.kind === 'finalize' || confirmAction?.kind === 'bulk-finalize'
            ? `Finalize ${confirmAction.records.length} reconciliation(s)?`
            : confirmAction?.kind === 'purge' || confirmAction?.kind === 'bulk-purge'
              ? `Permanently delete ${confirmAction.records.length} reconciliation(s)?`
              : `Delete ${confirmAction?.records.length ?? 0} reconciliation(s)?`
        }
        subtitle={
          confirmAction?.kind === 'finalize' || confirmAction?.kind === 'bulk-finalize'
            ? 'Finalized records are locked from edits unless explicitly reopened with a logged reason, and are always included even when “Include drafts” is turned off.'
            : confirmAction?.kind === 'purge' || confirmAction?.kind === 'bulk-purge'
              ? 'This permanently removes the reconciliation record(s) and their date override lines. This cannot be undone. Submitted daily cost sheets are unaffected.'
              : 'Soft-deleted records move to Deleted Entries and stop applying their overlay immediately. Submitted daily cost sheets remain untouched.'
        }
        onClose={() => setConfirmAction(null)}
        onSubmit={() => void handleConfirmExecute()}
        busy={confirmBusy}
        submitLabel={
          confirmAction?.kind === 'finalize' || confirmAction?.kind === 'bulk-finalize'
            ? 'Finalize'
            : confirmAction?.kind === 'purge' || confirmAction?.kind === 'bulk-purge'
              ? 'Permanent delete'
              : 'Move to Deleted Entries'
        }
        danger={Boolean(confirmAction && !confirmAction.kind.includes('finalize'))}
        maxWidth="sm"
        dirty={false}
      >
        <Box component="ul" sx={{ m: 0, pl: 2.5, fontSize: 13.5 }}>
          {(confirmAction?.records ?? []).slice(0, 10).map(r => (
            <li key={r.id}>
              <strong>{r.reconciliation_code}</strong> — {r.item_name} ({fmtSignedMoney(r.adjustment_standard, r.standard_currency)} · {shortDate(r.effective_date)})
            </li>
          ))}
          {(confirmAction?.records.length ?? 0) > 10 && (
            <li>...and {(confirmAction?.records.length ?? 0) - 10} more</li>
          )}
        </Box>
      </FormDialog>

      {/* Bulk XLSX / CSV Import Dialog */}
      <ImportDialog
        open={importOpen}
        onClose={() => setImportOpen(false)}
        title="Import Cost Reconciliations"
        subtitle="Upload an .xlsx or .csv file containing lump-sum or date-wise Services & non-mud Consumables reconciliations. Use the workspace for section-level mud agreements."
        headers={COST_RECON_IMPORT_HEADERS}
        optionalHeaders={COST_RECON_IMPORT_OPTIONAL_HEADERS}
        sample={COST_RECON_IMPORT_SAMPLE}
        templateName="cost-reconciliation-import-template.csv"
        onRows={handleImportRows}
      />

      {printSheet}
    </Box>
  )
}
