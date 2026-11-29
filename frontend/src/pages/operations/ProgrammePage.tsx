/**
 * Programme — the sequence register and the decision boards (figure 14).
 *
 * One page, two panes. Left: the baseline programme with every sequence's
 * budget — planned, logged, left, a spend bar and its outcome once finished.
 * Right: the decision board for the sequence under the pointer — skip (with
 * the three dispositions and the credit/write-off choice), finish, restore or
 * reopen. Nothing here opens a dialog; the board takes over the rail.
 *
 * The route `/operations/plans/:id` owns the page. `/operations/plans` stays
 * the version register; the page is linked from it.
 */
import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  ArrowBackRounded,
  DownloadRounded,
  LockOpenOutlined,
  TimelineRounded,
} from '@mui/icons-material'
import { Alert, Box, Button, CircularProgress, Typography } from '@mui/material'
import { ErrorMessage } from '../../components/Common'
import {
  BudgetBar,
  KpiCard,
  KpiDelta,
  OpsConsoleFrame,
  OpsPageHeader,
  OpsWorkArea,
  SpendCaption,
  Workbench,
} from '../../components/operations/console'
import { CloseBoard, ReasonBoard, SkipBoard } from '../../components/operations/programme/DecisionBoards'
import { PlannedSurveyPanel } from '../../components/operations/PlannedSurveyPanel'
import { StudyPanel } from '../../components/operations/StudyPanel'
import { TimelineEditor } from '../../components/operations/TimelineEditor'
import { useAuth } from '../../context/AuthContext'
import {
  getOpsPlan,
  opsSettingsGet,
  sequenceExport,
  studyTimeline,
  timelineRollup,
  type OpsPlan,
  type OpsPlanItem,
  type OpsTimelineRollup,
  type OpsTimelineRollupCode,
} from '../../lib/operations'
import { exportCsv } from '../../lib/export'
import {
  STATE_LABELS,
  signed,
  outcomeSentence,
} from '../../components/operations/report/sequenceBudget'
import { formatWatDateTime } from '../../lib/time'

const fmt = (value: string | number | null | undefined) => {
  if (value === null || value === undefined || value === '') return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed.toFixed(3) : String(value)
}

const mono = { fontFamily: 'var(--wcp-font-mono)', fontVariantNumeric: 'tabular-nums' } as const

export default function ProgrammePage() {
  const { id } = useParams<{ id: string }>()
  const planId = id ?? ''
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { can } = useAuth()

  const [plan, setPlan] = useState<OpsPlan | null>(null)
  const [loadError, setLoadError] = useState('')
  const [notice, setNotice] = useState('')
  const [rollup, setRollup] = useState<OpsTimelineRollup | null>(null)
  const [rollupError, setRollupError] = useState('')
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(false)
  const [selectedId, setSelectedId] = useState(searchParams.get('code') ?? '')
  const [boardTab, setBoardTab] = useState<'skip' | 'finish'>('skip')
  const [survey, setSurvey] = useState(searchParams.get('survey') === '1')
  const [editor, setEditor] = useState(searchParams.get('edit') === '1')
  const [creditDefault, setCreditDefault] = useState<'separate' | 'net'>('separate')

  // The plan, once.
  useEffect(() => {
    let current = true
    setLoadError('')
    getOpsPlan(planId)
      .then((p) => {
        if (current) setPlan(p)
      })
      .catch((e: unknown) => {
        if (current) setLoadError((e as Error).message)
      })
    return () => {
      current = false
    }
  }, [planId, reload])

  // The figures, re-read after every board action.
  useEffect(() => {
    let current = true
    setRollupError('')
    timelineRollup(planId)
      .then((r) => {
        if (current) setRollup(r)
      })
      .catch((e: unknown) => {
        if (current) setRollupError((e as Error).message)
      })
    return () => {
      current = false
    }
  }, [planId, reload])

  // D5: where the skip board starts. Failure to read settings never blocks the board.
  useEffect(() => {
    let current = true
    opsSettingsGet()
      .then((s) => {
        if (current) setCreditDefault(s.sequence_skip_credit_default ?? 'separate')
      })
      .catch(() => {})
    return () => {
      current = false
    }
  }, [])

  /** The programme rows, enriched with what the logs actually recorded per code. */
  const rows = useMemo<Array<OpsPlanItem & Partial<Omit<OpsTimelineRollupCode, 'state'>>>>(() => {
    if (!plan) return []
    if (!rollup) return plan.items.map((item) => ({ ...item }))
    // Joined on identity, never on the printed number: a saved order change must not
    // move one activity's actual hours onto its neighbour.
    const byItem = new Map(rollup.codes.map((c) => [c.item_id, c]))
    return plan.items.map((item) => {
      const code = byItem.get(item.id)
      return {
        ...item,
        actual_hours: code?.actual_hours ?? null,
        remaining_hours: code?.remaining_hours ?? null,
        progress_pct: code?.progress_pct ?? null,
        variance_hours: code?.variance_hours ?? null,
        variance_days: code?.variance_days ?? null,
        comparison: code?.comparison,
        line_count: code?.line_count,
        report_count: code?.report_count,
        effective_cum_days: code?.effective_cum_days ?? null,
        left_hours: code?.left_hours ?? null,
        overrun_hours: code?.overrun_hours ?? null,
        slow_progress_hours: code?.slow_progress_hours ?? null,
        auto_confirmed: code?.auto_confirmed ?? false,
        cum_shift_days: code?.cum_shift_days ?? null,
        close_suggested: code?.close_suggested ?? false,
        close_source: code?.close_source ?? '',
      }
    })
  }, [plan, rollup])

  const selectedCode: OpsTimelineRollupCode | null = useMemo(() => {
    if (!rollup || !selectedId) return null
    return rollup.codes.find((c) => c.item_id === selectedId) ?? null
  }, [rollup, selectedId])

  const boardDone = (message: string) => {
    setNotice(message)
    setReload((n) => n + 1)
  }

  const exportRegister = async () => {
    if (!plan) return
    setBusy(true)
    setRollupError('')
    try {
      const data = await sequenceExport(plan.id)
      exportCsv(
        `${plan.well_code}-${plan.scope}-sequence-register-v${plan.version_no}.csv`,
        data.rows,
        data.columns.map((column) => ({
          header: column.replace(/_/g, ' '),
          value: (row: Record<string, unknown>) => {
            const value = row[column]
            return value === null || value === undefined ? '' : String(value)
          },
        })),
      )
      setNotice(`Sequence register exported · ${data.notes[0]}`)
    } catch (e) {
      setRollupError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (loadError) {
    return (
      <OpsConsoleFrame>
        <OpsWorkArea>
          <ErrorMessage message={loadError} />
          <Button startIcon={<ArrowBackRounded />} onClick={() => navigate('/operations/plans')} sx={{ mt: 1 }}>
            Back to the plan register
          </Button>
        </OpsWorkArea>
      </OpsConsoleFrame>
    )
  }

  if (!plan) {
    return (
      <OpsConsoleFrame>
        <OpsPageHeader eyebrow="Well Operations · Programme" title="Timeline" />
        <OpsWorkArea>
          <Typography role="status" sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <CircularProgress size={16} /> Loading the plan…
          </Typography>
        </OpsWorkArea>
      </OpsConsoleFrame>
    )
  }

  const totals = rollup?.totals
  const closed = totals?.closed_code_count ?? 0
  const outcome = outcomeSentence(totals?.realised_variance, closed, totals?.outcome_basis)
  const position = rollup?.schedule_position_days
  const plannedSaved = Number(totals?.planned_saved ?? 0)

  return (
    <OpsConsoleFrame>
      <OpsPageHeader
        eyebrow={<>Well Operations · Programme · {plan.well_code} · {plan.scope}</>}
        title={`Timeline · ${plan.label}`}
        facts={
          <>
            Version {plan.version_no} · {plan.status}
            {plan.reopened_at ? ` · reopened ${formatWatDateTime(plan.reopened_at)}` : ''}
            {plan.planned_start_at ? ` · Start ${formatWatDateTime(plan.planned_start_at)}` : ''}
            {' · '}{plan.items.length} sequences
          </>
        }
        actions={
          <>
            {can('ops-plan:export') && (
              <Button variant="outlined" size="small" startIcon={<DownloadRounded />} disabled={busy || !rollup} onClick={() => void exportRegister()}>
                Export the register
              </Button>
            )}
            <Button variant="outlined" size="small" onClick={() => setSurvey((v) => !v)} aria-expanded={survey}>
              {survey ? 'Hide planned survey' : 'Planned survey'}
            </Button>
            {plan.status === 'draft' && can('ops-plan:update') && (
              <Button variant="outlined" size="small" startIcon={<TimelineRounded />} onClick={() => setEditor(true)}>
                Edit timeline
              </Button>
            )}
            {(plan.status === 'active' || plan.status === 'superseded') && can('ops-plan:reopen') && (
              <Button variant="outlined" size="small" color="warning" startIcon={<LockOpenOutlined />} onClick={() => navigate(`/operations/plans?reopen=${encodeURIComponent(plan.id)}`)}>
                Reopen as draft
              </Button>
            )}
            <Button size="small" variant="outlined" onClick={() => navigate('/operations/calculation')}>
              How this is calculated
            </Button>
            <Button size="small" onClick={() => navigate('/operations/plans')} startIcon={<ArrowBackRounded />}>
              Close
            </Button>
          </>
        }
      />
      <OpsWorkArea>
        {plan.reopened_at && (
          <Alert severity="info" sx={{ mb: 1.5 }}>
            Last reopened by <strong>{plan.reopened_by || 'workspace user'}</strong> on{' '}
            <strong>{formatWatDateTime(plan.reopened_at)}</strong>
            {plan.reopen_reason ? ` — Reason: ${plan.reopen_reason}` : ''}.
          </Alert>
        )}
        {rollupError && (
          <Alert severity="warning" sx={{ mb: 1.5 }}>
            Planned-vs-actual per sequence could not be loaded: {rollupError}
          </Alert>
        )}
        {notice && (
          <Alert severity="success" sx={{ mb: 1.5 }} onClose={() => setNotice('')}>
            {notice}
          </Alert>
        )}

        {rollup && (
          <Box
            display="grid"
            gap={1.25}
            sx={{ gridTemplateColumns: { xs: 'repeat(2, minmax(0,1fr))', lg: 'repeat(4, minmax(0,1fr))' }, mb: 1.5 }}
          >
            <KpiCard
              label="Planned in scope"
              value={fmt(totals?.planned_in_scope)}
              unit="h"
              caption={plannedSaved > 0 ? <KpiDelta tone="on">{fmt(plannedSaved)} h released by skips</KpiDelta> : <KpiDelta tone="neutral">nothing released yet</KpiDelta>}
              foot={`${plan.items.length} sequences`}
            />
            <KpiCard
              label="Hours spent"
              value={fmt(totals?.actual_total)}
              unit="h"
              caption={
                Number(totals?.actual_unplanned ?? 0) > 0 ? (
                  <KpiDelta tone="behind">{fmt(totals?.actual_unplanned)} h unplanned · {rollup.unplanned.line_count} line(s)</KpiDelta>
                ) : (
                  <KpiDelta tone="on">all coded</KpiDelta>
                )
              }
              foot="confirmed reports"
            />
            <KpiCard
              label="Sequence outcome"
              value={closed === 0 ? '—' : signed(totals?.realised_variance ?? 0)}
              unit="h"
              tone={outcome.label.startsWith('Lag') ? 'warning' : outcome.label.startsWith('Lead') ? 'success' : 'neutral'}
              caption={<KpiDelta tone={outcome.label.startsWith('Lag') ? 'behind' : outcome.label.startsWith('Lead') ? 'ahead' : 'on'}>{outcome.label}</KpiDelta>}
              foot={closed === 0 ? 'nothing finished' : `${closed} finished${totals?.outcome_basis === 'plus_released' ? ' · includes released credits' : ''}`}
            />
            <KpiCard
              label="Schedule position"
              value={position === null || position === undefined ? '—' : signed(position)}
              unit="d"
              tone={position == null ? 'neutral' : Number(position) < 0 ? 'warning' : 'success'}
              caption={<KpiDelta tone={position == null ? 'neutral' : Number(position) < 0 ? 'behind' : 'ahead'}>{rollup.schedule_position_basis || 'against the curve'}</KpiDelta>}
              foot="elapsed vs planned cumulative"
            />
          </Box>
        )}

        {rollup && rollup.findings.length > 0 && (
          <Alert severity={rollup.findings.some((f) => f.severity === 'warning') ? 'warning' : 'info'} sx={{ mb: 1.5 }}>
            {rollup.findings.slice(0, 4).map((finding) => (
              <Typography key={`${finding.kind}-${finding.item_id ?? finding.block_id ?? ''}`} variant="caption" component="p">
                {finding.message}
              </Typography>
            ))}
          </Alert>
        )}

        {survey && (
          <Box sx={{ mb: 1.5 }}>
            <PlannedSurveyPanel plan={plan} />
          </Box>
        )}

        <Box display="grid" gap={1.5} sx={{ gridTemplateColumns: { xs: 'minmax(0,1fr)', xl: 'minmax(0,1fr) 400px' }, alignItems: 'start' }}>
          {/* ------------------------------------------------ the register */}
          <Workbench
            eyebrow={`Programme ${plan.label} · v${plan.version_no}`}
            title="Every sequence — planned, spent and what is left"
            columns={[
              { header: 'Seq', width: 56 },
              { header: 'Activity', minWidth: 190 },
              { header: 'Planned', align: 'right', width: 78 },
              { header: 'Logged', align: 'right', width: 78 },
              { header: 'Left', align: 'right', width: 84 },
              { header: 'Spend', width: 128 },
              { header: 'Outcome', align: 'right', width: 88 },
              { header: 'State', width: 108 },
              { header: 'Lines', align: 'right', width: 52 },
            ]}
            footer={
              <Typography variant="caption" color="text.secondary">
                Hours are summed per sequence across confirmed reports. The outcome is planned − actual, ÷ 24 for
                days, printed once a sequence is finished. A skipped sequence releases its hours instead — pick a
                row to see its own board.
              </Typography>
            }
          >
            <tbody>
              {rows.map((row) => {
                const planned = num(row.planned_hours)
                const logged = num(row.actual_hours)
                const left = num(row.left_hours)
                const variance = num(row.variance_hours)
                const skipped = rollup?.codes.find((c) => c.item_id === row.id)?.state === 'skipped'
                  || (row as { state?: string }).state === 'skipped'
                const selected = row.id === selectedId
                const over = left !== null && left < 0
                return (
                  <tr
                    key={row.id}
                    data-selected={selected || undefined}
                    className={selected ? 'ops-row-selected' : undefined}
                    onClick={() => {
                      setSelectedId((current) => (current === row.id ? '' : row.id))
                      setBoardTab(row.close_suggested ? 'finish' : 'skip')
                    }}
                    tabIndex={0}
                    role="button"
                    aria-pressed={selected}
                    aria-label={`Sequence ${row.sequence_no}: ${row.description}. Load its decision board.`}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault()
                        setSelectedId((current) => (current === row.id ? '' : row.id))
                        setBoardTab(row.close_suggested ? 'finish' : 'skip')
                      }
                    }}
                    style={{ cursor: 'pointer' }}
                  >
                    <td className="ops-num" style={{ ...mono, fontWeight: 700 }}>{row.sequence_no}</td>
                    <td>
                      <Box minWidth={0}>
                        <Typography fontSize={11.5} fontWeight={600} noWrap title={row.description}>
                          {row.description}
                        </Typography>
                        {row.close_suggested && (
                          <Typography variant="caption" color="primary.main" fontWeight={700}>
                            close suggested{row.close_source ? ` · ${row.close_source}` : ''}
                          </Typography>
                        )}
                      </Box>
                    </td>
                    <td className="ops-num" style={mono}>{fmt(row.planned_hours)}</td>
                    <td className="ops-num" style={mono}>{fmt(row.actual_hours)}</td>
                    <td className="ops-num" style={{ ...mono, color: over ? 'var(--mui-palette-warning-main, inherit)' : undefined, fontWeight: over ? 700 : 400 }}>
                      {left === null ? '—' : `${left >= 0 ? '' : '−'}${Math.abs(left).toFixed(3)}`}
                    </td>
                    <td>
                      <BudgetBar planned={planned} logged={logged} released={Boolean(skipped)} height={7} />
                      <SpendCaption planned={planned} logged={logged} />
                    </td>
                    <td className="ops-num" style={{ ...mono, fontWeight: variance !== null ? 700 : 400 }}>
                      {variance === null || variance === undefined ? '—' : signed(variance)}
                    </td>
                    <td>
                      <Typography variant="caption" noWrap>
                        {STATE_LABELS[(rollup?.codes.find((c) => c.item_id === row.id)?.state ?? (row as { state?: keyof typeof STATE_LABELS }).state ?? 'not_started') as keyof typeof STATE_LABELS] ?? '—'}
                      </Typography>
                    </td>
                    <td className="ops-num" style={mono}>{row.line_count === undefined ? '—' : row.line_count}</td>
                  </tr>
                )
              })}
            </tbody>
          </Workbench>

          {/* ------------------------------------- the decision rail */}
          <Box sx={{ position: 'sticky', top: 8 }}>
            {selectedCode ? (
              <Box
                sx={{
                  border: '1px solid',
                  borderColor: 'divider',
                  borderRadius: 2,
                  bgcolor: 'background.paper',
                  overflow: 'hidden',
                  height: 560,
                  display: 'flex',
                  flexDirection: 'column',
                }}
              >
                {/* The board switch only makes sense for an open sequence. */}
                {selectedCode.state !== 'skipped' && selectedCode.state !== 'complete' && (
                  <Box display="flex" gap={0.5} px={1.5} pt={1} role="group" aria-label="Decision">
                    {(['skip', 'finish'] as const).map((tab) => (
                      <Button
                        key={tab}
                        size="small"
                        variant={boardTab === tab ? 'contained' : 'outlined'}
                        onClick={() => setBoardTab(tab)}
                        sx={{ fontSize: 10.5, minHeight: 26 }}
                      >
                        {tab === 'skip' ? 'Skip it' : 'Finish it'}
                      </Button>
                    ))}
                  </Box>
                )}
                <Box flex={1} minHeight={0}>
                  {selectedCode.state === 'skipped' && (
                    <ReasonBoard planId={plan.id} code={selectedCode} kind="unskip" onDone={boardDone} onBack={() => setSelectedId('')} />
                  )}
                  {selectedCode.state === 'complete' && (
                    <ReasonBoard planId={plan.id} code={selectedCode} kind="reopen" onDone={boardDone} onBack={() => setSelectedId('')} />
                  )}
                  {selectedCode.state !== 'skipped' && selectedCode.state !== 'complete' && (
                    boardTab === 'skip' ? (
                      <SkipBoard
                        planId={plan.id}
                        code={selectedCode}
                        codes={rollup?.codes ?? []}
                        creditDefault={creditDefault}
                        onDone={boardDone}
                        onBack={() => setSelectedId('')}
                      />
                    ) : (
                      <CloseBoard planId={plan.id} code={selectedCode} onDone={boardDone} onBack={() => setSelectedId('')} />
                    )
                  )}
                </Box>
              </Box>
            ) : (
              <Box
                sx={{
                  border: '1px dashed',
                  borderColor: 'divider',
                  borderRadius: 2,
                  p: 2,
                  textAlign: 'center',
                  color: 'text.secondary',
                }}
              >
                <Typography fontSize={12} fontWeight={700} color="text.primary">
                  Select a sequence
                </Typography>
                <Typography variant="caption">
                  Its decision board loads here — skip with the three dispositions and the credit/write-off
                  choice, finish with the outcome printed before the press, or restore/reopen. Nothing is
                  written until you confirm.
                </Typography>
              </Box>
            )}
          </Box>
        </Box>

        <Box mt={2}>
          <Typography variant="h6">Timeline study</Typography>
          <StudyPanel runLabel="Study saved timeline" run={(useAi) => studyTimeline(plan.id, useAi)} />
        </Box>

        {rollup && Number(rollup.totals.slow_progress_hours ?? 0) > 0 && (
          <Typography variant="caption" color="text.secondary" display="block" mt={1}>
            {fmt(rollup.totals.slow_progress_hours)} h slow progress (SP) — the reason for a lag, already inside it,
            never a second subtraction.
          </Typography>
        )}
      </OpsWorkArea>
      {editor && <TimelineEditor plan={plan} onClose={() => setEditor(false)} onSaved={async () => { setReload((n) => n + 1) }} />}
    </OpsConsoleFrame>
  )
}

const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined || value === '' ? null : Number(value)
