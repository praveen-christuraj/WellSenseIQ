import { KpiMoney } from '../components/ui/KpiMoney'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link as RouterLink, useParams } from 'react-router-dom'
import {
  PrintOutlined, AddRounded, ArrowBackRounded, ArrowForwardRounded, CloudUploadOutlined, ContentCopyOutlined, DeleteOutlineRounded, PostAddOutlined,
  DownloadOutlined, EditOutlined, LockOutlined, PlaylistAddRounded, RefreshRounded, SaveOutlined, SendRounded, UndoRounded, VisibilityOutlined,
} from '@mui/icons-material'
import {
  Alert, Box, Button, Chip, CircularProgress, LinearProgress, MenuItem, Paper, Table, TableBody, TableCell,
  TableHead, TableRow, TextField, Tooltip, Typography,
} from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { DataTable } from '../components/DataTable'
import { ErrorMessage, FormDialog, PageHeading, Tag, useUnsavedChangesGuard } from '../components/Common'
import { ContextBar } from '../components/ui/ContextBar'
import { DailyCostLineDialog, type DailyCostLineKind, type EditableDailyCostLine } from '../components/daily-cost/DailyCostLineDialog'
import { TemplatePickerDialog } from '../components/templates/TemplatePickerDialog'
import { DailyCostBulkScopeDialog } from '../components/daily-cost/DailyCostBulkScopeDialog'
import { DailyCostConsumableScopeDialog, type ConsumableScopeInitial } from '../components/daily-cost/DailyCostConsumableScopeDialog'
import { WellProgressPanel } from '../components/daily-cost/WellProgressPanel'
import { EntryChecksPanel } from '../components/daily-cost/EntryChecksPanel'
import { AdvancedSelectorDialog, type AdvancedSelectorItem, type AdvancedSelectorSelection } from '../components/AdvancedItemSelector'
import { DailyCostPrintSheet, useCostPrint, type CostPrintReport } from '../components/daily-cost/DailyCostPrintSheet'
import { PreviewPrintPortal, ReportViewDialog } from '../components/ui/ReportViewDialog'
import { Caution, RestoreCautions } from '../components/ui/Caution'
import { WellCostPrintDialog } from '../components/daily-cost/WellCostPrintDialog'
import { useAuth } from '../context/AuthContext'
import { api, body } from '../lib/api'
import { scopeLink } from '../lib/activeScope'
import { listEntryAmendments, type DailyCostAmendment } from '../lib/sowAdjustment'
import { downloadTemplate, parseImportFile, type ImportRow } from '../lib/export'
import {
  DAILY_CATALOGUE_AUTO_PRICE, DAILY_COST_STATUSES, DAILY_ONE_TIME_CATEGORIES, costReportTitle, dailyCatalogueKey, dailyMoney, deriveClassification, displayDate,
  commonAllocationPercent, commonAllocationUnits, entryQuery, leadLagText, MAX_COMMON_ALLOCATION_TARGETS, otherExpenseLabel,
  reportSections, saveFromDay, savedCommonAllocations, validLeadLagDays, validateCommonAllocations,
  type DailyCostBaseline, type DailyCostComparisonLine, type DailyCostDay, type DailyCostGroup,
  type AnyDailyCostLine, type DailyCostImportResult, type DailyCostPreview, type DailyCostReference,
  type DailyCostSavePayload, type DailyCostServiceInput, type WellProgressScope,
  type ConsumableCategory, type ConsumableKind, type ConsumableScopeAssignment, type DailyCostWellSummary, type DailyLeadLagKind,
  type DailyCostCommonAllocation, type DailyCostUnplannedSection, type DailyCostWorksheet,
} from '../lib/dailyCost'
import {
  ENTRY_CHECK_GROUP_LABEL, applyEntryCheck, entryCheckCounts, entryCheckSummary, fetchEntryChecks, reopenEntryChecks,
  reviewEntryChecks, type EntryCheck, type EntryCheckGroup, type EntryCheckLine, type EntryChecksResult,
} from '../lib/entryChecks'
import type { MudCostMaterialBalance, MudCostReconciliation } from '../lib/mudCost'
import type { LihCostReport } from '../lib/lihCost'
import type { NdtEntry } from '../lib/ndtInspection'
import { formatDepthMeters } from '../lib/units'

/** Local-storage namespace for the dismissible cautions shown on each daily sheet. */
const CAUTION_PAGE = 'daily-cost-sheet'
import { COSTING_SET_ITEM_KIND_LABEL, type CostingSet, type CostingSetGroup } from '../lib/costingSets'
import type { Template } from '../lib/recordTemplates'
import { formatWatDateTime } from '../lib/time'
import { formatBusinessDecimal } from '../lib/precision'

/** Where each dialog kind lives inside the save payload. */
type LineGroupKey = 'services' | 'consumables' | 'tangibles' | 'other_expenses'
const GROUP_KEY: Record<DailyCostLineKind, LineGroupKey> = {
  service: 'services', consumable: 'consumables', tangible: 'tangibles', other: 'other_expenses',
}
/** The dialog kind that edits a line of each payload group. */
const KIND_OF_GROUP: Record<EntryCheckGroup, DailyCostLineKind> = {
  services: 'service', consumables: 'consumable', tangibles: 'tangible', other_expenses: 'other',
}

type GridLine = {
  id: string; lineIndex: number; item: string; costItems: string; activity: string; section: string; actualDepth: string; subActivity: string
  /** Costed against an unplanned section (outside the AFE): highlighted in the grid. */
  unplanned: boolean
  vendor: string; quantity: string; quantityUnit: string; rate: string; currency: string
  amount: string; standardAmount: string; usdAmount: string; source: string; budget: string; overrideReason: string; remarks: string
}
type StatusAction = 'submit' | 'reopen'
type LineDelete = { kind: DailyCostLineKind; indices: number[]; label: string } | null

function StatCard({ label, value, hint, tone }: { label: string; value: React.ReactNode; hint: string; tone?: 'good' | 'bad' }) {
  return <Paper variant="outlined" sx={{ p: 1.8, borderRadius: 1.5, minWidth: 0 }}>
    <Typography color="text.secondary" fontSize={10} fontWeight={800} letterSpacing={.7} textTransform="uppercase">{label}</Typography>
    <Typography fontWeight={800} fontSize={21} mt={.6} sx={{ color: tone === 'good' ? 'success.main' : tone === 'bad' ? 'error.main' : 'text.primary', overflowWrap: 'anywhere' }}>{value}</Typography>
    <Typography color="text.secondary" fontSize={10.8} mt={.3}>{hint}</Typography>
  </Paper>
}

function amountForRate(rate: string, quantity: string, unit: string, basis?: string, category?: string): string {
  const billableQuantity = basis === 'Day Rate' && category && DAILY_ONE_TIME_CATEGORIES.includes(category as typeof DAILY_ONE_TIME_CATEGORIES[number])
    ? 1
    : Number(quantity) / (basis === 'Day Rate' && unit === 'hours' ? 24 : 1)
  const amount = Number(rate) * billableQuantity
  return Number.isFinite(amount) ? amount.toFixed(3) : '—'
}

export default function DailyCostSheet() {
  const { print, printSheet } = useCostPrint()
  const [printOpen, setPrintOpen] = useState(false)
  const [printBusy, setPrintBusy] = useState(false)
  const [printError, setPrintError] = useState('')
  // Report viewer: the saved daily report, before submission or printing.
  const [viewing, setViewing] = useState(false)
  const [viewReport, setViewReport] = useState<CostPrintReport | null>(null)
  const [viewError, setViewError] = useState('')
  const { entryId = '' } = useParams()
  const { can } = useAuth()
  const canReadCostingSets = can('costing-sets:read')
  const [day, setDay] = useState<DailyCostDay | null>(null)
  const [unplannedSections, setUnplannedSections] = useState<DailyCostUnplannedSection[]>([])
  // Well progress milestones (spud / progress completion) for this sheet's AFE scope.
  const [progress, setProgress] = useState<WellProgressScope | null>(null)
  const [progressDirty, setProgressDirty] = useState(false)
  const progressSaveRef = useRef<(() => Promise<boolean>) | null>(null)
  const [baseline, setBaseline] = useState<DailyCostBaseline | null>(null)
  const [reference, setReference] = useState<DailyCostReference | null>(null)
  const [referenceBusy, setReferenceBusy] = useState(false)
  const [referenceError, setReferenceError] = useState('')
  const referenceRequest = useRef<AbortController | null>(null)
  const [worksheetView, setWorksheetView] = useState({ entryId: '', bucket: '' })
  const [worksheetChoice, setWorksheetChoice] = useState('')
  const [allocationChoice, setAllocationChoice] = useState('')
  const [worksheetRows, setWorksheetRows] = useState<{ day: DailyCostDay; rows: DailyCostWorksheet[] } | null>(null)
  const [worksheetError, setWorksheetError] = useState('')
  const worksheetRequest = useRef<AbortController | null>(null)
  const [worksheetBusy, setWorksheetBusy] = useState(false)
  const [payload, setPayload] = useState<DailyCostSavePayload>({
    remarks: '', lead_lag_kind: '', lead_lag_days: null,
    services: [], consumables: [], tangibles: [], other_expenses: [],
  })
  const [preview, setPreview] = useState<DailyCostPreview | null>(null)
  // Entry checks: values that look mistyped. `savedChecks` describes the saved
  // sheet; `unsavedChecks` keeps the last preview's findings on screen while
  // the next preview is calculated, so the panel does not jump on every edit.
  const [savedChecks, setSavedChecks] = useState<EntryChecksResult | null>(null)
  const [savedChecksLoading, setSavedChecksLoading] = useState(false)
  const [savedChecksError, setSavedChecksError] = useState('')
  const [checksRetry, setChecksRetry] = useState(0)
  const [unsavedChecks, setUnsavedChecks] = useState<EntryCheck[] | null>(null)
  // A finding addresses lines by position, so it may only be acted on while the
  // sheet is exactly the one it was made for: the saved sheet (`day`) it was
  // read from, or the unsaved payload the preview priced.
  const [savedChecksDay, setSavedChecksDay] = useState<DailyCostDay | null>(null)
  const [previewedPayload, setPreviewedPayload] = useState<DailyCostSavePayload | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [previewError, setPreviewError] = useState('')
  const [previewRetry, setPreviewRetry] = useState(0)
  const [previewing, setPreviewing] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState('')
  const [notice, setNotice] = useState('')
  const [rateRefreshWarning, setRateRefreshWarning] = useState('')
  const [lineEditor, setLineEditor] = useState<{ kind: DailyCostLineKind; index: number | null } | null>(null)
  const [lineDelete, setLineDelete] = useState<LineDelete>(null)
  const [statusAction, setStatusAction] = useState<StatusAction | null>(null)
  const [statusRemarks, setStatusRemarks] = useState('')
  const [statusBusy, setStatusBusy] = useState(false)
  const [statusError, setStatusError] = useState('')
  const [dateDialogOpen, setDateDialogOpen] = useState(false)
  const [sheetDate, setSheetDate] = useState('')
  const [dateBusy, setDateBusy] = useState(false)
  const [dateError, setDateError] = useState('')
  const [importOpen, setImportOpen] = useState(false)
  const [importBusy, setImportBusy] = useState(false)
  const [importRows, setImportRows] = useState<ImportRow[]>([])
  const [importFileName, setImportFileName] = useState('')
  const [importErrors, setImportErrors] = useState<string[]>([])
  const [importError, setImportError] = useState('')
  const [previousDay, setPreviousDay] = useState<DailyCostDay | null>(null)
  const [previousBusy, setPreviousBusy] = useState(false)
  const [previousError, setPreviousError] = useState('')
  const [copyBusy, setCopyBusy] = useState(false)
  const [costingSets, setCostingSets] = useState<CostingSet[]>([])
  const [costingSetError, setCostingSetError] = useState('')
  const [setPickerGroup, setSetPickerGroup] = useState<CostingSetGroup | null>(null)
  const [selectedCostingSetId, setSelectedCostingSetId] = useState('')
  const [templatePickerOpen, setTemplatePickerOpen] = useState(false)
  const [pendingConsumableSet, setPendingConsumableSet] = useState<CostingSet | null>(null)
  const [selectedServiceIndices, setSelectedServiceIndices] = useState<number[]>([])
  const [selectedConsumableIndices, setSelectedConsumableIndices] = useState<number[]>([])
  const [selectedTangibleIndices, setSelectedTangibleIndices] = useState<number[]>([])
  const [seedServiceIds, setSeedServiceIds] = useState<string[] | undefined>()
  const [serviceSelectionResetKey, setServiceSelectionResetKey] = useState(0)
  const [consumableSelectionResetKey, setConsumableSelectionResetKey] = useState(0)
  const [tangibleSelectionResetKey, setTangibleSelectionResetKey] = useState(0)
  const [bulkScopeOpen, setBulkScopeOpen] = useState(false)
  const [consumableBulkOpen, setConsumableBulkOpen] = useState(false)
  // "Add from set" for consumables is two steps: the usage quantities are
  // entered first, then one scope (Activity, sub activity, section, phase,
  // depth) places them all, so no line needs an individual edit afterwards.
  // The quantities survive a Cancel on the scope step; a Cancel on the
  // quantity step discards both.
  const [consumableSetQuantities, setConsumableSetQuantities] = useState<Record<string, string>>({})
  const [pendingConsumableUsage, setPendingConsumableUsage] = useState<{ rows: AdvancedSelectorSelection[]; skipped: number } | null>(null)
  const consumableUsageStagedRef = useRef(false)
  const [amendments, setAmendments] = useState<DailyCostAmendment[]>([])
  const fileInput = useRef<HTMLInputElement>(null)
  const clearServiceSelection = () => {
    setSelectedServiceIndices([])
    setServiceSelectionResetKey(value => value + 1)
  }
  const clearConsumableSelection = () => {
    setSelectedConsumableIndices([])
    setConsumableSelectionResetKey(value => value + 1)
  }
  const clearTangibleSelection = () => {
    setSelectedTangibleIndices([])
    setTangibleSelectionResetKey(value => value + 1)
  }

  const load = useCallback(async () => {
    referenceRequest.current?.abort()
    referenceRequest.current = null
    setReferenceBusy(false)
    setReferenceError('')
    setLoading(true)
    setLoadError('')
    try {
      const [dayData, savedBaseline, referenceData] = await Promise.all([
        api<DailyCostDay>(`/daily-cost/entries/${entryId}`),
        api<DailyCostBaseline>(`/daily-cost/entries/${entryId}/baseline`),
        api<DailyCostReference>('/daily-cost/reference'),
      ])
      let baselineData = savedBaseline
      setRateRefreshWarning('')
      if (can('daily-cost:update') && dayData.entry.status === 'draft') {
        try {
          baselineData = await api<DailyCostBaseline>(`/daily-cost/entries/${entryId}/refresh-service-rates`, { method: 'POST' })
        } catch (caught) {
          setRateRefreshWarning(`Current AFE service rates could not be refreshed. Historical entries are still available. ${caught instanceof Error ? caught.message : ''}`)
        }
      }
      setDay(dayData)
      setBaseline(baselineData)
      setReference(referenceData)
      setProgress(dayData.progress)
      setPayload(saveFromDay(dayData))
      setSelectedServiceIndices([])
      setSelectedConsumableIndices([])
      setSelectedTangibleIndices([])
      setServiceSelectionResetKey(value => value + 1)
      setConsumableSelectionResetKey(value => value + 1)
      setTangibleSelectionResetKey(value => value + 1)
      setPreview(null)
      setPreviewError('')
      setSaveError('')
    } catch (caught) {
      setLoadError(caught instanceof Error ? caught.message : 'The daily cost sheet could not be loaded')
    } finally {
      setLoading(false)
    }
  }, [entryId])

  useEffect(() => {
    void load()
    return () => referenceRequest.current?.abort()
  }, [load])

  const refreshReference = async () => {
    if (loading || referenceRequest.current) return
    const request = new AbortController()
    referenceRequest.current = request
    setReferenceBusy(true)
    setReferenceError('')
    const options = { signal: request.signal, cache: 'no-store' as const }
    try {
      const [updated, sets] = await Promise.allSettled([
        api<DailyCostReference>('/daily-cost/reference', options),
        canReadCostingSets ? api<CostingSet[]>('/costing-sets', options) : Promise.resolve(null),
      ])
      if (request.signal.aborted) return
      if (updated.status === 'fulfilled') {
        setReference(updated.value)
        // Re-run dated pricing without resetting either the draft or its saved comparison.
        setPreview(null)
        setPreviewRetry(value => value + 1)
      } else {
        setReferenceError(updated.reason instanceof Error ? updated.reason.message : 'Daily Cost reference choices could not be refreshed.')
      }
      if (sets.status === 'fulfilled') {
        if (sets.value) { setCostingSets(sets.value); setCostingSetError('') }
      } else {
        setCostingSetError(sets.reason instanceof Error ? sets.reason.message : 'Costing sets could not be refreshed.')
      }
    } finally {
      if (referenceRequest.current === request) {
        referenceRequest.current = null
        setReferenceBusy(false)
      }
    }
  }

  const catalogueByKey = useMemo(() => new Map(reference?.catalogue_items.map(item => [dailyCatalogueKey(item.item_kind, item.id), item])), [reference?.catalogue_items])

  useEffect(() => {
    setWorksheetChoice('')
    setAllocationChoice('')
    setWorksheetError('')
    setWorksheetBusy(false)
    return () => {
      worksheetRequest.current?.abort()
      worksheetRequest.current = null
    }
  }, [entryId, day?.entry.cost_date, day?.entry.status])

  useEffect(() => {
    let active = true
    listEntryAmendments(entryId)
      .then(rows => { if (active) setAmendments(rows) })
      .catch(() => { if (active) setAmendments([]) })
    return () => { active = false }
  }, [entryId, day?.entry.status])

  useEffect(() => {
    if (!canReadCostingSets) {
      setCostingSets([])
      setCostingSetError('')
      return
    }
    let active = true
    setCostingSetError('')
    api<CostingSet[]>('/costing-sets')
      .then(records => { if (active) setCostingSets(records) })
      .catch(caught => {
        if (active) {
          setCostingSets([])
          setCostingSetError(caught instanceof Error ? caught.message : 'Costing sets could not be loaded')
        }
      })
    return () => { active = false }
  }, [canReadCostingSets])

  const selectedServiceLines = useMemo(
    () => selectedServiceIndices.flatMap(index => {
      const line = payload.services[index]
      return line ? [{ index, line }] : []
    }),
    [selectedServiceIndices, payload.services],
  )
  const selectedConsumableLines = useMemo(
    () => selectedConsumableIndices.flatMap(index => payload.consumables[index] ? [payload.consumables[index]] : []),
    [selectedConsumableIndices, payload.consumables],
  )
  // Where the placement step starts: the last consumable line's Activity, sub
  // activity and scope, else the first Planned Activity's sub activity and the
  // first section — so the usual case is one click. Depth is never pre-filled
  // for new lines: a stale depth from another section must not be placed by
  // accident.
  const consumableScopeInitial = useMemo<ConsumableScopeInitial | null>(() => {
    if (!day || !baseline || !reference) return null
    const sheetScope = reference.afes.find(item => item.id === day.entry.afe_id)?.configuration_scope ?? 'drilling'
    const last = payload.consumables[payload.consumables.length - 1]
    const preferredActivityId = last?.activity_id
      ?? payload.services[0]?.activity_id
      ?? reference.activities.find(item => deriveClassification(item) === 'Planned')?.id
      ?? reference.activities[0]?.id
      ?? ''
    const subActivity = reference.sub_activities.find(item => item.id === last?.sub_activity_id && item.activity_id === preferredActivityId)
      ?? reference.sub_activities.find(item => item.well_id === day.entry.well_id && (item.scope ?? 'drilling') === sheetScope && item.activity_id === preferredActivityId)
      ?? null
    const section = last
      ? baseline.sections.find(item => last.section_instance_id && item.instance_id === last.section_instance_id)
        ?? baseline.sections.find(item => !item.instance_id && item.hole_section_id === last.hole_section_id)
      : baseline.sections[0]
    const phaseId = section ? (last ? last.phase_id : section.phases[0]?.phase_id) ?? null : null
    return { activity_id: preferredActivityId, sub_activity_id: subActivity?.id ?? null,
      hole_section_id: section?.hole_section_id, section_instance_id: section?.instance_id, phase_id: phaseId }
  }, [day, baseline, reference, payload.consumables, payload.services])
  const originalPayload = useMemo(() => day ? saveFromDay(day) : null, [day])
  // Live unplanned sections of this sheet's well and scope: the Hole section choice offers them.
  const sheetWellId = day?.entry.well_id ?? ''
  const sheetScopeKey: 'drilling' | 'completion' = reference?.afes.find(item => item.id === day?.entry.afe_id)?.configuration_scope ?? 'drilling'
  useEffect(() => {
    if (!sheetWellId) { setUnplannedSections([]); return }
    void api<DailyCostUnplannedSection[]>(`/daily-cost/unplanned-sections?well_id=${encodeURIComponent(sheetWellId)}&scope=${sheetScopeKey}`)
      .then(rows => setUnplannedSections(rows.filter(row => !row.is_deleted)))
      .catch(() => setUnplannedSections([]))
  }, [sheetWellId, sheetScopeKey])
  const dirty = Boolean(originalPayload && JSON.stringify(payload) !== JSON.stringify(originalPayload))
  const editable = Boolean(day && day.entry.status === 'draft' && can('daily-cost:update'))
  // Capability fields are absent on older APIs whose draft GET could materialize
  // transient path ids and whose POST did not check dated coverage.
  const supportsWorksheetActions = Array.isArray(day?.worksheet_paths) && typeof day?.can_open_common_worksheet === 'boolean'
  const worksheets = worksheetRows && worksheetRows.day === day ? worksheetRows.rows : day?.worksheets ?? []
  const activeWorksheet = worksheetView.entryId === entryId ? worksheets.find(row => row.bucket_key === worksheetView.bucket) : undefined
  const unassignedView = worksheetView.entryId === entryId && worksheetView.bucket === 'unassigned'
  const scopedView = Boolean(activeWorksheet || unassignedView)
  const eligiblePaths = (day?.worksheet_paths ?? []).filter(path => path.well_id === day?.entry.well_id)
  const openPathOptions = eligiblePaths.filter(path => !worksheets.some(row => row.path_id === path.id))
  const commonWorksheet = worksheets.find(row => row.is_common)
  const canOpenCommon = Boolean(day?.can_open_common_worksheet && !commonWorksheet)
  const supportsCommonAllocations = supportsWorksheetActions && Boolean(commonWorksheet?.distributed_amount)
  const canEditAllocations = supportsCommonAllocations && editable
  const eligibleTargets = worksheets.filter(row => !row.is_common && eligiblePaths.some(path => path.id === row.path_id))
  // Use the sheet snapshot for rules, not the independent worksheet refresh. Its
  // revision remains the basis of all unsaved edits, including allocation changes.
  const savedAllocations = savedCommonAllocations(day?.worksheets ?? [])
  const allocations = payload.common_allocations ?? savedAllocations
  const allocationTargets = eligibleTargets.filter(row => !allocations.some(rule => rule.worksheet_id === row.id))
  const allocationValidation = validateCommonAllocations(allocations, new Set(eligibleTargets.map(row => row.id)), savedAllocations)
  const allocationBlocked = payload.common_allocations !== undefined && (!canEditAllocations || !allocationValidation.valid)
  const updateAllocations = (rows: DailyCostCommonAllocation[]) => {
    const matchesSaved = rows.length === savedAllocations.length && savedAllocations.every(saved =>
      rows.some(row => saved.worksheet_id === row.worksheet_id && saved.percent === row.percent))
    setPayload(current => ({ ...current, common_allocations: matchesSaved ? undefined : rows }))
  }
  const scopedPathId = activeWorksheet?.path_id
  const editorBaseline = useMemo(() => {
    if (!baseline || !scopedPathId || !day || lineEditor?.index !== null) return baseline
    const well = reference?.wells.find(item => item.id === day.entry.well_id)
    const pathByOccurrence = new Map(well?.sections.map(section => [section.instance_id, section]))
    return { ...baseline, sections: baseline.sections.flatMap(section => {
      const occurrence = section.instance_id ? pathByOccurrence.get(section.instance_id) : undefined
      return occurrence?.path_id === scopedPathId ? [{ ...section, wb_code: occurrence.wb_code, path_id: occurrence.path_id }] : []
    }) }
  }, [baseline, scopedPathId, day, reference?.wells, lineEditor?.index])

  const selectWorksheet = (bucket: string) => {
    clearServiceSelection()
    clearConsumableSelection()
    clearTangibleSelection()
    setWorksheetView({ entryId, bucket })
  }

  const requestWorksheets = async (target?: string) => {
    if (!day || day.entry.id !== entryId || !supportsWorksheetActions || !can('daily-cost:read') || worksheetRequest.current) return
    if (target && (!editable || saving || dateBusy || statusBusy || (target === 'common' ? !canOpenCommon : !openPathOptions.some(path => path.id === target)))) return
    const request = new AbortController()
    worksheetRequest.current = request
    setWorksheetBusy(true)
    setWorksheetError('')
    const url = `/daily-cost/entries/${entryId}/worksheets`
    const options = { signal: request.signal, cache: 'no-store' as const }
    try {
      const rows = await api<DailyCostWorksheet[]>(url, target ? {
        ...options, method: 'POST', body: body(target === 'common' ? { common: true } : { path_id: target }),
      } : options)
      if (request.signal.aborted) return
      setWorksheetRows({ day, rows })
      if (target) {
        setWorksheetChoice('')
        if (rows.some(row => row.bucket_key === target)) selectWorksheet(target)
      }
    } catch (caught) {
      if (request.signal.aborted) return
      setWorksheetError(caught instanceof Error ? caught.message : 'Worksheet request failed.')
      // A write may have committed before the response failed. Read first; never replay POST.
      if (target) {
        try {
          const rows = await api<DailyCostWorksheet[]>(url, { ...options, silent: true })
          if (!request.signal.aborted) {
            setWorksheetRows({ day, rows })
            if (rows.some(row => row.bucket_key === target)) setWorksheetChoice('')
          }
        } catch {
          if (!request.signal.aborted) setWorksheetError(current => `${current} Refresh worksheets before trying to open it again.`)
        }
      }
    } finally {
      if (worksheetRequest.current === request) {
        worksheetRequest.current = null
        setWorksheetBusy(false)
      }
    }
  }
  // Lead / lag is saved with the sheet, so it is validated with it.
  const leadLagInvalid = Boolean(payload.lead_lag_kind) && !validLeadLagDays(payload.lead_lag_kind, payload.lead_lag_days)
  const hasPreviewForEdits = Boolean(preview && dirty && previewedPayload === payload && !allocationBlocked)
  const allocationAmounts = dirty ? (hasPreviewForEdits ? preview?.worksheets : undefined) : day?.worksheets
  const commonAmounts = allocationAmounts?.find(row => row.is_common) ?? (!dirty ? commonWorksheet : undefined)
  const allocationBusy = saving || worksheetBusy || dateBusy || statusBusy
  const canAddAllocation = canEditAllocations && Boolean(day?.can_open_common_worksheet) && allocations.length < MAX_COMMON_ALLOCATION_TARGETS
  const allocationToAdd = allocationTargets.find(row => row.id === allocationChoice)
  const canExport = can('daily-cost:export')
  const saveDisabled = !editable || !hasPreviewForEdits || saving || previewing || dateBusy || worksheetBusy || Boolean(previewError) || leadLagInvalid || allocationBlocked
  const writeBody = useCallback((draft: DailyCostSavePayload, updatedAt?: string) => body({
    ...draft,
    ...(draft.common_allocations === undefined ? {} : {
      common_allocations: draft.common_allocations.map(row => {
        const units = commonAllocationUnits(row.percent)
        return { worksheet_id: row.worksheet_id, percent: units === null ? row.percent : commonAllocationPercent(units) }
      }),
    }),
    ...(supportsWorksheetActions && updatedAt ? { expected_updated_at: updatedAt } : {}),
  }), [supportsWorksheetActions])
  const retryPreview = () => { setPreviewError(''); setPreview(null); setPreviewRetry(value => value + 1) }

  useEffect(() => {
    if (!day || !dirty || !editable || loading || leadLagInvalid || allocationBlocked) {
      setPreviewing(false)
      setPreview(null)
      setPreviewError('')
      return
    }
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      setPreviewing(true)
      setPreviewError('')
      try {
         const priced = await api<DailyCostPreview>(`/daily-cost/entries/${entryId}/preview`, {
           method: 'PUT', body: writeBody(payload, day.entry.updated_at), signal: controller.signal,
         })
         if (controller.signal.aborted) return
         if (payload.common_allocations !== undefined) {
           const pricedRows = priced.worksheets ?? []
           if (!pricedRows.some(row => row.is_common && row.distributed_amount) || payload.common_allocations.some(rule =>
             !pricedRows.some(row => row.id === rule.worksheet_id && row.distributed_amount))) {
             throw new Error('The server did not return a complete Common allocation preview. Retry before saving.')
           }
         }
         setPreview(priced)
        setPreviewedPayload(payload)
      } catch (caught) {
        if (controller.signal.aborted) return
        setPreview(null)
        setPreviewError(caught instanceof Error ? caught.message : 'Daily cost preview could not be calculated')
      } finally {
        if (!controller.signal.aborted) setPreviewing(false)
      }
    }, 400)
    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [allocationBlocked, day, dirty, editable, entryId, leadLagInvalid, loading, payload, previewRetry, writeBody])

  // Entry checks of the saved sheet: read again whenever the saved sheet changes.
  useEffect(() => {
    if (!day) return
    const controller = new AbortController()
    setSavedChecksLoading(true)
    setSavedChecksError('')
    // Findings of another sheet say nothing about this one.
    setSavedChecks(current => current && current.entry_id !== entryId ? null : current)
    fetchEntryChecks(entryId, controller.signal)
      .then(result => {
        if (controller.signal.aborted) return
        setSavedChecks(result)
        setSavedChecksDay(day)
      })
      .catch(caught => {
        if (!controller.signal.aborted) setSavedChecksError(caught instanceof Error ? caught.message : 'Try again in a moment.')
      })
      .finally(() => { if (!controller.signal.aborted) setSavedChecksLoading(false) })
    return () => controller.abort()
  }, [day, entryId, checksRetry])

  useEffect(() => {
    if (!dirty) setUnsavedChecks(null)
    else if (preview) setUnsavedChecks(preview.entry_checks ?? [])
  }, [dirty, preview])

  useEffect(() => {
    if (!dirty) return
    const handler = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = '' }
    window.addEventListener('beforeunload', handler)
    return () => window.removeEventListener('beforeunload', handler)
  }, [dirty])

  // Page-level unsaved-changes guard (convention 15): navigation, back and tab
  // close first offer to save this sheet — including unsaved progress dates.
  // The beforeunload handler above stays for the raw reload case.
  const leaveGuard = useUnsavedChangesGuard({
    when: dirty || progressDirty,
    onSave: async () => {
      if (progressDirty && !(await (progressSaveRef.current?.() ?? true))) return false
       if (dirty) {
         if (saveDisabled) {
           setSaveError('Review the current sheet preview and resolve any validation errors before saving.')
           return false
         }
         return save()
       }
      return true
    },
    title: 'Leave without saving?',
    message: 'This daily cost sheet has unsaved changes. Save your edits before leaving, or discard them deliberately.',
  })

  const addOrEditLine = (lineOrLines: EditableDailyCostLine | EditableDailyCostLine[]) => {
    if (!lineEditor) return
    const group = GROUP_KEY[lineEditor.kind]
    const index = lineEditor.index
    // Safety net: tangible lines must never carry `unplanned_section_id` — the
    // backend contract forbids the field on them (even as null) and the sheet
    // save would fail with a 422.
    const linesToAdd = (Array.isArray(lineOrLines) ? lineOrLines : [lineOrLines]).map(line => {
      const placed = index === null && supportsWorksheetActions && activeWorksheet ? { ...line, worksheet_id: activeWorksheet.id } : line
      if (group !== 'tangibles' || !('unplanned_section_id' in placed)) return placed
      const copy: Record<string, unknown> = { ...placed }
      delete copy.unplanned_section_id
      return copy as EditableDailyCostLine
    })
    setPayload(current => {
      const rows = [...current[group]] as EditableDailyCostLine[]
      if (index === null) {
        rows.push(...linesToAdd)
      } else {
        rows.splice(index, 1, ...linesToAdd)
      }
      return { ...current, [group]: rows }
    })
    if (group === 'services') clearServiceSelection()
    if (group === 'consumables') clearConsumableSelection()
    if (group === 'tangibles') clearTangibleSelection()
    setPreview(null)
    setLineEditor(null)
    setSeedServiceIds(undefined)
    setNotice(group === 'other_expenses'
      ? 'Other expense updated. The AFE remaining balance is being recalculated with the deduction; save to commit the change.'
      : `${linesToAdd.length > 1 ? `${linesToAdd.length} lines` : 'Line'} updated. Preview and AFE remaining balance are recalculating; save to commit the change.`)
  }

  const removeLine = () => {
    if (!lineDelete) return
    const group = GROUP_KEY[lineDelete.kind]
    const removed = new Set(lineDelete.indices)
    setPayload(current => ({ ...current, [group]: current[group].filter((_row, rowIndex) => !removed.has(rowIndex)) }))
    if (group === 'services') clearServiceSelection()
    if (group === 'consumables') clearConsumableSelection()
    if (group === 'tangibles') clearTangibleSelection()
    setPreview(null)
    setLineDelete(null)
    setNotice(`${removed.size} line${removed.size === 1 ? '' : 's'} removed from the draft. Save to commit the change.`)
  }

  const applyBulkServiceScope = (updates: { index: number; line: DailyCostServiceInput; lines?: DailyCostServiceInput[] }[]) => {
    const updateByIndex = new Map(updates.map(item => [item.index, item.lines ?? [item.line]]))
    setPayload(current => ({
      ...current,
      services: current.services.flatMap((line, index) => updateByIndex.get(index) ?? [line]),
    }))
    clearServiceSelection()
    setBulkScopeOpen(false)
    setPreview(null)
    setPreviewError('')
    setNotice(`${updates.length} service line${updates.length === 1 ? '' : 's'} updated in the draft. Preview will validate the changes; save to commit them.`)
  }

  const save = async (): Promise<boolean> => {
    if (!day || saveDisabled) return false
    setSaving(true)
    setSaveError('')
    setNotice('')
    try {
      const updated = await api<DailyCostDay>(`/daily-cost/entries/${entryId}`, {
        method: 'PUT', body: writeBody(previewedPayload === payload && preview ? {
          ...payload,
          consumables: payload.consumables.map((line, index) => line.item_kind === 'mud_chemical'
            ? { ...line, expected_mud_revision: preview.consumables[index]?.rate_revision_number }
            : line),
        } : payload, day.entry.updated_at),
      })
      // The preview priced exactly what was saved, so its findings stand until
      // the saved sheet's own checks arrive a moment later.
      const justChecked = previewedPayload === payload ? preview?.entry_checks : undefined
      if (justChecked) {
        const counts = entryCheckCounts(justChecked)
        setSavedChecks(current => current ? {
          ...current, checks: justChecked, open_warnings: counts.warnings, open_notices: counts.notices, reviewed: counts.reviewed,
        } : current)
        setSavedChecksDay(updated)
      }
      setDay(updated)
      setProgress(current => updated.progress ?? current)
      setPayload(saveFromDay(updated))
      clearServiceSelection()
      clearConsumableSelection()
      clearTangibleSelection()
      setPreview(null)
      setNotice('Daily cost sheet saved. Actual-to-date and remaining AFE balance have been refreshed.')
      return true
    } catch (caught) {
      setSaveError(caught instanceof Error ? caught.message : 'The daily cost sheet could not be saved')
      return false
    } finally {
      setSaving(false)
    }
  }

  const openDateDialog = () => {
    if (!day) return
    setSheetDate(day.entry.cost_date)
    setDateError('')
    setDateDialogOpen(true)
  }

  const changeSheetDate = async () => {
    if (!day || !editable || dateBusy || !sheetDate || sheetDate === day.entry.cost_date) return
    const previousDate = day.entry.cost_date
    setDateBusy(true)
    setDateError('')
    try {
      const updated = await api<DailyCostDay>(`/daily-cost/entries/${entryId}/date`, {
        method: 'PATCH', body: body({ cost_date: sheetDate }),
      })
      // Keep the in-progress cost payload untouched: a date correction must not
      // discard unsaved line edits. The preview recalculates from the new date.
      setDay(updated)
      setProgress(updated.progress)
      setPreview(null)
      setPreviewError('')
      setDateDialogOpen(false)
      setNotice(`Sheet date changed from ${displayDate(previousDate)} to ${displayDate(updated.entry.cost_date)}. Costs and locked rates were kept${dirty ? '; your unsaved cost edits are still here' : ''}.`)
    } catch (caught) {
      setDateError(caught instanceof Error ? caught.message : 'The sheet date could not be changed')
    } finally {
      setDateBusy(false)
    }
  }

  // Drill days repeat the same crew, service and consumable pattern, so the
  // previous well-day sheet is offered as a starting point for today's entry.
  const loadPreviousDay = useCallback(async () => {
    if (!day) return
    setPreviousBusy(true)
    setPreviousError('')
    try {
      const candidates = await api<{ id: string; cost_date: string; daily_cost_code: string }[]>(
        `/daily-cost/entries${entryQuery({ afe_id: day.entry.afe_id, to: day.entry.cost_date })}`,
      )
      const previous = candidates
        .filter(item => item.cost_date < day.entry.cost_date)
        .sort((left, right) => right.cost_date.localeCompare(left.cost_date))[0]
      if (!previous) {
        setPreviousDay(null)
        setPreviousError('No earlier daily sheet exists for this AFE yet. Enter today\u2019s actuals from scratch.')
        return
      }
      setPreviousDay(await api<DailyCostDay>(`/daily-cost/entries/${previous.id}`))
    } catch (caught) {
      setPreviousDay(null)
      setPreviousError(caught instanceof Error ? caught.message : 'The previous daily sheet could not be loaded')
    } finally {
      setPreviousBusy(false)
    }
  }, [day])

  useEffect(() => { void loadPreviousDay() }, [loadPreviousDay])

  const copyPreviousDay = async (mode: 'replace' | 'append') => {
    if (!previousDay || scopedView || (mode === 'replace' && dirty)) return
    setCopyBusy(true)
    setNotice('')
    try {
      const source = saveFromDay(previousDay)
      const copyList = <T extends { id?: string | null; worksheet_id?: string | null }>(rows: T[]) => rows.map(line => ({ ...line, id: null, worksheet_id: null }))
      const copied = {
        services: copyList(source.services),
        consumables: copyList(source.consumables).map(line => ({ ...line, ...DAILY_CATALOGUE_AUTO_PRICE })),
        tangibles: copyList(source.tangibles).map(line => ({ ...line, ...DAILY_CATALOGUE_AUTO_PRICE })),
        other_expenses: copyList(source.other_expenses),
      }
      setPayload(current => ({
        ...current,
        services: mode === 'replace' ? copied.services : [...current.services, ...copied.services],
        consumables: mode === 'replace' ? copied.consumables : [...current.consumables, ...copied.consumables],
        tangibles: mode === 'replace' ? copied.tangibles : [...current.tangibles, ...copied.tangibles],
        other_expenses: mode === 'replace' ? copied.other_expenses : [...current.other_expenses, ...copied.other_expenses],
      }))
      setPreview(null)
      const count = source.services.length + source.consumables.length + source.tangibles.length
        + source.other_expenses.length
      setNotice(count
        ? `${count} line${count === 1 ? '' : 's'} copied from ${previousDay.entry.daily_cost_code} (${displayDate(previousDay.entry.cost_date)}). Review quantities, dates and rates before saving.`
        : `${previousDay.entry.daily_cost_code} has no lines to copy.`)
    } finally {
      setCopyBusy(false)
    }
  }

  /**
   * Fill this day from a saved daily sheet template.
   *
   * A template carries the lines a rig repeats — the services it always runs and
   * the consumables it always uses — not the amounts of the day. Quantities come
   * from the template as a starting point; prices come from the sheet's pricing rules for the cost date, never from the template. Every line stays editable, and
   * nothing is saved until the user saves the sheet.
   */
  const applyDayTemplate = (template: Template) => {
    setTemplatePickerOpen(false)
    if (!day || !reference || !baseline) return
    const sheetScope = reference.afes.find(item => item.id === day.entry.afe_id)?.configuration_scope ?? 'drilling'
    const preferredActivityId = payload.services[0]?.activity_id
      ?? reference.activities.find(item => deriveClassification(item) === 'Planned')?.id
      ?? reference.activities[0]?.id
      ?? ''
    const subActivity = reference.sub_activities.find(item =>
      item.well_id === day.entry.well_id
      && (item.scope ?? 'drilling') === sheetScope
      && item.activity_id === preferredActivityId,
    )
    const activity = reference.activities.find(item => item.id === preferredActivityId)
    const fallbackSection = baseline.sections.length === 1 ? baseline.sections[0] : undefined
    const scopeSection = (code: string) => {
      if (!code) return fallbackSection
      const matches = baseline.sections.filter(section => section.section_code.toUpperCase() === code.toUpperCase())
      return matches.length === 1 ? matches[0] : undefined
    }
    const sectionPhase = (section: DailyCostBaseline['sections'][number], phaseCode: string) =>
      section.phases.find(phase => phase.phase_code.toUpperCase() === phaseCode.toUpperCase())?.phase_id ?? null

    let skipped = 0
    const next = { ...payload, services: [...payload.services], consumables: [...payload.consumables], tangibles: [...payload.tangibles] }
    let added = 0

    if (!activity || !subActivity) {
      setSaveError('This sheet has no sub activity to charge lines to. Add a well sub activity first.')
      return
    }

    // Services the AFE actually carries a current rate for can be added directly.
    const rateFor = (serviceId: string) => baseline.service_rates.find(rate =>
      rate.service_id === serviceId && rate.is_current !== false)

    for (const line of template.services) {
      if (!line.is_available) { skipped += 1; continue }
      const rate = rateFor(line.service_id)
      if (!rate) { skipped += 1; continue }
      const section = scopeSection(line.section_code)
      if (!section) { skipped += 1; continue }
      const phaseId = line.phase_code ? sectionPhase(section, line.phase_code) : section.phases[0]?.phase_id ?? null
      const quantity = line.charging_basis === 'Day Rate'
        ? (line.operation_days ?? '1')
        : (line.operation_days ?? '1')
      next.services.push({
        activity_id: activity.id,
        hole_section_id: section.hole_section_id,
        section_instance_id: section.instance_id ?? null,
        phase_id: phaseId,
        sub_activity_id: subActivity.id,
        vendor_id: null,
        party_name: line.remarks || subActivity.responsible_party || '',
        quantity,
        currency: (line.currency || day.entry.standard_currency).toUpperCase(),
        override_rate: null,
        override_reason: '',
        remarks: line.remarks,
        service_id: line.service_id,
        baseline_service_rate_id: rate.id ?? null,
        charging_basis: rate.charging_basis ?? line.charging_basis,
        charge_category: line.operation_rate ? 'Operation' : rate.charge_category,
        quantity_unit: line.quantity_unit,
      } as DailyCostSavePayload['services'][number])
      added += 1
    }

    for (const line of template.consumables) {
      if (!line.is_available || !line.drill_bit_id) { skipped += 1; continue }
      if (!catalogueByKey.has(dailyCatalogueKey('drill_bit', line.drill_bit_id))) { skipped += 1; continue }
      const section = scopeSection(line.section_code)
      if (!section) { skipped += 1; continue }
      next.consumables.push({
        activity_id: activity.id,
        hole_section_id: section.hole_section_id,
        section_instance_id: section.instance_id ?? null,
        phase_id: line.phase_code ? sectionPhase(section, line.phase_code) : section.phases[0]?.phase_id ?? null,
        sub_activity_id: subActivity.id,
        vendor_id: null,
        party_name: subActivity.responsible_party || '',
        quantity: line.quantity || '1',
        ...DAILY_CATALOGUE_AUTO_PRICE,
        remarks: line.remarks,
        category: line.category,
        item_kind: 'drill_bit',
        item_id: line.drill_bit_id,
      } as DailyCostSavePayload['consumables'][number])
      added += 1
    }

    for (const line of template.tangibles) {
      if (!line.is_available) { skipped += 1; continue }
       const section = fallbackSection
       if (!catalogueByKey.has(dailyCatalogueKey('tangible', line.tangible_id))) { skipped += 1; continue }
       next.tangibles.push({
         activity_id: activity.id,
         hole_section_id: section?.hole_section_id ?? null,
         section_instance_id: section?.instance_id ?? null,
         phase_id: section?.phases[0]?.phase_id ?? null,
        sub_activity_id: subActivity.id,
        vendor_id: null,
        party_name: subActivity.responsible_party || '',
        quantity: line.quantity || '1',
        ...DAILY_CATALOGUE_AUTO_PRICE,
        remarks: line.remarks,
        tangible_id: line.tangible_id,
      } as DailyCostSavePayload['tangibles'][number])
      added += 1
    }

    if (added) {
      setPayload(next)
      setPreview(null)
    }
    setNotice(
      added
        ? `${added} line${added === 1 ? '' : 's'} added from “${template.name}”. Review the template quantities and dated pricing preview, then save the sheet.`
         : `No line from “${template.name}” is available in the current catalogue, AFE rates or section scope.`,
    )
    if (skipped) {
      setSaveError(`${skipped} template line${skipped === 1 ? '' : 's'} could not be placed in this day: they are not available or have no current AFE rate.`)
    }
    void api(`/record-templates/${template.id}/apply`, { method: 'POST', silent: true }).catch(() => undefined)
  }

  const completeStatusAction = async () => {
    if (!day || !statusAction) return
    if (statusAction === 'reopen' && statusRemarks.trim().length < 3) {
      setStatusError('Give a reason of at least 3 characters for reopening this sheet.')
      return
    }
    setStatusBusy(true)
    setStatusError('')
    try {
      const updated = await api<DailyCostDay>(`/daily-cost/entries/${entryId}/${statusAction}`, {
        method: 'POST', body: body({ remarks: statusRemarks.trim() }),
      })
      setDay(updated)
      setPayload(saveFromDay(updated))
      setPreview(null)
      setStatusAction(null)
      setStatusRemarks('')
      setNotice(statusAction === 'submit' ? 'Daily cost sheet submitted and locked for editing.' : 'Daily cost sheet reopened as Draft.')
    } catch (caught) {
      setStatusError(caught instanceof Error ? caught.message : `Could not ${statusAction} this sheet`)
    } finally {
      setStatusBusy(false)
    }
  }

  const readImportFile = async (file?: File) => {
    if (!file) return
    setImportError('')
    setImportErrors([])
    try {
      const parsed = await parseImportFile(file)
      if (!parsed.rows.length) throw new Error('This file contains no data rows.')
      setImportFileName(file.name)
      setImportRows(parsed.rows)
    } catch (caught) {
      setImportRows([])
      setImportFileName('')
      setImportError(caught instanceof Error ? caught.message : 'This file could not be read')
    }
  }

  const importDailyCosts = async () => {
    if (!importRows.length) return
    setImportBusy(true)
    setImportError('')
    setImportErrors([])
    try {
      const result = await api<DailyCostImportResult>(`/daily-cost/entries/${entryId}/import`, {
        method: 'POST', body: body({ rows: importRows }),
      })
      if (!result.success) {
        setImportErrors(result.errors)
        return
      }
      setImportOpen(false)
      setImportRows([])
      setImportFileName('')
      await load()
      setNotice(`${result.imported_count} line${result.imported_count === 1 ? '' : 's'} imported and validated. Existing lines were retained.`)
    } catch (caught) {
      setImportError(caught instanceof Error ? caught.message : 'Import could not be completed')
    } finally {
      setImportBusy(false)
    }
  }

  const recordExport = async (format: 'csv' | 'xlsx' | 'pdf', recordCount: number) => {
    await api('/daily-cost/export-audit', { method: 'POST', body: body({
      module: 'day-sheet', format, record_count: recordCount, include_deleted: false,
    }) })
  }

  const matchingSetChoices = costingSets.filter(set => set.item_group === setPickerGroup)
  const selectedCostingSet = matchingSetChoices.find(set => set.id === selectedCostingSetId)
  const availableSetMembers = selectedCostingSet?.items.filter(item => item.is_available) ?? []
  const openCostingSet = (group: CostingSetGroup) => {
    setSelectedCostingSetId(costingSets.find(set => set.item_group === group && set.items.some(item => item.is_available))?.id ?? '')
    setSetPickerGroup(group)
  }

  const applyCostingSet = (costingSet: CostingSet) => {
    if (!day || !baseline || !reference) return
    if (costingSet.item_group === 'services') {
      const activeServices = new Set(reference.services.map(service => service.id))
      const members = costingSet.items.filter(item => item.is_available && activeServices.has(item.item_id))
      const ids = [...new Set(members.map(item => item.item_id))]
      if (!ids.length) { setNotice('This set has no active services in the current reference choices.'); setSetPickerGroup(null); return }
      if (members.length !== costingSet.items.length) setNotice(`${costingSet.items.length - members.length} unavailable service(s) were not added from the set.`)
      setSeedServiceIds(ids)
      setLineEditor({ kind: 'service', index: null })
      setSetPickerGroup(null)
      return
    }
    if (costingSet.item_group === 'consumables') {
      setPendingConsumableSet(costingSet)
      setConsumableSetQuantities({})
      setSetPickerGroup(null)
      return
    }
    const available = costingSet.items.filter(item => item.is_available)
    let skipped = costingSet.items.length - available.length
    let addedCount = 0
    const nextTangibles = payload.tangibles.slice()
    const preferredActivityId = payload.services[0]?.activity_id
      ?? reference.activities.find(item => deriveClassification(item) === 'Planned')?.id
      ?? reference.activities[0]?.id
      ?? ''
    const sheetScope = reference.afes.find(item => item.id === day.entry.afe_id)?.configuration_scope ?? 'drilling'
    const activity = reference.activities.find(item => item.id === preferredActivityId)
    const subActivity = reference.sub_activities.find(item =>
      item.well_id === day.entry.well_id && (item.scope ?? 'drilling') === sheetScope && item.activity_id === preferredActivityId,
    )
    const defaultSection = baseline.sections[0]
    const defaultPhase = defaultSection?.phases[0]
    const duplicateCatalogueItems = new Set(nextTangibles.map(line => `tangible:${line.tangible_id}:${line.activity_id}:${line.sub_activity_id ?? ''}`))

    if (!activity || !subActivity) {
      skipped += available.length
    } else if (deriveClassification(activity) !== 'Planned' && !subActivity.responsible_party.trim()) {
      skipped += available.length
    } else {
      for (const item of available) {
        const catalogueItem = catalogueByKey.get(dailyCatalogueKey('tangible', item.item_id))
        const duplicateKey = `tangible:${item.item_id}:${activity.id}:${subActivity.id}`
        if (!catalogueItem || duplicateCatalogueItems.has(duplicateKey)) {
          skipped += 1
          continue
        }
        nextTangibles.push({
          id: null,
          activity_id: activity.id,
          hole_section_id: defaultSection?.hole_section_id ?? null,
          section_instance_id: defaultSection?.instance_id ?? null,
          phase_id: defaultPhase?.phase_id ?? null,
          sub_activity_id: subActivity.id,
          vendor_id: null,
          party_name: deriveClassification(activity) === 'Planned' ? 'Not Applicable' : subActivity.responsible_party,
          quantity: '1',
          ...DAILY_CATALOGUE_AUTO_PRICE,
          remarks: '',
          tangible_id: catalogueItem.id,
        })
        duplicateCatalogueItems.add(duplicateKey)
        addedCount += 1
      }
    }

    if (addedCount) {

      setPayload(current => ({
        ...current,
        tangibles: nextTangibles,
      }))
      setPreview(null)
      setPreviewError('')
      setNotice(`${addedCount} line${addedCount === 1 ? '' : 's'} added from “${costingSet.name}”.${skipped ? ` ${skipped} unavailable or duplicate item(s) skipped.` : ''} Review the dated pricing preview, then save.`)
    } else {
      setNotice(`No lines were added from “${costingSet.name}”. ${skipped} item(s) were unavailable, duplicated or could not be placed under the current Activity and well sub activity.`)
    }
    setSetPickerGroup(null)
  }

  const consumableSetItems = useMemo<AdvancedSelectorItem[]>(() => {
    if (!pendingConsumableSet) return []
    const seen = new Set<string>()
    return pendingConsumableSet.items.flatMap(member => {
      if (!member.is_available || member.item_kind === 'service' || member.item_kind === 'tangible') return []
      const key = dailyCatalogueKey(member.item_kind, member.item_id)
      const catalogue = catalogueByKey.get(key)
      if (!catalogue || seen.has(key)) return []
      seen.add(key)
      return [{
        id: key,
        code: catalogue.item_code,
        name: catalogue.item_name,
        description: catalogue.description,
        details: COSTING_SET_ITEM_KIND_LABEL[member.item_kind],
        uom: catalogue.uom,
        rate: '—',
      }]
    })
  }, [pendingConsumableSet, catalogueByKey])

  /**
   * Step 1 of "Add from set" for consumables: accept the usage quantities. The
   * rows are staged, not added — the scope dialog that opens next places them
   * under one Activity, sub activity and section, so no line needs an
   * individual edit afterwards. An error keeps the quantity selector open.
   */
  const stageConsumableSetUsage = (rows: AdvancedSelectorSelection[]): string | null => {
    if (!day || !baseline || !reference || !pendingConsumableSet) return 'The daily sheet is not ready.'
    const accepted: AdvancedSelectorSelection[] = []
    for (const row of rows) {
      if (!catalogueByKey.has(row.item.id)) return `${row.item.name} is no longer active in the catalogue. Review the set before placing it.`
      if (!accepted.some(item => item.item.id === row.item.id)) accepted.push(row)
    }
    const skipped = rows.length - accepted.length
    if (!accepted.length) return 'Enter usage for at least one catalogue item.'
    consumableUsageStagedRef.current = true
    setConsumableSetQuantities(Object.fromEntries(rows.map(row => [row.item.id, row.quantity])))
    setPendingConsumableUsage({ rows: accepted, skipped })
    return null
  }

  const closeConsumableSetSelector = () => {
    // Once the quantities are accepted the selector yields to the scope step
    // and the set stays chosen, so Cancel there can come back here with the
    // quantities intact; a plain Cancel discards both steps.
    if (!consumableUsageStagedRef.current) {
      setPendingConsumableSet(null)
      setConsumableSetQuantities({})
    }
    consumableUsageStagedRef.current = false
  }

  /** Step 2: the chosen scope places every staged usage row as its own line. */
  const placeConsumableSetUsage = (assignment: ConsumableScopeAssignment) => {
    const staged = pendingConsumableUsage
    if (!day || !baseline || !reference || !pendingConsumableSet || !staged) return
    const activity = reference.activities.find(item => item.id === assignment.activity_id)
    const subActivity = reference.sub_activities.find(item => item.id === assignment.sub_activity_id)
    if (!activity || !subActivity) {
      setSaveError('The selected Activity or well sub activity is no longer available. Choose the set again.')
      setPendingConsumableUsage(null)
      setPendingConsumableSet(null)
      setConsumableSetQuantities({})
      return
    }
    const classification = deriveClassification(activity)
    const partyName = classification === 'Planned' ? 'Not Applicable' : subActivity.responsible_party || ''
    const useKey = (kind: string, itemId: string, activityId: string, subId: string | null, section: string | null, phase: string | null) =>
      [kind, itemId, activityId, subId, section, phase].join(':')
    const existing = new Set(payload.consumables.map(line => useKey(line.item_kind, line.item_id, line.activity_id, line.sub_activity_id,
      line.section_instance_id ?? line.unplanned_section_id ?? line.hole_section_id, line.phase_id)))
    const selectedSection = assignment.section === 'keep' ? null : assignment.section
    const selectedPhase = assignment.phase === 'keep' ? null : assignment.phase
    const categoryByKind: Record<ConsumableKind, ConsumableCategory> = {
      mud_chemical: 'Mud Chemicals', cement_additive: 'Cement Additives', fuel: 'Fuel', drill_bit: 'Drill Bits',
    }
    const additions: DailyCostSavePayload['consumables'] = []
    let skipped = staged.skipped
    for (const row of staged.rows) {
      const [kindText, itemId] = row.item.id.split(':', 2)
      const kind = kindText as ConsumableKind
      const duplicateKey = useKey(kind, itemId, activity.id, subActivity.id, assignment.section_instance_id ?? selectedSection, selectedPhase)
      if (!catalogueByKey.has(row.item.id) || existing.has(duplicateKey)) { skipped += 1; continue }
      additions.push({
        id: null, activity_id: activity.id, sub_activity_id: subActivity.id,
         hole_section_id: selectedSection,
         section_instance_id: assignment.section_instance_id ?? null,
         unplanned_section_id: null,
         phase_id: selectedPhase,
        actual_depth: assignment.depth === 'keep' ? null : assignment.depth?.value ?? null,
        actual_depth_unit: assignment.depth && assignment.depth !== 'keep' ? assignment.depth.unit : 'm',
        vendor_id: null, party_name: partyName, quantity: row.quantity,
        ...DAILY_CATALOGUE_AUTO_PRICE, remarks: '',
        category: categoryByKind[kind], item_kind: kind, item_id: itemId,
      })
      existing.add(duplicateKey)
    }
    if (additions.length) {
      setPayload(current => ({ ...current, consumables: [...current.consumables, ...additions] }))
      setPreview(null); setPreviewError('')
    }
    const section = baseline.sections.find(item => item.hole_section_id === assignment.section)
    const scopeText = section ? `${section.section_code} · ${section.section_name}` : 'the chosen scope'
    setNotice(additions.length
      ? `${additions.length} consumable line${additions.length === 1 ? '' : 's'} added from “${pendingConsumableSet.name}” under ${activity.display_name} · ${subActivity.display_name} · ${scopeText}.${skipped ? ` ${skipped} duplicate or unavailable item(s) were skipped.` : ''} Review the dated pricing preview, then save.`
      : `No line was added from “${pendingConsumableSet.name}”: the entered items were unavailable or already on the sheet under ${activity.display_name} · ${subActivity.display_name}.`)
    setPendingConsumableUsage(null)
    setPendingConsumableSet(null)
    setConsumableSetQuantities({})
  }

  /** Bulk edit: one Activity, sub activity and (optionally) scope, depth and quantity for the ticked consumables. */
  const applyBulkConsumableScope = (assignment: ConsumableScopeAssignment) => {
    if (!reference) return
    const activity = reference.activities.find(item => item.id === assignment.activity_id)
    const subActivity = reference.sub_activities.find(item => item.id === assignment.sub_activity_id)
    const classification = deriveClassification(activity)
    const selected = new Set(selectedConsumableIndices)
    const keepSection = assignment.section === 'keep'
    setPayload(current => ({
      ...current,
      consumables: current.consumables.map((line, index) => {
        if (!selected.has(index)) return line
        return {
          ...line,
          activity_id: assignment.activity_id,
          sub_activity_id: assignment.sub_activity_id,
          hole_section_id: keepSection ? line.hole_section_id : assignment.section,
          section_instance_id: keepSection ? line.section_instance_id : assignment.section_instance_id ?? null,
          // Moving a line to an AFE section (or any section) leaves its unplanned section behind.
          unplanned_section_id: keepSection ? line.unplanned_section_id : null,
          phase_id: keepSection ? line.phase_id : assignment.phase,
          actual_depth: assignment.depth === 'keep' ? line.actual_depth : assignment.depth?.value ?? null,
          actual_depth_unit: assignment.depth && assignment.depth !== 'keep' ? assignment.depth.unit : line.actual_depth_unit,
          quantity: assignment.quantity && assignment.quantity !== 'keep' ? assignment.quantity : line.quantity,
          vendor_id: classification === 'Planned' ? null : line.vendor_id,
          party_name: classification === 'Planned' ? 'Not Applicable' : (subActivity?.responsible_party || line.party_name),
        }
      }),
    }))
    clearConsumableSelection()
    setConsumableBulkOpen(false)
    setPreview(null)
    setPreviewError('')
    setNotice(`${selected.size} consumable line${selected.size === 1 ? '' : 's'} updated in the draft. Preview will validate the changes; save to commit them.`)
  }

  if (loading && !day) return <Box py={12} display="grid" sx={{ placeItems: 'center' }}><CircularProgress/></Box>
  if (loadError || !day || !baseline || !reference) return <>
    <PageHeading eyebrow="DAILY COST MANAGEMENT / DAILY SHEET" title="Daily cost sheet" subtitle="The daily sheet could not be opened." action={<Button component={RouterLink} to="/daily-cost" startIcon={<ArrowBackRounded/>}>Back to register</Button>}/>
    <ErrorMessage message={loadError || 'This daily sheet is not available in the workspace.'}/>
  </>

  const entry = day.entry
  const standard = entry.standard_currency
  const allPreview = preview
    ? [...preview.services, ...preview.consumables, ...preview.tangibles, ...preview.other_expenses] : []
  const allSaved = [...day.services, ...day.consumables, ...day.tangibles, ...day.other_expenses]
  const savedAmount = Number(entry.total_cost)
  const workingAmount = hasPreviewForEdits ? Number(preview?.total_cost ?? savedAmount) : savedAmount
  const actualToDate = Number(day.comparison.actual_to_date) + (hasPreviewForEdits ? workingAmount - savedAmount : 0)
  // LIH Cost Register cost is never part of the sheet's lines: it is added to the
  // actual cost and subtracted from the AFE amount, so it reduces what is left.
  const lihToDate = Number(day.comparison.lih_cost_to_date ?? 0)
  const actualIncludingLih = Number(day.comparison.actual_including_lih ?? actualToDate)
  const remaining = Number(day.comparison.planned_total) - lihToDate - actualToDate
  const upaToDate = Number(day.comparison.upa_to_date) + (hasPreviewForEdits
    ? Number(preview?.upa_total ?? 0) - Number(entry.upa_total) : 0)
  const nptToDate = Number(day.comparison.npt_to_date) + (hasPreviewForEdits
    ? Number(preview?.npt_total ?? 0) - Number(entry.npt_total) : 0)
  const savedActualByBudget = new Map<string, number>()
  for (const line of allSaved) savedActualByBudget.set(line.budget_key, (savedActualByBudget.get(line.budget_key) ?? 0) + Number(line.standard_amount))
  const previewActualByBudget = new Map<string, number>()
  for (const line of allPreview) previewActualByBudget.set(line.budget_key, (previewActualByBudget.get(line.budget_key) ?? 0) + Number(line.standard_amount))
  const comparisonRows: DailyCostComparisonLine[] = day.comparison.budget_lines.map(line => {
    // The Tangibles lump-sum total row carries no lines of its own: it is
    // recomputed from its detail rows after the preview's new lines are merged.
    if (line.is_group_total) return { ...line }
    const delta = hasPreviewForEdits
      ? (previewActualByBudget.get(line.budget_key) ?? 0) - (savedActualByBudget.get(line.budget_key) ?? 0) : 0
    const actual = Number(line.actual_to_date) + delta
    return { ...line, actual_to_date: actual.toFixed(3), balance: (Number(line.planned) - actual).toFixed(3) }
  })
  if (hasPreviewForEdits && preview) {
    const knownKeys = new Set(comparisonRows.map(line => line.budget_key))
    for (const [group, lines] of [
      ['Services', preview.services], ['Consumables', preview.consumables], ['Tangibles', preview.tangibles],
      ['Other Expenses', preview.other_expenses],
    ] as const) {
      const added = new Map<string, { code: string; name: string; amount: number }>()
      for (const line of lines) {
        if (knownKeys.has(line.budget_key)) continue
        const previous = added.get(line.budget_key) ?? { code: '', name: '', amount: 0 }
        if ('service_code' in line) { previous.code = line.service_code; previous.name = line.service_name }
        else if ('item_code' in line) { previous.code = line.item_code; previous.name = line.item_name }
        else if ('expense_type' in line) { previous.code = line.expense_type; previous.name = line.expense_type_label }
        else { previous.code = line.tangible_code; previous.name = line.tangible_name }
        previous.amount += Number(line.standard_amount)
        added.set(line.budget_key, previous)
      }
      for (const [budgetKey, item] of added) {
        knownKeys.add(budgetKey)
        comparisonRows.push({
          budget_key: budgetKey, cost_group: group, budget_kind: budgetKey.split(':')[0],
          item_code: item.code, item_name: item.name, planned: '0.00',
          actual_to_date: item.amount.toFixed(3), balance: (-item.amount).toFixed(3), is_planned: false,
          is_group_detail: group === 'Tangibles',
        })
      }
    }
    // The Tangibles lump-sum total is the sum of its detail rows, including the
    // lines the preview just added.
    const tangibleTotal = comparisonRows.find(line => line.is_group_total)
    if (tangibleTotal) {
      const tangibleActual = comparisonRows
        .filter(line => line.cost_group === 'Tangibles' && !line.is_group_total)
        .reduce((sum, line) => sum + Number(line.actual_to_date), 0)
      tangibleTotal.actual_to_date = tangibleActual.toFixed(3)
      tangibleTotal.balance = (Number(tangibleTotal.planned) - tangibleActual).toFixed(3)
    }
  }

  // Other expenses are their own group: they are part of the day's cost and are
  // simultaneously deducted from the AFE amount, so both halves stay visible.
  const savedOther = Number(entry.other_expenses_total)
  const workingOther = hasPreviewForEdits ? Number(preview?.other_expenses_total ?? savedOther) : savedOther
  const otherDelta = workingOther - savedOther
  const otherToDate = Number(day.comparison.other_expenses_to_date) + otherDelta
  const otherItems = (hasPreviewForEdits ? preview?.other_expenses : day.other_expenses) ?? []
  const otherItemSummary = otherItems.length
    ? [...new Set(otherItems.map(line => line.expense_type_label))].join(', ')
    : [...new Set(day.other_expenses.map(line => line.expense_type_label))].join(', ')

  const unplannedLabel = (sectionId: string, phaseId: string | null) => {
    const item = unplannedSections.find(row => row.id === sectionId)
    if (!item) return 'Unplanned section'
    const phase = item.phases.find(row => row.phase_id === phaseId)
    return `${item.section_code}${phase ? ` · ${phase.phase_code}` : ''}`
  }
  const scopeName = (sectionId: string | null, phaseId: string | null, occurrenceId?: string | null) => {
    if (!sectionId) return 'No hole section'
    const candidates = baseline.sections.filter(item => item.hole_section_id === sectionId)
    const section = occurrenceId ? candidates.find(item => item.instance_id === occurrenceId) : candidates.length === 1 ? candidates[0] : null
    if (!section) return candidates.length > 1 ? 'Occurrence not identified' : 'Section outside baseline'
    const phase = section.phases.find(item => item.phase_id === phaseId)
    const occurrence = candidates.length > 1 ? section.wb_code ?? section.instance_id?.slice(0, 8) : null
    return `${section.section_code}${occurrence ? ` · ${occurrence}` : ''}${phase ? ` · ${phase.phase_code}` : ''}`
  }
  const activityName = (id: string) => {
    const activity = reference.activities.find(item => item.id === id)
    return activity ? `${activity.activity_code} · ${activity.activity_name}` : 'Activity unavailable'
  }
  const vendorName = (vendorId: string | null, party: string, activityId?: string) => {
    const act = activityId ? reference.activities.find(item => item.id === activityId) : null
    if (act && deriveClassification(act) === 'Planned') {
      return 'Not Applicable'
    }
    const vendor = reference.vendors.find(item => item.id === vendorId)
    return vendor?.vendor_name || party || (party === 'Not Applicable' ? 'Not Applicable' : '—')
  }
  const persistedWorksheetIds = new Set(worksheets.map(sheet => sheet.id))
  const getGridRows = (kind: DailyCostLineKind): GridLine[] => {
    const group = GROUP_KEY[kind]
    const inputs = payload[group] as EditableDailyCostLine[]
    // Priced rows come from the preview while the sheet is dirty, otherwise from the
    // saved sheet; either way they line up with `inputs` in order.
    const outputs = (dirty ? (previewedPayload === payload ? preview?.[group] ?? [] : []) : day[group]) as AnyDailyCostLine[]
    return inputs.flatMap((line, index) => {
      const priced = outputs[index]
      const worksheetId = priced ? priced.worksheet_id : line.worksheet_id
      if (activeWorksheet && worksheetId !== activeWorksheet.id) return []
      if (unassignedView && worksheetId && (persistedWorksheetIds.has(worksheetId) || (hasPreviewForEdits && priced))) return []
      let item = '—'
      let costItems = '—'
      let sourceRate = ''
      let sourceCurrency = line.currency
      let sourceLabel = ''
      if (kind === 'service' && 'service_id' in line) {
        const service = reference.services.find(option => option.id === line.service_id)
        const rate = baseline.service_rates.find(option => option.id === line.baseline_service_rate_id)
        const savedLine = day.services.find(option => option.id === line.id && option.service_id === line.service_id)
        item = rate?.display_name || (savedLine ? `${savedLine.service_code} · ${savedLine.service_name}` : service?.display_name) || 'Service unavailable'
        const componentIds = line.rate_items?.length
          ? line.rate_items.map(component => component.baseline_service_rate_id).filter((id): id is string => Boolean(id))
          : line.baseline_service_rate_id ? [line.baseline_service_rate_id] : []
        costItems = componentIds.map(id => {
          const componentRate = baseline.service_rates.find(option => option.id === id)
          return componentRate
            ? `${componentRate.charge_category || componentRate.display_name} · ${id.slice(0, 8)}`
            : id
        }).join(' · ') || 'Manual rate'
        sourceRate = line.override_rate ?? rate?.unit_rate ?? '0'
        sourceCurrency = line.currency || rate?.currency || standard
        sourceLabel = line.override_rate !== null ? 'Daily override' : rate ? 'Locked AFE' : 'Pricing pending'
      } else if (kind === 'consumable' && 'item_kind' in line) {
        const snapshot = baseline.catalogue_rates.find(option => option.id === line.item_id && option.item_kind === line.item_kind)
        const itemOption = reference.catalogue_items.find(option => option.id === line.item_id)
        const savedLine = day.consumables.find(option => option.id === line.id && option.item_id === line.item_id)
        item = snapshot?.display_name || savedLine?.item_name || itemOption?.display_name || 'Catalogue item unavailable'
        sourceRate = line.override_rate ?? ''
        sourceCurrency = line.currency
        sourceLabel = line.override_rate !== null ? 'Daily override' : 'Pricing pending'
      } else if (kind === 'other' && 'expense_type' in line) {
        const pricedOther = priced && 'expense_type' in priced ? priced : undefined
        const label = pricedOther?.expense_type_label
          ?? otherExpenseLabel(line.expense_type, reference.other_expense_types ?? [])
        const detail = (pricedOther?.expense_description ?? line.expense_description).trim()
        item = detail ? `${label} · ${detail}` : label
        sourceRate = line.unit_rate || '0'
        sourceCurrency = line.currency || standard
        sourceLabel = 'No AFE allowance'
      } else if (kind === 'tangible' && 'tangible_id' in line) {
        const snapshot = baseline.catalogue_rates.find(option => option.id === line.tangible_id && option.item_kind === 'tangible')
        const itemOption = reference.catalogue_items.find(option => option.id === line.tangible_id)
        const savedLine = day.tangibles.find(option => option.id === line.id && option.tangible_id === line.tangible_id)
        item = snapshot?.display_name || savedLine?.tangible_name || itemOption?.display_name || 'Tangible unavailable'
        sourceRate = line.override_rate ?? ''
        sourceCurrency = line.currency
        sourceLabel = line.override_rate !== null ? 'Daily override' : 'Pricing pending'
      }
      let localAmount = '—'
      if (priced) localAmount = priced.amount
      else if ('cost_items' in line && line.cost_items?.length) localAmount = String(line.cost_items.reduce((sum, item) => sum + Number(item.amount), 0))
      else if (line.override_rate !== null) localAmount = amountForRate(
        line.override_rate, line.quantity, 'quantity_unit' in line ? line.quantity_unit : 'unit',
        'charging_basis' in line ? line.charging_basis ?? undefined : undefined,
        'charge_category' in line ? line.charge_category : undefined,
      )
      else if (kind === 'service' && 'quantity_unit' in line) localAmount = amountForRate(
        sourceRate, line.quantity, line.quantity_unit,
        'charging_basis' in line ? line.charging_basis ?? undefined : undefined,
        'charge_category' in line ? line.charge_category : undefined,
      )
      else if (sourceRate && sourceRate !== '0') localAmount = amountForRate(sourceRate, line.quantity, 'unit')
      const activity = activityName(line.activity_id)
      const vendor = vendorName(line.vendor_id, line.party_name, line.activity_id)
      const sub = priced
        ? (priced.sub_activity_code ? `${priced.sub_activity_code} · ${priced.sub_activity_name}` : priced.sub_activity_name || '—')
        : reference.sub_activities.find(item => item.id === line.sub_activity_id)?.display_name ?? '—'
      const resolvedDepth = priced?.actual_depth != null
        ? formatDepthMeters(priced.actual_depth, 'm')
        : formatDepthMeters(line.actual_depth, line.actual_depth_unit ?? 'm')
      const unplannedId = 'unplanned_section_id' in line ? line.unplanned_section_id : null
      return {
        id: line.id || `${kind}-${index}`, lineIndex: index, item, costItems, activity,
         section: unplannedId ? unplannedLabel(unplannedId, line.phase_id) : scopeName(line.hole_section_id, line.phase_id, priced?.section_instance_id ?? line.section_instance_id),
        unplanned: Boolean(unplannedId),
        actualDepth: resolvedDepth,
        subActivity: sub,
        vendor, quantity: line.quantity, quantityUnit: 'quantity_unit' in line ? line.quantity_unit : '',
         rate: priced
           ? `${dailyMoney(priced.effective_rate, priced.currency)} · ${priced.rate_source.replaceAll('_', ' ')}${'item_kind' in line && line.item_kind === 'mud_chemical' && priced.rate_revision_number != null ? ` · Rev ${priced.rate_revision_number} · ${priced.rate_effective_date ?? 'undated'}` : ''}`
           : sourceRate ? `${dailyMoney(sourceRate, sourceCurrency)} · ${sourceLabel}` : sourceLabel,
        currency: priced?.currency ?? sourceCurrency,
        amount: dailyMoney(localAmount, priced?.currency ?? sourceCurrency),
        standardAmount: priced ? dailyMoney(priced.standard_amount, standard) : 'Preview pending',
        usdAmount: priced ? dailyMoney(priced.usd_amount ?? priced.standard_amount, 'USD') : 'Preview pending',
        source: priced?.rate_source ?? sourceLabel,
        budget: priced?.budget_name ?? 'AFE comparison pending',
        overrideReason: line.override_reason,
        remarks: line.remarks,
      }
    })
  }

  const makeColumns = (kind: DailyCostLineKind): ColDef<GridLine>[] => {
    const columns: ColDef<GridLine>[] = [
      { headerName: 'ITEM', field: 'item', minWidth: 190, flex: 1.2 },
      ...(kind === 'service' ? [{ headerName: 'COST ITEMS', field: 'costItems' as const, minWidth: 190, flex: 1 }] : []),
      { headerName: 'ACTIVITY', field: 'activity', minWidth: 140 },
      { headerName: 'SUB ACTIVITY', field: 'subActivity', minWidth: 140 },
      {
        headerName: 'SECTION / PHASE', field: 'section', minWidth: 140,
        cellRenderer: (params: ICellRendererParams<GridLine>) => params.data?.unplanned
          ? <Box display="flex" alignItems="center" height="100%" gap={.6} sx={{ minWidth: 0 }}>
            <Chip size="small" label="Unplanned" color="warning" variant="outlined" sx={{ height: 20, fontSize: 10.5 }}/>
            <span>{params.value}</span>
          </Box>
          : params.value,
      },
      { headerName: 'ACTUAL DEPTH (m)', field: 'actualDepth', minWidth: 135 },
      { headerName: 'RESPONSIBLE PARTY', field: 'vendor', minWidth: 150 },
      { headerName: 'QUANTITY', field: 'quantity', minWidth: 115, valueGetter: params => params.data ? `${params.data.quantity} ${params.data.quantityUnit}`.trim() : '' },
      { headerName: 'RATE / SOURCE', field: 'rate', minWidth: 190, tooltipField: 'overrideReason' },
      { headerName: 'NATIVE AMOUNT', field: 'amount', minWidth: 145 },
      { headerName: `AFE AMOUNT (${standard})`, field: 'standardAmount', minWidth: 155 },
      ...(standard.toUpperCase() !== 'USD' ? [{ headerName: 'USD AMOUNT (STD)', field: 'usdAmount' as const, minWidth: 150 }] : []),
      { headerName: 'AFE BUDGET MATCH', field: 'budget', minWidth: 185 },
    ]
    // The remark is what explains an unbudgeted charge, so it gets a column here.
    if (kind === 'other') columns.splice(1, 0, { headerName: 'REMARKS', field: 'remarks', minWidth: 240, flex: 1 })
    if (editable) columns.push({
      headerName: 'ACTIONS', field: 'id', minWidth: 118, width: 118, sortable: false,
      cellRenderer: (params: ICellRendererParams<GridLine>) => params.data ? <Box display="flex" alignItems="center" height="100%" gap={.2}>
        <Tooltip title="Edit line"><Button size="small" aria-label={`Edit ${params.data.item}`} onClick={() => setLineEditor({ kind, index: params.data!.lineIndex })}><EditOutlined sx={{ fontSize: 16 }}/></Button></Tooltip>
        <Tooltip title="Remove line"><Button size="small" color="error" aria-label={`Remove ${params.data.item}`} onClick={() => setLineDelete({ kind, indices: [params.data!.lineIndex], label: params.data!.item })}><DeleteOutlineRounded sx={{ fontSize: 17 }}/></Button></Tooltip>
      </Box> : null,
    })
    return columns
  }

  const services = getGridRows('service')
  const consumables = getGridRows('consumable')
  const tangibles = getGridRows('tangible')
  const otherExpenses = getGridRows('other')
  const canAddInView = editable && !worksheetBusy && (!scopedView || Boolean(activeWorksheet && supportsWorksheetActions &&
    (activeWorksheet.is_common ? day.can_open_common_worksheet : day.worksheet_paths?.some(path => path.id === activeWorksheet.path_id))))
  const lineGroupImport = !dirty && !progressDirty && !scopedView && !worksheetBusy ? openImport : undefined
  const tableTotal = (group: 'services' | 'consumables' | 'tangibles') => {
    const lines = hasPreviewForEdits ? preview?.[group] : day[group]
    if (!lines) return 'Preview pending'
    return dailyMoney(lines.reduce((sum, line) => sum + Number(line.standard_amount), 0), standard)
  }
  // Unplanned-section cost inside a group: already part of the group total, shown as its own sub-total row.
  const unplannedGroupTotal = (group: 'services' | 'consumables') => {
    const lines = hasPreviewForEdits ? preview?.[group] : day[group]
    if (!lines) return undefined
    const amount = lines.reduce((sum, line) => sum + (line.unplanned_section_id ? Number(line.standard_amount) : 0), 0)
    return amount > 0 ? dailyMoney(amount, standard) : undefined
  }
  const lineCount = payload.services.length + payload.consumables.length + payload.tangibles.length
    + payload.other_expenses.length

  // Entry checks shown beside the sheet: for the unsaved edits while there are
  // any, otherwise for the saved sheet.
  const checksEnabled = savedChecks?.enabled !== false
  const checksSource: 'saved' | 'unsaved' = dirty ? 'unsaved' : 'saved'
  const shownChecks: EntryCheck[] = dirty
    ? preview?.entry_checks ?? unsavedChecks ?? savedChecks?.checks ?? []
    : savedChecks?.checks ?? []
  const checksStale = dirty
    ? !preview || previewing || previewedPayload !== payload
    : savedChecksLoading || savedChecksDay !== day
  const checksStaleText = !dirty
    ? 'Reading the saved sheet…'
    : previewError || leadLagInvalid
      ? 'Waiting for a valid preview. Correct the error shown on this sheet first.'
      : 'Recalculating for your unsaved changes…'
  const openCheckCounts = entryCheckCounts(savedChecks?.checks ?? [])
  const gridRowsOf: Record<EntryCheckGroup, GridLine[]> = {
    services, consumables, tangibles, other_expenses: otherExpenses,
  }
  const describeCheckLine = (line: EntryCheckLine): string => {
    const row = gridRowsOf[line.group][line.index]
    if (!row) return ENTRY_CHECK_GROUP_LABEL[line.group]
    return [
      ENTRY_CHECK_GROUP_LABEL[line.group], row.item, row.section,
      row.subActivity && row.subActivity !== '—' ? row.subActivity : '',
      `quantity ${row.quantity}${row.quantityUnit ? ` ${row.quantityUnit}` : ''}`,
    ].filter(Boolean).join(' · ')
  }
  const applyCheck = (check: EntryCheck): boolean => {
    if (!editable) return false
    const next = applyEntryCheck(payload, check)
    if (!next) return false
    setPayload(next)
    setPreview(null)
    setPreviewError('')
    setNotice(`Suggestion applied${check.subject_label ? ` to ${check.subject_label}` : ''}: ${check.suggested_display}. The preview is recalculating; save to commit the change.`)
    return true
  }
  const openCheckLine = (line: EntryCheckLine) => {
    if (!editable || !payload[line.group][line.index]) return
    setLineEditor({ kind: KIND_OF_GROUP[line.group], index: line.index })
  }
  const keepCheck = async (check: EntryCheck, note: string) => {
    setSavedChecks(await reviewEntryChecks(entryId, [check], note))
    setNotice(`Kept as entered: ${check.subject_label || check.title}. The decision is recorded in the audit trail.`)
  }
  const reopenCheck = async (check: EntryCheck) => {
    setSavedChecks(await reopenEntryChecks(entryId, [check.key]))
    setNotice(`Entry check reopened: ${check.subject_label || check.title}.`)
  }
  const otherLineCount = payload.other_expenses.length
  const canSubmit = can('daily-cost:submit') && entry.status === 'draft'
  const canReopen = can('daily-cost:reopen') && entry.status === 'submitted'

  function openImport() {
    if (dirty || progressDirty || scopedView || worksheetBusy) return
    setImportRows([])
    setImportFileName('')
    setImportErrors([])
    setImportError('')
    setImportOpen(true)
  }
  const importHeaders = [
    'line_type', 'activity_code', 'section_code', 'phase_code', 'sub_activity_code',
    'actual_depth', 'actual_depth_unit',
    'vendor_code', 'party_name', 'service_code', 'baseline_service_rate_id', 'charging_basis', 'charge_category',
    'quantity_unit', 'category', 'item_kind', 'item_code', 'quantity', 'currency', 'exchange_rate',
    'override_rate', 'override_reason',
    'expense_type', 'expense_description', 'unit_rate', 'remarks',
  ]
  const exportTemplate = () => {
    const rate = baseline.service_rates[0]
    const section = baseline.sections.find(item => item.hole_section_id === rate?.hole_section_id)
    const phase = section?.phases.find(item => item.phase_id === rate?.phase_id)
    const category = rate?.charge_category || 'Operation'
    const unit = rate?.charging_basis === 'Per Service Rate' ? 'service'
      : rate?.charging_basis === 'Per Section Rate' ? 'section'
        : ['Mobilization', 'Demobilization', 'Fixed Charge'].includes(category) ? 'unit' : 'days'
    const sheetScope = reference.afes.find(item => item.id === entry.afe_id)?.configuration_scope ?? 'drilling'
    const activityCode = reference.activities[0]?.activity_code || 'DRILL'
    const subActivityCode = reference.sub_activities.find(item => item.well_id === entry.well_id && (item.scope ?? 'drilling') === sheetScope)?.sub_activity_code ?? ''
    downloadTemplate('daily-cost-import-template.csv', importHeaders, [
      {
        line_type: 'Service', activity_code: activityCode,
        section_code: section?.section_code ?? '', phase_code: phase?.phase_code ?? '',
        sub_activity_code: subActivityCode,
        actual_depth: section?.to_depth ?? '', actual_depth_unit: 'm',
        vendor_code: '', service_code: rate?.service_code ?? 'SERVICE-001',
        baseline_service_rate_id: rate?.id ?? '', charging_basis: rate?.charging_basis ?? 'Day Rate',
        charge_category: category, quantity_unit: unit, quantity: '1', currency: rate?.currency ?? standard,
        exchange_rate: '',
        override_rate: '', override_reason: '', remarks: '',
      },
      {
        // An unexpected charge: no AFE allowance, mandatory remark, own unit rate.
        line_type: 'Other', activity_code: reference.activities.find(item => /npt|non.?productive/i.test(`${item.activity_code} ${item.activity_name}`))?.activity_code ?? activityCode,
        section_code: section?.section_code ?? '', phase_code: phase?.phase_code ?? '',
        sub_activity_code: subActivityCode,
        actual_depth: '', actual_depth_unit: 'm',
        vendor_code: '', party_name: 'Operator',
        expense_type: 'LIH', expense_description: '6 5/8 in BHA left in hole', unit_rate: '250000',
        quantity: '1', quantity_unit: 'unit', currency: 'USD', exchange_rate: '', remarks: 'Tools lost in hole during tripping',
      },
    ])
  }
  const openStatus = (action: StatusAction) => {
    setStatusRemarks('')
    setStatusError('')
    setStatusAction(action)
  }

  const currentGroupActual = (group: DailyCostGroup) => {
    const lineGroup = group === 'Services' ? preview?.services
      : group === 'Consumables' ? preview?.consumables
        : group === 'Tangibles' ? preview?.tangibles : preview?.other_expenses
    if (!hasPreviewForEdits || !lineGroup) {
      return day.comparison.groups.find(item => item.cost_group === group)?.actual_to_date ?? '0'
    }
    const savedGroup = group === 'Services' ? day.services : group === 'Consumables' ? day.consumables
      : group === 'Tangibles' ? day.tangibles : day.other_expenses
    const previous = savedGroup.reduce((sum, line) => sum + Number(line.standard_amount), 0)
    const current = lineGroup.reduce((sum, line) => sum + Number(line.standard_amount), 0)
    const initial = Number(day.comparison.groups.find(item => item.cost_group === group)?.actual_to_date ?? 0)
    return (initial + current - previous).toFixed(3)
  }

  /**
   * The saved daily report, as data. Both the View action and the Print action
   * read it through here, so the sheet that is checked on screen is exactly the
   * sheet that prints.
   */
  const loadDayReport = async (): Promise<CostPrintReport | null> => {
    if (!day) return null
    try {
      // Re-fetch the saved record, never print an unsaved preview.
      const saved = await api<DailyCostDay>(`/daily-cost/entries/${entry.id}`)
      const reportScope = saved.progress?.scope ?? progress?.scope
      const params = new URLSearchParams({ to: entry.cost_date, include_draft: 'true' })
      if (reportScope) params.set('scope', reportScope)
      const mudParams = new URLSearchParams({
        rig_id: entry.rig_id, well_id: entry.well_id, to: entry.cost_date, include_draft: 'true',
      })
      if (reportScope) mudParams.set('scope', reportScope)
      const mudBalanceParams = new URLSearchParams({
        rig_id: entry.rig_id, well_id: entry.well_id, view: 'section', to: entry.cost_date,
      })
      const lihParams = new URLSearchParams({ well_id: entry.well_id, to: entry.cost_date, from: entry.cost_date })
      const ndtParams = new URLSearchParams({ well_id: entry.well_id })
      if (reportScope) ndtParams.set('scope', reportScope)
      const [overviewDays, summary, mudReconciliation, mudBalance, lihReport, ndtInspections] = await Promise.all([
        api<DailyCostDay[]>(`/daily-cost/wells/${entry.well_id}/cost-report?${params}`, { silent: true }).catch(() => [saved]),
        api<DailyCostWellSummary>(`/daily-cost/wells/${entry.well_id}/cost-summary?${params}`, { silent: true }).catch(() => null),
        api<MudCostReconciliation>(`/mud-cost/reconciliation?${mudParams}`, { silent: true }).catch(() => null),
        api<MudCostMaterialBalance>(`/mud-cost/material-balance?${mudBalanceParams}`, { silent: true }).catch(() => null),
        // LIH cost lives in its own register, so the printed day panel reads it
        // directly instead of deriving it from the daily sheet lines.
        api<LihCostReport>(`/lih-cost/wells/${entry.well_id}/report?${lihParams}`, { silent: true }).catch(() => null),
        api<NdtEntry[]>(`/ndt-inspections/entries?${ndtParams}`, { silent: true }).catch(() => []),
      ])
      await api('/daily-cost/export-audit', { method: 'POST', body: body({
        module: 'day-sheet', format: 'pdf', record_count: 1, entry_id: entry.id,
        well_id: entry.well_id, include_deleted: entry.is_deleted,
      }) })
      const well = reference?.wells.find(item => item.id === entry.well_id)
      return {
        // The report title names the well scope the sheet costs.
        title: costReportTitle('daily', [saved.progress?.scope ?? progress?.scope], entry.well_name),
        period: displayDate(entry.cost_date), days: [saved],
        overviewDays, summary, mudReconciliation, mudBalance, lihReport, ndtInspections,
        sections: baseline?.sections?.length ? baseline.sections : reportSections(well, [reportScope]),
        wellObjective: well?.objective,
        services: reference?.services,
        afeScope: reference?.afes.find(a => a.id === entry.afe_id)?.configuration_scope ?? reportScope,
        reportKind: 'daily',
      } as CostPrintReport
    } finally { setPrintBusy(false) }
  }

  const printDay = async () => {
    if (dirty || !day) return
    setPrintBusy(true)
    setPrintError('')
    try {
      const report = await loadDayReport()
      if (report) print(report)
    } catch (caught) {
      setPrintError(caught instanceof Error ? caught.message : 'The daily sheet could not be printed')
    }
  }

  /**
   * Open the saved daily report on screen. The same payload the Print action
   * uses is loaded first, so the user reads the real report — not a summary —
   * before submitting or printing it.
   */
  const viewDay = async () => {
    if (dirty || !day) return
    setViewing(true)
    setViewError('')
    setViewReport(null)
    setPrintBusy(true)
    try {
      setViewReport(await loadDayReport())
    } catch (caught) {
      setViewError(caught instanceof Error ? caught.message : 'The daily sheet report could not be prepared')
    } finally {
      setPrintBusy(false)
    }
  }

  const statusTitle = statusAction === 'submit' ? 'Submit daily cost sheet?' : 'Reopen this daily cost sheet?'
  const statusSubtitle = statusAction === 'submit'
    ? 'Submission freezes editing and records the current daily actuals in the review workflow.'
    : 'Reopening returns this sheet to Draft so an authorized user can correct it. The reason is written to the audit trail.'

  return <>
    <PageHeading
      eyebrow="DAILY COST MANAGEMENT / DAILY SHEET"
      title={entry.daily_cost_code}
      subtitle={`${entry.well_code} · ${entry.well_name} · ${entry.rig_code} · ${entry.afe_code} ${entry.afe_name} · ${displayDate(entry.cost_date)}`}
      action={<Box display="flex" gap={1} flexWrap="wrap">
        {canExport && <>
          <Tooltip title={dirty
          ? 'Save or discard changes before printing the saved daily sheet.'
          : `Prints the saved daily report with this sheet's milestone label and ${leadLagText(entry.lead_lag_kind, entry.lead_lag_days)}.`}>
          <span><Button variant="outlined" startIcon={<PrintOutlined/>} disabled={dirty || saving || printBusy} onClick={() => void printDay()}>{printBusy ? 'Preparing print…' : 'Print daily sheet'}</Button></span>
        </Tooltip>
          <Tooltip title={dirty ? 'Save or discard changes before viewing the saved daily sheet.' : 'Open the saved daily report on screen before submitting or printing.'}>
            <span><Button variant="outlined" startIcon={<VisibilityOutlined/>} disabled={dirty || saving || printBusy} onClick={() => void viewDay()}>View</Button></span>
          </Tooltip>
          <Button variant="outlined" startIcon={<PrintOutlined/>} onClick={() => setPrintOpen(true)}>Print well costing sheet</Button>
        </>}
        <Button component={RouterLink} to="/daily-cost" variant="outlined" startIcon={<ArrowBackRounded/>}>Register</Button>
        <Button variant="outlined" startIcon={<RefreshRounded/>} onClick={() => void refreshReference()} disabled={loading || referenceBusy}>{referenceBusy ? 'Refreshing references…' : 'Refresh references'}</Button>
         <Button variant="outlined" onClick={() => void load()} disabled={loading || referenceBusy || worksheetBusy || saving || dateBusy || dirty || progressDirty}>Reload saved sheet</Button>
        {entry.status === 'draft' && editable && <>
          <Tooltip title={previousDay
            ? `Start from ${previousDay.entry.daily_cost_code} · ${displayDate(previousDay.entry.cost_date)}`
            : 'No earlier daily sheet for this AFE'}>
             <span><Button variant="outlined" startIcon={<ContentCopyOutlined/>} disabled={!previousDay || copyBusy || dirty || scopedView} onClick={() => void copyPreviousDay('replace')}>Copy previous day</Button></span>
          </Tooltip>
          {can('template:read') && <Tooltip title="Start from a saved daily sheet template: the lines this rig repeats are added, and you change only the quantities that differ.">
             <span><Button variant="outlined" startIcon={<PostAddOutlined/>} onClick={() => setTemplatePickerOpen(true)} disabled={scopedView}>Use a template</Button></span>
          </Tooltip>}
           <Button variant="outlined" startIcon={<CloudUploadOutlined/>} onClick={openImport} disabled={dirty || progressDirty || scopedView || worksheetBusy}
             title="Import updates the saved sheet. Save pending edits first and use All paths.">Import lines</Button>
          {can('daily-cost:update') && <Button variant="contained" startIcon={<SaveOutlined/>} onClick={() => void save()} disabled={saveDisabled}>{saving ? 'Saving…' : 'Save sheet'}</Button>}
        </>}
        {canSubmit && <Tooltip title={dirty ? 'Save changes before submitting.' : 'Submit this daily sheet for review.'}><span><Button variant="contained" color="success" startIcon={<SendRounded/>} onClick={() => openStatus('submit')} disabled={dirty || saving}>Submit</Button></span></Tooltip>}
        {canReopen && <Button variant="outlined" startIcon={<UndoRounded/>} onClick={() => openStatus('reopen')}>Reopen</Button>}
      </Box>}
    />

    <Box sx={{ mb: 1.6 }}>
      <ContextBar
        label="Daily sheet context"
        items={[
          { label: 'Well', value: `${entry.well_code} · ${entry.well_name}`, title: `${entry.well_code} ${entry.well_name}` },
          { label: 'Rig', value: entry.rig_code },
          { label: 'AFE', value: `${entry.afe_code} ${entry.afe_name}`, title: `${entry.afe_code} ${entry.afe_name}` },
          { label: 'Sheet date', value: <span className="tnum">{displayDate(entry.cost_date)}</span> },
          { label: 'Status', value: <Tag tone={entry.status === 'submitted' ? 'success' : 'info'}>{DAILY_COST_STATUSES[entry.status]}</Tag> },
        ]}
        status={<Typography fontSize={11.5} color="text.secondary">
          {editable
            ? 'Correct the operating date without re-entering costs.'
            : entry.status === 'draft'
              ? 'Read-only without the Daily Cost update permission.'
              : 'The operating date is locked after submission.'}
        </Typography>}
        actions={editable
          ? <Button variant="outlined" size="small" startIcon={<EditOutlined/>} disabled={saving || dateBusy} onClick={openDateDialog}>Change date</Button>
          : undefined}
      />
    </Box>

    {progress && <WellProgressPanel
      wellId={entry.well_id} scopes={[progress]} canEdit={can('daily-cost:update')}
      canEditMilestone={can('ops-report:milestone-edit')}
      asOfLabel={`the sheet date (${displayDate(entry.cost_date)})`}
      asOfDate={entry.cost_date}
      onSaved={report => setProgress(report.scopes.find(scope => scope.scope === progress.scope) ?? progress)}
      onDirtyChange={setProgressDirty} saveRef={progressSaveRef}
    />}

    <Paper variant="outlined" sx={{ p: 1.6, borderRadius: 1.5, mb: 1.6 }}>
      <Box display="grid" gap={1.2} alignItems="center" sx={{ gridTemplateColumns: { xs: '1fr', md: '1.4fr .7fr .7fr 1.2fr' } }}>
        <Box>
          <Typography fontWeight={800} fontSize={13.5}>Cost report lead / lag</Typography>
          <Typography color="text.secondary" fontSize={11}>
            Saved with this daily sheet and printed on its cost report — no need to enter it again at print time.
            Choose neither when there is no lead or lag.
          </Typography>
        </Box>
        <TextField
          select size="small" label="Lead / Lag" value={payload.lead_lag_kind} disabled={!editable}
          onChange={event => {
            const next = event.target.value as DailyLeadLagKind
            setPayload(current => ({ ...current, lead_lag_kind: next, lead_lag_days: next ? current.lead_lag_days : null }))
          }}
        >
          <MenuItem value="">Neither</MenuItem><MenuItem value="LEAD">Lead</MenuItem><MenuItem value="LAG">Lag</MenuItem>
        </TextField>
        <TextField
          size="small" type="number" label="Lead / lag days" value={payload.lead_lag_days ?? ''}
          disabled={!editable || !payload.lead_lag_kind}
          onChange={event => setPayload(current => ({ ...current, lead_lag_days: event.target.value === '' ? null : event.target.value }))}
          error={leadLagInvalid}
          inputProps={{ min: 0, step: '0.001' }}
          helperText={leadLagInvalid ? 'Enter a non-negative value.' : 'Decimals allowed.'}
        />
        <Box>
          <Typography fontSize={10.5} fontWeight={800} letterSpacing={.6} color="text.secondary">REPORT TITLE</Typography>
          <Typography fontSize={12} fontWeight={700} mt={.2} sx={{ overflowWrap: 'anywhere' }}>
            {costReportTitle('daily', progress ? [progress.scope] : [], entry.well_name)} ({leadLagText(payload.lead_lag_kind, payload.lead_lag_days)})
          </Typography>
        </Box>
      </Box>
    </Paper>

    <RestoreCautions page={CAUTION_PAGE}/>
    <ErrorMessage message={referenceError}/>
    {rateRefreshWarning && <Caution cautionKey="rate-refresh" page={CAUTION_PAGE} signature={[rateRefreshWarning]} sx={{ mb: 1.5 }}>{rateRefreshWarning}</Caution>}
    {notice && <Alert severity="success" sx={{ mb: 1.5 }} onClose={() => setNotice('')}>{notice}</Alert>}
    {costingSetError && <Alert severity="warning" sx={{ mb: 1.5 }} onClose={() => setCostingSetError('')}>{costingSetError}</Alert>}
    <ErrorMessage message={saveError}/>
    {previewError && payload.common_allocations === undefined && <Alert severity="error" sx={{ mb: 1.5 }} action={can('daily-cost:update') ? <Button color="inherit" size="small" onClick={retryPreview}>Retry preview</Button> : undefined}>{previewError}</Alert>}
    {entry.status === 'submitted' && <Caution
      cautionKey="submitted-read-only"
      page={CAUTION_PAGE}
      severity="info"
      icon={<LockOutlined/>}
      signature={[entry.status_remarks ?? '', entry.submitted_at ?? '']}
      sx={{ mb: 1.5 }}
    >
      Submitted by {entry.submitted_by || 'workspace user'}{entry.submitted_at ? ` on ${formatWatDateTime(entry.submitted_at)}` : ''}. The daily sheet is read-only{entry.status_remarks ? ` · ${entry.status_remarks}` : ''}.
    </Caution>}
    {!editable && entry.status === 'draft' && <Caution cautionKey="draft-no-permission" page={CAUTION_PAGE} severity="info" icon={false} sx={{ mb: 1.5 }}>You can view this Draft. Editing requires the Daily Cost update permission.</Caution>}
    {entry.status === 'draft' && editable && previousDay && <Caution
      cautionKey="previous-day-available"
      page={CAUTION_PAGE}
      severity="info"
      icon={<ContentCopyOutlined/>}
      signature={[previousDay.entry.id, previousDay.services.length, previousDay.consumables.length, previousDay.tangibles.length, previousDay.other_expenses.length]}
      sx={{ mb: 1.5 }}
      action={<Box display="flex" gap={.6}>
         <Button color="inherit" size="small" disabled={copyBusy || dirty || scopedView} onClick={() => void copyPreviousDay('replace')}>Replace lines</Button>
         <Button color="inherit" size="small" disabled={copyBusy || scopedView} onClick={() => void copyPreviousDay('append')}>Add to current</Button>
      </Box>}>
      {previousDay.entry.daily_cost_code} · {displayDate(previousDay.entry.cost_date)} carried {previousDay.services.length} service,{' '}
      {previousDay.consumables.length} consumable, {previousDay.tangibles.length} tangible and{' '}
      {previousDay.other_expenses.length} other-expense line(s) totalling{' '}
      {dailyMoney(previousDay.entry.total_cost, standard)}. Copied lines keep the activity, section, vendor and locked AFE rate, and are saved as new lines on this sheet.
    </Caution>}
    {entry.status === 'draft' && editable && previousError && <Alert severity="info" sx={{ mb: 1.5 }}>{previousError}</Alert>}
    {previousBusy && <LinearProgress sx={{ mb: 1.5 }}/>}
    {dirty && <Alert severity="warning" sx={{ mb: 1.5 }} action={can('daily-cost:update') ? <Button color="inherit" size="small" onClick={() => { setPayload(originalPayload ?? payload); setPreview(null); setPreviewError('') }}>Discard changes</Button> : undefined}>
      Unsaved changes{previewing ? ' · checking pricing for this sheet date…' : hasPreviewForEdits ? ' · preview is current' : ' · save to update the register'}.
    </Alert>}

    {checksEnabled && <EntryChecksPanel
      checks={shownChecks} source={checksSource}
      loading={savedChecks === null && !savedChecksError}
      stale={checksStale} staleText={checksStaleText}
      error={dirty ? '' : savedChecksError} onRetry={() => setChecksRetry(value => value + 1)}
      editable={editable} historySheets={savedChecks?.history_sheets ?? null}
      describeLine={describeCheckLine} onApply={applyCheck} onOpenLine={openCheckLine}
      onKeep={keepCheck} onReopen={reopenCheck}
    />}

    {standard.toUpperCase() !== 'USD' && (
      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 1.5, mb: 1.5, display: 'flex', gap: 2, alignItems: 'center', flexWrap: 'wrap' }}>
        <Box flex={1} minWidth={240}>
          <Typography fontSize={12} fontWeight={800}>Standardized USD Conversion Rate ({standard.toUpperCase()} → USD)</Typography>
          <Typography fontSize={11} color="text.secondary">
            USD is the standard currency across all wells. Enter the conversion rate (1 {standard.toUpperCase()} = ? USD) so this sheet’s USD totals remain accurate.
          </Typography>
        </Box>
        <TextField
          size="small"
          type="number"
          required
          disabled={!editable}
          label={`1 ${standard.toUpperCase()} = ? USD`}
          value={payload.usd_exchange_rate ?? entry.usd_exchange_rate ?? '1'}
          onChange={event => setPayload(current => ({ ...current, usd_exchange_rate: event.target.value }))}
          inputProps={{ min: 0.001, step: 0.001 }}
          sx={{ width: 210 }}
        />
        <Typography fontSize={12} fontWeight={800} color="primary">
          Today in USD: {dailyMoney(hasPreviewForEdits ? preview?.total_cost_usd : entry.total_cost_usd, 'USD')}
        </Typography>
      </Paper>
    )}

    <Box display="grid" gap={1.2} mb={1.6} sx={{ gridTemplateColumns: { xs: '1fr 1fr', md: day.comparison.has_adjustment ? 'repeat(12, 1fr)' : 'repeat(10, 1fr)' } }}>
      <StatCard label="AFE planned" value={<KpiMoney value={day.comparison.planned_total} currency={standard}/>} hint="Locked standard-currency budget"/>
      {day.comparison.has_adjustment && day.comparison.adjusted_planned_total != null && <>
        <StatCard label="Adjusted AFE" value={<KpiMoney value={day.comparison.adjusted_planned_total} currency={standard}/>} hint="Latest approved SOW revision"/>
        <StatCard
          label="Adjusted balance"
          value={<KpiMoney value={Number(day.comparison.adjusted_planned_total) - lihToDate - actualToDate} currency={standard}/>}
          hint={Number(day.comparison.adjusted_planned_total) - lihToDate - actualToDate < 0 ? 'Adjusted budget is exceeded' : 'Adjusted less LIH and actual to date'}
          tone={Number(day.comparison.adjusted_planned_total) - lihToDate - actualToDate < 0 ? 'bad' : 'good'}
        />
      </>}
      <StatCard
        label="Cost on this date"
        value={<KpiMoney value={workingAmount} currency={standard}/>}
        hint={hasPreviewForEdits ? `Includes the unsaved preview · ${displayDate(entry.cost_date)}` : `Saved day total · ${displayDate(entry.cost_date)}`}
      />
      <StatCard label="Cumulative cost to date" value={<KpiMoney value={actualToDate} currency={standard}/>} hint={hasPreviewForEdits ? 'Includes the current unsaved preview' : 'All four cost groups through this day'}/>
      <StatCard
        label="Actual / AFE %"
        value={(() => {
          const base = Number(day.comparison.has_adjustment && day.comparison.adjusted_planned_total != null
            ? day.comparison.adjusted_planned_total : day.comparison.planned_total)
          return base > 0 ? `${(((actualToDate + lihToDate) / base) * 100).toFixed(0)}%` : '—'
        })()}
        hint="(Actual ÷ AFE) × 100"
        tone={(() => {
          const base = Number(day.comparison.has_adjustment && day.comparison.adjusted_planned_total != null
            ? day.comparison.adjusted_planned_total : day.comparison.planned_total)
          return base > 0 && (actualToDate + lihToDate) > base ? 'bad' : 'good'
        })()}
      />
      <StatCard
        label="Actual depth"
        value={formatDepthMeters(hasPreviewForEdits ? preview?.actual_depth : entry.actual_depth, 'm')}
        hint="Last entered depth (ft × 0.3048 → m)"
      />
      <StatCard label="Other expenses deducted" value={<KpiMoney value={otherToDate} currency={standard}/>} hint={otherItemSummary || 'LIH, hole problems and similar charges'} tone={otherToDate ? 'bad' : undefined}/>
      <StatCard
        label="LIH cost (register)"
        value={<KpiMoney value={lihToDate} currency={standard}/>}
        hint={lihToDate ? 'Deducted from the AFE, added to actual' : 'No LIH recorded against this AFE up to this day'}
        tone={lihToDate ? 'bad' : undefined}
      />
      <StatCard label="Remaining balance" value={<KpiMoney value={remaining} currency={standard}/>} hint={remaining < 0 ? 'AFE budget is exceeded' : 'Planned less LIH and actual, other expenses included'} tone={remaining < 0 ? 'bad' : 'good'}/>
      <StatCard label="UPA to date" value={<KpiMoney value={upaToDate} currency={standard}/>} hint="Unplanned Activity charges" tone={upaToDate ? 'bad' : undefined}/>
      <StatCard label="NPT to date" value={<KpiMoney value={nptToDate} currency={standard}/>} hint="Non-Productive Time charges" tone={nptToDate ? 'bad' : undefined}/>
    </Box>
    {amendments.length > 0 && <Caution
      cautionKey="amendments"
      page={CAUTION_PAGE}
      severity="info"
      signature={[amendments.length, amendments[amendments.length - 1]?.reopened_at]}
      sx={{ mb: 1.5 }}
    >
      Amended {amendments.length} time{amendments.length === 1 ? '' : 's'} after its cost date
      {amendments[amendments.length - 1] ? ` — latest by ${amendments[amendments.length - 1].reopened_by || 'workspace user'} on ${formatWatDateTime(amendments[amendments.length - 1].reopened_at)}: ${amendments[amendments.length - 1].reason}` : ''}.
    </Caution>}

    <Paper variant="outlined" sx={{ p: 1.8, borderRadius: 1.5, mb: 1.7 }}>
      <Box display="flex" justifyContent="space-between" gap={1.5} flexWrap="wrap" alignItems="center">
        <Box>
          <Typography fontWeight={800} fontSize={14}>Immutable daily cost baseline</Typography>
          <Typography color="text.secondary" fontSize={11.5} mt={.3}>
            AFE budget and exchange rates locked {formatWatDateTime(baseline.locked_at)} · Well catalogue prices locked {formatWatDateTime(entry.rate_baseline_locked_at)} · AFE status when started: {entry.afe_status}.
          </Typography>
        </Box>
        <Box display="flex" gap={1} flexWrap="wrap">
          <Tag tone={entry.status === 'submitted' ? 'success' : 'info'}>{DAILY_COST_STATUSES[entry.status]}</Tag>
          <Tag>{`${lineCount} line${lineCount === 1 ? '' : 's'}`}</Tag>
          {previewing && <Tag tone="warning">Repricing…</Tag>}
        </Box>
      </Box>
      <Box display="grid" gap={1.1} mt={1.5} sx={{ gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, 1fr)', lg: 'repeat(4, 1fr)' } }}>
        {day.comparison.groups.map(group => {
          const actual = currentGroupActual(group.cost_group)
          const balance = Number(group.planned) - Number(actual)
          const isOtherGroup = group.cost_group === 'Other Expenses'
          return <Box key={group.cost_group} sx={{ p: 1.15, border: '1px solid', borderColor: 'divider', borderRadius: 1.5 }}>
            <Typography fontSize={11} fontWeight={800}>{group.cost_group}</Typography>
            <Typography fontSize={10.5} color="text.secondary" mt={.3}>
              {isOtherGroup ? 'No AFE allowance' : `Planned ${dailyMoney(group.planned, standard)}`} · Actual to date {dailyMoney(actual, standard)}
            </Typography>
            <Typography fontSize={11.5} fontWeight={700} color={balance < 0 ? 'error.main' : 'success.main'} mt={.3}>
              {isOtherGroup ? `Deducted from AFE ${dailyMoney(Number(actual), standard)}` : `Remaining ${dailyMoney(balance, standard)}`}
            </Typography>
          </Box>
        })}
      </Box>
    </Paper>

    {/* Per-path worksheets (Revision 2 §5.2): the sheet's cost columns by path.
        Unassigned lines are never folded into Common — the bucket is explicit. */}
    {(worksheets.length > 0 || (supportsWorksheetActions && editable && (openPathOptions.length > 0 || canOpenCommon))) && (
      <Paper component="section" aria-label="Path worksheets" variant="outlined" sx={{ p: 1.5, mb: 1.6 }}>
        <Typography variant="subtitle1">Path worksheets</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          Filter the line tables without changing the draft. Worksheet amounts below are saved direct charges, before any Common allocation. Sheet totals and printing cover all lines.
        </Typography>
        <Box display="flex" gap={1} flexWrap="wrap" role="group" aria-label="Filter cost lines by worksheet">
          <Button variant={!scopedView ? 'contained' : 'outlined'} aria-pressed={!scopedView} onClick={() => selectWorksheet('')}>All paths</Button>
          {worksheets.map(sheet => <Button key={sheet.id} variant={activeWorksheet?.id === sheet.id ? 'contained' : 'outlined'}
            aria-pressed={activeWorksheet?.id === sheet.id} onClick={() => selectWorksheet(sheet.bucket_key)}>
            {sheet.is_common ? 'Common' : sheet.path_code || 'Path'} · {sheet.line_count} saved · {sheet.standard_amount != null ? dailyMoney(sheet.standard_amount, standard) : dailyMoney(sheet.amount_usd, 'USD')}
          </Button>)}
          <Button variant={unassignedView ? 'contained' : 'outlined'} aria-pressed={unassignedView} onClick={() => selectWorksheet('unassigned')}>
            Unassigned · {allSaved.filter(line => !line.worksheet_id || !persistedWorksheetIds.has(line.worksheet_id)).length} saved
          </Button>
        </Box>
        {supportsWorksheetActions && can('daily-cost:read') && <Box display="flex" flexWrap="wrap" gap={1} alignItems="center" mt={1.5}>
          <Button variant="outlined" onClick={() => void requestWorksheets()} disabled={worksheetBusy || loading || saving || dateBusy || statusBusy}>Refresh worksheets</Button>
          {editable && (openPathOptions.length > 0 || canOpenCommon) && <>
            <TextField select size="small" label="Worksheet to open" value={worksheetChoice === 'common' && canOpenCommon || openPathOptions.some(path => path.id === worksheetChoice) ? worksheetChoice : ''}
              onChange={event => setWorksheetChoice(event.target.value)} sx={{ minWidth: 180 }}>
              <MenuItem value="">Choose a worksheet</MenuItem>
              {openPathOptions.map(path => <MenuItem key={path.id} value={path.id}>{path.path_name || path.path_code}</MenuItem>)}
              {canOpenCommon && <MenuItem value="common">Common</MenuItem>}
            </TextField>
            <Button variant="outlined" disabled={!worksheetChoice || worksheetBusy || loading || saving || dateBusy || statusBusy} onClick={() => void requestWorksheets(worksheetChoice)}>
              {worksheetBusy ? 'Working…' : 'Open worksheet'}
            </Button>
          </>}
        </Box>}
        {scopedView && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
          {unassignedView ? 'Unassigned is historical attribution, not Common. ' : ''}Use All paths for imports, costing sets and bulk scope changes.
        </Typography>}
        <ErrorMessage message={worksheetError}/>
        {(supportsCommonAllocations || payload.common_allocations !== undefined) && (
          <Box component="section" aria-label="Common allocation" sx={{ borderTop: '1px solid', borderColor: 'divider', pt: 1.5, mt: 1.5 }}>
            <Typography component="h2" variant="subtitle1">Common allocation</Typography>
            <Typography variant="body2" color="text.secondary">
              Split Common charges for path reporting only. This does not move cost lines, include Unassigned charges, or change the sheet total or AFE balance.
              {canEditAllocations && ' Changes are saved with Save sheet.'}
            </Typography>
            <Box role="status" sx={{ mt: 1 }}>
              {commonAmounts?.distributed_amount ? <Typography className="tnum">
                {dirty ? 'Draft preview' : 'Saved'} · Common charges: {commonAmounts.standard_amount != null
                  ? `${standard} ${formatBusinessDecimal(commonAmounts.standard_amount)}` : '—'}
                {' · Common residual: '}{standard} {formatBusinessDecimal(commonAmounts.distributed_amount.standard_amount)}
              </Typography> : <Typography color="text.secondary">
                {dirty ? 'Common amounts are unavailable until the current draft has a valid server preview.' : 'No saved Common amounts are available.'}
              </Typography>}
            </Box>
            {allocations.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>No path shares set.</Typography>}
            {allocations.map((rule, index) => {
              const target = worksheets.find(row => row.id === rule.worksheet_id)
              const label = target?.path_code || 'Path worksheet'
              const eligible = eligibleTargets.some(row => row.id === rule.worksheet_id)
              const amount = allocationAmounts?.find(row => row.id === rule.worksheet_id)?.distributed_amount
              const changePercent = (percent: string) => updateAllocations(allocations.map((row, i) => i === index ? { ...row, percent } : row))
              return <Box key={rule.worksheet_id} sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.5, alignItems: 'center', mt: 1.5 }}>
                <Typography fontWeight={600}>{label}</Typography>
                {canEditAllocations && eligible ? <TextField size="small" label={`Share for ${label} (%)`} value={rule.percent}
                  autoFocus={rule.percent === ''} disabled={allocationBusy} error={Boolean(allocationValidation.errors[index])}
                  helperText={allocationValidation.errors[index]} slotProps={{ htmlInput: { inputMode: 'decimal' }, formHelperText: { role: 'alert' } }}
                  sx={{ maxWidth: '100%', '@media (pointer: coarse)': { '& .MuiInputBase-root': { minHeight: 44 } } }}
                  onChange={event => changePercent(event.target.value)}/>
                  : <Typography className="tnum">{rule.percent}%{canEditAllocations && !eligible ? ' · No longer eligible' : ''}</Typography>}
                {allocationValidation.errors[index] && (!canEditAllocations || !eligible) && <ErrorMessage message={allocationValidation.errors[index]}/>}
                <Typography className="tnum" color="text.secondary">From Common: {amount ? `${standard} ${formatBusinessDecimal(amount.standard_amount)}` : '—'}</Typography>
                {canEditAllocations && <Button size="small" aria-label={`Remove Common share for ${label}`} disabled={allocationBusy}
                  sx={{ '@media (pointer: coarse)': { minHeight: 44 } }}
                  onClick={() => updateAllocations(allocations.filter((_, i) => i !== index))}>Remove share</Button>}
              </Box>
            })}
            {canEditAllocations && <>
              <Typography variant="body2" sx={{ mt: 1 }}>
                {allocationValidation.total !== null ? `${commonAllocationPercent(allocationValidation.total)}% allocated · ` : ''}
                Enter up to three decimal places. Any unallocated share stays in Common.
              </Typography>
              <ErrorMessage message={allocationValidation.totalError}/>
              {canAddAllocation && allocationTargets.length > 0 ? (
                <Box display="flex" flexWrap="wrap" gap={1} alignItems="center" mt={1.5}>
                  <TextField select size="small" label="Path to allocate to" value={allocationToAdd?.id ?? ''}
                    disabled={allocationBusy} onChange={event => setAllocationChoice(event.target.value)}
                    sx={{ minWidth: 180, maxWidth: '100%', '@media (pointer: coarse)': { '& .MuiSelect-select': { minHeight: '44px', boxSizing: 'border-box' } } }}>
                    <MenuItem value="">Choose a path</MenuItem>
                    {allocationTargets.map(row => <MenuItem key={row.id} value={row.id}>{row.path_code || 'Path'}</MenuItem>)}
                  </TextField>
                  <Button variant="outlined" disabled={!allocationToAdd || allocationBusy} sx={{ '@media (pointer: coarse)': { minHeight: 44 } }} onClick={() => {
                    if (!allocationToAdd) return
                    updateAllocations([...allocations, { worksheet_id: allocationToAdd.id, percent: '' }])
                    setAllocationChoice('')
                  }}>Add path share</Button>
                </Box>
              ) : canAddAllocation && openPathOptions.length > 0 ? <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                Open an eligible path worksheet above to add a share.
              </Typography> : eligibleTargets.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                No eligible path worksheets are available for this sheet date.
              </Typography>}
            </>}
            {previewError && payload.common_allocations !== undefined && <Alert severity="error" sx={{ mt: 1.5 }}
              action={<Button color="inherit" size="small" onClick={retryPreview}>Retry preview</Button>}>{previewError}</Alert>}
          </Box>
        )}
      </Paper>
    )}

    {(Number(day.entry.unplanned_services_total ?? 0) > 0 || Number(day.entry.unplanned_consumables_total ?? 0) > 0) && (
      <Alert severity="warning" data-testid="daily-cost-unplanned-banner" sx={{ mb: 1.5 }}>
        Unplanned sections on this sheet, outside the AFE and included in the totals: Services {dailyMoney(day.entry.unplanned_services_total ?? '0', day.entry.standard_currency)} · Consumables {dailyMoney(day.entry.unplanned_consumables_total ?? '0', day.entry.standard_currency)}.
      </Alert>
    )}
    <Box display="grid" gap={1.8}>
      <LineGroup
        title="Services" subtitle="AFE Day Rate, Per Service Rate and Per Section Rate charges. Hours convert to a portion of the locked day rate."
         count={services.length} rows={services} columns={makeColumns('service')} editable={editable} canExport={canExport}
         onExport={recordExport} onAdd={canAddInView ? () => setLineEditor({ kind: 'service', index: null }) : undefined} onImport={lineGroupImport}
         selectable={!scopedView} selectedCount={scopedView ? 0 : selectedServiceLines.length} selectionResetKey={serviceSelectionResetKey}
        onSelectionChange={rows => setSelectedServiceIndices(rows.map(row => row.lineIndex))}
        onBulkEdit={() => setBulkScopeOpen(true)} bulkEditLabel="Assign scope / depth / quantity"
        onBulkDelete={() => setLineDelete({ kind: 'service', indices: selectedServiceIndices, label: `${selectedServiceIndices.length} selected services` })}
                 onAddFromSet={canReadCostingSets && !scopedView ? () => openCostingSet('services') : undefined}
         total={!scopedView ? tableTotal('services') : undefined}
         unplannedTotal={!scopedView ? unplannedGroupTotal('services') : undefined}
      />
      <LineGroup
        title="Consumables" subtitle="Itemized chemical, additive, fuel and drill-bit usage, reconciled to either item or category-level AFE allowances."
         count={consumables.length} rows={consumables} columns={makeColumns('consumable')} editable={editable} canExport={canExport}
         onExport={recordExport} onAdd={canAddInView ? () => setLineEditor({ kind: 'consumable', index: null }) : undefined} onImport={lineGroupImport}
         selectable={!scopedView} selectedCount={scopedView ? 0 : selectedConsumableIndices.length} selectionResetKey={consumableSelectionResetKey}
        onSelectionChange={rows => setSelectedConsumableIndices(rows.map(row => row.lineIndex))}
        onBulkEdit={() => setConsumableBulkOpen(true)} bulkEditLabel="Assign activity / scope / depth"
        onBulkDelete={() => setLineDelete({ kind: 'consumable', indices: selectedConsumableIndices, label: `${selectedConsumableIndices.length} selected consumables` })}
                 onAddFromSet={canReadCostingSets && !scopedView ? () => openCostingSet('consumables') : undefined}
         total={!scopedView ? tableTotal('consumables') : undefined}
         unplannedTotal={!scopedView ? unplannedGroupTotal('consumables') : undefined}
      />
      <LineGroup
         title="Tangibles" subtitle="Items charged on the cost-incurring date. Pricing uses the applicable AFE rate, catalogue price for that date or a justified daily override."
         count={tangibles.length} rows={tangibles} columns={makeColumns('tangible')} editable={editable} canExport={canExport}
         onExport={recordExport} onAdd={canAddInView ? () => setLineEditor({ kind: 'tangible', index: null }) : undefined} onImport={lineGroupImport}
         selectable={!scopedView} selectedCount={scopedView ? 0 : selectedTangibleIndices.length} selectionResetKey={tangibleSelectionResetKey}
        onSelectionChange={rows => setSelectedTangibleIndices(rows.map(row => row.lineIndex))}
        onBulkDelete={() => setLineDelete({ kind: 'tangible', indices: selectedTangibleIndices, label: `${selectedTangibleIndices.length} selected tangibles` })}
                 onAddFromSet={canReadCostingSets && !scopedView ? () => openCostingSet('tangibles') : undefined}
                 total={!scopedView ? tableTotal('tangibles') : undefined}
      />
      <LineGroup
        title="Other Expenses"
        subtitle="Unexpected charges — Lost In Hole, hole problems, fishing, claims. No AFE allowance: the amount is deducted from the AFE total and every line needs a remark."
         count={otherExpenses.length} rows={otherExpenses} columns={makeColumns('other')} addLabel="other expense"
         editable={editable} canExport={canExport} onExport={recordExport}
         onAdd={canAddInView ? () => setLineEditor({ kind: 'other', index: null }) : undefined} onImport={lineGroupImport}
      />
    </Box>

    <Paper variant="outlined" sx={{ p: 2, borderRadius: 1.5, mt: 1.8 }}>
      <Box display="flex" justifyContent="space-between" alignItems="start" gap={2} flexWrap="wrap" mb={1.3}>
        <Box>
          <Typography fontWeight={800} fontSize={15}>AFE budget reconciliation</Typography>
          <Typography color="text.secondary" fontSize={11.5} mt={.3}>
            Category-level bulk allowances are intentionally matched against itemized actuals; balances update as the cost date advances.
            {' '}Tangibles are whole-well items compared by lump sum (AFE total vs actual total); their per-item rows are details for information only.
            {day.comparison.has_mud_reconciliation && ` Mud Chemicals cumulative cost uses reconciled section mud cost (${dailyMoney(day.comparison.reconciled_mud_cost, standard)} vs recorded chemicals ${dailyMoney(day.comparison.actual_mud_chemicals, standard)}).`}
            {day.comparison.has_cost_reconciliation && ` Services & Consumables reconciliation overlay active (${day.comparison.reconciled_items_count ?? 0} item(s), net ${Number(day.comparison.cost_reconciliation_adjustment ?? 0) >= 0 ? '+' : ''}${dailyMoney(day.comparison.cost_reconciliation_adjustment, standard)}). Submitted daily lines stay unchanged.`}
          </Typography>
        </Box>
        <Box display="flex" gap={1} alignItems="center">
          <Button size="small" component={RouterLink} to={`/daily-cost/reconciliation?wellId=${day.entry.well_id}&afeId=${day.entry.afe_id}`}>
            Cost Reconciliation
          </Button>
          {editable && <Button size="small" startIcon={<DownloadOutlined/>} onClick={exportTemplate}>Import template</Button>}
        </Box>
      </Box>
      <Box display="grid" gap={1} mb={1.5} sx={{ gridTemplateColumns: { xs: '1fr', sm: 'repeat(6, auto)' }, justifyContent: { sm: 'flex-end' }, alignItems: 'center' }}>
        <Typography fontSize={11.5} color="text.secondary">Total AFE {dailyMoney(day.comparison.planned_total, standard)}</Typography>
        <Typography fontSize={11.5} color="text.secondary">Actual (recorded) {dailyMoney(day.comparison.raw_actual_to_date ?? day.comparison.actual_to_date, standard)}</Typography>
        <Typography fontSize={11.5} fontWeight={700} color={day.comparison.has_any_reconciliation ? 'primary.main' : 'text.secondary'}>Reconciled {dailyMoney(day.comparison.reconciled_actual_to_date ?? day.comparison.actual_to_date, standard)}</Typography>
        <Typography fontSize={11.5} fontWeight={700} color={otherToDate ? 'error.main' : 'text.secondary'}>Less other {dailyMoney(otherToDate, standard)}</Typography>
        <Typography fontSize={11.5} fontWeight={700} color={lihToDate ? 'error.main' : 'text.secondary'}>Less LIH {<KpiMoney value={lihToDate} currency={standard}/>}</Typography>
        <Typography fontSize={12} fontWeight={800} color={remaining < 0 ? 'error.main' : 'success.main'}>AFE available {dailyMoney(remaining, standard)}</Typography>
      </Box>
      {Boolean(otherLineCount || day.other_expenses.length) && <Caution
        cautionKey="other-expenses-not-in-afe"
        page={CAUTION_PAGE}
        signature={[otherLineCount, workingOther, otherItemSummary ?? '']}
        sx={{ mb: 1.4 }}
      >
        Other expenses on this sheet: {otherLineCount} line(s) totalling {dailyMoney(workingOther, standard)}
        {otherItemSummary ? ` (${otherItemSummary})` : ''}. They are not part of the AFE estimate, so the amount is
        deducted from the AFE total rather than reconciled against a budget line.
      </Caution>}
      <Box sx={{ overflowX: 'auto' }}>
        <Table size="small" sx={{ minWidth: 700 }}>
          <TableHead><TableRow><TableCell>AFE budget line</TableCell><TableCell>Group</TableCell><TableCell align="right">Planned</TableCell><TableCell align="right">Actual to date</TableCell><TableCell align="right">Balance</TableCell></TableRow></TableHead>
          <TableBody>{comparisonRows.map((line, index) => <TableRow key={`${line.budget_key}-${index}`} sx={line.is_group_total ? { bgcolor: 'action.hover' } : undefined}>
            <TableCell>
              <Typography fontSize={12} fontWeight={line.is_group_total ? 800 : 700}>{line.item_code || line.item_name || 'Unbudgeted actual'}</Typography>
              <Typography fontSize={10.5} color="text.secondary" sx={line.is_group_detail ? { pl: 1.5 } : undefined}>
                {line.item_name}{!line.is_planned && !line.is_group_total ? ' · unplanned' : ''}{line.is_group_detail ? ' · detail' : ''}
              </Typography>
              {line.is_group_total && <Typography fontSize={10} color="text.secondary" fontStyle="italic">{line.note || 'Compared by lump sum: AFE total vs actual total.'}</Typography>}
            </TableCell>
            <TableCell><Tag>{line.cost_group}</Tag></TableCell>
            <TableCell align="right">{dailyMoney(line.planned, standard)}</TableCell>
            <TableCell align="right">
              {dailyMoney(line.actual_to_date, standard)}
              {line.is_cost_reconciled && (
                <Typography fontSize={10} color="primary.main">
                  Reconciled ({line.cost_reconciliation_mode === 'date_wise' ? 'date-wise' : 'lump-sum'}) · rec {dailyMoney(line.raw_actual_to_date ?? '0', standard)}
                </Typography>
              )}
            </TableCell>
            <TableCell align="right"><Typography fontSize={12} fontWeight={700} color={Number(line.balance) < 0 ? 'error.main' : 'success.main'}>{dailyMoney(line.balance, standard)}</Typography></TableCell>
          </TableRow>)}
            {!comparisonRows.length && <TableRow><TableCell colSpan={5} align="center"><Typography color="text.secondary" fontSize={12} py={2}>The AFE has no cost lines in its saved estimate.</Typography></TableCell></TableRow>}
          </TableBody>
        </Table>
      </Box>
      {payload.remarks !== entry.remarks && <Typography fontSize={11} color="warning.dark" mt={1}>Daily remarks are not saved yet.</Typography>}
      <TextField
        fullWidth label="Daily sheet / shift remarks" value={payload.remarks} disabled={!editable}
        onChange={event => setPayload(current => ({ ...current, remarks: event.target.value }))}
        multiline minRows={2} inputProps={{ maxLength: 1000 }} sx={{ mt: 1.7 }}
      />
    </Paper>

    <Paper variant="outlined" sx={{ p: 2, borderRadius: 1.5, mt: 1.8 }}>
      <Box display="flex" justifyContent="space-between" alignItems="flex-start" gap={1.5} flexWrap="wrap">
        <Box>
          <Typography fontWeight={800} fontSize={15}>LIH cost against this AFE</Typography>
          <Typography color="text.secondary" fontSize={11.5} mt={.3}>
            Lost In Hole cost is recorded in its own register, outside this sheet. It is added to the actual cost and
            subtracted from the AFE total, so it never needs an Other Expenses line here.
          </Typography>
        </Box>
        <Box display="flex" gap={1.2} alignItems="center" flexWrap="wrap">
          <Box textAlign="right">
            <Typography fontSize={10.5} fontWeight={800} letterSpacing={.6} color="text.secondary">LIH TO THIS DATE</Typography>
            <Typography fontSize={17} fontWeight={800} color={lihToDate ? 'warning.main' : 'text.primary'}>{dailyMoney(lihToDate, standard)}</Typography>
            <Typography fontSize={10.5} color="text.secondary">Actual incl. LIH {dailyMoney(actualIncludingLih + (hasPreviewForEdits ? workingAmount - savedAmount : 0), standard)}</Typography>
          </Box>
          <Button component={RouterLink} to={scopeLink('/daily-cost/lih-register', { rigId: entry.rig_id, wellId: entry.well_id })} size="small" variant="outlined" endIcon={<ArrowForwardRounded fontSize="small"/>}>
            Open LIH register
          </Button>
        </Box>
      </Box>
    </Paper>

    {editable && <Box display="flex" justifyContent="flex-end" gap={1} mt={1.6}>
      <Button variant="outlined" onClick={() => setPayload(originalPayload ?? payload)} disabled={!dirty || saving}>Discard changes</Button>
      <Button variant="contained" startIcon={<SaveOutlined/>} onClick={() => void save()} disabled={saveDisabled}>{saving ? 'Saving…' : 'Save daily sheet'}</Button>
    </Box>}

    <ErrorMessage message={printError}/>
    {printSheet}

    {/* View before print: the saved daily report on screen, with a deliberate Print action. */}
    <ReportViewDialog
      open={viewing}
      title={`Daily cost report · ${entry.daily_cost_code}`}
      subtitle={`${entry.rig_code} · ${entry.well_code} ${entry.well_name} · ${displayDate(entry.cost_date)}. The saved report exactly as it prints; nothing is submitted or printed until you choose to.`}
      onClose={() => { setViewing(false); setViewReport(null); setViewError('') }}
      onPrint={printDay}
      printLabel="Print daily sheet"
      busy={!viewReport && !viewError && printBusy}
      error={viewError}
    >
      {viewReport && <PreviewPrintPortal><DailyCostPrintSheet report={viewReport}/></PreviewPrintPortal>}
      {viewReport && <DailyCostPrintSheet report={viewReport} preview/>}
    </ReportViewDialog>
    <WellCostPrintDialog open={printOpen} onClose={() => setPrintOpen(false)} wells={reference?.wells ?? []} initialWellId={entry.well_id}/>

    <DailyCostBulkScopeDialog
      open={bulkScopeOpen && editable}
      selections={selectedServiceLines}
      allLines={payload.services}
      baseline={baseline}
      reference={reference}
      wellId={entry.well_id}
      scope={reference.afes.find(item => item.id === entry.afe_id)?.configuration_scope ?? 'drilling'}
      onClose={() => setBulkScopeOpen(false)}
      onApply={applyBulkServiceScope}
    />
    <FormDialog
      open={setPickerGroup !== null && editable && canReadCostingSets}
      title={`Add from ${setPickerGroup ?? 'costing'} set`}
      subtitle="Choose a saved set. The sheet preview resolves catalogue prices for the cost date. Services without an AFE cost item need a rate and reason."
      onClose={() => setSetPickerGroup(null)}
      onSubmit={() => { if (selectedCostingSet && availableSetMembers.length) applyCostingSet(selectedCostingSet) }}
      submitLabel={`Add ${availableSetMembers.length || ''} ${availableSetMembers.length === 1 ? 'item' : 'items'}`.trim()}
      submitDisabled={!availableSetMembers.length}
      maxWidth="sm"
    >
      {matchingSetChoices.length ? <Box display="grid" gap={1.5}>
        <TextField select label="Reusable set" value={selectedCostingSetId} onChange={event => setSelectedCostingSetId(event.target.value)}>
          <MenuItem value="">Choose a set</MenuItem>
          {matchingSetChoices.map(set => <MenuItem key={set.id} value={set.id} disabled={!set.items.some(item => item.is_available)}>
            {set.name}{set.is_global ? ' (Global)' : ''}
          </MenuItem>)}
        </TextField>
        {selectedCostingSet && <Typography variant="body2" color="text.secondary">
          {availableSetMembers.length} active · {selectedCostingSet.items.length - availableSetMembers.length} inactive or unavailable
        </Typography>}
        <Box display="flex" gap={1} flexWrap="wrap">
          {availableSetMembers.map(item => <Chip key={item.id} size="small" variant="outlined" label={item.display_name}/>)}
        </Box>
      </Box> : <>
        <Typography variant="body2">No sets are available for this cost group.</Typography>
        <Button component={RouterLink} to="/costing-sets" onClick={() => setSetPickerGroup(null)}>Manage costing sets</Button>
      </>}
    </FormDialog>
    <AdvancedSelectorDialog
      open={Boolean(pendingConsumableSet) && !pendingConsumableUsage && editable}
      title={`Enter usage from set — ${pendingConsumableSet?.name ?? ''}`}
      subtitle={`Enter quantities for items used on this sheet. Next, choose their Activity, sub activity and hole section. ${Math.max(0, (pendingConsumableSet?.items.length ?? 0) - consumableSetItems.length)} unavailable or duplicate set member(s) not listed.`}
      itemNoun="consumable"
      items={consumableSetItems}
      quantityEntryOnly
      quantityLabel="Usage quantity"
      initialQuantities={consumableSetQuantities}
      rateText={() => 'Priced in preview'}
      footerNote={`The server resolves rates and currency for ${displayDate(entry.cost_date)} when the sheet previews or saves. No master-list price is used here.`}
      existingIds={payload.consumables.map(line => dailyCatalogueKey(line.item_kind, line.item_id))}
      onClose={closeConsumableSetSelector}
      onAdd={stageConsumableSetUsage}
    />
    {/* Step 2 of "Add from set": one scope for the whole batch, chosen before any line exists. */}
    <DailyCostConsumableScopeDialog
      open={Boolean(pendingConsumableUsage) && editable}
      mode="new"
      title={`Place ${pendingConsumableUsage?.rows.length ?? 0} consumable line${pendingConsumableUsage?.rows.length === 1 ? '' : 's'} from “${pendingConsumableSet?.name ?? ''}”`}
      subtitle={`Every entered usage below is added under one Activity, well sub activity and hole section (phase and depth optional).${pendingConsumableUsage?.skipped ? ` ${pendingConsumableUsage.skipped} duplicate item(s) were already skipped.` : ''}`}
      items={(pendingConsumableUsage?.rows ?? []).map(row => ({ code: row.item.code, name: row.item.name, quantity: row.quantity }))}
      initial={consumableScopeInitial}
      baseline={baseline}
      reference={reference}
      wellId={entry.well_id}
      scope={reference.afes.find(item => item.id === entry.afe_id)?.configuration_scope ?? 'drilling'}
      onClose={() => setPendingConsumableUsage(null)}
      onApply={placeConsumableSetUsage}
    />
    <DailyCostConsumableScopeDialog
      open={consumableBulkOpen && editable}
      mode="bulk"
      title={`Bulk edit ${selectedConsumableLines.length} selected consumable line(s)`}
       subtitle="Apply one Activity and well sub activity to the selected consumables, optionally changing scope, depth or quantity. Preview validates the updated lines without reusing a current master-list price."
      lines={selectedConsumableLines}
      baseline={baseline}
      reference={reference}
      wellId={entry.well_id}
      scope={reference.afes.find(item => item.id === entry.afe_id)?.configuration_scope ?? 'drilling'}
      onClose={() => setConsumableBulkOpen(false)}
      onApply={applyBulkConsumableScope}
    />

    <TemplatePickerDialog
      open={templatePickerOpen && editable}
      kind="daily-cost"
      onClose={() => setTemplatePickerOpen(false)}
      onApply={template => applyDayTemplate(template)}
    />

    <DailyCostLineDialog
      open={Boolean(lineEditor)} kind={lineEditor?.kind ?? null}
      initialLine={(() => {
        if (!lineEditor || lineEditor.index === null) return null
        return payload[GROUP_KEY[lineEditor.kind]][lineEditor.index] as EditableDailyCostLine | undefined ?? null
      })()}
      serviceIds={seedServiceIds}
      onSubActivityCreated={item => setReference(current => current ? { ...current, sub_activities: [...current.sub_activities, item] } : current)}
      serviceLines={payload.services}
      lineIndex={lineEditor?.kind === 'service' ? lineEditor.index : null}
       baseline={editorBaseline ?? baseline} reference={reference} wellId={entry.well_id}
       scope={sheetScopeKey}
       scopedPath={Boolean(scopedPathId && lineEditor?.index === null)}
       unplannedSections={scopedPathId && lineEditor?.index === null ? [] : unplannedSections}
      onClose={() => { setLineEditor(null); setSeedServiceIds(undefined) }} onSave={addOrEditLine}
    />

    <FormDialog open={Boolean(lineDelete)} title={`Remove ${lineDelete?.label ?? 'line'}?`} subtitle="This removes the selected line(s) from this unsaved daily sheet. Saved lines are deleted only after you save the sheet." onClose={() => setLineDelete(null)} onSubmit={removeLine} submitLabel={lineDelete && lineDelete.indices.length > 1 ? 'Remove selected lines' : 'Remove line'} danger>
      <Alert severity="warning">This change will affect the AFE actual-to-date and remaining balance after you save.</Alert>
    </FormDialog>

    {/* Intercepts navigation, the back button and tab close while the sheet has unsaved edits. */}
    {leaveGuard}

    <FormDialog
      open={dateDialogOpen && editable}
      title="Change sheet date"
      subtitle={`Current sheet date: ${displayDate(entry.cost_date)}. Choose the operating date these costs belong to.`}
      onClose={() => { if (!dateBusy) setDateDialogOpen(false) }}
      onSubmit={() => void changeSheetDate()}
      busy={dateBusy}
      busyLabel="Changing date…"
      submitLabel="Save new date"
      submitDisabled={!editable || dateBusy || !sheetDate || sheetDate === entry.cost_date}
      dirty={sheetDate !== entry.cost_date}
      maxWidth="xs"
    >
      <Box display="grid" gap={1.5}>
        <TextField
          autoFocus required type="date" label="New sheet date" value={sheetDate}
          onChange={event => { setSheetDate(event.target.value); setDateError('') }}
          InputLabelProps={{ shrink: true }}
          helperText="The sheet keeps its ID, cost lines, locked rates and AFE budget. Cumulative totals and reports use the new date."
        />
        <Alert severity="info">Only Draft sheets can change date. A date already used by another active sheet for this well and AFE is rejected.</Alert>
        {dateError && <Alert severity="error">{dateError}</Alert>}
      </Box>
    </FormDialog>

    <FormDialog open={Boolean(statusAction)} title={statusTitle} subtitle={statusSubtitle} onClose={() => { if (!statusBusy) setStatusAction(null) }} onSubmit={() => void completeStatusAction()} busy={statusBusy} submitLabel={statusAction === 'submit' ? 'Submit daily sheet' : 'Reopen as Draft'} submitDisabled={statusAction === 'reopen' && statusRemarks.trim().length < 3}>
      <Box display="grid" gap={1.5}>
        {statusAction === 'reopen' && Math.floor((Date.now() - Date.parse(`${entry.cost_date}T00:00:00Z`)) / 86_400_000) > 30 && <Alert severity="warning">
          This sheet is more than 30 days old, so reopening it is recorded as an amendment and needs the daily-cost amendment permission.
        </Alert>}
        {statusAction === 'submit' && checksEnabled && openCheckCounts.open > 0 && <Alert severity={openCheckCounts.warnings ? 'warning' : 'info'}>
          Entry checks still open on this sheet: {entryCheckSummary(openCheckCounts)}. They do not stop the submission,
          but once the sheet is submitted a value can only be corrected or kept as entered after it is reopened.
        </Alert>}
        <TextField label={statusAction === 'reopen' ? 'Reopen reason (required)' : 'Submission remarks (optional)'} value={statusRemarks} onChange={event => setStatusRemarks(event.target.value)} multiline minRows={2} inputProps={{ maxLength: 500 }} helperText={statusAction === 'reopen' ? 'At least 3 characters; recorded in the audit trail.' : 'Optional note recorded with the submission.'}/>
        {statusError && <Alert severity="error">{statusError}</Alert>}
      </Box>
    </FormDialog>

    <FormDialog open={importOpen} title="Import daily actuals" subtitle="Upload one CSV or Excel file. Rows are validated as a batch; invalid files make no changes and existing lines are retained." onClose={() => { if (!importBusy) setImportOpen(false) }} onSubmit={() => void importDailyCosts()} busy={importBusy} submitLabel={`Validate and import${importRows.length ? ` (${importRows.length})` : ''}`} submitDisabled={!importRows.length || !editable} maxWidth="md">
      <Box display="grid" gap={1.4}>
        <Alert severity="info">Use the template for line_type (Service, Consumable, Tangible or Other), activity_code, sub_activity_code and the item/service code. The Activity classifies the line (Planned / UPA / NPT); planned services must include their baseline_service_rate_id, while UPA/NPT manual rates require an override reason. An Other row also needs expense_type, unit_rate and a remark, and is deducted from the AFE total. Distinct AFE cost-item rows for the same service and scope are grouped into one service line when imported.</Alert>
        <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
          <Button variant="outlined" startIcon={<CloudUploadOutlined/>} onClick={() => fileInput.current?.click()}>Choose CSV / XLSX</Button>
          <Button variant="text" startIcon={<DownloadOutlined/>} onClick={exportTemplate}>Download CSV template</Button>
          {importFileName && <Typography fontSize={12} color="text.secondary">{importFileName} · {importRows.length} data rows</Typography>}
          <input ref={fileInput} hidden type="file" accept=".csv,.xlsx,.xls" onChange={event => { void readImportFile(event.target.files?.[0]); event.target.value = '' }}/>
        </Box>
        {importRows.length > 0 && <Paper variant="outlined" sx={{ p: 1.3, borderRadius: 1.5 }}>
          <Typography fontSize={12} fontWeight={700}>Import preview</Typography>
          <Typography color="text.secondary" fontSize={11} mt={.35}>First row: {Object.entries(importRows[0]).filter(([, value]) => value).slice(0, 6).map(([key, value]) => `${key}: ${value}`).join(' · ')}</Typography>
          <Typography color="text.secondary" fontSize={10.5} mt={.4}>The import is all-or-nothing. Validate errors below before retrying.</Typography>
        </Paper>}
        {importErrors.length > 0 && <Alert severity="error"><Typography fontSize={12} fontWeight={700}>Import validation found {importErrors.length} issue{importErrors.length === 1 ? '' : 's'}:</Typography><Box component="ul" sx={{ mb: 0, mt: .6, pl: 2.2 }}>{importErrors.map((error, index) => <li key={`${index}-${error}`}><Typography fontSize={11.5}>{error}</Typography></li>)}</Box></Alert>}
        {importError && <Alert severity="error">{importError}</Alert>}
      </Box>
    </FormDialog>
  </>
}

function LineGroup({
  title, subtitle, count, rows, columns, editable, canExport, onExport, onAdd, onImport, addLabel,
  onAddFromSet, selectable = false, selectedCount = 0, onSelectionChange, onBulkEdit, bulkEditLabel, onBulkDelete,
  selectionResetKey, total, unplannedTotal,
}: {
  title: string; subtitle: string; count: number; rows: GridLine[]; columns: ColDef<GridLine>[]; editable: boolean
  canExport: boolean; onExport: (format: 'csv' | 'xlsx' | 'pdf', count: number) => Promise<void>
   onAdd?: () => void; onImport?: () => void; addLabel?: string; onAddFromSet?: () => void
  selectable?: boolean; selectedCount?: number; onSelectionChange?: (rows: GridLine[]) => void
  onBulkEdit?: () => void; bulkEditLabel?: string; selectionResetKey?: number
  onBulkDelete?: () => void
  total?: string
  /** Formatted cost booked against unplanned sections (outside the AFE) inside this group. */
  unplannedTotal?: string
}) {
  return <Paper variant="outlined" sx={{ borderRadius: 1.5, overflow: 'hidden' }}>
    <Box display="flex" justifyContent="space-between" alignItems="center" gap={1.5} flexWrap="wrap" p={1.8}>
      <Box><Typography fontWeight={800} fontSize={14}>{title} <Typography component="span" fontSize={12} color="text.secondary" fontWeight={600}>({count})</Typography></Typography><Typography color="text.secondary" fontSize={11.2} mt={.25}>{subtitle}</Typography></Box>
      {editable && <Box display="flex" gap={.7} flexWrap="wrap">
         {onImport && <Button size="small" onClick={onImport} startIcon={<CloudUploadOutlined sx={{ fontSize: 17 }}/>}>Import</Button>}
        {onAddFromSet && <Button size="small" variant="outlined" onClick={onAddFromSet} startIcon={<PlaylistAddRounded sx={{ fontSize: 17 }}/>}>Add from set</Button>}
        {onBulkEdit && selectedCount > 0 && <Button size="small" variant="outlined" onClick={onBulkEdit} startIcon={<EditOutlined sx={{ fontSize: 16 }}/>}>{bulkEditLabel ?? 'Bulk edit'} ({selectedCount})</Button>}
        {onBulkDelete && selectedCount > 0 && <Button size="small" color="error" variant="outlined" onClick={onBulkDelete} startIcon={<DeleteOutlineRounded sx={{ fontSize: 17 }}/>}>Delete selected ({selectedCount})</Button>}
         {onAdd && <Button size="small" variant="contained" onClick={onAdd} startIcon={<AddRounded sx={{ fontSize: 17 }}/>}>Add {addLabel ?? (title === 'Services' ? 'service' : title === 'Consumables' ? 'usage' : 'tangible')}</Button>}
      </Box>}
    </Box>
    <DataTable
      rows={rows} columns={columns} rowKey="id"
      searchPlaceholder={`Search ${title.toLowerCase()} by item, activity, vendor or status…`}
      exportName={`daily-cost-${title.toLowerCase()}`} canExport={canExport} onExport={canExport ? onExport : undefined}
      selectable={editable && selectable} onSelectionChange={onSelectionChange} selectionResetKey={selectionResetKey}
    />
    {total && unplannedTotal && <Box display="flex" justifyContent="flex-end" alignItems="center" gap={1} sx={{ px: 2, py: .8, borderTop: '1px dashed', borderColor: 'divider' }} data-testid="daily-cost-group-unplanned-subtotal">
      <Tag tone="warning">Unplanned sections (outside AFE)</Tag>
      <Typography fontSize={11.5} color="text.secondary">of which</Typography>
      <Typography fontSize={12.5} fontWeight={700} className="tnum">{unplannedTotal}</Typography>
    </Box>}
    {total && <Box display="flex" justifyContent="flex-end" alignItems="center" gap={1} sx={{ px: 2, py: 1.1, borderTop: '1px solid', borderColor: 'divider', bgcolor: 'action.hover' }}><Typography fontSize={11.5} color="text.secondary">Table total</Typography><Typography fontSize={13} fontWeight={800} className="tnum">{total}</Typography></Box>}
    {count === 0 && <Typography color="text.secondary" fontSize={11.5} textAlign="center" py={1.2}>No {title.toLowerCase()} recorded for this day yet.</Typography>}
  </Paper>
}
