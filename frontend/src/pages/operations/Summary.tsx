/**
 * The sequence ledger (figure 17) — “where every hour went”.
 *
 * The page answers “sequence vs actual activity mapping”: one row per sequence
 * with the plan it carries, the hours logged against it, the balance still owed,
 * a spend bar, its line count and — once it is finished — its outcome. On the
 * right, the selected sequence's own lines, each with its report and day (drafts
 * shown but never counted), the provenance of any lag, and a plain-words reading
 * of the row. Nothing on this page is new arithmetic: every figure is the same
 * ledger the report, the programme and the command centre read (B2).
 *
 * The flat cumulative register survives intact as the “By day” sibling view —
 * same tabs, same columns, same exports — behind the segmented switch in the
 * header. All 29 operation-log fields are reachable in that view through the
 * pinned identity group and the table's Columns control; nothing is dropped.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink, useSearchParams } from 'react-router-dom'
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  FormControlLabel,
  InputAdornment,
  MenuItem,
  Paper,
  Stack,
  Switch,
  Tab,
  Tabs,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import {
  DescriptionOutlined,
  DownloadOutlined,
  HelpOutlineRounded,
  PictureAsPdfOutlined,
  SearchRounded,
  TableChartOutlined,
  TableViewOutlined,
} from '@mui/icons-material'
import type { ColDef } from 'ag-grid-community'
import { ErrorMessage, Tag, type Tone } from '../../components/Common'
import { Caution, RestoreCautions } from '../../components/ui/Caution'
import { DataTable } from '../../components/DataTable'
import { OpsAiReviewPanel } from '../../components/operations/OpsAiReviewPanel'
import { PathLookupStatus, useOperationsPathTree } from '../../components/operations/ActivityAttribution'
import { ATTRIBUTED_SUMMARY_NOTE, matchesSummaryAttribution, occurrenceName, occurrenceOption, pathName, pathOption } from '../../lib/operationsAttribution'
import { SummaryReading } from '../../components/operations/summary/SummaryReading'
import { WellBundlePdfDialog } from '../../components/reports/WellBundlePdfDialog'
import {
  OpsAllocationBadge,
  OpsShellV2,
  OpsStatusBadge,
  SequenceBudgetGauge,
} from '../../components/operations/v2'
import { AmountFigure, Figure, Hairline } from '../../components/operations/console'
import { OperationsLogKpis } from '../../components/operations/summary/OperationsLogKpis'
import { SectionCard } from '../../components/ui/SectionCard'
import { useAuth } from '../../context/AuthContext'
import {
  allocationName,
  auditSummaryExport,
  getWellOperationSummary,
  listPlans,
  opsScopeReference,
  sequenceLedger,
  type OpsLedger,
  type OpsLedgerCode,
  type OpsLedgerLine,
  type OpsScopeReference,
  type OpsSequenceState,
  type OpsSummaryActivity,
  type OpsSummaryBreakdown,
  type OpsSummaryDay,
  type OpsSummaryPhase,
  type OpsSummarySurvey,
  type OpsWellSummary,
} from '../../lib/operations'
import { exportCsv, type ExportColumn } from '../../lib/export'
import {
  exportWellSummaryCsv,
  exportWellSummaryPdf,
  exportWellSummaryXlsx,
} from '../../lib/operationsPdf'
import { formatWatDateTime, WAT_SHORT, watTodayIso } from '../../lib/time'
import { DISPOSITION_LABELS, STATE_LABELS } from '../../components/operations/report/sequenceBudget'

type SummaryTab = 'activities' | 'daily' | 'breakdown' | 'phases' | 'surveys'
type LedgerView = 'summary' | 'day' | 'sequence'

const fmtNum = (v: number | string | null | undefined, suffix = ''): string => {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (!Number.isFinite(n)) return String(v)
  const text = Number.isInteger(n) ? n.toLocaleString() : n.toLocaleString(undefined, { maximumFractionDigits: 3 })
  return `${text}${suffix}`
}

const num = (v: number | string | null | undefined): number | null =>
  v === null || v === undefined || v === '' ? null : Number.isFinite(Number(v)) ? Number(v) : null

/** Signed figure, three decimals, explicit sign: `+1.000`, `−2.000`. */
const f3 = (v: number | string | null | undefined): string => {
  const n = num(v)
  return n === null ? '—' : n.toFixed(3)
}
const s3 = (v: number | string | null | undefined): string => {
  const n = num(v)
  return n === null ? '—' : `${n >= 0 ? '+' : '−'}${Math.abs(n).toFixed(3)}`
}

const allocTone = (alloc: string): Tone => {
  if (alloc === 'PT') return 'success'
  if (alloc === 'NPT') return 'error'
  if (alloc === 'UPA') return 'warning'
  if (alloc === 'SP') return 'info'
  return 'neutral'
}

const statusTone = (status: string): Tone => {
  if (status === 'approved') return 'success'
  if (status === 'submitted') return 'info'
  if (status === 'rejected') return 'error'
  return 'warning'
}

const CAUTION_PAGE = 'operations-summary'
const WELL_ASSISTANT_QUESTION = 'Summarize this well’s recent operations and current progress.'

export default function OperationsSummary() {
  const { can } = useAuth()
  const [params, setParams] = useSearchParams()
  const [ref, setRef] = useState<OpsScopeReference | null>(null)
  const [rig, setRig] = useState(params.get('rig') || '')
  const [well, setWell] = useState(params.get('well') || params.get('well_id') || '')
  const [scope, setScope] = useState(params.get('scope') || '')
  const [from, setFrom] = useState(params.get('from') || '')
  const [to, setTo] = useState(params.get('to') || '')
  const [includeDrafts, setIncludeDrafts] = useState(params.get('drafts') === 'true')
  const [path, setPath] = useState(params.get('scope') !== 'completion' ? params.get('path_id') || '' : '')
  const [occurrence, setOccurrence] = useState(params.get('scope') !== 'completion' ? params.get('section_instance_id') || '' : '')
  const attributed = Boolean(path || occurrence)
  const [view, setView] = useState<LedgerView>(params.get('view') === 'day' ? 'day' : params.get('view') === 'sequence' && !attributed ? 'sequence' : 'summary')
  const attribution = useOperationsPathTree(well, view !== 'sequence' && scope !== 'completion')
  const clearAttribution = () => { setPath(''); setOccurrence(''); setSelectedLineId('') }
  const selectWell = (next: string) => {
    if (next !== well) clearAttribution()
    setWell(next)
  }
  const [tab, setTab] = useState<SummaryTab>('activities')
  const [selectedLineId, setSelectedLineId] = useState(params.get('line') || '')

  const summaryKey = JSON.stringify([well, scope, path, occurrence, from, to, includeDrafts])
  const [summaryResult, setSummaryResult] = useState<{ key: string; data: OpsWellSummary } | null>(null)
  const summary = view !== 'sequence' && summaryResult?.key === summaryKey ? summaryResult.data : null
  const [dayLoading, setDayLoading] = useState(false)
  const [ledger, setLedger] = useState<OpsLedger | null>(null)
  const [ledgerLoading, setLedgerLoading] = useState(false)
  const [baselinePlanId, setBaselinePlanId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [ledgerError, setLedgerError] = useState('')
  const [exporting, setExporting] = useState<'' | 'pdf' | 'xlsx' | 'csv'>('')
  const [bundleOpen, setBundleOpen] = useState(false)

  // Sequence-view filters — the ones the ledger payload can actually answer.
  const [query, setQuery] = useState('')
  const [stateFilter, setStateFilter] = useState<'' | OpsSequenceState>('')
  const [onlyBalance, setOnlyBalance] = useState(false)
  const [onlyOverPlan, setOnlyOverPlan] = useState(false)
  const [onlyFinished, setOnlyFinished] = useState(false)
  const [onlySkipped, setOnlySkipped] = useState(false)
  const [selectedItemId, setSelectedItemId] = useState(params.get('code') ?? '')

  const mayExport = can('ops-report:export') || can('ops-analytics:export')
  const selectedWell = useMemo(
    () => (ref?.wells ?? []).find((w) => w.id === well) ?? null,
    [ref, well],
  )
  const wellCode = selectedWell?.well_code ?? ''

  useEffect(() => {
    opsScopeReference()
      .then((loaded) => {
        setRef(loaded)
        const filtered = rig ? loaded.wells.filter((w) => w.rig_id === rig) : loaded.wells
        if (!filtered.some(w => w.id === well)) selectWell(filtered[0]?.id ?? '')
      })
      .catch((e) => setError((e as Error).message))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const wells = useMemo(
    () => (ref?.wells ?? []).filter((w) => !rig || w.rig_id === rig),
    [ref, rig],
  )

  useEffect(() => {
    const next = new URLSearchParams()
    if (rig) next.set('rig', rig)
    if (well) next.set('well', well)
    if (scope) next.set('scope', scope)
    next.set('view', view)
    // The register's own window belongs to the by-day sibling; the ledger is plan-scoped.
    if (view !== 'sequence') {
      if (from) next.set('from', from)
      if (to) next.set('to', to)
      if (includeDrafts) next.set('drafts', 'true')
      if (path) next.set('path_id', path)
      if (occurrence) next.set('section_instance_id', occurrence)
    }
    if (view === 'sequence' && selectedItemId) next.set('code', selectedItemId)
    if (view === 'summary' && selectedLineId) next.set('line', selectedLineId)
    setParams(next, { replace: true })
  }, [rig, well, scope, path, occurrence, from, to, includeDrafts, view, selectedItemId, selectedLineId, setParams])

  // Clear results before each request; reject a whole-well response from an older API.
  const usesSummary = view !== 'sequence'
  useEffect(() => {
    setSummaryResult(null)
    setDayLoading(false)
    if (!usesSummary || !well || !ref) return
    let active = true
    setDayLoading(true)
    setError('')
    const selection = { path_id: path || undefined, section_instance_id: occurrence || undefined }
    getWellOperationSummary({
      well_id: well,
      scope: path || occurrence ? 'drilling' : scope || undefined,
      from: from || undefined,
      to: to || undefined,
      include_drafts: includeDrafts,
      ...selection,
    })
      .then((res) => {
        if (!active) return
        if (!matchesSummaryAttribution(selection, res)) throw new Error('The API did not apply the selected path or occurrence. No totals or exports are shown.')
        setSummaryResult({ key: summaryKey, data: res })
      })
      .catch((e) => {
        if (active) setError((e as Error).message)
      })
      .finally(() => {
        if (active) setDayLoading(false)
      })
    return () => {
      active = false
    }
  }, [usesSummary, ref, summaryKey, well, scope, path, occurrence, from, to, includeDrafts])

  // The ledger is one call: codes + their lines + provenance + totals (B2).
  useEffect(() => {
    if (view !== 'sequence' || !well) {
      setLedger(null)
      setBaselinePlanId(null)
      return
    }
    let active = true
    setLedgerLoading(true)
    setLedgerError('')
    setLedger(null)
    listPlans(well, scope || undefined)
      .then(async (plans) => {
        const chosen = [...plans]
          .filter((p) => p.status === 'active')
          .sort((a, b) => b.version_no - a.version_no)[0] ?? null
        if (!active) return
        setBaselinePlanId(chosen?.id ?? null)
        if (!chosen) return
        const loaded = await sequenceLedger(chosen.id)
        if (active) setLedger(loaded)
      })
      .catch((e) => {
        if (active) setLedgerError((e as Error).message)
      })
      .finally(() => {
        if (active) setLedgerLoading(false)
      })
    return () => {
      active = false
    }
  }, [view, well, scope])

  const codes = useMemo(() => ledger?.codes ?? [], [ledger])

  // Keep the URL's `code` honest: fall back to the first open row once the ledger lands.
  useEffect(() => {
    if (!codes.length) return
    if (selectedItemId && codes.some((c) => c.item_id === selectedItemId)) return
    const preferred =
      codes.find((c) => c.state === 'in_progress' || c.state === 'overrun_open') ??
      codes.find((c) => c.state === 'not_started') ??
      codes.find((c) => c.state !== 'skipped') ??
      codes[0]
    setSelectedItemId(preferred?.item_id ?? '')
  }, [codes, selectedItemId])

  const sequenceFiltersActive = Boolean(query.trim() || stateFilter || onlyBalance || onlyOverPlan || onlyFinished || onlySkipped)
  const clearSequenceFilters = () => {
    setQuery('')
    setStateFilter('')
    setOnlyBalance(false)
    setOnlyOverPlan(false)
    setOnlyFinished(false)
    setOnlySkipped(false)
  }

  const filteredCodes = useMemo(() => {
    const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
    return codes.filter((code) => {
      if (terms.length) {
        const hay = `${code.sequence_no} ${code.description} ${STATE_LABELS[code.state] ?? ''}`.toLowerCase()
        if (!terms.every((term) => hay.includes(term))) return false
      }
      if (stateFilter && code.state !== stateFilter) return false
      const left = num(code.left_hours)
      const over = num(code.overrun_hours)
      if (onlyBalance && !(left !== null && left > 0)) return false
      if (onlyOverPlan && !((over !== null && over > 0) || code.state === 'overrun_open')) return false
      if (onlyFinished && code.state !== 'complete') return false
      if (onlySkipped && code.state !== 'skipped') return false
      return true
    })
  }, [codes, query, stateFilter, onlyBalance, onlyOverPlan, onlyFinished, onlySkipped])

  const filteredStats = useMemo(() => {
    let lines = 0
    let confirmed = 0
    let logged = 0
    let planned = 0
    const reports = new Set<string>()
    for (const code of filteredCodes) {
      planned += num(code.planned_hours) ?? 0
      for (const line of code.lines) {
        lines += 1
        if (line.report_id) reports.add(line.report_id)
        if (line.confirmed) {
          confirmed += 1
          logged += num(line.hours) ?? 0
        }
      }
    }
    return { lines, confirmed, logged, planned, reports: reports.size }
  }, [filteredCodes])

  const selected = useMemo(() => {
    if (!codes.length) return null
    return codes.find((c) => c.item_id === selectedItemId) ?? codes[0] ?? null
  }, [codes, selectedItemId])

  const selectedLines = selected?.lines ?? []
  const draftLineHours = useMemo(
    () => selectedLines.filter((l) => !l.confirmed).reduce((acc, l) => acc + (num(l.hours) ?? 0), 0),
    [selectedLines],
  )
  const draftLineCount = selectedLines.filter((l) => !l.confirmed).length

  const totals = ledger?.totals ?? null
  const provenance = ledger?.provenance ?? null

  const exportLedgerCsv = async () => {
    if (!ledger || !mayExport || attributed) return
    setExporting('csv')
    setError('')
    try {
      const rows = filteredCodes
      const stamp = watTodayIso()
      await auditSummaryExport('csv', rows.length)
      const ledgerCols: ExportColumn<OpsLedgerCode>[] = [
        { header: 'Seq', value: (c) => String(c.sequence_no) },
        { header: 'Activity', value: (c) => c.description },
        { header: 'State', value: (c) => STATE_LABELS[c.state] ?? c.state },
        { header: 'Planned (h)', value: (c) => f3(c.planned_hours) },
        { header: 'Logged (h)', value: (c) => f3(c.budget?.logged_hours ?? c.actual_hours) },
        { header: 'Left (h)', value: (c) => (c.state === 'skipped' ? 'released' : f3(c.left_hours)) },
        { header: 'Lines', value: (c) => String(c.lines.length) },
        { header: 'Outcome (h)', value: (c) => (c.state === 'complete' ? f3(c.outcome_hours) : '') },
        { header: 'Outcome (d)', value: (c) => (c.state === 'complete' ? f3(c.outcome_days) : '') },
      ]
      exportCsv(`${wellCode || 'well'}-sequence-ledger-${stamp}.csv`, rows, ledgerCols)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setExporting('')
    }
  }

  const handleDayExport = async (kind: 'pdf' | 'xlsx' | 'csv') => {
    if (!summary || !mayExport || exporting) return
    setExporting(kind)
    setError('')
    try {
      if (kind === 'pdf') await exportWellSummaryPdf(summary)
      else if (kind === 'xlsx') await exportWellSummaryXlsx(summary)
      else await exportWellSummaryCsv(summary, view === 'day' ? tab : 'activities')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setExporting('')
    }
  }

  const pathTree = attribution.tree
  const attributionCols = useMemo<ColDef[]>(() => [
    { field: 'path_id', headerName: 'PATH', minWidth: 125, valueFormatter: p => pathName(pathTree, p.value), filterValueGetter: p => pathName(pathTree, p.data?.path_id) },
    { field: 'section_instance_id', headerName: 'OCCURRENCE', minWidth: 135, valueFormatter: p => occurrenceName(pathTree, p.value), filterValueGetter: p => occurrenceName(pathTree, p.data?.section_instance_id) },
  ], [pathTree])

  // ---- the by-day register's column sets ----
  const activityCols = useMemo<ColDef<OpsSummaryActivity>[]>(
    () => [
      { field: 'line_no', headerName: '#', minWidth: 68, maxWidth: 82, pinned: 'left', lockPinned: true },
      { field: 'report_date', headerName: 'DATE', minWidth: 112, pinned: 'left', lockPinned: true },
      { field: 'scope', headerName: 'SCOPE', minWidth: 105 },
      {
        field: 'report_no',
        headerName: 'REPORT',
        minWidth: 115,
        valueGetter: (p) => (p.data ? `${p.data.report_type} ${p.data.report_no || '—'}` : ''),
      },
      {
        field: 'report_status',
        headerName: 'STATUS',
        minWidth: 110,
        cellRenderer: (p: { value: string }) => <Tag tone={statusTone(p.value)}>{p.value}</Tag>,
      },
      { field: 'start_wat', headerName: 'FROM (WAT)', minWidth: 145 },
      { field: 'end_wat', headerName: 'TO (WAT)', minWidth: 145 },
      { field: 'duration_hours', headerName: 'HRS', minWidth: 85, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'cum_days', headerName: 'CUM DAYS', minWidth: 102, valueFormatter: (p) => fmtNum(p.value) },
      // Criteria in the order the daily report lists them.
      ...attributionCols,
      { field: 'hole_section_label', headerName: 'HOLE SECTION', minWidth: 165 },
      { field: 'phase_label', headerName: 'PHASE', minWidth: 150 },
      { field: 'sub_phase_label', headerName: 'SUB-PHASE', minWidth: 155 },
      {
        field: 'activity_label',
        headerName: 'ACTIVITY',
        minWidth: 195,
      },
      {
        field: 'allocation',
        headerName: 'ALLOCATION',
        minWidth: 155,
        valueFormatter: (p) => allocationName(p.value),
        cellRenderer: (p: { value: string }) => <Tag tone={allocTone(p.value)}>{allocationName(p.value)}</Tag>,
      },
      { field: 'cause', headerName: 'CAUSE', minWidth: 110 },
      { field: 'operation_label', headerName: 'OPERATIONS', minWidth: 185 },
      { field: 'responsible_party', headerName: 'AGENCY / SERVICE VENDOR', minWidth: 200 },
      { field: 'responsible_agency_label', headerName: 'RESPONSIBLE AGENCY', minWidth: 190 },
      { field: 'depth_from_m', headerName: 'MD FROM (M)', minWidth: 115, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'depth_to_m', headerName: 'MD TO (M)', minWidth: 112, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'tvd_from_m', headerName: 'TVD FROM (M)', minWidth: 118, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'tvd_to_m', headerName: 'TVD TO (M)', minWidth: 115, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'bit_depth_m', headerName: 'BIT (M)', minWidth: 100, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'footage_m', headerName: 'FOOTAGE (M)', minWidth: 112, valueFormatter: (p) => fmtNum(p.value) },
      {
        field: 'rop_m_per_hr',
        headerName: 'ROP (M/H)',
        minWidth: 105,
        valueFormatter: (p) => (p.data?.scope === 'completion' ? 'N/A' : fmtNum(p.value)),
      },
      { field: 'mud_weight_ppg', headerName: 'MW (PPG)', minWidth: 100, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'reason', headerName: 'REASON', minWidth: 180 },
      { field: 'narrative', headerName: 'OPERATION DESCRIPTION', minWidth: 320, flex: 2 },
      {
        headerName: 'ACTIONS',
        minWidth: 95,
        sortable: false,
        cellRenderer: (p: { data?: OpsSummaryActivity }) =>
          p.data ? (
            <Button component={RouterLink} to={`/operations/reports/${p.data.report_id}`} size="small">
              Report
            </Button>
          ) : null,
      },
    ],
    [attributionCols],
  )

  const dailyCols = useMemo<ColDef<OpsSummaryDay>[]>(
    () => [
      { field: 'report_date', headerName: 'DATE', minWidth: 115, pinned: 'left', lockPinned: true },
      { field: 'scope', headerName: 'SCOPE', minWidth: 105 },
      {
        field: 'report_no',
        headerName: 'REPORT',
        minWidth: 118,
        valueGetter: (p) => (p.data ? `${p.data.report_type} ${p.data.report_no || '—'}` : ''),
      },
      { field: 'day_number', headerName: 'DAY #', minWidth: 82, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'actual_days', headerName: 'ACTUAL DAYS', minWidth: 112, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'actual_hours', headerName: 'ACTUAL HRS', minWidth: 108, valueFormatter: (p) => fmtNum(p.value) },
      {
        field: 'lead_days', headerName: 'AS-OF LEAD / LAG (D)', minWidth: 150,
        valueFormatter: (p) => p.value == null ? '—' : `${Number(p.value) > 0 ? '+' : ''}${fmtNum(p.value)}`,
      },
      {
        field: 'lead_hours', headerName: 'AS-OF LEAD / LAG (H)', minWidth: 150,
        valueFormatter: (p) => p.value == null ? '—' : `${Number(p.value) > 0 ? '+' : ''}${fmtNum(p.value)}`,
      },
      { field: 'slow_progress_hours', headerName: 'CUM SP DEDUCTED (H)', minWidth: 152, valueFormatter: (p) => fmtNum(p.value) },
      {
        field: 'lead_provisional', headerName: 'AS-OF STATUS', minWidth: 120,
        cellRenderer: (p: { value?: boolean; data?: OpsSummaryDay }) => {
          if (p.data?.lead_hours == null || p.data.lead_days == null) return <Tag tone="neutral">No reading</Tag>
          return p.value ? <Tag tone="warning">Provisional</Tag> : <Tag tone="success">Confirmed</Tag>
        },
      },
      { field: 'schedule_position_days', headerName: 'SCHEDULE POSITION (D)', minWidth: 160, valueFormatter: (p) => fmtNum(p.value) },
      {
        field: 'status',
        headerName: 'STATUS',
        minWidth: 130,
        cellRenderer: (p: { data?: OpsSummaryDay }) =>
          p.data ? (
            <Stack direction="row" gap={0.5} alignItems="center">
              <Tag tone={statusTone(p.data.status)}>{p.data.status}</Tag>
              {p.data.reopened && <Tag tone="warning">Reopened</Tag>}
            </Stack>
          ) : null,
      },
      { field: 'hole_section', headerName: 'SECTION', minWidth: 115 },
      { field: 'depth_start_m', headerName: 'START MD (M)', minWidth: 120, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'depth_end_m', headerName: 'END MD (M)', minWidth: 115, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'tvd_start_m', headerName: 'START TVD (M)', minWidth: 122, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'tvd_m', headerName: 'END TVD (M)', minWidth: 118, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'bit_depth_m', headerName: 'BIT (M)', minWidth: 102, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'progress_m', headerName: 'PROGRESS (M)', minWidth: 118, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'rotating_hours', headerName: 'ROT HRS', minWidth: 98, valueFormatter: (p) => fmtNum(p.value) },
      {
        field: 'rop_m_per_hr',
        headerName: 'ROP (M/H)',
        minWidth: 105,
        valueFormatter: (p) => (p.data?.scope === 'completion' ? 'N/A' : fmtNum(p.value)),
      },
      { field: 'mud_type', headerName: attributed ? 'REPORT MUD' : 'MUD', minWidth: 105 },
      { field: 'mud_weight_ppg', headerName: attributed ? 'REPORT MW (PPG)' : 'MW (PPG)', minWidth: 100, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'last_casing', headerName: attributed ? 'REPORT LAST CASING' : 'LAST CASING', minWidth: 155 },
      { field: 'pob_count', headerName: attributed ? 'REPORT POB' : 'POB', minWidth: 80, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'logged_hours', headerName: 'LOGGED HRS', minWidth: 110, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'pt_hours', headerName: 'PT HRS', minWidth: 92, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'upa_hours', headerName: 'UPA HRS', minWidth: 95, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'npt_hours', headerName: 'NPT HRS', minWidth: 95, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'productive_pct', headerName: 'PROD %', minWidth: 95, valueFormatter: (p) => (p.value != null ? `${p.value}%` : '—') },
      { field: 'operation_summary', headerName: '24-HR OPERATION SUMMARY', minWidth: 280, flex: 2 },
      { field: 'forward_plan', headerName: '24-HR FORECAST', minWidth: 240 },
      {
        headerName: 'ACTIONS',
        minWidth: 92,
        sortable: false,
        cellRenderer: (p: { data?: OpsSummaryDay }) =>
          p.data ? (
            <Button component={RouterLink} to={`/operations/reports/${p.data.report_id}`} size="small">
              Open
            </Button>
          ) : null,
      },
    ],
    [attributed],
  )

  const breakdownCols = useMemo<ColDef<OpsSummaryBreakdown>[]>(
    () => [
      { field: 'classification', headerName: 'ACTIVITY TYPE', minWidth: 130, pinned: 'left', lockPinned: true },
      {
        field: 'allocation',
        headerName: 'ALLOCATION',
        minWidth: 155,
        valueFormatter: (p) => allocationName(p.value),
        cellRenderer: (p: { value: string }) => <Tag tone={allocTone(p.value)}>{allocationName(p.value)}</Tag>,
      },
      { field: 'responsible_party', headerName: 'AGENCY / VENDOR', minWidth: 185 },
      { field: 'code', headerName: 'CODE', minWidth: 185 },
      { field: 'cause', headerName: 'CAUSE', minWidth: 135 },
      { field: 'events', headerName: 'EVENTS', minWidth: 95 },
      { field: 'hours', headerName: 'HOURS', minWidth: 105, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'days', headerName: 'DAYS', minWidth: 98, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'pct_of_total', headerName: '% TOTAL', minWidth: 100, valueFormatter: (p) => `${p.value ?? 0}%` },
      {
        field: 'pct_of_npt',
        headerName: '% NPT',
        minWidth: 95,
        valueFormatter: (p) => (p.data?.allocation === 'NPT' ? `${p.value ?? 0}%` : '—'),
      },
      { field: 'sample_reason', headerName: 'SAMPLE REASON / OPERATION', minWidth: 280, flex: 2 },
    ],
    [],
  )

  const phaseCols = useMemo<ColDef<OpsSummaryPhase>[]>(
    () => [
      { field: 'phase', headerName: 'PHASE', minWidth: 185, pinned: 'left', lockPinned: true },
      ...attributionCols,
      { field: 'hole_section', headerName: 'HOLE SECTION', minWidth: 150 },
      { field: 'events', headerName: 'BLOCKS', minWidth: 95 },
      { field: 'total_hours', headerName: 'TOTAL HRS', minWidth: 110, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'total_days', headerName: 'DAYS', minWidth: 95, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'pt_hours', headerName: 'PT HRS', minWidth: 95, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'upa_hours', headerName: 'UPA HRS', minWidth: 98, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'npt_hours', headerName: 'NPT HRS', minWidth: 98, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'sp_hours', headerName: 'SP HRS', minWidth: 95, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'productive_pct', headerName: 'PROD %', minWidth: 100, valueFormatter: (p) => `${p.value ?? 0}%` },
      { field: 'max_md_m', headerName: 'MAX MD (M)', minWidth: 118, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'max_tvd_m', headerName: 'MAX TVD (M)', minWidth: 120, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'footage_m', headerName: 'FOOTAGE (M)', minWidth: 118, valueFormatter: (p) => fmtNum(p.value) },
    ],
    [attributionCols],
  )

  const surveyCols = useMemo<ColDef<OpsSummarySurvey>[]>(
    () => [
      { field: 'report_date', headerName: 'DATE', minWidth: 115, pinned: 'left', lockPinned: true },
      { field: 'report_no', headerName: 'REPORT #', minWidth: 105 },
      { field: 'scope', headerName: 'SCOPE', minWidth: 105 },
      ...attributionCols,
      { field: 'md_m', headerName: 'MD (M)', minWidth: 115, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'tvd_m', headerName: 'TVD (M)', minWidth: 115, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'inc_deg', headerName: 'INC (°)', minWidth: 100, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'azi_deg', headerName: 'AZIMUTH (°)', minWidth: 115, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'ns_m', headerName: 'N/S (M)', minWidth: 105, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'ew_m', headerName: 'E/W (M)', minWidth: 105, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'vsec_m', headerName: 'V. SEC (M)', minWidth: 110, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'dls_deg_per_30m', headerName: 'DLS (°/30M)', minWidth: 118, valueFormatter: (p) => fmtNum(p.value) },
      { field: 'tool', headerName: 'TOOL', minWidth: 120 },
      {
        headerName: 'ACTIONS',
        minWidth: 92,
        sortable: false,
        cellRenderer: (p: { data?: OpsSummarySurvey }) =>
          p.data ? (
            <Button component={RouterLink} to={`/operations/reports/${p.data.report_id}`} size="small">
              Report
            </Button>
          ) : null,
      },
    ],
    [attributionCols],
  )

  const k = summary?.kpis
  const scopeLabel = attributed || scope === 'drilling' ? 'drilling' : scope === 'completion' ? 'completion' : 'drilling & completion'
  const pathOptions = attribution.tree?.paths ?? []
  const occurrenceOptions = attribution.tree?.sections.filter(s => !path || s.path_id === path) ?? []
  const selectionLabel = [path && pathName(attribution.tree, path), occurrence && occurrenceName(attribution.tree, occurrence)].filter(Boolean).join(' · ')
  const exportSuffix = [path, occurrence].filter(Boolean).map(id => `-${id}`).join('')
  const facts = (
    <>
      {wellCode || 'no well'} · {scopeLabel}{selectionLabel ? ` · ${selectionLabel}` : ''}
      {view === 'sequence'
        ? ledger
          ? ` · ${ledger.basis}`
          : ' · programme ledger'
        : summary
          ? ` · ${summary.first_report_date ?? '—'} → ${summary.last_report_date ?? '—'}`
          : ''}
      {view !== 'sequence' && summary ? ` · compiled ${formatWatDateTime(summary.generated_at)}` : ''}
    </>
  )

  const planLink = baselinePlanId ? `/operations/plans/${baselinePlanId}` : '/operations/plans'

  const renderLine = (line: OpsLedgerLine) => {
    const label = `${line.report_type}${line.report_no_text ? `-${line.report_no_text}` : ''}`.trim()
    const hours = num(line.hours)
    return (
      <Box
        key={line.block_id}
        sx={{
          display: 'grid',
          gridTemplateColumns: 'minmax(0,1fr) auto',
          gap: 1,
          alignItems: 'center',
          py: 0.85,
          borderBottom: '1px solid var(--ops-border)',
          '&:last-of-type': { borderBottom: 'none' },
        }}
      >
        <Box minWidth={0}>
          <Typography fontSize={12.5} fontWeight={600} noWrap title={line.narrative}>
            {line.narrative || 'Untitled line'}
          </Typography>
          <Typography className="ops2-mono" sx={{ fontSize: 11.5, color: 'var(--ops-text-secondary)' }}>
            {label || 'Report'}
            {hours !== null ? ` · ${hours.toFixed(3)} h` : ''}
            {line.day_number !== null && line.day_number !== undefined ? ` · day ${line.day_number}` : ''}
          </Typography>
        </Box>
        <Stack direction="row" spacing={0.75} alignItems="center">
          <AmountFigure value={hours} unit="h" size={12.5} />
          {line.allocation && (
            <OpsAllocationBadge allocation={line.allocation} compact />
          )}
          <OpsStatusBadge status={line.confirmed ? 'approved' : 'draft'} />
        </Stack>
      </Box>
    )
  }

  const selPlanned = selected ? num(selected.planned_hours) : null
  const selLogged = selected ? num(selected.budget?.logged_hours ?? selected.actual_hours) : null
  const selLeft = selected ? num(selected.left_hours) ?? (selPlanned !== null && selLogged !== null ? selPlanned - selLogged : null) : null
  const selOver = selected ? num(selected.overrun_hours) ?? (selPlanned !== null && selLogged !== null ? Math.max(0, selLogged - selPlanned) : null) : null
  const selPct = selected && selPlanned && selPlanned > 0 && selLogged !== null ? Math.min(999, (selLogged / selPlanned) * 100) : null
  const selSkipped = selected?.state === 'skipped'
  const selComplete = selected?.state === 'complete'
  const selOutcomeDays = selected ? num(selected.outcome_days) : null
  const selVerdictHours = selLeft

  return (
    <OpsShellV2
      eyebrow={`Well Operations${wellCode ? ` · ${wellCode}` : ''} · ${WAT_SHORT}`}
      title="Operation summary · daily and sequence views"
      facts={facts}
      actions={
        <Stack direction="row" spacing={1} flexWrap="wrap" alignItems="center" useFlexGap>
          {well && !attributed && can('assistant:read') && (
            <Button
              size="small"
              variant="outlined"
              component={RouterLink}
              to={`/assistant?context=well&record_id=${encodeURIComponent(well)}&q=${encodeURIComponent(WELL_ASSISTANT_QUESTION)}`}
              startIcon={<HelpOutlineRounded fontSize="small" />}
            >
              Ask Assistant
            </Button>
          )}
          {view === 'sequence' ? (
            mayExport && <Button
              size="small"
              variant="outlined"
              disabled={!ledger || exporting === 'csv'}
              onClick={() => void exportLedgerCsv()}
              startIcon={exporting === 'csv' ? <CircularProgress size={14} /> : <DownloadOutlined />}
            >
              Export CSV
            </Button>
          ) : (
            mayExport && (
              <>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={exporting === 'csv' ? <CircularProgress size={14} /> : <TableChartOutlined />}
                  disabled={!summary || !!exporting || (!summary.activities.length && !summary.daily_rollup.length)}
                  onClick={() => void handleDayExport('csv')}
                >
                  {view === 'day' ? 'Export tab CSV' : 'Export CSV'}
                </Button>
                <Button
                  size="small"
                  variant="outlined"
                  startIcon={exporting === 'xlsx' ? <CircularProgress size={14} /> : <TableViewOutlined />}
                  disabled={!summary || !!exporting || (!summary.activities.length && !summary.daily_rollup.length)}
                  onClick={() => void handleDayExport('xlsx')}
                >
                  Export Excel (.xlsx)
                </Button>
                <Button
                  size="small"
                  variant="contained"
                  startIcon={exporting === 'pdf' ? <CircularProgress size={14} color="inherit" /> : <PictureAsPdfOutlined />}
                  disabled={!summary || !!exporting || (!summary.activities.length && !summary.daily_rollup.length)}
                  onClick={() => void handleDayExport('pdf')}
                >
                  Export PDF
                </Button>
              </>
            )
          )}
          {mayExport && <Button size="small" variant="outlined" disabled={!well || attributed} onClick={() => setBundleOpen(true)}>Bundle PDF</Button>}
          <ToggleButtonGroup
            size="small"
            exclusive
            value={view}
            onChange={(_, next: LedgerView | null) => {
              if (next && !(next === 'sequence' && attributed)) setView(next)
            }}
            aria-label="Ledger views"
          >
            <ToggleButton value="summary" sx={{ textTransform: 'none', fontSize: 12.5, px: 1.5 }}>Summary</ToggleButton>
            <ToggleButton value="day" sx={{ textTransform: 'none', fontSize: 12.5, px: 1.5 }}>
              By day
            </ToggleButton>
            <ToggleButton value="sequence" disabled={attributed} sx={{ textTransform: 'none', fontSize: 12.5, px: 1.5 }}>By sequence</ToggleButton>
          </ToggleButtonGroup>
        </Stack>
      }
    >
      <WellBundlePdfDialog open={bundleOpen && !attributed} onClose={() => setBundleOpen(false)} initialWellId={well} initialDateFrom={from} initialDateTo={to} initialIncludeDraft={includeDrafts} initialScope={scope === 'drilling' || scope === 'completion' ? scope : 'both'} />
      <RestoreCautions page={CAUTION_PAGE} />

      {/* Scope & Date Filter Bar */}
      <Box
        display="flex"
        flexWrap="wrap"
        gap={1}
        alignItems="center"
        sx={{
          p: 1.25,
          borderRadius: '8px',
          bgcolor: 'var(--ops-surface-1)',
          border: '1px solid var(--ops-border)',
        }}
      >
        <TextField
          select
          size="small"
          label="Rig"
          value={rig}
          sx={{ minWidth: 155 }}
          onChange={(e) => {
            const nextRig = e.target.value
            setRig(nextRig)
            const nextWells = (ref?.wells ?? []).filter((w) => !nextRig || w.rig_id === nextRig)
            if (!nextWells.some((w) => w.id === well)) selectWell(nextWells[0]?.id ?? '')
          }}
        >
          <MenuItem value="">All rigs</MenuItem>
          {ref?.rigs.map((r) => (
            <MenuItem key={r.id} value={r.id}>
              {r.display_name}
            </MenuItem>
          ))}
        </TextField>

        <TextField select size="small" label="Well" value={wells.some(w => w.id === well) ? well : ''} disabled={!wells.length} onChange={(e) => selectWell(e.target.value)} sx={{ minWidth: 175 }}>
          <MenuItem value="" disabled>Select a well</MenuItem>
          {wells.map((w) => (
            <MenuItem key={w.id} value={w.id}>
              {w.display_name}
            </MenuItem>
          ))}
        </TextField>

        <TextField select size="small" label="Scope" value={attributed ? 'drilling' : scope} onChange={(e) => {
          if (e.target.value !== 'drilling') clearAttribution()
          setScope(e.target.value)
        }} sx={{ minWidth: 175 }}>
          <MenuItem value="">Drilling &amp; Completion</MenuItem>
          <MenuItem value="drilling">Drilling</MenuItem>
          <MenuItem value="completion">Completion</MenuItem>
        </TextField>

        <TextField
          size="small"
          type="date"
          label="From (WAT)"
          slotProps={{ inputLabel: { shrink: true } }}
          value={from}
          onChange={(e) => setFrom(e.target.value)}
          disabled={view === 'sequence'}
          sx={{ width: 158 }}
          title={view === 'sequence' ? 'The ledger reads the programme, not a date window' : undefined}
        />
        <TextField
          size="small"
          type="date"
          label="To (WAT)"
          slotProps={{ inputLabel: { shrink: true } }}
          value={to}
          onChange={(e) => setTo(e.target.value)}
          disabled={view === 'sequence'}
          sx={{ width: 158 }}
          title={view === 'sequence' ? 'The ledger reads the programme, not a date window' : undefined}
        />
        <FormControlLabel
          control={<Switch size="small" checked={includeDrafts} onChange={(_, v) => setIncludeDrafts(v)} disabled={view === 'sequence'} />}
          label={<Typography fontSize={12.5}>Include draft reports</Typography>}
          sx={{ ml: 0.5 }}
          title={view === 'sequence' ? 'Drafts are listed per sequence and never enter the confirmed total' : undefined}
        />
        {view !== 'sequence' && (
          <Button component={RouterLink} to="/operations/reports" variant="outlined" size="small" startIcon={<DescriptionOutlined />} sx={{ ml: 'auto' }}>
            {attributed ? 'Daily reports (whole reports)' : 'Daily reports'}
          </Button>
        )}
      </Box>

      {view !== 'sequence' && scope !== 'completion' && well && (
        <Stack spacing={0.75} sx={{ mb: 1.5 }}>
          <Stack direction="row" gap={1} useFlexGap flexWrap="wrap" alignItems="center">
            {pathOptions.length > 0 && <>
              <TextField select size="small" label="Drilling path" value={path} sx={{ width: { xs: '100%', sm: 235 } }} onChange={event => {
                setPath(event.target.value)
                if (event.target.value && !attribution.tree?.sections.some(s => s.id === occurrence && s.path_id === event.target.value)) setOccurrence('')
                setSelectedLineId('')
              }}>
                <MenuItem value="">All paths</MenuItem>
                {path && !pathOptions.some(p => p.id === path) && <MenuItem value={path} disabled>{path}</MenuItem>}
                {pathOptions.map(p => <MenuItem key={p.id} value={p.id}>{pathOption(p)}</MenuItem>)}
              </TextField>
              <TextField select size="small" label="Section occurrence" value={occurrence} sx={{ width: { xs: '100%', sm: 245 } }} disabled={!occurrenceOptions.length && !occurrence}
                onChange={event => { setOccurrence(event.target.value); setSelectedLineId('') }}>
                <MenuItem value="">All occurrences</MenuItem>
                {occurrence && !occurrenceOptions.some(s => s.id === occurrence) && <MenuItem value={occurrence} disabled>{occurrence}</MenuItem>}
                {occurrenceOptions.map(s => <MenuItem key={s.id} value={s.id}>{occurrenceOption(attribution.tree!, s)}</MenuItem>)}
              </TextField>
            </>}
            {attributed && <Button size="small" onClick={clearAttribution}>Clear path and occurrence</Button>}
          </Stack>
          <PathLookupStatus lookup={attribution} />
          {attributed && <Typography variant="body2" color="text.secondary">
            {ATTRIBUTED_SUMMARY_NOTE} Clear the selection to use By sequence{mayExport ? ', Bundle PDF' : ''} or AI review.
          </Typography>}
        </Stack>
      )}
      <ErrorMessage message={error} />

      {view !== 'sequence' && includeDrafts && (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          Provisional view: unsubmitted <strong>draft</strong> and <strong>in-review</strong> reports are included in the summary and register below. Rejected reports remain excluded.
        </Alert>
      )}
      {view !== 'sequence' && summary && (summary.rejected_reports ?? summary.kpis?.rejected_reports ?? 0) > 0 && (
        <Alert severity="info" sx={{ mb: 1.5 }}>
          {summary.rejected_reports ?? summary.kpis.rejected_reports} rejected report{(summary.rejected_reports ?? summary.kpis.rejected_reports) === 1 ? ' is' : 's are'} excluded from these totals and tracked separately.
        </Alert>
      )}
      {view !== 'sequence' && !scope && summary && (summary.scope_sections?.length ?? 0) > 1 && (
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5, borderColor: 'var(--ops-border)', bgcolor: 'var(--ops-surface-1)' }}>
          <Typography fontSize={12} fontWeight={700} mb={0.75}>
            Separate scope breakdown · combined totals are reported in {summary.time_unit_label || 'well-scope-days'} ({summary.hour_unit_label || 'well-scope-hours'})
          </Typography>
          <Box display="grid" gap={1.25} gridTemplateColumns={{ xs: '1fr', md: `repeat(${summary.scope_sections!.length}, minmax(0, 1fr))` }}>
            {summary.scope_sections!.map((sec) => (
              <Paper key={sec.scope} variant="outlined" sx={{ p: 1.25, borderRadius: 1.25 }}>
                <Typography fontSize={11} fontWeight={800} textTransform="uppercase" color="text.secondary">
                  {sec.scope} · {sec.kpis.total_reports ?? 0} report(s){(sec.rejected_reports ?? 0) > 0 ? ` (${sec.rejected_reports} rejected excl.)` : ''}
                </Typography>
                <Typography fontSize={15} fontWeight={800} className="tnum" mt={0.25}>
                  {Number(sec.kpis.total_logged_hours ?? 0).toFixed(3)} h · {Number(sec.kpis.total_logged_days ?? 0).toFixed(3)} d
                </Typography>
                <Typography fontSize={11.5} color="text.secondary" className="tnum">
                  PT {Number(sec.kpis.pt_hours ?? 0).toFixed(3)} h · UPA {Number(sec.kpis.alloc_upa_hours ?? 0).toFixed(3)} h · NPT {Number(sec.kpis.alloc_npt_hours ?? 0).toFixed(3)} h
                  {Number(sec.kpis.sp_hours ?? 0) > 0 ? ` · SP (of PT) ${Number(sec.kpis.sp_hours).toFixed(3)} h` : ''}
                </Typography>
              </Paper>
            ))}
          </Box>
        </Paper>
      )}

      {summary && Boolean(summary.path_breakdown?.length) && (
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5 }}>
          <Typography variant="subtitle1">Logged time by path{attributed ? ' · selected activity' : ''}</Typography>
          <Stack direction="row" flexWrap="wrap" gap={2} mt={0.5}>
            {summary.path_breakdown?.map(row => (
              <Typography key={JSON.stringify([row.scope, row.path_id])} variant="body2" sx={{ overflowWrap: 'anywhere' }}>
                {row.scope} · {pathName(attribution.tree, row.path_id)}: {f3(row.logged_hours)} h · {f3(row.logged_days)} d
              </Typography>
            ))}
          </Stack>
        </Paper>
      )}
      {!well && !dayLoading && !ledgerLoading && (
        <Caution cautionKey="no-well-selected" page={CAUTION_PAGE} severity="info" signature={[wells.length]}>
          No wells are registered yet, or no well is selected. Choose a well above to read its sequence ledger.
        </Caution>
      )}

      {/* -------------------------------------------------- by sequence */}
      {view === 'sequence' && (
        <>
          {ledgerLoading && (
            <Box display="flex" alignItems="center" gap={1.5} py={4} justifyContent="center" role="status">
              <CircularProgress size={22} />
              <Typography color="var(--ops-text-secondary)" fontSize={13}>
                Reading programme ledger…
              </Typography>
            </Box>
          )}
          {ledgerError && <ErrorMessage message={ledgerError} />}
          {!ledgerLoading && !ledgerError && well && !baselinePlanId && (
            <Caution cautionKey="no-baseline" page={CAUTION_PAGE} severity="info" signature={[well, scope]}>
              No active programme for this well and scope yet — the ledger needs a baseline to code against. Activate one in
              Plans &amp; timeline, or switch to “By day” for the flat register.
            </Caution>
          )}

          {ledger && selected && (
            <>
              <Box display="flex" flexWrap="wrap" gap={1} alignItems="center" justifyContent="space-between">
                <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
                  <TextField
                    size="small"
                    placeholder="Search sequences…"
                    aria-label="Search sequences"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    sx={{ width: { xs: '100%', sm: 230 } }}
                    slotProps={{
                      input: {
                        startAdornment: (
                          <InputAdornment position="start">
                            <SearchRounded sx={{ color: 'var(--ops-text-secondary)', fontSize: 17 }} />
                          </InputAdornment>
                        ),
                      },
                    }}
                  />
                  <TextField select size="small" label="State" value={stateFilter} onChange={(e) => setStateFilter(e.target.value as '' | OpsSequenceState)} sx={{ minWidth: 185 }}>
                    <MenuItem value="">Any state</MenuItem>
                    {(Object.keys(STATE_LABELS) as OpsSequenceState[]).map((state) => (
                      <MenuItem key={state} value={state}>
                        {STATE_LABELS[state]}
                      </MenuItem>
                    ))}
                  </TextField>
                  <Chip size="small" variant={onlyBalance ? 'filled' : 'outlined'} color={onlyBalance ? 'primary' : 'default'} label="Has balance left" onClick={() => setOnlyBalance((v) => !v)} />
                  <Chip size="small" variant={onlyOverPlan ? 'filled' : 'outlined'} color={onlyOverPlan ? 'primary' : 'default'} label="Over plan" onClick={() => setOnlyOverPlan((v) => !v)} />
                  <Chip size="small" variant={onlyFinished ? 'filled' : 'outlined'} color={onlyFinished ? 'primary' : 'default'} label="Finished" onClick={() => setOnlyFinished((v) => !v)} />
                  <Chip size="small" variant={onlySkipped ? 'filled' : 'outlined'} color={onlySkipped ? 'primary' : 'default'} label="Skipped" onClick={() => setOnlySkipped((v) => !v)} />
                  {sequenceFiltersActive && (
                    <Button size="small" color="inherit" onClick={clearSequenceFilters} sx={{ minWidth: 0 }}>
                      Clear
                    </Button>
                  )}
                </Box>
                <Typography className="ops2-mono" sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)', whiteSpace: 'nowrap' }}>
                  {filteredStats.lines} lines · {filteredStats.reports} reports · {filteredStats.logged.toFixed(3)} h logged · {filteredStats.planned.toFixed(3)} h planned
                </Typography>
              </Box>

              <Box display="grid" gap={2} gridTemplateColumns={{ xs: '1fr', xl: 'minmax(0,1fr) 410px' }} alignItems="start">
                {/* Left: Sequence Ledger Table */}
                <Box className="ops2-panel">
                  <Box className="ops2-panel-head">
                    <Box>
                      <Typography className="ops2-eyebrow">The programme, spent</Typography>
                      <Typography className="ops2-section-title">One row per sequence — budget, burn &amp; outcome</Typography>
                    </Box>
                  </Box>
                  <Box sx={{ overflowX: 'auto' }}>
                    <table className="ops2-table">
                      <thead>
                        <tr>
                          <th style={{ width: 52 }}>Seq</th>
                          <th style={{ minWidth: 210 }}>Activity · State</th>
                          <th className="num">Planned (h)</th>
                          <th className="num">Logged (h)</th>
                          <th className="num">Left (h)</th>
                          <th style={{ width: 155 }}>Budget spent</th>
                          <th className="num">Lines</th>
                          <th className="num">Outcome</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredCodes.length === 0 ? (
                          <tr>
                            <td colSpan={8} style={{ color: 'var(--ops-text-muted)' }}>
                              Nothing matches these filters. Clear them to see every sequence on the programme.
                            </td>
                          </tr>
                        ) : (
                          filteredCodes.map((code) => {
                            const planned = num(code.planned_hours)
                            const logged = num(code.budget?.logged_hours ?? code.actual_hours)
                            const left = num(code.left_hours)
                            const outcome = num(code.outcome_hours)
                            const outcomeDays = num(code.outcome_days)
                            const isSelected = code.item_id === selectedItemId
                            const skipped = code.state === 'skipped'
                            const complete = code.state === 'complete'
                            return (
                              <tr
                                key={code.item_id}
                                className={isSelected ? 'is-selected' : undefined}
                                data-selected={isSelected || undefined}
                                tabIndex={0}
                                role="row"
                                aria-selected={isSelected}
                                aria-label={`Sequence ${code.sequence_no}: ${code.description}. ${STATE_LABELS[code.state] ?? code.state}.`}
                                style={{ cursor: 'pointer' }}
                                onClick={() => setSelectedItemId(code.item_id)}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter' || e.key === ' ') {
                                    e.preventDefault()
                                    setSelectedItemId(code.item_id)
                                  }
                                }}
                              >
                                <td className="ops2-mono" style={{ fontWeight: 700 }}>
                                  {String(code.sequence_no).padStart(2, '0')}
                                </td>
                                <td>
                                  <Typography fontSize={12.5} fontWeight={700} noWrap title={code.description} sx={{ maxWidth: 340 }}>
                                    {code.description}
                                  </Typography>
                                  <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-secondary)' }}>
                                    {STATE_LABELS[code.state] ?? code.state}
                                    {code.auto_confirmed ? ' · auto-confirmed' : ''}
                                  </Typography>
                                </td>
                                <td className="num">{f3(planned)}</td>
                                <td className="num">{f3(logged)}</td>
                                <td className="num" style={{ fontWeight: left !== null && left < 0 ? 700 : 400 }}>
                                  {skipped ? (
                                    <Typography sx={{ fontSize: 11.5, fontStyle: 'italic', color: 'var(--ops-text-muted)' }}>
                                      released
                                    </Typography>
                                  ) : left === null ? (
                                    '—'
                                  ) : left >= 0 ? (
                                    left.toFixed(3)
                                  ) : (
                                    <Figure value={left} size={12.5} />
                                  )}
                                </td>
                                <td>
                                  <SequenceBudgetGauge plannedHours={planned} loggedHours={logged} skipped={skipped} />
                                </td>
                                <td className="num">{code.lines.length}</td>
                                <td className="num">
                                  {skipped ? (
                                    <Typography sx={{ fontSize: 11.5, fontStyle: 'italic', color: 'var(--ops-text-muted)' }}>
                                      released
                                    </Typography>
                                  ) : complete ? (
                                    <Stack alignItems="flex-end" spacing={0}>
                                      <Figure value={outcome} unit="h" size={12.5} />
                                      <Figure value={outcomeDays} unit="d" size={11.5} tone="muted" />
                                    </Stack>
                                  ) : (
                                    <Typography sx={{ fontSize: 12, color: 'var(--ops-text-muted)' }}>—</Typography>
                                  )}
                                </td>
                              </tr>
                            )
                          })
                        )}
                      </tbody>
                    </table>
                  </Box>
                  <Box
                    display="flex"
                    justifyContent="space-between"
                    flexWrap="wrap"
                    gap={1}
                    sx={{ px: 1.75, py: 1.25, borderTop: '1px solid var(--ops-border)', bgcolor: 'var(--ops-surface-2)' }}
                  >
                    <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }}>
                      Outcome prints once per finished sequence. Open sequences show balance remaining.
                    </Typography>
                    <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }}>
                      Totals: outcome {s3(totals?.realised_variance)} h ({s3(totals?.realised_variance_days)} d) · overrun{' '}
                      {f3(totals?.planned_overrun_hours)} h · unplanned {f3(totals?.unplanned_hours)} h · released{' '}
                      {f3(totals?.planned_released)} h
                    </Typography>
                  </Box>
                </Box>

                {/* Right: Inspector */}
                <Paper variant="outlined" className="ops2-panel" sx={{ position: { xl: 'sticky' }, top: { xl: 84 } }}>
                  <Box className="ops2-panel-head">
                    <Box minWidth={0}>
                      <Typography className="ops2-eyebrow">
                        Sequence {selected.sequence_no} · {selectedLines.filter((l) => l.confirmed).length}{' '}
                        {selectedLines.filter((l) => l.confirmed).length === 1 ? 'confirmed line' : 'confirmed lines'}
                      </Typography>
                      <Typography component="h2" fontSize={15} fontWeight={800} lineHeight={1.3} sx={{ mt: 0.25 }}>
                        {selected.description}
                      </Typography>
                      <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }}>
                        planned {f3(selPlanned)} h
                        {selected.target_depth_m ? ` · target ${selected.target_depth_m} m` : ''}
                        {selected.skip_disposition ? ` · ${DISPOSITION_LABELS[selected.skip_disposition as keyof typeof DISPOSITION_LABELS] ?? selected.skip_disposition}` : ''}
                      </Typography>
                    </Box>
                  </Box>

                  <Box px={1.75} py={1.5}>
                    <Box display="grid" gridTemplateColumns="repeat(4,minmax(0,1fr))" gap={1}>
                      {[
                        { label: 'Planned', value: f3(selPlanned), unit: 'h' },
                        { label: 'Logged', value: f3(selLogged), unit: 'h' },
                        { label: 'Left', value: selSkipped ? 'released' : f3(selLeft), unit: selSkipped ? '' : 'h' },
                        { label: 'Over plan', value: selOver && selOver > 0 ? f3(selOver) : '0.000', unit: 'h', alert: Boolean(selOver && selOver > 0) },
                      ].map((tile) => (
                        <Box
                          key={tile.label}
                          sx={{
                            border: '1px solid',
                            borderColor: tile.alert ? 'var(--ops-crimson)' : 'var(--ops-border)',
                            borderRadius: '6px',
                            px: 1,
                            py: 0.75,
                            bgcolor: 'var(--ops-surface-2)',
                          }}
                        >
                          <Typography className="ops2-eyebrow" sx={{ display: 'block', mb: 0.25 }}>
                            {tile.label}
                          </Typography>
                          <Typography className="ops2-mono" sx={{ fontSize: 13.5, fontWeight: 800, color: tile.alert ? 'var(--ops-crimson)' : 'var(--ops-text)' }}>
                            {tile.value}
                            {tile.unit && (
                              <Typography component="span" sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)', ml: 0.25 }}>
                                {tile.unit}
                              </Typography>
                            )}
                          </Typography>
                        </Box>
                      ))}
                    </Box>
                    <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)', display: 'block', mt: 0.85 }}>
                      {selSkipped
                        ? 'Skipped — planned hours were released to the curve.'
                        : selOver && selOver > 0
                          ? `${selOver.toFixed(3)} h over plan · burn past plan, not a lead`
                          : `${selPct !== null ? selPct.toFixed(0) : 0}% spent · ${selLeft !== null && selLeft >= 0 ? selLeft.toFixed(3) : '0.000'} h still owed`}
                    </Typography>

                    <Hairline sx={{ my: 1.25 }} />

                    <Box display="flex" justifyContent="space-between" alignItems="baseline" gap={1}>
                      <Typography className="ops2-eyebrow">Logged lines</Typography>
                      <Typography className="ops2-eyebrow">Allocation · Hours</Typography>
                    </Box>
                    <Box sx={{ mt: 0.5, maxHeight: 230, overflow: 'auto' }}>
                      {selectedLines.length === 0 ? (
                        <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-muted)', display: 'block', py: 1 }}>
                          No lines coded to this sequence yet — balance is the whole plan.
                        </Typography>
                      ) : (
                        selectedLines.map(renderLine)
                      )}
                    </Box>
                    {draftLineCount > 0 && (
                      <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)', display: 'block', mt: 0.5 }}>
                        Drafts appear on their own line and never enter confirmed totals.
                      </Typography>
                    )}

                    <Hairline sx={{ my: 1.25 }} />

                    <Typography className="ops2-eyebrow">If this sequence runs over, lag source</Typography>
                    <Box sx={{ mt: 0.65 }}>
                      {[
                        { label: 'planned overrun', value: provenance?.overrun, color: 'var(--ops-crimson)' },
                        { label: 'slow progress (SP)', value: provenance?.sp, color: 'var(--ops-amber)' },
                        { label: 'NPT', value: provenance?.npt, color: 'var(--ops-text-muted)' },
                        { label: 'UPA', value: provenance?.upa, color: 'var(--ops-cyan)' },
                      ].map((row) => (
                        <Box key={row.label} display="flex" justifyContent="space-between" alignItems="baseline" sx={{ py: 0.35 }}>
                          <Typography fontSize={12.5}>
                            <Box component="span" sx={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%', mr: 0.85, bgcolor: row.color }} />
                            {row.label}
                          </Typography>
                          <AmountFigure value={num(row.value)} unit="h" size={12.5} muted={!num(row.value)} />
                        </Box>
                      ))}
                    </Box>

                    <Box
                      sx={{
                        mt: 1.25,
                        p: 1.25,
                        borderRadius: '6px',
                        bgcolor: 'var(--ops-surface-2)',
                        border: '1px solid var(--ops-border)',
                      }}
                    >
                      <Typography className="ops2-eyebrow" sx={{ mb: 0.5 }}>Reading this row</Typography>
                      <Stack spacing={0.5}>
                        <Typography fontSize={12}>
                          {selSkipped
                            ? 'Released to the curve. Planned hours left scope and later activities moved earlier.'
                            : selLeft !== null && selLeft >= 0
                              ? `${selLeft.toFixed(3)} h left — hours still owed on this sequence.`
                              : `${(selOver ?? 0).toFixed(3)} h over plan — hours owed beyond baseline.`}
                        </Typography>
                        {selPct !== null && !selSkipped && (
                          <Typography fontSize={12}>
                            {selPct.toFixed(0)}% spent — a burn metric, not a lead verdict.
                          </Typography>
                        )}
                        <Typography fontSize={12}>
                          {selComplete
                            ? `Finished at ${f3(selLogged)} h. Outcome ${s3(selected.outcome_hours)} h = ${s3(selOutcomeDays)} d.`
                            : selSkipped
                              ? selected.skip_credit
                                ? 'Credited at skip — outcome rises by released hours per decision log.'
                                : 'Outcome unchanged; released hours shift the curve.'
                              : `Finishing at ${f3(selLogged)} h would print ${s3(selVerdictHours)} h = ${s3((selVerdictHours ?? 0) / 24)} d.`}
                        </Typography>
                        {draftLineCount > 0 && (
                          <Typography fontSize={12}>
                            {draftLineHours.toFixed(3)} h of draft {draftLineCount === 1 ? 'line is' : 'lines are'} excluded until submission.
                          </Typography>
                        )}
                      </Stack>
                    </Box>
                  </Box>

                  <Box px={1.75} py={1.25} sx={{ borderTop: '1px solid var(--ops-border)', bgcolor: 'var(--ops-surface-2)' }}>
                    <Box display="flex" gap={1} flexWrap="wrap">
                      {selComplete ? (
                        <Button size="small" variant="contained" component={RouterLink} to={`${planLink}?code=${encodeURIComponent(selected.item_id)}`}>
                          Reopen sequence
                        </Button>
                      ) : selSkipped ? (
                        <Button size="small" variant="contained" component={RouterLink} to={`${planLink}?code=${encodeURIComponent(selected.item_id)}`}>
                          Restore sequence
                        </Button>
                      ) : (
                        <>
                          <Button size="small" variant="contained" component={RouterLink} to={`${planLink}?code=${encodeURIComponent(selected.item_id)}`}>
                            Mark finished
                          </Button>
                          <Button size="small" variant="outlined" component={RouterLink} to={`${planLink}?code=${encodeURIComponent(selected.item_id)}`}>
                            Skip
                          </Button>
                        </>
                      )}
                      <Button size="small" variant="text" component={RouterLink} to={`${planLink}?code=${encodeURIComponent(selected.item_id)}`}>
                        Reopen a line’s code
                      </Button>
                    </Box>
                  </Box>
                </Paper>
              </Box>
            </>
          )}
        </>
      )}

      {/* -------------------------------------------------- consolidated summary */}
      {view === 'summary' && <>
        {dayLoading && <Box display="flex" alignItems="center" gap={1.5} py={4} justifyContent="center" role="status"><CircularProgress size={22} />Compiling the well narrative…</Box>}
        {!dayLoading && summary && <SummaryReading summary={summary} lineId={selectedLineId} onSelectLine={setSelectedLineId} tree={pathTree} />}
      </>}

      {/* -------------------------------------------------------- by day */}
      {view === 'day' && (
        <>
          {dayLoading && (
            <Box display="flex" alignItems="center" gap={1.5} py={4} justifyContent="center" role="status">
              <CircularProgress size={22} />
              <Typography color="var(--ops-text-secondary)" fontSize={13}>
                Compiling multi-day well operation summary…
              </Typography>
            </Box>
          )}

          {summary && k && !dayLoading && (
            <>
              <SectionCard
                title="The register, by day"
                subtitle={`Times shown in ${summary.timezone_label}. Header exports use the well, scope, date, draft and attribution selections; export from a table menu to include that table’s search and column filters.`}
              >
                <Tabs
                  value={tab}
                  onChange={(_, v: SummaryTab) => setTab(v)}
                  variant="scrollable"
                  scrollButtons="auto"
                  sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}
                >
                  <Tab value="activities" label={`Operations Log (${summary.activities.length})`} />
                  <Tab value="daily" label={`Daily Rollup (${summary.daily_rollup.length})`} />
                  <Tab value="breakdown" label={`PT / UPA / NPT Breakdown (${summary.pt_npt_breakdown.length})`} />
                  <Tab value="phases" label={`Phase & Section Summary (${summary.phase_breakdown.length})`} />
                  <Tab value="surveys" label={`Directional Surveys (${summary.surveys.length})`} />
                </Tabs>

                {tab === 'activities' && (
                  <OperationsLogKpis
                    rows={summary.activities}
                    unitLabel={summary.time_unit_label && summary.time_unit_label !== 'days' ? summary.time_unit_label : 'd'}
                  />
                )}
                {tab === 'activities' && (
                  <DataTable
                    rows={summary.activities}
                    columns={activityCols}
                    rowHeight={48}
                    rowKey="id"
                    exportName={`${summary.well_code}${exportSuffix}-operations-log`}
                    searchPlaceholder="Search operation description, phase, vendor, code, reason…"
                    canExport={mayExport}
                    onExport={auditSummaryExport}
                    columnsControl
                  />
                )}
                {tab === 'daily' && (
                  <DataTable
                    rows={summary.daily_rollup}
                    columns={dailyCols}
                    rowHeight={48}
                    rowKey="report_id"
                    exportName={`${summary.well_code}${exportSuffix}-daily-rollup`}
                    searchPlaceholder="Search date, report #, hole section, mud, 24-hr summary…"
                    canExport={mayExport}
                    onExport={auditSummaryExport}
                    columnsControl
                  />
                )}
                {tab === 'breakdown' && (
                  <DataTable
                    rows={summary.pt_npt_breakdown}
                    columns={breakdownCols}
                    rowHeight={48}
                    rowKey="id"
                    exportName={`${summary.well_code}${exportSuffix}-pt-npt-breakdown`}
                    searchPlaceholder="Search hole section, phase, activity, operations, cause, agency…"
                    canExport={mayExport}
                    onExport={auditSummaryExport}
                    columnsControl
                  />
                )}
                {tab === 'phases' && (
                  <DataTable
                    rows={summary.phase_breakdown}
                    columns={phaseCols}
                    rowHeight={48}
                    rowKey="id"
                    exportName={`${summary.well_code}${exportSuffix}-phase-summary`}
                    searchPlaceholder="Search phase or hole section…"
                    canExport={mayExport}
                    onExport={auditSummaryExport}
                    columnsControl
                  />
                )}
                {tab === 'surveys' && (
                  <DataTable
                    rows={summary.surveys}
                    columns={surveyCols}
                    rowHeight={48}
                    rowKey={(r) => JSON.stringify([r.station_no, r.report_id, r.path_id, r.section_instance_id, r.md_m, r.tvd_m, r.inc_deg])}
                    exportName={`${summary.well_code}${exportSuffix}-directional-surveys`}
                    searchPlaceholder="Search survey depth, date, report # or tool…"
                    canExport={mayExport}
                    onExport={auditSummaryExport}
                    columnsControl
                  />
                )}
              </SectionCard>

              {k.total_reports === 0 && (
                <Alert severity="info" sx={{ mt: 1.5 }}>
                  No daily operation reports match the selected filter for <strong>{summary.well_code}</strong>.
                  {!includeDrafts
                    ? ' Enable “Include draft reports” or submit a report in Daily reports.'
                    : ' Upload and extract a DDR/DCR or create a daily report first.'}
                </Alert>
              )}

              {!attributed && <Box mt={1.5}>
                <OpsAiReviewPanel
                  wellId={well}
                  rigId={rig || undefined}
                  scope={scope || undefined}
                  dateFrom={from || undefined}
                  dateTo={to || undefined}
                />
              </Box>}
            </>
          )}
        </>
      )}
    </OpsShellV2>
  )
}
