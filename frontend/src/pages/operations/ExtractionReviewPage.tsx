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
import { ErrorMessage } from '../../components/Common'
import {
  OpsConsoleFrame,
  OpsPageHeader,
  OpsWorkArea,
  SourcePane,
  Eyebrow,
} from '../../components/operations/console'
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
import { formatWatClock } from '../../lib/time'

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
  'timeline_code', 'timeline_plan_item_id',
] as const

const projectBlocks = (blocks: OpsBlock[]) =>
  blocks.map((b, i) => ({
    ...Object.fromEntries(EDITABLE.map((k) => [k, (b as unknown as Record<string, unknown>)[k]])),
    block_id: b.id,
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
  const editableReport = can('ops-report:update')
  const [report, setReport] = useState<OpsReport | null>(null)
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
    if (!report) return false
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
    <OpsConsoleFrame>
      <OpsPageHeader
        eyebrow={`Well Operations${report ? ` · ${report.well_code_snapshot}` : ''} · Extraction review`}
        title={report ? `Review extraction · ${report.report_type}${report.report_no_text ? `-${report.report_no_text}` : ''} · ${report.report_date}` : 'Review extraction'}
        facts={
          report
            ? `${blocks.length} extracted lines · ${suggested.length} need review · ${pageCount} source page${pageCount === 1 ? '' : 's'} known from the lines · ${meanConfidence.toFixed(0)}% mean confidence · submit stays blocked until every line is accepted or edited`
            : 'Reading the draft…'
        }
        actions={
          <>
            {editableReport && sourceId && (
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
              <Button size="small" variant="contained" disabled={saving || !suggested.length || !editableReport} onClick={() => void confirmAll()}>
                {saving ? 'Confirming…' : `Confirm ${suggested.length || ''} line${suggested.length === 1 ? '' : 's'}`.trim()}
              </Button>
            )}
          </>
        }
      />
      <OpsWorkArea>
        {loading && (
          <Box display="flex" alignItems="center" gap={1.5} py={4} justifyContent="center" role="status">
            <CircularProgress size={22} />
            <Typography color="text.secondary" fontSize={13}>
              Reading the extraction…
            </Typography>
          </Box>
        )}
        <ErrorMessage message={error} />
        {notice && <Alert severity="success" sx={{ mb: 1.5 }} onClose={() => setNotice('')}>{notice}</Alert>}

        {report && !loading && (
          <>
            {suggested.length === 0 && (
              <Caution cautionKey="extraction-reviewed" page="operations-extraction-review" severity="info" signature={[report.id, report.updated_at]}>
                Nothing is waiting for you — every line on this extraction is accepted or edited. Open the report to
                finish the day.
              </Caution>
            )}
            {report.status !== 'draft' && (
              <Alert severity="info" sx={{ mb: 1.5 }}>
                This report is <strong>{report.status}</strong> — lines can be read but not edited here. Reopen it in the
                report to change anything.
              </Alert>
            )}

            <Box display="grid" gap={1.5} gridTemplateColumns={{ xs: '1fr', xl: 'minmax(0,5fr) minmax(0,7fr)' }} alignItems="start">
              {/* ---------------- left: the source page */}
              <Box className="ops-panel" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', overflow: 'hidden', minHeight: 560 }}>
                {sourceId ? (
                  <SourcePane
                    documentId={sourceId}
                    pageCount={pageCount}
                    defaultPage={selectedSourcePage}
                    boxes={sourceBoxes}
                    caption="The stored page is the source of every figure on the right. Selecting a line opens its source page; verify against it — never re-type it."
                  />
                ) : (
                  <Alert severity="info" sx={{ m: 1.5 }}>
                    This draft has no source document — it was created from a file the vault no longer links. Verify the
                    lines against the original DDR/DCR directly.
                  </Alert>
                )}
                {needsYou.length > 0 && (
                  <Box sx={{ borderTop: '1px solid', borderColor: 'divider', px: 1.5, py: 1.25, bgcolor: 'warning.light' }}>
                    <Eyebrow sx={{ color: 'warning.dark' }}>Why these {needsYou.length} line{needsYou.length === 1 ? '' : 's'} need you</Eyebrow>
                    <Stack spacing={0.25} sx={{ mt: 0.5 }}>
                      {needsYou.map(({ block, reasons }) => (
                        <Typography key={block.id} variant="caption" component="div" sx={{ color: 'warning.dark' }}>
                          <strong>Line {block.sequence_no}</strong>
                          {block.narrative ? ` · “${block.narrative.slice(0, 64)}${block.narrative.length > 64 ? '…' : ''}”` : ''}
                          {' — '}
                          {reasons.length ? reasons.join(' · ') : 'suggested by the reader — never approved until you accept'}
                        </Typography>
                      ))}
                    </Stack>
                    <Typography variant="caption" component="div" sx={{ color: 'warning.dark', mt: 0.5 }}>
                      Neither is guessed. Each stays unallocated until you choose.
                    </Typography>
                  </Box>
                )}
              </Box>

              {/* ---------------- right: the lines read from it */}
              <Stack spacing={1.5}>
                <Box className="ops-panel" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', overflow: 'hidden' }}>
                  <Box className="ops-panel-head">
                    <Box minWidth={0}>
                      <Eyebrow>What was read — {blocks.length} line{blocks.length === 1 ? '' : 's'}, ready to review</Eyebrow>
                      <Typography fontSize={11} fontWeight={600} color="text.secondary">
                        Same columns as the report. Accept or reject each line — nothing enters a report unresolved.
                      </Typography>
                    </Box>
                  </Box>
                  <Box sx={{ maxHeight: 340, overflow: 'auto' }}>
                    {/* column header */}
                    <Box
                      display="grid"
                      gridTemplateColumns="96px 56px minmax(0,1fr) 44px 44px 76px"
                      gap={1}
                      px={1.5} py={0.5}
                      sx={{ borderBottom: '1px solid', borderColor: 'divider', position: 'sticky', top: 0, bgcolor: 'background.paper', zIndex: 1 }}
                    >
                      {['Time (WAT)', 'Dur', 'Activity', 'Seq', 'Alloc', 'Conf.'].map((h) => (
                        <Typography key={h} variant="caption" sx={{ fontSize: 8.4, fontWeight: 700, letterSpacing: '.08em', textTransform: 'uppercase', color: 'text.secondary' }}>
                          {h}
                        </Typography>
                      ))}
                    </Box>
                    {blocks.map((block) => {
                      const flagged = isSuggested(block)
                      const conf = confOf(block)
                      const selectedRow = block.id === selectedId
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
                            gridTemplateColumns: '96px 56px minmax(0,1fr) 44px 44px 76px',
                            gap: 1, alignItems: 'center', px: 1.5, py: 0.75,
                            borderBottom: '1px solid', borderColor: 'divider', cursor: 'pointer',
                            bgcolor: selectedRow ? 'action.selected' : flagged ? 'warning.light' : undefined,
                            '&:last-of-type': { borderBottom: 'none' },
                            '&:hover': { bgcolor: selectedRow ? 'action.selected' : 'action.hover' },
                          }}
                        >
                          <Typography className="ops-num" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 9.6, fontVariantNumeric: 'tabular-nums' }}>
                            {formatWatClock(block.started_at)}–{formatWatClock(block.ended_at)}
                          </Typography>
                          <Typography className="ops-num" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 9.6, fontVariantNumeric: 'tabular-nums' }}>
                            {hoursOf(block).toFixed(3)}
                          </Typography>
                          <Box minWidth={0}>
                            <Typography fontSize={11} fontWeight={flagged ? 700 : 500} noWrap title={block.narrative}>
                              {block.activity_label || block.source_operation_label || block.narrative || 'no activity matched'}
                            </Typography>
                            <Typography variant="caption" color="text.secondary" noWrap title={block.narrative}>
                              {flagged && !block.activity_id ? 'no activity matched — choose one' : `activity ${block.activity_id ? (block.activity_label || '') : '—'}`}
                              {block.hole_section_label ? ` · ${block.hole_section_label}` : ''}
                            </Typography>
                            {flagged && (
                              <Box display="flex" gap={0.5} mt={0.5} flexWrap="wrap" onClick={(e) => e.stopPropagation()}>
                                <Button size="small" variant="contained" sx={{ fontSize: 10, py: 0.25, minWidth: 0 }} disabled={!editableReport || saving} onClick={() => setActivityFor(block.id)}>
                                  Choose activity
                                </Button>
                                <Button size="small" variant="outlined" sx={{ fontSize: 10, py: 0.25, minWidth: 0 }} disabled={!editableReport || saving} onClick={() => acceptLine(block.id)}>
                                  Accept anyway
                                </Button>
                                <Button size="small" variant="text" color="error" sx={{ fontSize: 10, py: 0.25, minWidth: 0 }} disabled={!editableReport || saving} onClick={() => setDropConfirm(block.id)}>
                                  Reject
                                </Button>
                              </Box>
                            )}
                            {!flagged && (
                              <Typography variant="caption" sx={{ display: 'block', mt: 0.25, color: 'success.main', fontSize: 9 }}>
                                accepted · page {block.source_page || '—'}
                              </Typography>
                            )}
                          </Box>
                          <Typography className="ops-num" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 9.6 }}>
                            {block.timeline_code || '—'}
                          </Typography>
                          <Typography className="ops-num" sx={{ fontFamily: 'var(--wcp-font-mono)', fontSize: 9.6 }}>
                            {block.allocation}
                          </Typography>
                          <Box>
                            <Box sx={{ height: 5, borderRadius: 999, overflow: 'hidden', bgcolor: 'action.hover' }}>
                              <Box sx={{ height: '100%', width: `${conf * 100}%`, bgcolor: conf >= 0.9 ? 'success.main' : conf >= 0.7 ? 'warning.main' : 'error.main' }} />
                            </Box>
                            <Typography variant="caption" sx={{ fontSize: 9, fontFamily: 'var(--wcp-font-mono)' }}>{Math.round(conf * 100)}%</Typography>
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
                  <Box className="ops-panel" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', px: 1.5, py: 1.25 }}>
                    <Eyebrow>Evidence for the selected line</Eyebrow>
                    <Box display="grid" gap={0.5} sx={{ mt: 0.5 }}>
                      {[
                        ['read from', sourceCitation(selected)],
                        ['matched by', selected.classification_evidence || 'no rule fired — a human choice is required'],
                        ['what is missing', missingFor(selected).join(' · ') || 'nothing missing — only the reader’s confidence'],
                        ['what is kept', 'printed tokens, source page and box, confidence, your decision'],
                        ['correction source', 'your decision is stored on the line; correlations in Code Library suggest, they never approve'],
                      ].map(([label, value]) => (
                        <Box key={label as string} display="grid" gridTemplateColumns="118px minmax(0,1fr)" gap={1}>
                          <Typography variant="caption" sx={{ fontSize: 8.6, fontWeight: 700, letterSpacing: '.08em', textTransform: 'uppercase', color: 'text.secondary' }}>
                            {label}
                          </Typography>
                          <Typography variant="caption" fontSize={10.5}>
                            {value}
                          </Typography>
                        </Box>
                      ))}
                    </Box>
                  </Box>
                )}

                {/* the workspace's printed-mark → allocation rules */}
                <Box className="ops-panel" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', px: 1.5, py: 1.25 }}>
                  <Box display="flex" justifyContent="space-between" alignItems="center" gap={1}>
                    <Eyebrow>Printed mark to allocation — this workspace's rules</Eyebrow>
                    <Button size="small" component={RouterLink} to="/operations/library?tab=correlations" sx={{ fontSize: 10 }}>
                      Code Library →
                    </Button>
                  </Box>
                  <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 0.5 }}>
                    A rule suggests; it never approves a line. Configured in Code Library under Correlations.
                  </Typography>
                  {links.length === 0 ? (
                    <Typography variant="caption" color="text.secondary">
                      No allocation rules configured yet — every mark waits for you.
                    </Typography>
                  ) : (
                    links.map((link) => (
                      <Box key={link.id} display="flex" justifyContent="space-between" alignItems="center" gap={1} sx={{ py: 0.25, borderBottom: '1px solid', borderColor: 'divider', '&:last-of-type': { borderBottom: 'none' } }}>
                        <Typography variant="caption" noWrap title={link.summary_label || link.rule_name}>
                          <Box component="span" sx={{ fontFamily: 'var(--wcp-font-mono)', fontWeight: 700 }}>
                            {link.mark_label || link.rule_name || 'rule'} → {link.default_allocation || '—'}
                          </Box>
                          {link.activity_label ? ` · ${link.activity_label}` : ''}
                        </Typography>
                        <Typography variant="caption" sx={{ fontSize: 9, color: 'text.secondary', whiteSpace: 'nowrap' }}>
                          {link.criteria_count ?? 0} criteria · suggests
                        </Typography>
                      </Box>
                    ))
                  )}
                </Box>

                {/* what confirming means — printed before the press */}
                <Box className="ops-tinted">
                  <Box className="ops-tinted-title">If you confirm these {blocks.length} line{blocks.length === 1 ? '' : 's'}</Box>
                  <Stack spacing={0.5}>
                    <Typography variant="caption" component="div">
                      The draft {report.report_type}-{report.report_no_text || '—'} · {blocks.length} time lines · {' '}
                      {totalHours.toFixed(3)} h of {periodHours.toFixed(3)} h.
                    </Typography>
                    <Typography variant="caption" component="div">
                      {gapHours > 0
                        ? `The ${gapHours.toFixed(3)} h gap is recorded as unaccounted time, not invented as a line.`
                        : 'The day is fully accounted for — no gap to record.'}
                    </Typography>
                    <Typography variant="caption" component="div">
                      Submit stays blocked until every line has an activity and a sequence code.
                    </Typography>
                    <Typography variant="caption" component="div">
                      Your decisions are stored on the lines themselves — a re-read of the same source keeps them.
                    </Typography>
                  </Stack>
                </Box>

                <Typography variant="caption" color="text.secondary">
                  Confidence is a reading aid, never an approval: a 94% line still waits for you. Re-read the same source
                  keeps your review — a retry never resets a decision.
                </Typography>
              </Stack>
            </Box>
          </>
        )}
      </OpsWorkArea>

      {/* choose activity — the one picker this page needs */}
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
                    <Typography fontSize={12} fontWeight={600}>
                      {option.code} · {option.label}
                    </Typography>
                    {option.activity_type && (
                      <Typography variant="caption" color="text.secondary">
                        {option.activity_type}
                      </Typography>
                    )}
                  </Box>
                </li>
              )}
            />
          )}
          <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 1 }}>
            Choosing marks the line <strong>edited</strong> and classifies it with the activity's own type. Accepting happens
            on the line, never in bulk.
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setActivityFor(null)}>Cancel</Button>
        </DialogActions>
      </Dialog>
    </OpsConsoleFrame>
  )
}
