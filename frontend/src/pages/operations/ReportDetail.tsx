import { useEffect, useRef, useState } from 'react'
import { useOperationsPathTree } from '../../components/operations/ActivityAttribution'
import { activitySaveIdentity, occurrenceName, pathName } from '../../lib/operationsAttribution'
import { Link as RouterLink, useNavigate } from 'react-router-dom'
import { AutoAwesomeOutlined, DownloadRounded, ExpandMoreRounded, HelpOutlineRounded, LockOpenOutlined, MoreHorizRounded, UploadRounded } from '@mui/icons-material'
import {
  Alert,
  Box,
  Button,
  Checkbox,
  Chip,
  CircularProgress,
  Divider,
  FormControlLabel,
  IconButton,
  Menu,
  MenuItem,
  Stack,
  Switch,
  TextField,
  Typography,
} from '@mui/material'
import { AiStatusAlert } from '../../components/assistant/AiStatusAlert'
import { ErrorMessage, FormDialog, PanelDialog, useUnsavedChangesGuard } from '../../components/Common'
import { Caution, RestoreCautions } from '../../components/ui/Caution'
import { BulkAssignDialog } from '../../components/operations/BulkAssignDialog'
import { OpsShellV2, OpsStatusBadge, TourTimelineBar } from '../../components/operations/v2'
import { ActivityGrid } from '../../components/operations/report/ActivityGrid'
import { OpsMilestoneBanner } from '../../components/operations/report/OpsMilestoneBanner'
import { ProgrammeRail } from '../../components/operations/report/ProgrammeRail'
import { RowInspector, type InspectorMode } from '../../components/operations/report/RowInspector'
import { SourceDialog } from '../../components/operations/SourceDialog'
import { SurveyImportDialog } from '../../components/operations/SurveyImportDialog'
import { StudyPanel } from '../../components/operations/StudyPanel'
import { TimelineHoursReview } from '../../components/operations/TimelineHoursReview'
import { SectionCard } from '../../components/ui/SectionCard'
import { useAuth } from '../../context/AuthContext'
import { downloadFile, isRewrittenRequestError } from '../../lib/api'
import { downloadTemplate } from '../../lib/export'
import {
  aiPrefillReport,
  approveReport,
  auditExport,
  generateReportNarratives,
  getBrief,
  getReport,
  listReportRevisions,
  opsReference,
  reconcileMinutes,
  reportTimelineCodes,
  opsReviewTimeline,
  rejectReport,
  reopenReport,
  reviewBrief,
  saveReport,
  submitReadiness,
  submitReport,
  type OpsAiPrefill,
  type OpsBlock,
  type OpsNarratives,
  type OpsReference,
  type OpsReport,
  type OpsReportRevision,
  type OpsSubmitReadiness,
  type OpsReportTimelineCodes,
  type OpsSurvey,
} from '../../lib/operations'
import { printDailyReport } from '../../lib/operationsPdf'
import {
  formatTourWindow,
  formatWatAudit,
  formatWatDateTime,
  formatWatDisplayDate,
  fromWatDateTimeInput,
  parseInstant,
  toWatDateTimeInput,
  WAT_LABEL,
} from '../../lib/time'

const editFields = [
  'sequence_no',
  'started_at',
  'ended_at',
  'duration_minutes',
  'phase_raw',
  // Criteria in review order. Hole Section, Phase and Activity are Master Data;
  // Sub-phase, Operations, Cause and the responsible agency label are Code
  // Library lists. The Activity decides ``classification``.
  'hole_section_id',
  'phase_id',
  'sub_phase_id',
  'activity_id',
  'classification',
  'allocation',
  'is_productive',
  'classification_source',
  'classification_evidence',
  'source_page',
  'source_bbox',
  'cause_code',
  'operation_id',
  'responsible_agency_id',
  'depth_from_m',
  'depth_to_m',
  'tvd_from_m',
  'tvd_to_m',
  'bit_depth_m',
  'mud_weight_ppg',
  'footage_m',
  'rotating_hours',
  'rop_m_per_hr',
  'rop_basis',
  'vendor_id',
  'responsible_party',
  'reason',
  'narrative',
  'confidence',
  'review_state',
  // The visible comparison travels with the block so a save does not silently
  // reset an engineer's accept/edit decision back to "suggested".
  'timeline_comparison',
  'timeline_review_state',
  'timeline_note',
  // The sequence code travels with the block so saving a draft never drops the
  // link between a line and the programme activity it logs. The item id travels
  // beside it: sequence numbers are positional, ids are not (G15).
  'progress_reading',
  'timeline_code',
  'timeline_plan_item_id',
  'slow_progress_hours',
] as const

type Block = Pick<
  OpsBlock,
  | (typeof editFields)[number]
  | 'source_activity_code'
  | 'source_activity_label'
  | 'source_operation_label'
  | 'source_phase_label'
  | 'source_mark_label'
  | 'source_cause_label'
  // Labels the API resolves, so the register prints the criterion's own text.
  | 'hole_section_label'
  | 'phase_label'
  | 'sub_phase_label'
  | 'activity_label'
  | 'activity_type'
  | 'operation_code'
  | 'operation_name'
  | 'cause_label'
  | 'responsible_agency_label'
  | 'timeline_variance_days'
  | 'timeline_planned_days'
  | 'timeline_actual_days'
  | 'timeline_basis'
  | 'timeline_reviewed_by'
  | 'timeline_reviewed_at'
  // Hours: planned comes from the programme, actual from the engineer (or the
  // logged duration when nobody corrected it), and the variance follows.
  | 'timeline_plan_item_id'
  | 'timeline_plan_step_no'
  | 'timeline_plan_label'
  | 'timeline_planned_hours'
  | 'timeline_actual_hours'
  | 'timeline_system_actual_hours'
  | 'timeline_variance_hours'
  | 'timeline_actual_edited'
  // The state of the code this line logs. An open code has no verdict — only
  // progress and the hours it still owes.
  | 'timeline_sequence_state'
  | 'timeline_split_state'
  | 'path_id'
  | 'section_instance_id'
  | 'split_group_id'
  | 'split_part'
  | 'split_count'
> & { id: string }

const surveyFields = {
  md_m: 'MD (m)',
  tvd_m: 'TVD (m)',
  inc_deg: 'Inclination (°)',
  azi_deg: 'Azimuth (°)',
  ns_m: 'N/S (m)',
  ew_m: 'E/W (m)',
  vsec_m: 'Vertical section (m)',
  dls_deg_per_30m: 'Dogleg (°/30 m)',
}

const newSurvey = (): OpsSurvey => ({
  md_m: null,
  tvd_m: null,
  vsec_m: null,
  dls_deg_per_30m: null,
  inc_deg: null,
  azi_deg: null,
  ns_m: null,
  ew_m: null,
  source: 'manual',
  tool: '',
})

const CAUTION_PAGE = 'operations-report-detail'

export default function OperationsReportDetail({
  id,
  includeDeleted,
  onClose,
  onChanged,
  peek = false,
}: {
  id: string
  includeDeleted: boolean
  onClose: (report: OpsReport | null) => void
  onChanged: () => Promise<void>
  /**
   * Read-only peek from the register (decision D2): the report opens in a
   * dialog over the register with every edit action off. The full page at
   * /operations/reports/:id is the editing surface.
   */
  peek?: boolean
}) {
  const { can, user } = useAuth()
  // The page is one work area: the activity log. Everything else is a
  // collapsible band under the header — never a tab that hides the grid.
  const [band, setBand] = useState<'' | 'measurements' | 'sources' | 'revisions'>('')
  const [revisions, setRevisions] = useState<OpsReportRevision[] | null>(null)
  const [revisionsBusy, setRevisionsBusy] = useState(false)
  const [assignConfirmIds, setAssignConfirmIds] = useState<string[] | null>(null)
  const [splitNotes, setSplitNotes] = useState<string[]>([])
  const openBand = (name: 'measurements' | 'sources' | 'revisions') => {
    setBand((current) => {
      const next = current === name ? '' : name
      if (next === 'revisions' && report && revisions === null && !revisionsBusy) {
        setRevisionsBusy(true)
        listReportRevisions(report.id)
          .then(setRevisions)
          .catch((e) => setError((e as Error).message))
          .finally(() => setRevisionsBusy(false))
      }
      return next
    })
  }
  const [report, setReport] = useState<OpsReport | null>(null)
  const [ref, setRef] = useState<OpsReference | null>(null)
  const [brief, setBrief] = useState('')
  const [briefError, setBriefError] = useState('')
  const [header, setHeader] = useState<Partial<OpsReport>>({})
  const [blocks, setBlocks] = useState<Block[]>([])
  const nextLocalBlock = useRef(0)
  const attribution = useOperationsPathTree(report?.well_id, report?.scope === 'drilling')
  const [surveys, setSurveys] = useState<OpsSurvey[]>([])
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [clockNotes, setClockNotes] = useState<string[]>([])
  // Set when the API reports that the request was rewritten on the way to it
  // (the browser sent POST, the server received GET) — see the inline banner.
  const [rewrittenRequest, setRewrittenRequest] = useState(false)
  const [remove, setRemove] = useState<Block | null>(null)
  const [source, setSource] = useState(false)
  const [reject, setReject] = useState(false)
  const [reason, setReason] = useState('')
  const [reopenOpen, setReopenOpen] = useState(false)
  const [reopenRemarks, setReopenRemarks] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [bulkOpen, setBulkOpen] = useState(false)
  // The workspace's own state: which line the inspector holds, what it is showing,
  // and which lines the assignment picker is working on. Nothing here is a dialog
  // stacked over another dialog.
  const [inspectId, setInspectId] = useState<string | null>(null)
  const [inspectorMode, setInspectorMode] = useState<InspectorMode>('line')
  const navigate = useNavigate()
  const [surveyImportOpen, setSurveyImportOpen] = useState(false)
  const [timelineCodes, setTimelineCodes] = useState<OpsReportTimelineCodes | null>(null)
  const [selected, setSelected] = useState<Block[]>([])
  // Bumped on every load so a stale selection never carries onto a new report.
  const [selectionKey, setSelectionKey] = useState(0)
  // The hours review is a controlled dialog: the page owns the submission so it
  // can reload the report and echo the server's own variance back to the user.
  const [timelineOpen, setTimelineOpen] = useState(false)
  const [timelineError, setTimelineError] = useState('')
  const [activityMenuAnchor, setActivityMenuAnchor] = useState<HTMLElement | null>(null)

  // WellSenseIQ AI narrative generator & AI extraction prefill state
  const [narUseAi, setNarUseAi] = useState(true)
  const [narFocus, setNarFocus] = useState('')
  const [narBusy, setNarBusy] = useState(false)
  const [narratives, setNarratives] = useState<OpsNarratives | null>(null)
  const [prefillBusy, setPrefillBusy] = useState(false)
  const [prefillResult, setPrefillResult] = useState<OpsAiPrefill | null>(null)
  // The server's own submit checklist, read after every save so the engineer sees
  // what is still outstanding instead of discovering it from a bare 422.
  const [readiness, setReadiness] = useState<OpsSubmitReadiness | null>(null)
  const [readinessBusy, setReadinessBusy] = useState(false)


  const reset = (r: OpsReport) => {
    setConfirmed(false)
    setReport(r)
    setHeader({})
    setBlocks(r.blocks)
    setSurveys(r.surveys)
    setSelected([])
    setSelectionKey((n) => n + 1)
    setDirty(false)
  }

  /**
   * Read the submit checklist for the saved report. Deliberately silent on
   * failure: a checklist that cannot be loaded must never stop the editor working,
   * and Submit still answers with the same sentences if pressed.
   */
  const refreshReadiness = (reportId = id) => {
    if (!reportId) return Promise.resolve()
    setReadinessBusy(true)
    return submitReadiness(reportId)
      .then((next) => setReadiness(next))
      .catch(() => setReadiness(null))
      .finally(() => setReadinessBusy(false))
  }

  useEffect(() => {
    let current = true
    setError('')
    setRewrittenRequest(false)
    setBrief('')
    setBriefError('')
    setNarratives(null)
    setPrefillResult(null)
    setReport(null)
    if (id)
      Promise.all([getReport(id, includeDeleted), opsReference(), reportTimelineCodes(id).catch(() => null)])
        .then(([r, refs, codes]) => {
          if (current) {
            reset(r)
            setRef(refs)
            setTimelineCodes(codes)
            void refreshReadiness(id)
          }
        })
        .catch((e) => {
          if (current) setError((e as Error).message)
        })
    void getBrief(id, includeDeleted)
      .then((b) => {
        if (current) setBrief(b.summary)
      })
      .catch((e) => {
        if (current) setBriefError((e as Error).message)
      })
    return () => {
      current = false
    }
  }, [id, includeDeleted])

  /** Re-read the report after a bulk or review action, keeping the bands as they are. */
  const load = () => {
    void refreshReadiness()
    return Promise.all([getReport(id, includeDeleted), reportTimelineCodes(id).catch(() => null)])
      .then(([r, codes]) => {
        reset(r)
        setTimelineCodes(codes)
      })
      .catch((e) => setError((e as Error).message))
  }

  const refreshBrief = () => {
    setBriefError('')
    return getBrief(id, includeDeleted)
      .then((b) => setBrief(b.summary))
      .catch((e) => setBriefError((e as Error).message))
  }

  const editable =
    !!report &&
    !peek &&
    !report.is_deleted &&
    ['draft', 'in_review', 'rejected'].includes(report.status) &&
    can('ops-report:update')

  // The checklist applies only while the report can still be submitted. A dirty
  // draft's stored figures are stale, so the panel says so instead of listing
  // reasons that the unsaved edits may already have fixed.
  const canSubmitNow =
    !!report &&
    !report.is_deleted &&
    ['draft', 'in_review', 'rejected'].includes(report.status)
  const submitBlockers =
    canSubmitNow && !dirty && can('ops-report:submit') && readiness ? readiness.blockers : []
  const submitBlocked = submitBlockers.length > 0

  const approvalBlock = report?.status === 'submitted' && can('ops-report:approve')
    ? !report.submitted_by_user_id
      ? 'The submitter could not be verified. Reopen and resubmit this report before approval.'
      : report.submitted_by_user_id === user?.id
        ? 'A different authorized user must approve your submission.'
        : ''
    : ''

  const mayReopen =
    !!report &&
    !report.is_deleted &&
    ['submitted', 'approved'].includes(report.status) &&
    can('ops-report:reopen')

  // The assign surface is a full page (figure 13, decision D3); the in-cell
  // sequence menu in the grid stays for fast re-coding.
  const openAssign = async (lines: Block[]) => {
    const ids = lines.map((b) => b.id).filter(Boolean)
    if (!ids.length) return
    if (dirty) {
      setAssignConfirmIds(ids)
      return
    }
    navigate(`/operations/reports/${report?.id ?? id}/assign?blocks=${encodeURIComponent(ids.join(','))}`)
  }

  const confirmSaveAndAssign = async () => {
    const ids = assignConfirmIds
    if (!ids) return
    setAssignConfirmIds(null)
    const saved = await persist()
    if (!saved) return
    navigate(`/operations/reports/${report?.id ?? id}/assign?blocks=${encodeURIComponent(ids.join(','))}`)
  }

  const updateHeader = (patch: Partial<OpsReport>) => {
    setDirty(true)
    setHeader((prev) => ({ ...prev, ...patch }))
  }

  const persist = async (updatedBlocks = blocks) => {
    if (!report || !editable || busy) return false
    setBusy(true)
    setError('')
    setNotice('')
    setClockNotes([])
    try {
      const payload = updatedBlocks.map((b, i) => ({
        ...Object.fromEntries(editFields.map((k) => [k, b[k]])),
        ...activitySaveIdentity(b),
        sequence_no: i + 1,
        review_state: b.review_state === 'suggested' && confirmed ? 'accepted' : b.review_state,
      }))
      const r = await saveReport(report.id, {
        expected_updated_at: report.updated_at,
        confirm_review: confirmed,
        report: header,
        blocks: payload,
        surveys,
      })
      reset(r)
      void reportTimelineCodes(r.id).then(setTimelineCodes).catch(() => {})
      setClockNotes(r.clock_notes ?? [])
      setSplitNotes(r.split_notes ?? [])
      void refreshBrief()
      void refreshReadiness(r.id)
      void onChanged()
      setNotice(
        r.extraction_status === 'needs_review'
          ? 'Draft saved. Confirm remaining extracted suggestions before submitting.'
          : 'Draft saved. Submit when ready.',
      )
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setBusy(false)
    }
  }

  const transition = async (action: 'submit' | 'approve' | 'reject' | 'reopen') => {
    if (!report || dirty) return
    setBusy(true)
    setError('')
    setNotice('')
    setRewrittenRequest(false)
    try {
      const r =
        action === 'submit'
          ? await submitReport(report.id, report.updated_at)
          : action === 'approve'
            ? await approveReport(report.id)
            : action === 'reject'
              ? await rejectReport(report.id, reason)
              : await reopenReport(report.id, reopenRemarks.trim())
      reset(r)
      if (action === 'reopen') setRevisions(null)
      void refreshReadiness()
      void onChanged()
      void refreshBrief()
      setReject(false)
      setReopenOpen(false)
      setNotice(
        action === 'reopen'
          ? 'Report reopened to editable draft. Update any fields or activity blocks, save, and submit when ready.'
          : `Report ${r.status}.`,
      )
    } catch (e) {
      setError((e as Error).message)
      // The clearest signal that the network path rewrote the request: keep the
      // remedies on screen instead of only the top-right pop-up.
      if (isRewrittenRequestError(e)) setRewrittenRequest(true)
      // The refusal and this checklist are the same arithmetic: re-read it so the
      // reason stays on screen with every other outstanding item.
      if (action === 'submit') void refreshReadiness()
    } finally {
      setBusy(false)
    }
  }

  const runAiPrefill = async () => {
    if (!report || !editable || dirty || prefillBusy) return
    setPrefillBusy(true)
    setError('')
    setNotice('')
    try {
      const res = await aiPrefillReport(report.id)
      setPrefillResult(res)
      reset(res.report)
      void refreshBrief()
      void onChanged()
      if (res.ai_used) {
        const parts = []
        if (res.updated_header_fields.length) parts.push(`${res.updated_header_fields.length} header field(s)`)
        if (res.updated_block_count) parts.push(`${res.updated_block_count} activity block(s)`)
        setNotice(
          parts.length
            ? `WellSenseIQ AI refined ${parts.join(' and ')}. Review all suggestions and save when satisfied.`
            : 'WellSenseIQ AI checked the extracted draft — all available fields are already populated.',
        )
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setPrefillBusy(false)
    }
  }

  const runNarratives = async (withAi = narUseAi) => {
    if (!report || narBusy) return
    setNarBusy(true)
    setError('')
    try {
      setNarratives(await generateReportNarratives(report.id, withAi, narFocus.trim()))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setNarBusy(false)
    }
  }

  const applyNarratives = () => {
    if (!narratives || !editable) return
    const patch: Partial<OpsReport> = {}
    if (narratives.operation_summary) patch.operation_summary = narratives.operation_summary
    if (narratives.forward_plan) patch.forward_plan = narratives.forward_plan
    if (narratives.hse_summary) patch.hse_summary = narratives.hse_summary
    updateHeader(patch)
    setNotice('Generated D&C narratives applied to the draft fields — review, edit as needed, and click Save draft.')
  }

  const h = (field: keyof OpsReport) => (field in header ? header[field] : report?.[field])

  /**
   * Add a line straight into the draft, either spanning a clicked TourTimelineBar gap
   * or one hour after the previous line ended.
   */
  const addBlock = (customStartIso?: string, customEndIso?: string) => {
    const startDate = customStartIso
      ? parseInstant(customStartIso)
      : parseInstant(blocks.at(-1)?.ended_at ?? report?.period_start_at)
    if (!startDate) return
    const endDate = customEndIso
      ? parseInstant(customEndIso) ?? new Date(startDate.getTime() + 3600000)
      : new Date(startDate.getTime() + 3600000)
    const durationMinutes = Math.max(1, Math.round((endDate.getTime() - startDate.getTime()) / 60_000))
    const id = `new-${++nextLocalBlock.current}`
    const block: Block = {
      id,
      sequence_no: blocks.length + 1,
      started_at: startDate.toISOString(),
      ended_at: endDate.toISOString(),
      duration_minutes: durationMinutes,
      phase_raw: '',
      path_id: null,
      section_instance_id: null,
      hole_section_id: null,
      phase_id: null,
      sub_phase_id: null,
      activity_id: null,
      classification: 'Planned',
      allocation: 'PT',
      is_productive: true,
      classification_source: 'reviewer',
      cause_code: '',
      operation_id: null,
      responsible_agency_id: null,
      depth_from_m: null,
      depth_to_m: null,
      tvd_from_m: null,
      tvd_to_m: null,
      bit_depth_m: null,
      mud_weight_ppg: null,
      footage_m: null,
      rotating_hours: null,
      rop_m_per_hr: null,
      rop_basis: 'rotating',
      vendor_id: null,
      responsible_party: '',
      reason: '',
      narrative: '',
      confidence: '1',
      review_state: 'edited',
      timeline_code: null,
      timeline_plan_item_id: null,
    } as unknown as Block
    setBlocks((current) => [...current, block])
    setInspectId(id)
    setInspectorMode('line')
    setDirty(true)
    setBand('')
  }

  const guard = useUnsavedChangesGuard({
    when: dirty,
    onSave: async () => persist(),
    title: 'Close with unsaved report changes?',
  })

  if (!report)
    return (
      <PanelDialog open title="Daily report" maxWidth={false} onClose={() => onClose(null)}>
        {error ? <ErrorMessage message={error} /> : <Typography role="status">Loading daily report…</Typography>}
      </PanelDialog>
    )

  const print = async () => {
    setBusy(true)
    try {
      await printDailyReport(report, brief)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const totals = { Planned: 0, UPA: 0, NPT: 0 }
  const allocTotals = { PT: 0, UPA: 0, NPT: 0 }
  let spMinutesTotal = 0
  for (const b of blocks) {
    const mins = Math.round(b.duration_minutes || 0)
    totals[b.classification] += mins
    if (b.allocation === 'NPT') allocTotals.NPT += mins
    else if (b.allocation === 'UPA') allocTotals.UPA += mins
    else if (b.allocation === 'SP') {
      allocTotals.PT += mins
      spMinutesTotal += mins
    } else {
      allocTotals.PT += mins
      const spm = Math.round(Number(b.slow_progress_hours ?? 0) * 60)
      spMinutesTotal += Math.max(0, Math.min(mins, spm))
    }
  }
  const actDays = reconcileMinutes(
    [['Planned', totals.Planned], ['UPA', totals.UPA], ['NPT', totals.NPT]] as const,
    1440,
    3,
  )
  const allocDays = reconcileMinutes(
    [['PT', allocTotals.PT], ['UPA', allocTotals.UPA], ['NPT', allocTotals.NPT]] as const,
    1440,
    3,
  )
  const gap = report.period_minutes - totals.Planned - totals.UPA - totals.NPT

  const numField = (k: keyof OpsReport, label: string, helper?: string) => (
    <TextField
      key={k}
      size="small"
      label={label}
      helperText={helper}
      disabled={!editable}
      value={h(k) ?? ''}
      onChange={(e) => {
        const raw = e.target.value
        if (k === 'day_number' || k === 'pob_count') {
          updateHeader({ [k]: raw ? Number(raw) : null })
        } else {
          updateHeader({ [k]: raw || null })
        }
      }}
    />
  )

  const textField = (k: keyof OpsReport, label: string, full = false) => (
    <TextField
      key={k}
      size="small"
      sx={full ? { gridColumn: '1 / -1' } : undefined}
      label={label}
      disabled={!editable}
      value={h(k) ?? ''}
      onChange={(e) => updateHeader({ [k]: e.target.value })}
    />
  )

  const reportHeading = `${report.is_deleted ? 'Deleted daily report' : report.extraction_status === 'needs_review' ? 'Review extracted report' : 'Daily report'} · ${report.well_code_snapshot} · ${formatWatDisplayDate(report.report_date) || report.report_date}`
  const reportSub = `${report.rig_code_snapshot || 'Rig —'} / ${report.scope} · ${report.report_type} ${report.report_no_text} · ${formatTourWindow(report.period_start_at, report.period_end_at, report.report_date)}`

  // The page header's actions — wraps cleanly on any viewport width.
  const headerActions = (
          <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap" useFlexGap justifyContent="flex-end">
            <Button size="small" onClick={() => onClose(report)} disabled={busy} color="inherit">
              {editable ? 'Cancel' : 'Close'}
            </Button>
            {can('assistant:read') && !dirty && <Button
              size="small"
              variant="outlined"
              startIcon={<HelpOutlineRounded/>}
              onClick={() => navigate(`/assistant?context=operations_report&record_id=${encodeURIComponent(report.id)}&q=${encodeURIComponent(`Summarize report ${report.report_no_text}`)}`)}
            >
              Ask about report
            </Button>}
            {!dirty && (
              <>
                <Button
                  size="small"
                  variant="outlined"
                  component={RouterLink}
                  to={`/operations/summary?well=${encodeURIComponent(report.well_id)}&scope=${encodeURIComponent(report.scope)}`}
                >
                  Sequence ledger
                </Button>
                <Button
                  size="small"
                  variant="outlined"
                  component={RouterLink}
                  to={`/operations/well-path?well=${encodeURIComponent(report.well_id)}&scope=${encodeURIComponent(report.scope)}`}
                >
                  Well path &amp; diagram
                </Button>
              </>
            )}
            {!dirty && report.extraction_status === 'needs_review' && (
              <Button
                size="small"
                component={RouterLink}
                to={`/operations/reports/${report.id}/review`}
                variant="contained"
                color="warning"
              >
                Review extraction
              </Button>
            )}
            {can('ops-report:print') && (
              <Button size="small" variant="outlined" onClick={print} disabled={busy || dirty}>
                Report PDF
              </Button>
            )}
            {mayReopen && (
              <Button
                size="small"
                variant="outlined"
                color="warning"
                startIcon={<LockOpenOutlined />}
                disabled={busy}
                onClick={() => {
                  setReopenRemarks('')
                  setError('')
                  setReopenOpen(true)
                }}
              >
                Reopen as draft
              </Button>
            )}
            {editable && (
              <Button size="small" variant="contained" disabled={busy} onClick={() => void persist()}>
                {confirmed ? 'Save reviewed draft' : 'Save draft'}
              </Button>
            )}
            {!report.is_deleted &&
              can('ops-report:submit') &&
              ['draft', 'in_review', 'rejected'].includes(report.status) && (
                <Button
                  size="small"
                  variant="outlined"
                  disabled={busy || dirty}
                  onClick={() => void transition('submit')}
                >
                  {readinessBusy ? 'Checking…' : submitBlocked ? `Submit (${readiness?.blocker_count} to fix)` : 'Submit'}
                </Button>
              )}
            {!report.is_deleted && report.status === 'submitted' && can('ops-report:approve') && (
              <>
                <Button size="small" variant="contained" disabled={busy || !!approvalBlock} onClick={() => void transition('approve')}>
                  Approve
                </Button>
                <Button
                  size="small"
                  variant="outlined"
                  color="error"
                  disabled={busy}
                  onClick={() => {
                    setReason('')
                    setReject(true)
                  }}
                >
                  Reject
                </Button>
              </>
            )}
          </Stack>
  )

  const pageBody = (
    <>
          <RestoreCautions page={CAUTION_PAGE}/>
          {error && <ErrorMessage message={error} />}
          {rewrittenRequest && (
            <Alert severity="warning" onClose={() => setRewrittenRequest(false)} role="alert" sx={{ alignItems: 'flex-start' }}>
              <Typography fontWeight={700} fontSize={13} mb={0.5}>This action was blocked on the way to the server</Typography>
              <Typography fontSize={13} mb={0.5}>
                The browser sent the request correctly (POST), but something on the network path — a web filter,
                antivirus web protection, proxy or browser extension — rewrote it into a GET, so the server refused it.
                This is not a problem with the report or with your permissions.
              </Typography>
              <Typography component="div" fontSize={13}>
                <ol style={{ margin: '4px 0 0 18px', padding: 0 }}>
                  <li>Try a private/incognito window with extensions off, or another browser.</li>
                  <li>Try another network (for example a phone hotspot) — if that works, the network filter is the cause.</li>
                  <li>Check the browser console entry for this request: status 405 (instead of 200/4xx) with a “proxy, security filter or browser extension” message confirms the rewrite.</li>
                  <li>Ask the administrator to allow this application on the network, or to check the API log for a “Method not allowed” line showing the rewritten method.</li>
                </ol>
              </Typography>
            </Alert>
          )}
          {clockNotes.length > 0 && <Caution cautionKey="printed-close-normalised" page={CAUTION_PAGE} signature={[report.id, report.updated_at, ...clockNotes]}>
            {clockNotes.join(' ')} The block records the corrected instant and its evidence; no submitted or approved report was changed.
          </Caution>}
          {splitNotes.length > 0 && (
            <Alert severity={splitNotes.some((n) => n.toLowerCase().includes('quarantine')) ? 'warning' : 'info'} onClose={() => setSplitNotes([])}>
              <Typography fontWeight={700} fontSize={13} mb={0.25}>Cross-boundary split notes</Typography>
              <Box component="ul" sx={{ m: 0, pl: 2.25, fontSize: 12.5, lineHeight: 1.5 }}>
                {splitNotes.map((note, idx) => (
                  <li key={idx}>{note}</li>
                ))}
              </Box>
            </Alert>
          )}
          {notice && (
            <Alert severity="success" onClose={() => setNotice('')}>
              {notice}
            </Alert>
          )}
          {prefillResult?.ai_error && (
            <AiStatusAlert
              message={prefillResult.ai_error}
              errorCode={prefillResult.ai_error_code}
              model={prefillResult.ai_model}
              busy={prefillBusy}
              fallbackNote="All deterministically extracted MDs, TVDs, wellbore parameters, surveys and time blocks remain intact below."
              onRetry={() => void runAiPrefill()}
              onDismiss={() => setPrefillResult(null)}
            />
          )}
          {report.status === 'rejected' && (
            <Caution cautionKey="returned-for-correction" page={CAUTION_PAGE} signature={[report.id, report.rejection_reason ?? '']}>
              Returned for correction: {report.rejection_reason}
            </Caution>
          )}
          {report.reopened_at && (
            <Caution cautionKey="report-reopened" page={CAUTION_PAGE} severity="info" signature={[report.id, report.reopened_at]}>
              Last reopened by <strong>{report.reopened_by || 'workspace user'}</strong> on{' '}
              <strong>{formatWatDateTime(report.reopened_at)}</strong>
              {report.reopen_reason ? ` — Reason: ${report.reopen_reason}` : ''}.
            </Caution>
          )}
          {approvalBlock && !report.is_deleted && <Alert severity="info">{approvalBlock}</Alert>}
          {['submitted', 'approved'].includes(report.status) && !report.is_deleted && (
            <Alert severity="success">
              This report is <strong>{report.status}</strong>
              {report.approved_at
                ? ` (approved by ${report.approved_by || 'approver'} on ${formatWatDateTime(report.approved_at)})`
                : report.submitted_at
                  ? ` (submitted by ${report.submitted_by || 'engineer'} on ${formatWatDateTime(report.submitted_at)})`
                  : ''}
              . {mayReopen ? 'Click “Reopen as draft” with remarks if you need to revise any entry.' : 'Read-only.'}
            </Alert>
          )}
          {report.is_deleted && (
            <Caution cautionKey="report-deleted" page={CAUTION_PAGE} severity="info" signature={[report.id]}>
              This report is read-only. Restore it from the register before making changes.
            </Caution>
          )}
          {!report.is_deleted && report.extraction_status === 'needs_review' && (
            <Caution cautionKey="extraction-needs-review" page={CAUTION_PAGE} severity="info" signature={[report.id, report.current_extraction_id]}>
              Extracted fields and blocks are prefilled as suggestions — including Measured Depths (MD), True Vertical
              Depths (TVD), bit depth, casing, mud, BHA, surveys, narratives and WAT activity blocks. Verify, adjust any
              value, and save the reviewed draft.
            </Caution>
          )}
          {submitBlockers.length > 0 && (
            <Alert severity="warning" data-testid="submit-blockers">
              <Typography fontWeight={700} fontSize={13} mb={0.5}>
                {submitBlockers.length === 1
                  ? 'One item still stops this report being submitted:'
                  : `${submitBlockers.length} items still stop this report being submitted:`}
              </Typography>
              <Box component="ol" sx={{ m: 0, pl: 2.25, fontSize: 12.5, lineHeight: 1.55 }}>
                {submitBlockers.map((blocker, index) => (
                  <li key={index}>{blocker}</li>
                ))}
              </Box>
              <Typography variant="caption" color="text.secondary" display="block" mt={0.75}>
                These are the server's own checks, so what you see here is exactly what Submit would refuse with.
              </Typography>
            </Alert>
          )}
          {/* Submitting is the act that closes an overrun. Say so before the button,
              not after: a code that leaves the month open has no outcome at all. */}
          {!dirty && readiness?.would_confirm && readiness.would_confirm.length > 0 && (
            <Alert severity="info" data-testid="submit-would-confirm">
              <Typography fontWeight={700} fontSize={13} mb={0.5}>
                Submitting will finish {readiness.would_confirm.length} sequence
                {readiness.would_confirm.length === 1 ? '' : 's'} that ran over plan
              </Typography>
              <Box component="ul" sx={{ m: 0, pl: 2.25, fontSize: 12.5, lineHeight: 1.55 }}>
                {readiness.would_confirm.map((row) => (
                  <li key={row}>{row}</li>
                ))}
              </Box>
              <Typography variant="caption" color="text.secondary" display="block" mt={0.75}>
                Each is closed on the confirmed hours logged so far, recorded as finished by the submission rather
                than by a person, one Audit Log line per sequence. Turn this off in Settings → Sequence if your
                workspace closes activities by hand.
              </Typography>
            </Alert>
          )}
          {editable &&
            (report.current_extraction_id || blocks.some((b) => b.review_state === 'suggested')) &&
            can('ops-report:review') && (
            <FormControlLabel
              control={
                <Checkbox
                  checked={confirmed}
                  onChange={(e) => {
                    setConfirmed(e.target.checked)
                    setDirty(true)
                  }}
                />
              }
              label="I checked the source, scope, MD/TVD depths, wellbore parameters and WAT time allocations. Accept the remaining suggestions when I save."
            />
          )}

        {!report.is_deleted && (
          <OpsMilestoneBanner report={report} dirty={dirty} onSaved={load} />
        )}

        {/* Collapsible bands: the grid stays the page; the rest is one disclosure away. */}
        <Box display="flex" gap={0.75} mb={1.25} flexWrap="wrap" role="group" aria-label="Report sections">
          <Button
            size="small"
            variant={band === 'measurements' ? 'contained' : 'outlined'}
            onClick={() => openBand('measurements')}
            aria-expanded={band === 'measurements'}
            startIcon={<ExpandMoreRounded sx={{ transform: band === 'measurements' ? 'rotate(180deg)' : 'none', transition: 'transform 160ms' }} />}
          >
            Measurements, wellbore & narratives
          </Button>
          <Button
            size="small"
            variant={band === 'sources' ? 'contained' : 'outlined'}
            onClick={() => openBand('sources')}
            aria-expanded={band === 'sources'}
            startIcon={<ExpandMoreRounded sx={{ transform: band === 'sources' ? 'rotate(180deg)' : 'none', transition: 'transform 160ms' }} />}
          >
            Sources & surveys ({surveys.length})
          </Button>
          {(report.revision_count ?? 0) > 0 && (
            <Button
              size="small"
              variant={band === 'revisions' ? 'contained' : 'outlined'}
              onClick={() => openBand('revisions')}
              aria-expanded={band === 'revisions'}
              startIcon={<ExpandMoreRounded sx={{ transform: band === 'revisions' ? 'rotate(180deg)' : 'none', transition: 'transform 160ms' }} />}
            >
              Prior revisions ({report.revision_count})
            </Button>
          )}
        </Box>

        {band === 'revisions' && (
          <Box mb={2}>
            <SectionCard
              title="Immutable prior revisions"
              subtitle="Captured automatically before each reopen. Submitted/approved snapshots are read-only."
            >
              {revisionsBusy ? (
                <Box display="flex" alignItems="center" gap={1}>
                  <CircularProgress size={16} />
                  <Typography fontSize={13} color="text.secondary">Loading prior revisions…</Typography>
                </Box>
              ) : !revisions?.length ? (
                <Typography fontSize={13} color="text.secondary">No prior revisions recorded.</Typography>
              ) : (
                <Stack spacing={1.25}>
                  {revisions.map((rev) => (
                    <Box key={rev.id} sx={{ p: 1.25, borderRadius: 1.25, border: '1px solid', borderColor: 'divider' }}>
                      <Stack direction="row" justifyContent="space-between" flexWrap="wrap" gap={1}>
                        <Typography fontWeight={700} fontSize={13}>
                          Revision {rev.revision_no} · {rev.status_snapshot} · {rev.block_count} block(s)
                        </Typography>
                        <Typography fontSize={12} color="text.secondary">
                          Captured {formatWatDateTime(rev.captured_at)} by {rev.captured_by || 'user'}
                        </Typography>
                      </Stack>
                      <Typography fontSize={12} className="ops2-mono" sx={{ mt: 0.4 }}>
                        Logged {(rev.logged_minutes / 60).toFixed(3)} h · Activity type: Planned {(rev.planned_minutes / 60).toFixed(3)} / UPA {(rev.upa_minutes / 60).toFixed(3)} / NPT {(rev.npt_minutes / 60).toFixed(3)} h · Allocation: PT {(rev.pt_minutes / 60).toFixed(3)} / UPA {(rev.alloc_upa_minutes / 60).toFixed(3)} / NPT {(rev.alloc_npt_minutes / 60).toFixed(3)} h{rev.sp_minutes > 0 ? ` · SP (of PT) ${(rev.sp_minutes / 60).toFixed(3)} h` : ''}
                      </Typography>
                      {rev.blocks.some(b => b.path_id || b.section_instance_id) && (
                        <Box component="details" sx={{ mt: 0.5 }}>
                          <Typography component="summary" variant="body2">Saved path and occurrence by line</Typography>
                          {rev.blocks.filter(b => b.path_id || b.section_instance_id).map(b => (
                            <Typography key={b.id} variant="body2" sx={{ overflowWrap: 'anywhere' }}>
                              Line {b.sequence_no} · {pathName(attribution.tree, b.path_id)} · {occurrenceName(attribution.tree, b.section_instance_id)}
                              {b.split_part && b.split_count ? ` · boundary split ${b.split_part}/${b.split_count}` : ''}
                            </Typography>
                          ))}
                        </Box>
                      )}
                      {rev.reopen_reason && (
                        <Typography fontSize={12} color="text.secondary" sx={{ mt: 0.25 }}>
                          Reopen reason: {rev.reopen_reason}
                        </Typography>
                      )}
                    </Box>
                  ))}
                </Stack>
              )}
            </SectionCard>
          </Box>
        )}

        {band === 'measurements' && (
          <Box display="grid" gap={2} gridTemplateColumns={{ xs: 'minmax(0,1fr)', lg: 'minmax(0,3fr) minmax(0,2fr)' }}>
            <Stack spacing={2}>
              <SectionCard
                title="Depths (MD & TVD) & Drilling Performance"
                subtitle="All depths stored in metres (source ft automatically converted on extraction). Edit any prefilled value before saving."
              >
                <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: 'repeat(3,minmax(0,1fr))' }} gap={1.5}>
                  {numField('depth_start_m', 'Starting MD (m)')}
                  {numField('depth_end_m', 'Closing MD (m)')}
                  {numField('progress_m', 'Daily progress (m)')}
                  {numField('tvd_start_m', 'Starting TVD (m)')}
                  {numField(
                    'tvd_m',
                    'Closing TVD (m)',
                    report.tvd_source ? `Basis: ${report.tvd_source}` : undefined,
                  )}
                  {numField('bit_depth_m', 'Bit depth (m)')}
                  {numField('md_auth_m', 'Authorized TD MD (m)')}
                  {numField('rotating_hours', 'Rotating hours (h)')}
                  {numField('cum_rotating_hours', 'Cum. rotating hours (h)')}
                  {numField('est_days', 'Authorized / est. days')}
                  {numField('day_number', 'Day number')}
                  {textField('datum', 'Depth datum (e.g. RKB/RT)')}
                  {numField('pob_count', 'Personnel on board (POB)')}
                </Box>
              </SectionCard>

              <SectionCard
                title="Wellbore, Casing, Drilling Fluid & BHA"
                subtitle="Prefilled from OpenWells casing/section/fluid/BHA blocks and DMR/Summary sheets."
              >
                <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: 'repeat(3,minmax(0,1fr))' }} gap={1.5}>
                  {textField('hole_section_text', 'Hole section')}
                  {numField('hole_size_in', 'Hole size (in)')}
                  {numField('last_casing_size_in', 'Last casing OD (in)')}
                  {numField('last_casing_depth_m', 'Last casing shoe MD (m)')}
                  {textField('mud_type', 'Mud / fluid type')}
                  {numField('mud_weight_ppg', 'Mud weight (ppg)')}
                  {numField('mud_viscosity_sec', 'Funnel viscosity (s/qt)')}
                  {numField('mud_pv_cp', 'Plastic viscosity PV (cP)')}
                  {numField('mud_yp_lbf', 'Yield point YP (lbf/100ft²)')}
                  {textField('bha_summary', 'BHA / completion string summary', true)}
                  {textField('current_status', 'Current status at report cut-off', true)}
                </Box>
              </SectionCard>

              <SectionCard
                title={`Report Metadata, Period (${WAT_LABEL}) & Engineer Narratives`}
                subtitle="Verify header identifiers, WAT period boundaries, 24-hr operation summary, forecast and HSE notes."
              >
                <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1fr 1fr' }} gap={1.5}>
                  {textField('report_no_text', 'Report no.')}
                  {textField('event_code', 'Event code')}
                  {textField('customer', 'Operator / customer')}
                  {textField('project', 'Project')}
                  {textField('block_text', 'Block / concession')}
                  {textField('site', 'Site / field / well position')}
                  {textField('uwi', 'UWI')}
                  {textField('supervisor', 'Rig supervisor')}
                  {textField('engineer', 'Well engineer')}
                  <Box />
                  {(['period_start_at', 'period_end_at'] as const).map((k) => (
                    <TextField
                      key={k}
                      label={k === 'period_start_at' ? `Period start (${WAT_LABEL})` : `Period end (${WAT_LABEL})`}
                      type="datetime-local"
                      size="small"
                      slotProps={{ inputLabel: { shrink: true } }}
                      disabled={!editable}
                      value={toWatDateTimeInput(h(k) as string)}
                      onChange={(e) => {
                        const iso = fromWatDateTimeInput(e.target.value)
                        if (iso) updateHeader({ [k]: iso })
                      }}
                    />
                  ))}
                  {report.plan_checkpoints.length > 0 && (
                    <TextField
                      sx={{ gridColumn: '1 / -1' }}
                      select
                      size="small"
                      label="Last completed programme activity"
                      value={h('completed_plan_item_id') ?? ''}
                      disabled={!editable}
                      onChange={(e) => updateHeader({ completed_plan_item_id: e.target.value || null })}
                      helperText={report.scope === 'completion' ? 'Select only a finished activity. Otherwise the schedule uses confirmed sequence closures and previous checkpoints.' : 'Confirm a checkpoint when depth stays constant.'}
                    >
                      <MenuItem value="">{report.scope === 'completion' ? 'Use confirmed completion progress' : 'Compare at measured depth'}</MenuItem>
                      {report.plan_checkpoints.map((c) => (
                        <MenuItem key={c.id} value={c.id}>
                          {c.description}
                        </MenuItem>
                      ))}
                    </TextField>
                  )}
                  {(
                    [
                      ['operation_summary', '24-hour operation summary'],
                      ['forward_plan', '24-hour forecast / planned operations'],
                      ['hse_summary', 'HSE & safety summary'],
                      ['remarks', 'Engineer remarks'],
                    ] as const
                  ).map(([k, l]) => (
                    <TextField
                      key={k}
                      sx={{ gridColumn: '1 / -1' }}
                      label={l}
                      multiline
                      minRows={2}
                      disabled={!editable}
                      value={h(k) ?? ''}
                      onChange={(e) => updateHeader({ [k]: e.target.value })}
                    />
                  ))}
                </Box>
              </SectionCard>
            </Stack>

            <Stack spacing={2}>
              <SectionCard
                title="AI D&C Narrative Generator"
                subtitle="Generate concise, engineering-grade 24-hr operation summary, forecast and HSE text strictly from this report’s saved data using your configured private AI provider (with instant rule-based fallback)."
              >
                <Stack spacing={1.25}>
                  <TextField
                    size="small"
                    label="Optional focus (e.g. highlight casing run, mud conditioning, NPT recovery)"
                    value={narFocus}
                    onChange={(e) => setNarFocus(e.target.value)}
                    disabled={narBusy || dirty}
                  />
                  <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
                    <FormControlLabel
                      control={
                        <Switch
                          size="small"
                          checked={narUseAi}
                          onChange={(_, v) => setNarUseAi(v)}
                          disabled={narBusy}
                        />
                      }
                      label={<Typography fontSize={12.5}>WellSenseIQ AI</Typography>}
                    />
                    <Button
                      variant="contained"
                      size="small"
                      startIcon={
                        narBusy ? <CircularProgress size={13} color="inherit" /> : <AutoAwesomeOutlined fontSize="small" />
                      }
                      disabled={narBusy || dirty || busy}
                      onClick={() => void runNarratives(narUseAi)}
                    >
                      {narBusy ? 'Drafting…' : 'Generate narratives'}
                    </Button>
                  </Stack>
                  {dirty && (
                    <Typography variant="caption" color="text.secondary">
                      Save current edits first so the generator reads your latest measurements and blocks.
                    </Typography>
                  )}
                  {narratives?.ai_error && (
                    <AiStatusAlert
                      message={narratives.ai_error}
                      errorCode={narratives.ai_error_code}
                      model={narratives.ai_model}
                      busy={narBusy}
                      fallbackNote="Rule-based engineer narratives drafted from saved figures are shown below."
                      onRetry={() => void runNarratives(true)}
                    />
                  )}
                  {narratives && (
                    <Box
                      sx={{
                        p: 1.5,
                        borderRadius: 1.5,
                        border: '1px solid',
                        borderColor: 'divider',
                        bgcolor: 'background.default',
                        display: 'grid',
                        gap: 1,
                      }}
                    >
                      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
                        <Chip
                          size="small"
                          color={narratives.ai_used ? 'primary' : 'default'}
                          label={narratives.ai_used ? `WellSenseIQ AI · ${narratives.ai_model}` : 'Rule-based D&C draft'}
                        />
                        {editable && (
                          <Button size="small" variant="outlined" sx={{ ml: 'auto' }} onClick={applyNarratives}>
                            Apply to draft fields
                          </Button>
                        )}
                      </Stack>
                      {narratives.operation_summary && (
                        <Box>
                          <Typography variant="caption" fontWeight={700} color="text.secondary">
                            24-HR SUMMARY
                          </Typography>
                          <Typography fontSize={12.5}>{narratives.operation_summary}</Typography>
                        </Box>
                      )}
                      {narratives.forward_plan && (
                        <Box>
                          <Typography variant="caption" fontWeight={700} color="text.secondary">
                            24-HR FORECAST
                          </Typography>
                          <Typography fontSize={12.5}>{narratives.forward_plan}</Typography>
                        </Box>
                      )}
                      {narratives.hse_summary && (
                        <Box>
                          <Typography variant="caption" fontWeight={700} color="text.secondary">
                            HSE SUMMARY
                          </Typography>
                          <Typography fontSize={12.5}>{narratives.hse_summary}</Typography>
                        </Box>
                      )}
                      {narratives.engineering_brief && (
                        <>
                          <Divider />
                          <Box>
                            <Typography variant="caption" fontWeight={700} color="text.secondary">
                              ENGINEERING BRIEF
                            </Typography>
                            <Typography fontSize={12.5}>{narratives.engineering_brief}</Typography>
                          </Box>
                        </>
                      )}
                    </Box>
                  )}
                </Stack>
              </SectionCard>

              <SectionCard
                title="Daily brief"
                subtitle={dirty ? 'Based on the last saved draft.' : 'Based on the saved report.'}
              >
                {briefError && <ErrorMessage message={briefError} />}
                <StudyPanel
                  key={report.updated_at}
                  summary={brief}
                  disabled={dirty || busy}
                  runLabel="Generate brief"
                  run={(useAi) => reviewBrief(report.id, useAi, includeDeleted)}
                />
              </SectionCard>
            </Stack>
          </Box>
        )}

        {band === 'sources' && (
          <Stack spacing={2}>
            <SectionCard
              title="Source documents & extraction notes"
              action={
                <Stack direction="row" gap={1} flexWrap="wrap">
                  {editable && (report.source_document_id || report.sources.length > 0) && (
                    <Button
                      variant="outlined"
                      size="small"
                      startIcon={prefillBusy ? <CircularProgress size={13} /> : <AutoAwesomeOutlined fontSize="small" />}
                      disabled={dirty || busy || prefillBusy}
                      onClick={() => void runAiPrefill()}
                    >
                      {prefillBusy ? 'Refining…' : 'AI Prefill from Source'}
                    </Button>
                  )}
                  {editable && report.status === 'draft' && can('ops-doc:read') && can('ops-doc:extract') && (
                    <Button variant="contained" size="small" disabled={dirty || busy} onClick={() => setSource(true)}>
                      Extract PDF / Excel
                    </Button>
                  )}
                </Stack>
              }
            >
              {report.sources.length ? (
                <Stack direction="row" gap={1} flexWrap="wrap" mb={report.extraction_notes ? 1 : 0}>
                  {report.sources.map((s) =>
                    can('ops-doc:download') ? (
                      <Button
                        key={s.id}
                        variant="outlined"
                        size="small"
                        onClick={() =>
                          downloadFile(`/operations/documents/${s.id}/download`, s.file_name).catch((e) =>
                            setError((e as Error).message),
                          )
                        }
                      >
                        {s.file_name}
                      </Button>
                    ) : (
                      <Typography key={s.id}>{s.file_name}</Typography>
                    ),
                  )}
                </Stack>
              ) : (
                <Typography variant="body2">
                  {report.source_document_id ? 'Previously filed source' : 'Manual entry · no source attached'}
                </Typography>
              )}
              {report.extraction_notes && (
                <Typography whiteSpace="pre-line" variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                  {report.extraction_notes}
                </Typography>
              )}
            </SectionCard>

            <ReportSnapshotStrip report={report} editable={editable} />

            <SectionCard
              title="Directional survey stations"
              subtitle="Reported MD, TVD, inclination, azimuth, offsets and dogleg severity relative to the survey datum. Blank means unrecorded, never zero."
              action={
                editable && (
                  <Stack direction="row" gap={1} flexWrap="wrap" justifyContent="flex-end">
                    <Button
                      size="small"
                      variant="text"
                      startIcon={<DownloadRounded />}
                      onClick={() =>
                        downloadTemplate(
                          'survey-import.csv',
                          ['md_m', 'inc_deg', 'azi_deg', 'tvd_m', 'ns_m', 'ew_m', 'vsec_m', 'dls_deg_per_30m', 'tool', 'survey_at', 'source'],
                          { md_m: '0', inc_deg: '0', azi_deg: '0', tvd_m: '0', ns_m: '0', ew_m: '0', vsec_m: '0', dls_deg_per_30m: '', tool: 'MWD', survey_at: '2026-03-12 10:00', source: '' },
                        )
                      }
                    >
                      Template
                    </Button>
                    {can('ops-report:import') && (
                      <Button
                        size="small"
                        variant="outlined"
                        startIcon={<UploadRounded />}
                        onClick={() => setSurveyImportOpen(true)}
                      >
                        Import survey file
                      </Button>
                    )}
                    <Button
                      size="small"
                      variant="outlined"
                      onClick={() => {
                        setSurveys([...surveys, newSurvey()])
                        setDirty(true)
                      }}
                    >
                      Add station
                    </Button>
                  </Stack>
                )
              }
            >
              {!surveys.length && (
                <Typography variant="body2">
                  No survey measurements reported. Download the template, fill it, and use “Import survey file” — or import a DDR-style Excel/PDF and the stations will be studied for your review.
                </Typography>
              )}
              {surveys.map((s, i) => (
                <Box key={i} display="flex" gap={1} alignItems="center" flexWrap="wrap" mb={1.25}>
                  <Typography variant="body2" sx={{ minWidth: 110, fontWeight: 600 }}>
                    Station {i + 1} · {s.tool || s.source}
                  </Typography>
                  {(Object.keys(surveyFields) as (keyof typeof surveyFields)[]).map((k) => (
                    <TextField
                      size="small"
                      key={k}
                      sx={{ width: 132 }}
                      label={surveyFields[k]}
                      value={s[k] ?? ''}
                      disabled={!editable}
                      onChange={(e) => {
                        setDirty(true)
                        setSurveys(surveys.map((x, j) => (j === i ? { ...x, [k]: e.target.value || null } : x)))
                      }}
                    />
                  ))}
                  {editable && (
                    <Button
                      size="small"
                      color="error"
                      onClick={() => {
                        setSurveys(surveys.filter((_, j) => i !== j))
                        setDirty(true)
                      }}
                    >
                      Remove
                    </Button>
                  )}
                </Box>
              ))}
            </SectionCard>
          </Stack>
        )}

        {source && ref && (
          <SourceDialog
            extract
            reference={ref}
            report={report}
            initial={{ well_id: report.well_id, scope: report.scope }}
            onClose={() => setSource(false)}
            onSaved={(r) => {
              if (r) {
                reset(r)
                void refreshBrief()
                void onChanged()
                setBand('')
              }
              setSource(false)
            }}
          />
        )}

        {(
          <Box>
            {/* The programme strip: the three numbers, each named for its own question. */}
            <ProgrammeRail codes={timelineCodes} />
            <Box
              display="grid"
              gridTemplateColumns={{ xs: 'minmax(0,1fr)', xl: 'minmax(0,1fr) 400px' }}
              sx={{
                border: '1px solid var(--ops-border)',
                borderRadius: '8px',
                bgcolor: 'var(--ops-surface-1)',
                overflow: 'hidden',
              }}
            >
              <Box minWidth={0}>
                <Box
                  display="flex"
                  alignItems="center"
                  gap={1}
                  flexWrap="wrap"
                  sx={{ px: 1.5, py: 1, borderBottom: '1px solid', borderColor: 'divider' }}
                >
                  <Box flex={1} minWidth={0}>
                    <Typography fontWeight={800} fontSize={13}>
                      Activity log ({blocks.length})
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      Times in {WAT_LABEL} · select a row to edit its full details in the inspector.
                    </Typography>
                  </Box>
                  {editable && (
                    <Stack direction="row" gap={0.75} flexWrap="wrap">
                      <Button
                        variant="outlined"
                        size="small"
                        disabled={!blocks.length}
                        onClick={() => setBulkOpen(true)}
                      >
                        Assign codes in bulk{selected.length ? ` (${selected.length})` : ''}
                      </Button>
                      <Button
                        variant="outlined"
                        size="small"
                        disabled={!blocks.length}
                        onClick={() => openAssign((selected.length ? selected : blocks) as unknown as Block[])}
                      >
                        Sequence budget{selected.length ? ` (${selected.length})` : ''}
                      </Button>
                      <Button variant="contained" size="small" onClick={() => addBlock()}>
                        Add block
                      </Button>
                      <IconButton size="small" aria-label="More activity actions" onClick={(event) => setActivityMenuAnchor(event.currentTarget)}>
                        <MoreHorizRounded fontSize="small" />
                      </IconButton>
                      <Menu anchorEl={activityMenuAnchor} open={Boolean(activityMenuAnchor)} onClose={() => setActivityMenuAnchor(null)}>
                        {(report.source_document_id || blocks.length > 0) && (
                          <MenuItem disabled={dirty || busy || prefillBusy} onClick={() => {
                            setActivityMenuAnchor(null)
                            void runAiPrefill()
                          }}>
                            <AutoAwesomeOutlined fontSize="small" sx={{ mr: 1 }} />{prefillBusy ? 'Refining…' : 'AI prefill gaps'}
                          </MenuItem>
                        )}
                        <MenuItem disabled={!blocks.length} onClick={() => {
                          setActivityMenuAnchor(null)
                          setTimelineOpen(true)
                        }}>Review hours</MenuItem>
                      </Menu>
                    </Stack>
                  )}
                </Box>

                {/* Proportional 24h WAT tour timeline ribbon: click block to inspect or gap to fill */}
                <Box sx={{ px: 1.5, pt: 1.25 }}>
                  <TourTimelineBar
                    blocks={blocks as unknown as OpsBlock[]}
                    periodStart={report.period_start_at}
                    periodEnd={report.period_end_at}
                    reportDate={report.report_date}
                    selectedBlockId={inspectId}
                    onSelectBlock={(b) => {
                      setInspectId(b.id)
                      setInspectorMode('line')
                    }}
                    onSelectGap={editable ? (sIso, eIso) => addBlock(sIso, eIso) : undefined}
                  />
                </Box>

                <ActivityGrid
                  blocks={blocks as unknown as OpsBlock[]}
                  editable={Boolean(editable)}
                  codes={timelineCodes}
                  selectable={Boolean(editable)}
                  selectionKey={selectionKey}
                  onSelectionChange={(rows) => setSelected(rows as unknown as Block[])}
                  onInspect={(b) => {
                    setInspectId(b.id)
                    setInspectorMode('line')
                  }}
                  onPatch={(blockId, patch) => {
                    setBlocks((current) =>
                      current.map((x) => (x.id === blockId ? ({ ...x, ...patch } as Block) : x)),
                    )
                    setDirty(true)
                  }}
                  onRemove={(b) => setRemove(b as unknown as Block)}
                  unaccountedMinutes={gap}
                  tourEndAt={report.period_end_at}
                  onAssign={(b) => openAssign([b as unknown as Block])}
                  onSource={report.source_document_id ? (b) => {
                    setInspectId(b.id)
                    setSource(true)
                  } : undefined}
                  canExport={can('ops-report:export')}
                  exportName={`${report.well_code_snapshot}-${report.report_date}-activities`}
                  onExport={auditExport('reports')}
                />
              </Box>

              <Box
                sx={{
                  borderLeft: { xs: 0, xl: '1px solid var(--ops-border)' },
                  borderTop: { xs: '1px solid var(--ops-border)', xl: 0 },
                  bgcolor: 'var(--ops-surface-1)',
                  maxHeight: { xs: 680, xl: 780 },
                  overflow: 'auto',
                }}
              >
                <RowInspector
                  block={(blocks.find((b) => b.id === inspectId) ?? null) as unknown as OpsBlock | null}
                  blocks={blocks as unknown as OpsBlock[]}
                  mode={inspectorMode}
                  editable={Boolean(editable)}
                  dirty={dirty}
                  reportConfirmed={report.status === 'submitted' || report.status === 'approved'}
                  reference={ref}
                  codes={timelineCodes}
                  scope={report.scope}
                  attribution={attribution}
                  savedPlacement={report.blocks.find(b => b.id === inspectId)}
                  onPatch={(patch) => {
                    if (!inspectId) return
                    setBlocks((current) =>
                      current.map((x) => (x.id === inspectId ? ({ ...x, ...patch } as Block) : x)),
                    )
                    setDirty(true)
                  }}
                  onMode={setInspectorMode}
                  onClose={() => setInspectId(null)}
                  onAction={async (message) => {
                    setNotice(message)
                    await load()
                    void onChanged()
                  }}
                />
              </Box>
            </Box>
          </Box>
        )}

        <BulkAssignDialog
          open={bulkOpen}
          reference={ref}
          reportIds={report ? [report.id] : []}
          blocks={(selected.length ? selected : blocks) as unknown as OpsBlock[]}
          onClose={() => setBulkOpen(false)}
          onApplied={() => {
            void load()
            void onChanged()
          }}
        />

        <SurveyImportDialog
          open={surveyImportOpen}
          reportId={report?.id ?? ''}
          existingCount={surveys.length}
          busy={busy}
          onClose={() => setSurveyImportOpen(false)}
          onApply={(rows, mode) => {
            setDirty(true)
            setSurveys((current) => (mode === 'replace' ? rows : [...current, ...rows]))
            setNotice(
              mode === 'replace'
                ? `Imported ${rows.length} station(s), replacing the previous table. Save the report to keep them.`
                : `Imported ${rows.length} station(s) appended to the existing table. Save the report to keep them.`,
            )
          }}
        />

        <TimelineHoursReview
          open={timelineOpen}
          rows={selected.length ? selected : blocks}
          busy={busy}
          error={timelineError}
          canEdit={Boolean(editable)}
          onClose={() => setTimelineOpen(false)}
          onSubmit={async (submission) => {
            if (!report) return
            setBusy(true)
            setTimelineError('')
            try {
              const result = await opsReviewTimeline(report.id, {
                ...submission,
                block_ids: (selected.length ? selected : blocks).map((b) => b.id),
              })
              setTimelineOpen(false)
              await load()
              const total = result.total_variance_hours
              const corrected = result.corrected_blocks
              // "Sequence outcome", not "variance": the printed figure has one name.
              setNotice(
                total === null
                  ? 'Hours review saved.'
                  : `Hours review saved — sequence outcome ${Number(total) > 0 ? '+' : ''}${Number(total).toFixed(3)} h across ${result.updated_count} finished activit${result.updated_count === 1 ? 'y' : 'ies'}${corrected ? `, ${corrected} corrected by hand` : ''}.`,
              )
            } catch (e) {
              setTimelineError((e as Error).message)
            } finally {
              setBusy(false)
            }
          }}
        />

        {remove && (
          <FormDialog
            open
            danger
            title={`Remove block ${remove.sequence_no} from this draft?`}
            onClose={() => setRemove(null)}
            submitLabel="Remove"
            onSubmit={() => {
              setBlocks(blocks.filter((b) => b.id !== remove.id).map((b, i) => ({ ...b, sequence_no: i + 1 })))
              setRemove(null)
              setDirty(true)
            }}
          >
            The stored log will change only when you save.
          </FormDialog>
        )}

        {reject && (
          <FormDialog
            open
            title="Return report for correction"
            onClose={() => setReject(false)}
            submitLabel="Reject"
            busy={busy}
            submitDisabled={!reason.trim()}
            onSubmit={() => void transition('reject')}
          >
            <TextField fullWidth label="Reason" value={reason} onChange={(e) => setReason(e.target.value)} />
            {error && <ErrorMessage message={error} />}
          </FormDialog>
        )}

        {assignConfirmIds && (
          <FormDialog
            open
            title="Save draft before assigning sequences?"
            subtitle="Sequence assignment runs on its own page and writes directly to the server. Saving first prevents your unsaved edits from being overwritten."
            onClose={() => setAssignConfirmIds(null)}
            submitLabel="Save & continue"
            busy={busy}
            onSubmit={() => void confirmSaveAndAssign()}
            maxWidth="xs"
          >
            <Typography fontSize={13} color="text.secondary">
              {assignConfirmIds.length} block{assignConfirmIds.length === 1 ? '' : 's'} selected for sequence assignment.
            </Typography>
          </FormDialog>
        )}

        {reopenOpen && (
          <FormDialog
            open
            title={`Reopen ${report.report_type} ${report.report_no_text} (${report.report_date})?`}
            subtitle="Moves this submitted or approved daily report back to editable draft so you can revise measurements, MD/TVD depths, time blocks, surveys or narratives, then save and re-submit. Reports older than 30 days require ops-report:amend. Logged permanently in the Audit Log."
            onClose={() => setReopenOpen(false)}
            submitLabel="Reopen as draft"
            busyLabel="Reopening…"
            busy={busy}
            submitDisabled={reopenRemarks.trim().length < 3}
            onSubmit={() => void transition('reopen')}
            maxWidth="sm"
          >
            <Box display="grid" gap={2} pt={1}>
              <TextField
                required
                fullWidth
                multiline
                minRows={3}
                label="Reason for reopening (audit log)"
                value={reopenRemarks}
                onChange={(e) => setReopenRemarks(e.target.value)}
                slotProps={{ htmlInput: { maxLength: 500 } }}
                helperText="Minimum 3 characters. Describe the correction or update required."
              />
              {error && <ErrorMessage message={error} />}
            </Box>
          </FormDialog>
        )}

        {/* Pinned footer: the day's arithmetic, always in view. The unaccounted
            row in the grid is the action; this strip is the verdict. */}
        <Box
          component="footer"
          sx={{
            position: 'sticky',
            bottom: 0,
            zIndex: 2,
            px: 1.5,
            py: 0.75,
            borderTop: '1px solid',
            borderColor: 'divider',
            bgcolor: 'background.paper',
            display: 'flex',
            alignItems: 'center',
            gap: 1,
            flexWrap: 'wrap',
          }}
        >
          {(['Planned', 'UPA', 'NPT'] as const).map((k) => (
            <Chip key={`act-${k}`} size="small" label={`Type ${k}: ${(totals[k] / 60).toFixed(3)} h · ${actDays[k].toFixed(3)} d`} />
          ))}
          {(['PT', 'UPA', 'NPT'] as const).map((k) => (
            <Chip key={`alloc-${k}`} size="small" variant="outlined" label={`Alloc ${k}: ${(allocTotals[k] / 60).toFixed(3)} h · ${allocDays[k].toFixed(3)} d`} />
          ))}
          {spMinutesTotal > 0 && (
            <Chip size="small" color="warning" variant="outlined" label={`SP (of PT): ${(spMinutesTotal / 60).toFixed(3)} h`} />
          )}
          <Chip
            size="small"
            label={`Productive ${(blocks.reduce((n, b) => n + (b.is_productive ? b.duration_minutes : 0), 0) / 60).toFixed(3)} h · Nonproductive ${(blocks.reduce((n, b) => n + (b.is_productive ? 0 : b.duration_minutes), 0) / 60).toFixed(3)} h`}
          />
          <Chip
            size="small"
            color={Math.abs(gap) >= 1 ? 'warning' : 'default'}
            variant={Math.abs(gap) >= 1 ? 'outlined' : 'filled'}
            label={`Period balance: ${gap} min${Math.abs(gap) >= 1 ? (gap > 0 ? ' · unaccounted time below' : ' · over-logged') : ''}`}
          />
          {report.scope === 'completion' && <Chip size="small" variant="outlined" label="ROP: N/A" />}
          {(report.depth_end_m || report.tvd_m) && (
            <Chip
              size="small"
              color="primary"
              variant="outlined"
              label={`MD: ${report.depth_start_m ?? '—'}→${report.depth_end_m ?? '—'} m · TVD: ${report.tvd_m ?? '—'} m${report.bit_depth_m ? ` · Bit: ${report.bit_depth_m} m` : ''}`}
            />
          )}
        </Box>
    </>
  )

  const reportLogged = (blocks.reduce((sum, b) => sum + (b.duration_minutes || 0), 0) / 60).toFixed(3)
  const title = report.is_deleted
    ? `Deleted daily report · ${report.well_code_snapshot} · ${formatWatDisplayDate(report.report_date) || report.report_date}`
    : report.extraction_status === 'needs_review'
      ? `Review extracted report · ${report.report_type}-${report.report_no_text} · ${formatWatDisplayDate(report.report_date) || report.report_date}`
      : `Daily report · ${report.report_type}-${report.report_no_text} · ${formatWatDisplayDate(report.report_date) || report.report_date}`

  const tourWindow = formatTourWindow(report.period_start_at, report.period_end_at, report.report_date)
  const auditInfo = formatWatAudit(report.approved_at || report.submitted_at || report.reopened_at || report.updated_at)

  if (peek) {
    return (
      <>
        <PanelDialog
          open
          maxWidth={false}
          onClose={() => onClose(report)}
          title={reportHeading}
          subtitle={reportSub}
          footer={<Button onClick={() => onClose(report)} color="inherit">Close</Button>}
        >
          <Box className="ops-v2">{pageBody}</Box>
        </PanelDialog>
        {guard}
      </>
    )
  }

  return (
    <>
      <OpsShellV2
        eyebrow={`Well Operations · ${report.well_code_snapshot} · Daily Reports`}
        title={title}
        facts={
          <>
            <OpsStatusBadge status={report.status} />
            <span className="ops2-mono">{tourWindow}</span>
            <span>·</span>
            <span>
              {report.rig_code_snapshot || 'Rig —'} · {report.scope}
              {report.day_number ? ` · Day ${report.day_number}` : ''}
            </span>
            <span>·</span>
            <span className="ops2-mono">
              {blocks.length} lines · {reportLogged} / {(report.period_minutes / 60).toFixed(2)} h
            </span>
            {auditInfo.primary !== '—' && (
              <>
                <span>·</span>
                <span className="ops2-mono">Updated {auditInfo.primary}{auditInfo.relative ? ` (${auditInfo.relative})` : ''}</span>
              </>
            )}
          </>
        }
        actions={headerActions}
      >
        {pageBody}
      </OpsShellV2>
      {guard}
    </>
  )
}

/**
 * The report's own positions, drawn as a strip rather than as a trajectory.
 *
 * These are the values this sheet records: closing hole depth, its printed TVD,
 * the reported bit/string depth and the last casing header. They are kept apart
 * from the survey table on purpose — a report position is an observation at a
 * stated status, and a survey station is a measured direction. One is never used
 * as evidence for the other, and nothing here is inferred from the narrative.
 */
function ReportSnapshotStrip({ report, editable }: { report: OpsReport; editable: boolean }) {
  const value = (raw: string | null | undefined) => {
    if (raw === null || raw === undefined || raw === '') return null
    const parsed = Number(raw)
    return Number.isFinite(parsed) ? parsed : null
  }
  const hole = value(report.depth_end_m)
  const tvd = value(report.tvd_m)
  const bit = value(report.bit_depth_m)
  const shoeDepth = value(report.last_casing_depth_m)
  const start = value(report.depth_start_m)
  const progress = value(report.progress_m)
  const comparable = hole !== null && bit !== null && bit <= hole + 0.001
  const offBottom = comparable && hole !== null && bit !== null ? hole - bit : null
  const rows: { label: string; value: string; note: string }[] = [
    {
      label: 'Closing hole depth',
      value: hole === null ? '— not recorded' : `${hole.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m MD`,
      note: `Datum ${report.datum || 'not stated'}${start !== null ? ` · from ${start.toLocaleString()} m` : ''}${progress !== null ? ` · progress ${progress.toLocaleString()} m` : ''}`,
    },
    {
      label: 'Hole TVD (printed)',
      value: tvd === null ? '— not printed' : `${tvd.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m`,
      note: report.tvd_source ? `Source: ${report.tvd_source}` : 'No source stated for the printed TVD.',
    },
    {
      label: 'Bit / string depth',
      value: bit === null ? '— not recorded' : `${bit.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m MD`,
      note: bit === null
        ? 'Missing is not surface and not out of hole.'
        : offBottom !== null
          ? `${offBottom.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m off bottom — both figures are on this report`
          : 'Not comparable with the closing depth on this report; both are shown, neither is corrected.',
    },
    {
      label: 'Last casing (header)',
      value: shoeDepth === null
        ? '— not recorded'
        : `${report.last_casing_size_in ? `${report.last_casing_size_in}"` : 'size —'} @ ${shoeDepth.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} m MD`,
      note: shoeDepth === null
        ? 'A recorded size without a depth is a shoe with no interval, so no top is drawn.'
        : 'A shoe only: this is not a complete casing history.',
    },
  ]
  return (
    <SectionCard
      title="Report snapshot"
      subtitle="The positions this report states, kept separate from the survey table. A tool can move up while the hole bottom stays put."
      action={<Chip size="small" variant="outlined" label={editable ? 'As entered on this report' : 'Saved record'} sx={{ height: 24, fontSize: 11.5 }} />}
    >
      <Box display="grid" gap={1.5} gridTemplateColumns={{ xs: '1fr', sm: '1fr 1fr' }}>
        {rows.map((row) => (
          <Box key={row.label} sx={{ borderBottom: '1px solid var(--ops-border)', pb: 0.9 }}>
            <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }}>{row.label}</Typography>
            <Typography className="ops2-mono" sx={{ fontSize: 13.5, fontWeight: 700, color: 'var(--ops-text)' }}>{row.value}</Typography>
            <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)', lineHeight: 1.45 }}>{row.note}</Typography>
          </Box>
        ))}
      </Box>
      {report.current_status && (
        <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)', mt: 1.25 }}>
          Current status as printed: “{report.current_status}”. Long- and short-string positions stay as printed text;
          they are not parsed into separate depths without a typed entry.
        </Typography>
      )}
    </SectionCard>
  )
}
