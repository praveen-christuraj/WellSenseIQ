/**
 * Review extraction (figure 16) — the draft the reader wrote, beside the page
 * it was read from.
 *
 * The blocks the extraction wrote already exist on the draft report; this page
 * is the review surface over them, not a second copy of the data. Nothing is
 * re-typed and nothing new is invented: each line shows its printed time, its
 * hours, the activity the reader chose (or why it could not), the programme
 * sequence it logs, the allocation and the confidence — and the engineer's
 * decision is stored on the line itself, so a re-read of the same source
 * never resets it.
 *
 * Confirming accepts the remaining suggested lines wholesale. The server is
 * the authority: it refuses while any line is unresolved, and the message it
 * returns is shown verbatim rather than paraphrased.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink, useNavigate, useParams } from 'react-router-dom'
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import { ErrorMessage, FormDialog, useUnsavedChangesGuard } from '../../components/Common'
import { ActivityAttribution, PathLookupStatus, useOperationsPathTree } from '../../components/operations/ActivityAttribution'
import { activitySaveIdentity, occurrenceName, pathName, type OpsPlacement } from '../../lib/operationsAttribution'
import { SourcePane } from '../../components/operations/console'
import { OpsAllocationBadge, OpsShellV2, OpsStatusBadge } from '../../components/operations/v2'
import { Caution } from '../../components/ui/Caution'
import { useAuth } from '../../context/AuthContext'
import {
  extractReport,
  getReport,
  opsCodeLinks,
  opsReference,
  saveReport,
  type OpsBlock,
  type OpsCodeLink,
  type OpsReference,
  type OpsReport,
} from '../../lib/operations'
import { formatWatDisplayDate, formatWatInterval, WAT_SHORT } from '../../lib/time'

/** The fields the report save accepts per block (mirrors ReportDetail). */
const EDITABLE = [
  'sequence_no', 'started_at', 'ended_at', 'duration_minutes', 'phase_raw',
  'hole_section_id', 'phase_id', 'sub_phase_id', 'activity_id',
  'classification', 'allocation', 'is_productive',
  'classification_source', 'classification_evidence', 'source_page', 'source_bbox',
  'cause_code', 'operation_id', 'responsible_agency_id',
  'depth_from_m', 'depth_to_m', 'tvd_from_m', 'tvd_to_m', 'bit_depth_m',
  'mud_weight_ppg', 'footage_m', 'rotating_hours', 'rop_m_per_hr', 'rop_basis',
  'vendor_id', 'responsible_party', 'reason', 'narrative', 'confidence',
  'review_state', 'timeline_comparison', 'timeline_review_state', 'timeline_note',
  'timeline_code', 'timeline_plan_item_id', 'slow_progress_hours',
] as const

const projectBlocks = (blocks: OpsBlock[]) =>
  blocks.map((b, i) => ({
    ...Object.fromEntries(EDITABLE.map((k) => [k, (b as unknown as Record<string, unknown>)[k]])),
    ...activitySaveIdentity(b),
    sequence_no: i + 1,
    review_state: b.review_state,
  }))

const isSuggested = (b: OpsBlock) => b.review_state === 'suggested'

const confOf = (b: OpsBlock): number => {
  const n = Number(b.confidence)
  return Number.isFinite(n) ? n : 0
}

const hoursOf = (b: OpsBlock) => (b.duration_minutes || 0) / 60

const sourceCitation = (block: OpsBlock): string => {
  const raw = block.source_bbox?.trim() ?? ''
  if (!raw) return `page ${block.source_page || '—'}`
  const isNormalizedBox = /^-?\d+(?:\.\d+)?[,;\s]+-?\d+(?:\.\d+)?[,;\s]+-?\d+(?:\.\d+)?[,;\s]+-?\d+(?:\.\d+)?$/.test(raw)
  return isNormalizedBox
    ? `PDF page ${block.source_page || '—'} · highlighted source row ${raw}`
    : raw
}

function missingFor(b: OpsBlock): string[] {
  const missing: string[] = []
  if (!b.activity_id) missing.push('Activity (required)')
  if (!b.hole_section_id) missing.push('Hole Section')
  if (!b.phase_id) missing.push('Phase')
  if (!b.sub_phase_id) missing.push('Sub-phase')
  return missing
}

export default function ExtractionReviewPage() {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const { can } = useAuth()
  const [report, setReport] = useState<OpsReport | null>(null)
  const reportCanBeEdited = Boolean(report && !report.is_deleted && ['draft', 'in_review', 'rejected'].includes(report.status))
  const editableReport = reportCanBeEdited && can('ops-report:update')
  const attribution = useOperationsPathTree(report?.well_id, report?.scope === 'drilling')
  const [placementDraft, setPlacementDraft] = useState<{ id: string; patch: Partial<OpsPlacement> } | null>(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [selectedId, setSelectedId] = useState('')
  const [activityFor, setActivityFor] = useState<string | null>(null)
  const [activityQuery, setActivityQuery] = useState('')
  const [reference, setReference] = useState<OpsReference | null>(null)
  const [referenceError, setReferenceError] = useState('')
  const [links, setLinks] = useState<OpsCodeLink[]>([])
  const [dropConfirm, setDropConfirm] = useState<string | null>(null)

  const load = () => {
    if (!id) return
    setLoading(true)
    setError('')
    getReport(id)
      .then((loaded) => {
        setReport(loaded)
        setSelectedId((current) =>
          current && loaded.blocks.some((b) => b.id === current)
            ? current
            : (loaded.blocks.find(isSuggested) ?? loaded.blocks[0])?.id ?? '',
        )
      })
      .catch((e) => setError((e as Error).message))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    load()
    opsCodeLinks()
      .then((rows) => setLinks(rows.filter((r) => r.is_active && !r.is_deleted).slice(0, 8)))
      .catch(() => setLinks([]))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id])

  useEffect(() => {
    if (activityFor && !reference && !referenceError) {
      opsReference()
        .then(setReference)
        .catch((e) => setReferenceError((e as Error).message))
    }
  }, [activityFor, reference, referenceError])

  const blocks = useMemo(() => report?.blocks.filter((b) => !b.is_deleted) ?? [], [report])
  const suggested = blocks.filter(isSuggested)
  const sourceId = report?.source_document_id ?? null
  const maxSourcePage = blocks.reduce((acc, b) => Math.max(acc, b.source_page || 0), 0)
  const pageCount = Math.max(1, maxSourcePage)
  const totalMinutes = blocks.reduce((acc, b) => acc + (b.duration_minutes || 0), 0)
  const totalHours = totalMinutes / 60
  const periodHours = 24
  const gapHours = Math.max(0, periodHours - totalHours)
  const meanConfidence = blocks.length
    ? (blocks.reduce((acc, b) => acc + confOf(b), 0) / blocks.length) * 100
    : 0
  const selected = blocks.find((b) => b.id === selectedId) ?? null
  const placementLine = blocks.find(b => b.id === placementDraft?.id)
  const placementDirty = Boolean(placementLine && placementDraft && (
    (placementDraft.patch.path_id !== undefined && placementDraft.patch.path_id !== placementLine.path_id)
    || (placementDraft.patch.section_instance_id !== undefined && placementDraft.patch.section_instance_id !== placementLine.section_instance_id)
  ))
  const selectedSourcePage = Math.max(
    1,
    selected?.source_page || blocks.find(isSuggested)?.source_page || maxSourcePage || 1,
  )
  const sourceBoxes = useMemo(
    () => blocks.map((block) => ({
      key: block.id,
      label: `Line ${block.sequence_no}${block.narrative ? ` · ${block.narrative.slice(0, 80)}` : ''}`,
      flagged: isSuggested(block),
      raw: block.source_bbox,
      page: Math.max(1, block.source_page || 1),
    })),
    [blocks],
  )

  const persist = async (nextBlocks: OpsBlock[], confirmReview: boolean): Promise<boolean> => {
    if (!report || !editableReport || saving || (confirmReview && !can('ops-report:review'))) return false
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const updated = await saveReport(report.id, {
        expected_updated_at: report.updated_at,
        confirm_review: confirmReview,
        report: {},
        blocks: projectBlocks(nextBlocks),
      })
      setReport(updated)
      setNotice(
        confirmReview
          ? 'Extraction confirmed. The draft opens in the report.'
          : updated.extraction_status === 'needs_review'
            ? 'Saved. Confirm the remaining suggested lines before submitting.'
            : 'Saved.',
      )
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setSaving(false)
    }
  }

  const savePlacement = async () => {
    if (!placementDraft || !placementDirty || !attribution.tree) return false
    const done = await persist(blocks.map(b => b.id === placementDraft.id ? { ...b, ...placementDraft.patch } : b), false)
    if (done) setPlacementDraft(null)
    return done
  }
  const placementGuard = useUnsavedChangesGuard({ when: placementDirty, onSave: savePlacement })

  const acceptLine = (blockId: string) => {
    if (!report) return
    void persist(report.blocks.map((b) => (b.id === blockId ? { ...b, review_state: 'accepted' } : b)), false)
  }

  const dropLine = (blockId: string) => {
    if (!report) return
    setDropConfirm(null)
    void persist(report.blocks.filter((b) => b.id !== blockId), false)
  }

  const chooseActivity = (blockId: string, activityId: string) => {
    if (!report || !reference) return
    const chosen = reference.activities.find((a) => a.id === activityId)
    const nextType = chosen?.activity_type ?? ''
    const nextBlocks = report.blocks.map((b) =>
      b.id === blockId
        ? {
            ...b,
            activity_id: activityId || null,
            classification: (nextType || 'Planned') as OpsBlock['classification'],
            activity_type: nextType as OpsBlock['activity_type'],
            classification_source: 'reviewer',
            is_productive: nextType !== 'NPT',
            allocation: nextType === 'Planned' ? 'PT' : (nextType as OpsBlock['allocation']),
            review_state: 'edited' as OpsBlock['review_state'],
          }
        : b,
    )
    setActivityFor(null)
    void persist(nextBlocks, false)
  }

  const confirmAll = async () => {
    if (!report) return
    const done = await persist(report.blocks, true)
    if (done) navigate(`/operations/reports/${report.id}`)
  }

  const reRead = async () => {
    if (!report || !sourceId) return
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await extractReport(sourceId, report.report_date, report.id)
      setNotice('The source was re-read. Your review is untouched — a retry never resets a decision.')
      load()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const activityOptions = useMemo(() => reference?.activities ?? [], [reference])
  const filteredActivities = useMemo(() => {
    const q = activityQuery.trim().toLowerCase()
    if (!q) return activityOptions.slice(0, 60)
    return activityOptions
      .filter((a) => `${a.code} ${a.name} ${a.label}`.toLowerCase().includes(q))
      .slice(0, 60)
  }, [activityOptions, activityQuery])

  const needsYou = suggested.map((b) => ({
    block: b,
    reasons: [
      !b.activity_id ? 'no activity matched — choose one' : '',
      !b.hole_section_id ? 'no hole section read' : '',
      confOf(b) < 0.7 ? `low printed confidence (${Math.round(confOf(b) * 100)}%)` : '',
    ].filter(Boolean),
  }))

  return (
    <OpsShellV2
      eyebrow={`Well Operations${report ? ` · ${report.well_code_snapshot}` : ''} · Extraction review · ${WAT_SHORT}`}
      title={report ? `Review extraction · ${report.report_type}${report.report_no_text ? `-${report.report_no_text}` : ''} · ${formatWatDisplayDate(report.report_date) || report.report_date}` : 'Review extraction'}
      facts={
        report ? (
          <>
            <OpsStatusBadge status={report.status} />
            <span>{blocks.length} extracted lines</span>
            <span>·</span>
            <span>{suggested.length} need review</span>
            <span>·</span>
            <span>{pageCount} source page{pageCount === 1 ? '' : 's'}</span>
            <span>·</span>
            <span className="ops2-mono">{meanConfidence.toFixed(0)}% mean confidence</span>
          </>
        ) : (
          'Reading the draft…'
        )
      }
      actions={
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          {editableReport && report?.status === 'draft' && sourceId && can('ops-doc:read') && can('ops-doc:extract') && (
            <Button size="small" variant="outlined" disabled={saving} onClick={() => void reRead()}>
              Re-read source
            </Button>
          )}
          {report && (
            <Button size="small" variant="outlined" component={RouterLink} to={`/operations/reports/${report.id}`}>
              Open in report
            </Button>
          )}
          {report && (
            <Button size="small" variant="contained" disabled={saving || !suggested.length || !editableReport || !can('ops-report:review')} onClick={() => void confirmAll()}>
              {saving ? 'Confirming…' : `Confirm ${suggested.length || ''} line${suggested.length === 1 ? '' : 's'}`.trim()}
            </Button>
          )}
        </Stack>
      }
    >
      {loading && (
        <Box display="flex" alignItems="center" gap={1.5} py={4} justifyContent="center" role="status">
          <CircularProgress size={22} />
          <Typography color="var(--ops-text-secondary)" fontSize={13}>
            Reading extraction…
          </Typography>
        </Box>
      )}
      <ErrorMessage message={error} />
      {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}

      {report && !loading && (
        <>
          {suggested.length === 0 && (
            <Caution cautionKey="extraction-reviewed" page="operations-extraction-review" severity="info" signature={[report.id, report.updated_at]}>
              Nothing is waiting for you — every line on this extraction is accepted or edited. Open the report to
              finish the day.
            </Caution>
          )}
          {!editableReport && (
            <Alert severity="info">
              This report is read-only here. {reportCanBeEdited ? 'Editing requires report update permission.' : 'Only active drafts, in-review or rejected reports can be edited.'}
            </Alert>
          )}

          <Box display="grid" gap={2} gridTemplateColumns={{ xs: '1fr', xl: 'minmax(0,5fr) minmax(0,7fr)' }} alignItems="start">
            {/* ---------------- left: the source page */}
            <Box className="ops2-panel" sx={{ minHeight: 620 }}>
              {sourceId ? (
                <SourcePane
                  documentId={sourceId}
                  pageCount={pageCount}
                  defaultPage={selectedSourcePage}
                  boxes={sourceBoxes}
                  caption="The stored page is the source of every figure on the right. Selecting a line opens its source page; verify against it directly."
                />
              ) : (
                <Alert severity="info" sx={{ m: 2 }}>
                  This draft has no source document — it was created from a file the vault no longer links. Verify the
                  lines against the original DDR/DCR directly.
                </Alert>
              )}
              {needsYou.length > 0 && (
                <Box
                  sx={{
                    borderTop: '1px solid var(--ops-border)',
                    px: 1.75,
                    py: 1.25,
                    bgcolor: 'var(--ops-amber-soft)',
                  }}
                >
                  <Typography className="ops2-eyebrow" sx={{ color: 'var(--ops-amber)' }}>
                    Why these {needsYou.length} line{needsYou.length === 1 ? '' : 's'} need you
                  </Typography>
                  <Stack spacing={0.35} sx={{ mt: 0.65 }}>
                    {needsYou.map(({ block, reasons }) => (
                      <Typography key={block.id} sx={{ fontSize: 12.5, color: 'var(--ops-text)' }}>
                        <strong>Line {block.sequence_no}</strong>
                        {block.narrative ? ` · “${block.narrative.slice(0, 64)}${block.narrative.length > 64 ? '…' : ''}”` : ''}
                        {' — '}
                        {reasons.length ? reasons.join(' · ') : 'suggested by the reader — never approved until you accept'}
                      </Typography>
                    ))}
                  </Stack>
                </Box>
              )}
            </Box>

            {/* ---------------- right: the lines read from it */}
            <Stack spacing={1.75} minWidth={0}>
              <Box className="ops2-panel">
                <Box className="ops2-panel-head">
                  <Box minWidth={0}>
                    <Typography className="ops2-eyebrow">What was read — {blocks.length} line{blocks.length === 1 ? '' : 's'}</Typography>
                    <Typography className="ops2-section-title">Accept, edit or reject each extracted line</Typography>
                  </Box>
                </Box>
                <Box sx={{ maxHeight: 460, overflow: 'auto' }}>
                  <Box
                    display="grid"
                    gridTemplateColumns="150px 64px minmax(0,1fr) 54px 72px 84px"
                    gap={1.25}
                    px={1.75}
                    py={0.85}
                    sx={{
                      borderBottom: '1px solid var(--ops-border)',
                      position: 'sticky',
                      top: 0,
                      bgcolor: 'var(--ops-surface-1)',
                      zIndex: 1,
                    }}
                  >
                    {['Time (WAT)', 'Dur (h)', 'Activity', 'Seq', 'Alloc', 'Conf.'].map((h) => (
                      <Typography key={h} className="ops2-eyebrow">
                        {h}
                      </Typography>
                    ))}
                  </Box>
                  {blocks.map((block) => {
                    const flagged = isSuggested(block)
                    const conf = confOf(block)
                    const selectedRow = block.id === selectedId
                    const iv = formatWatInterval(block.started_at, block.ended_at)
                    return (
                      <Box
                        key={block.id}
                        role="button"
                        tabIndex={0}
                        aria-selected={selectedRow}
                        onClick={() => setSelectedId(block.id)}
                        onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setSelectedId(block.id) } }}
                        sx={{
                          display: 'grid',
                          gridTemplateColumns: '150px 64px minmax(0,1fr) 54px 72px 84px',
                          gap: 1.25,
                          alignItems: 'center',
                          px: 1.75,
                          py: 1,
                          borderBottom: '1px solid var(--ops-border)',
                          cursor: 'pointer',
                          bgcolor: selectedRow ? 'var(--ops-selected)' : flagged ? 'var(--ops-amber-soft)' : undefined,
                          '&:last-of-type': { borderBottom: 'none' },
                          '&:hover': { bgcolor: selectedRow ? 'var(--ops-selected)' : 'var(--ops-hover)' },
                        }}
                      >
                        <Box>
                          <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 600 }}>
                            {iv.clockRange}
                          </Typography>
                          {iv.crossesMidnight && (
                            <Typography className="ops2-mono" sx={{ fontSize: 11.5, color: 'var(--ops-cyan)' }}>
                              {iv.dateRange}
                            </Typography>
                          )}
                        </Box>
                        <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }}>
                          {hoursOf(block).toFixed(2)}
                        </Typography>
                        <Box minWidth={0}>
                          <Typography fontSize={12.5} fontWeight={flagged ? 700 : 600} noWrap title={block.narrative}>
                            {block.activity_label || block.source_operation_label || block.narrative || 'no activity matched'}
                          </Typography>
                          <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-secondary)' }} noWrap title={block.narrative}>
                            {flagged && !block.activity_id ? 'no activity matched — choose one' : `activity ${block.activity_id ? (block.activity_label || '') : '—'}`}
                            {block.hole_section_label ? ` · ${block.hole_section_label}` : ''}
                          </Typography>
                          {flagged && (
                            <Box display="flex" gap={0.75} mt={0.65} flexWrap="wrap" onClick={(e) => e.stopPropagation()}>
                              <Button size="small" variant="contained" disabled={!editableReport || saving} onClick={() => setActivityFor(block.id)}>
                                Choose activity
                              </Button>
                              <Button size="small" variant="outlined" disabled={!editableReport || saving} onClick={() => acceptLine(block.id)}>
                                Accept anyway
                              </Button>
                              <Button size="small" variant="text" color="error" disabled={!editableReport || saving} onClick={() => setDropConfirm(block.id)}>
                                Reject
                              </Button>
                            </Box>
                          )}
                          {!flagged && (
                            <Typography sx={{ display: 'block', mt: 0.25, color: 'var(--ops-emerald)', fontSize: 11.5, fontWeight: 700 }}>
                              accepted · page {block.source_page || '—'}
                            </Typography>
                          )}
                        </Box>
                        <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }}>
                          {block.timeline_code || '—'}
                        </Typography>
                        <Box>
                          <OpsAllocationBadge allocation={block.allocation} compact />
                        </Box>
                        <Box>
                          <Box sx={{ height: 6, borderRadius: 999, overflow: 'hidden', bgcolor: 'var(--ops-surface-3)' }}>
                            <Box sx={{ height: '100%', width: `${conf * 100}%`, bgcolor: conf >= 0.9 ? 'var(--ops-emerald)' : conf >= 0.7 ? 'var(--ops-amber)' : 'var(--ops-crimson)' }} />
                          </Box>
                          <Typography className="ops2-mono" sx={{ fontSize: 11.5 }}>{Math.round(conf * 100)}%</Typography>
                        </Box>
                      </Box>
                    )
                  })}
                </Box>
              </Box>

              {dropConfirm && (
                <Alert
                  severity="warning"
                  action={
                    <Box display="flex" gap={0.5}>
                      <Button size="small" color="inherit" onClick={() => setDropConfirm(null)}>Keep it</Button>
                      <Button size="small" color="error" variant="contained" onClick={() => dropLine(dropConfirm)}>Remove line</Button>
                    </Box>
                  }
                >
                  Removing the line deletes it from the draft. The source page still shows it — re-extract if you need it back.
                </Alert>
              )}

              {/* evidence for the selected line */}
              {selected && (
                <Box className="ops2-panel" sx={{ px: 1.75, py: 1.5 }}>
                  <Typography className="ops2-eyebrow" sx={{ mb: 0.75 }}>Evidence for selected line</Typography>
                  <Box display="grid" gap={0.65}>
                    {[
                      ['Read from', sourceCitation(selected)],
                      ['Matched by', selected.classification_evidence || 'no rule fired — human choice required'],
                      ['Missing', missingFor(selected).join(' · ') || 'nothing missing — only reader confidence'],
                      ['Retained', 'printed tokens, source page & box, confidence, reviewer decision'],
                      ['Correction rule', 'decisions save on the line; Code Library rules suggest but never approve'],
                    ].map(([label, value]) => (
                      <Box key={label as string} display="grid" gridTemplateColumns="130px minmax(0,1fr)" gap={1.25}>
                        <Typography className="ops2-eyebrow">{label}</Typography>
                        <Typography sx={{ fontSize: 12.5 }}>{value}</Typography>
                      </Box>
                    ))}
                  </Box>
                  {report.scope === 'drilling' && <Stack spacing={0.5} mt={1} alignItems="flex-start">
                    <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>
                      {pathName(attribution.tree, selected.path_id)} · {occurrenceName(attribution.tree, selected.section_instance_id)}
                    </Typography>
                    {editableReport && <PathLookupStatus lookup={attribution} />}
                    {editableReport && Boolean(attribution.tree?.paths.length) && (
                      <Button size="small" variant="outlined" disabled={saving} onClick={() => {
                        setError('')
                        setPlacementDraft({ id: selected.id, patch: {} })
                      }}>Assign path / occurrence</Button>
                    )}
                  </Stack>}
                </Box>
              )}

              {/* workspace's printed-mark → allocation rules */}
              <Box className="ops2-panel" sx={{ px: 1.75, py: 1.5 }}>
                <Box display="flex" justifyContent="space-between" alignItems="center" gap={1}>
                  <Typography className="ops2-eyebrow">Printed mark to allocation — workspace rules</Typography>
                  <Button size="small" component={RouterLink} to="/operations/library?tab=correlations">
                    Code Library →
                  </Button>
                </Box>
                <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)', display: 'block', mb: 0.75 }}>
                  Rules suggest; they never auto-approve a line. Configured in Code Library under Source mark rules.
                </Typography>
                {links.length === 0 ? (
                  <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-muted)' }}>
                    No allocation rules configured yet — every mark waits for review.
                  </Typography>
                ) : (
                  links.map((link) => (
                    <Box key={link.id} display="flex" justifyContent="space-between" alignItems="center" gap={1} sx={{ py: 0.45, borderBottom: '1px solid var(--ops-border)', '&:last-of-type': { borderBottom: 'none' } }}>
                      <Typography sx={{ fontSize: 12.5 }} noWrap title={link.summary_label || link.rule_name}>
                        <Box component="span" className="ops2-mono" sx={{ fontWeight: 700 }}>
                          {link.mark_label || link.rule_name || 'rule'} → {link.default_allocation || '—'}
                        </Box>
                        {link.activity_label ? ` · ${link.activity_label}` : ''}
                      </Typography>
                      <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)', whiteSpace: 'nowrap' }}>
                        {link.criteria_count ?? 0} criteria · suggests
                      </Typography>
                    </Box>
                  ))
                )}
              </Box>

              {/* confirmation consequences */}
              <Box
                sx={{
                  p: 1.75,
                  borderRadius: '8px',
                  bgcolor: 'var(--ops-cyan-soft)',
                  border: '1px solid var(--ops-cyan)',
                }}
              >
                <Typography className="ops2-section-title" sx={{ mb: 0.75 }}>
                  If you confirm these {blocks.length} line{blocks.length === 1 ? '' : 's'}
                </Typography>
                <Stack spacing={0.45}>
                  <Typography sx={{ fontSize: 12.5 }}>
                    Draft {report.report_type}-{report.report_no_text || '—'} · {blocks.length} time lines ·{' '}
                    {totalHours.toFixed(3)} h of {periodHours.toFixed(3)} h.
                  </Typography>
                  <Typography sx={{ fontSize: 12.5 }}>
                    {gapHours > 0
                      ? `The ${gapHours.toFixed(3)} h gap records as unaccounted time, never fabricated.`
                      : 'The 24-hour tour is fully accounted for.'}
                  </Typography>
                  <Typography sx={{ fontSize: 12.5 }}>
                    Submission remains blocked until every line carries an activity and sequence code.
                  </Typography>
                </Stack>
              </Box>
            </Stack>
          </Box>
        </>
      )}

      {placementLine && placementDraft && (
        <FormDialog open title={`Path and occurrence · line ${placementLine.sequence_no}`}
          subtitle="Assign where this activity took place. Saving does not confirm the extraction."
          onClose={() => setPlacementDraft(null)} onSubmit={() => void savePlacement()}
          busy={saving} submitDisabled={!placementDirty || !editableReport || !attribution.tree} dirty={placementDirty}>
          <Stack spacing={1}>
            <ActivityAttribution value={{ ...placementLine, ...placementDraft.patch }} startedAt={placementLine.started_at}
              lookup={attribution} editable={editableReport && !saving}
              sectionLabels={new Map(reference?.hole_sections.map(s => [s.id, s.label]))}
              onChange={patch => setPlacementDraft(current => current && { ...current, patch: { ...current.patch, ...patch } })} />
            <ErrorMessage message={error} />
          </Stack>
        </FormDialog>
      )}
      <Dialog open={Boolean(activityFor)} onClose={() => setActivityFor(null)} maxWidth="sm" fullWidth aria-labelledby="choose-activity-title">
        <DialogTitle id="choose-activity-title" sx={{ fontSize: 15, fontWeight: 800 }}>
          Choose the activity this line is
        </DialogTitle>
        <DialogContent>
          {referenceError ? (
            <Alert severity="error">{referenceError}</Alert>
          ) : !reference ? (
            <Box display="flex" justifyContent="center" py={3}>
              <CircularProgress size={22} />
            </Box>
          ) : (
            <Autocomplete
              autoHighlight
              autoFocus
              options={filteredActivities}
              getOptionLabel={(option) => `${option.code} · ${option.label}`}
              onInputChange={(_, value) => setActivityQuery(value)}
              onChange={(_, value) => {
                if (value && activityFor) chooseActivity(activityFor, value.id)
              }}
              renderInput={(params) => (
                <TextField {...params} label="Activity" placeholder="Search the code library…" size="small" autoFocus />
              )}
              renderOption={(props, option) => (
                <li {...props} key={option.id}>
                  <Box>
                    <Typography fontSize={12.5} fontWeight={600}>
                      {option.code} · {option.label}
                    </Typography>
                    {option.activity_type && (
                      <Typography sx={{ fontSize: 11.5, color: 'text.secondary' }}>
                        {option.activity_type}
                      </Typography>
                    )}
                  </Box>
                </li>
              )}
            />
          )}
          <Typography sx={{ fontSize: 12, color: 'text.secondary', display: 'block', mt: 1 }}>
            Choosing marks the line <strong>edited</strong> and classifies it with the activity’s own type.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setActivityFor(null)}>Cancel</Button>
        </DialogActions>
      </Dialog>
      {placementGuard}
    </OpsShellV2>
  )
}
