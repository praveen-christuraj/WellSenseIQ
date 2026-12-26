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
import { Alert, Box, Button, CircularProgress, Stack, Typography } from '@mui/material'
import { ErrorMessage } from '../../components/Common'
import { OpsKpiTile, OpsShellV2, OpsStatusBadge, SequenceBudgetGauge } from '../../components/operations/v2'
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
import { formatWatAudit, formatWatDateTime, WAT_SHORT } from '../../lib/time'

const fmt = (value: string | number | null | undefined) => {
  if (value === null || value === undefined || value === '') return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed.toFixed(3) : String(value)
}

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
      <OpsShellV2 eyebrow="Well Operations · Programme" title="Timeline unavailable">
        <ErrorMessage message={loadError} />
        <Button startIcon={<ArrowBackRounded />} onClick={() => navigate('/operations/plans')} sx={{ alignSelf: 'flex-start' }}>
          Back to plan register
        </Button>
      </OpsShellV2>
    )
  }

  if (!plan) {
    return (
      <OpsShellV2 eyebrow="Well Operations · Programme" title="Timeline">
        <Typography role="status" sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <CircularProgress size={16} /> Loading programme…
        </Typography>
      </OpsShellV2>
    )
  }

  const totals = rollup?.totals
  const closed = totals?.closed_code_count ?? 0
  const outcome = outcomeSentence(totals?.realised_variance, closed, totals?.outcome_basis)
  const position = rollup?.schedule_position_days
  const plannedSaved = Number(totals?.planned_saved ?? 0)

  return (
    <OpsShellV2
      eyebrow={`Well Operations · Programme · ${plan.well_code} · ${plan.scope} · ${WAT_SHORT}`}
      title={`Timeline · ${plan.label}`}
      facts={
        <>
          <OpsStatusBadge status={plan.status} />
          <span className="ops2-mono">v{plan.version_no}</span>
          {plan.reopened_at && <span>· reopened {formatWatAudit(plan.reopened_at).primary}</span>}
          {plan.planned_start_at && <span>· Start {formatWatDateTime(plan.planned_start_at)}</span>}
          <span>· {plan.items.length} sequences</span>
        </>
      }
      actions={
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          {can('ops-plan:export') && (
            <Button variant="outlined" size="small" startIcon={<DownloadRounded />} disabled={busy || !rollup} onClick={() => void exportRegister()}>
              Export register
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
        </Stack>
      }
    >
      {plan.reopened_at && (
        <Alert severity="info">
          Last reopened by <strong>{plan.reopened_by || 'workspace user'}</strong> on{' '}
          <strong>{formatWatDateTime(plan.reopened_at)}</strong>
          {plan.reopen_reason ? ` — Reason: ${plan.reopen_reason}` : ''}.
        </Alert>
      )}
      {rollupError && (
        <Alert severity="warning">
          Planned-vs-actual per sequence could not be loaded: {rollupError}
        </Alert>
      )}
      {notice && (
        <Alert severity="success" onClose={() => setNotice('')}>
          {notice}
        </Alert>
      )}

      {rollup && (
        <Box
          display="grid"
          gap={1.5}
          sx={{ gridTemplateColumns: { xs: 'repeat(2, minmax(0,1fr))', lg: 'repeat(4, minmax(0,1fr))' } }}
        >
          <OpsKpiTile
            label="Planned in scope"
            value={fmt(totals?.planned_in_scope)}
            unit="h"
            accent="cyan"
            badge={plannedSaved > 0 ? `${fmt(plannedSaved)} h released` : 'Baseline'}
            detail={`${plan.items.length} sequences`}
          />
          <OpsKpiTile
            label="Hours spent"
            value={fmt(totals?.actual_total)}
            unit="h"
            accent={Number(totals?.actual_unplanned ?? 0) > 0 ? 'amber' : 'emerald'}
            badge={Number(totals?.actual_unplanned ?? 0) > 0 ? `${fmt(totals?.actual_unplanned)} h unplanned` : 'All coded'}
            detail="Confirmed reports"
          />
          <OpsKpiTile
            label="Sequence outcome"
            value={closed === 0 ? '—' : signed(totals?.realised_variance ?? 0)}
            unit={closed === 0 ? '' : 'h'}
            accent={outcome.label.startsWith('Lag') ? 'crimson' : outcome.label.startsWith('Lead') ? 'emerald' : 'neutral'}
            badge={outcome.label}
            detail={closed === 0 ? 'Nothing finished' : `${closed} finished${totals?.outcome_basis === 'plus_released' ? ' · incl. released' : ''}`}
          />
          <OpsKpiTile
            label="Schedule position"
            value={position === null || position === undefined ? '—' : signed(position)}
            unit={position == null ? '' : 'd'}
            accent={position == null ? 'neutral' : Number(position) < 0 ? 'crimson' : 'emerald'}
            detail={rollup.schedule_position_basis || 'Elapsed vs planned cumulative'}
          />
        </Box>
      )}

      {rollup && rollup.findings.length > 0 && (
        <Alert severity={rollup.findings.some((f) => f.severity === 'warning') ? 'warning' : 'info'}>
          {rollup.findings.slice(0, 4).map((finding) => (
            <Typography key={`${finding.kind}-${finding.item_id ?? finding.block_id ?? ''}`} sx={{ fontSize: 12.5 }}>
              {finding.message}
            </Typography>
          ))}
        </Alert>
      )}

      {survey && <PlannedSurveyPanel plan={plan} />}

      <Box display="grid" gap={2} sx={{ gridTemplateColumns: { xs: 'minmax(0,1fr)', xl: 'minmax(0,1fr) 420px' }, alignItems: 'start' }}>
        {/* Left: Sequence Register */}
        <Box className="ops2-panel">
          <Box className="ops2-panel-head">
            <Box>
              <Typography className="ops2-eyebrow">Programme {plan.label} · v{plan.version_no}</Typography>
              <Typography className="ops2-section-title">Every sequence — planned, spent &amp; remaining</Typography>
            </Box>
          </Box>
          <Box sx={{ overflowX: 'auto' }}>
            <table className="ops2-table">
              <thead>
                <tr>
                  <th style={{ width: 54 }}>Seq</th>
                  <th style={{ minWidth: 210 }}>Activity</th>
                  <th className="num">Planned (h)</th>
                  <th className="num">Logged (h)</th>
                  <th className="num">Left (h)</th>
                  <th style={{ width: 145 }}>Spend</th>
                  <th className="num">Outcome (h)</th>
                  <th style={{ width: 120 }}>State</th>
                  <th className="num">Lines</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const planned = num(row.planned_hours)
                  const logged = num(row.actual_hours)
                  const left = num(row.left_hours)
                  const variance = num(row.variance_hours)
                  const skipped = rollup?.codes.find((c) => c.item_id === row.id)?.state === 'skipped'
                    || (row as { state?: string }).state === 'skipped'
                  const rowState = rollup?.codes.find((c) => c.item_id === row.id)?.state ?? (row as { state?: keyof typeof STATE_LABELS }).state ?? 'not_started'
                  const selected = row.id === selectedId
                  const over = left !== null && left < 0
                  return (
                    <tr
                      key={row.id}
                      data-selected={selected || undefined}
                      className={selected ? 'is-selected' : undefined}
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
                      <td className="ops2-mono" style={{ fontWeight: 700 }}>{String(row.sequence_no).padStart(2, '0')}</td>
                      <td>
                        <Typography sx={{ fontSize: 12.5, fontWeight: 700 }} noWrap title={row.description}>
                          {row.description}
                        </Typography>
                        {row.close_suggested && (
                          <Typography sx={{ fontSize: 11.5, color: 'var(--ops-cyan)', fontWeight: 700 }}>
                            close suggested{row.close_source ? ` · ${row.close_source}` : ''}
                          </Typography>
                        )}
                      </td>
                      <td className="num">{fmt(row.planned_hours)}</td>
                      <td className="num">{fmt(row.actual_hours)}</td>
                      <td className="num" style={{ color: over ? 'var(--ops-amber)' : undefined, fontWeight: over ? 700 : 400 }}>
                        {left === null ? '—' : `${left >= 0 ? '' : '−'}${Math.abs(left).toFixed(3)}`}
                      </td>
                      <td>
                        <SequenceBudgetGauge plannedHours={planned} loggedHours={logged} skipped={Boolean(skipped)} />
                      </td>
                      <td className="num" style={{ fontWeight: variance !== null ? 700 : 400, color: variance === null ? undefined : variance >= 0 ? 'var(--ops-emerald)' : 'var(--ops-crimson)' }}>
                        {variance === null || variance === undefined ? '—' : signed(variance)}
                      </td>
                      <td>
                        <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }} noWrap>
                          {STATE_LABELS[rowState as keyof typeof STATE_LABELS] ?? '—'}
                        </Typography>
                      </td>
                      <td className="num">{row.line_count === undefined ? '—' : row.line_count}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </Box>
          <Box sx={{ px: 1.75, py: 1.25, borderTop: '1px solid var(--ops-border)', bgcolor: 'var(--ops-surface-2)' }}>
            <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }}>
              Hours sum per sequence across confirmed reports. Outcome = planned − actual (÷ 24 for days) once finished. Select a row to open its decision board.
            </Typography>
          </Box>
        </Box>

        {/* Right: Sticky Decision Board Rail */}
        <Box sx={{ position: { xl: 'sticky' }, top: { xl: 84 } }}>
          {selectedCode ? (
            <Box
              className="ops2-panel"
              sx={{
                maxHeight: { xl: 'calc(100vh - 104px)' },
                display: 'flex',
                flexDirection: 'column',
              }}
            >
              {selectedCode.state !== 'skipped' && selectedCode.state !== 'complete' && (
                <Box display="flex" gap={0.75} px={1.75} pt={1.25} role="group" aria-label="Decision">
                  {(['skip', 'finish'] as const).map((tab) => (
                    <Button
                      key={tab}
                      size="small"
                      variant={boardTab === tab ? 'contained' : 'outlined'}
                      onClick={() => setBoardTab(tab)}
                    >
                      {tab === 'skip' ? 'Skip it' : 'Finish it'}
                    </Button>
                  ))}
                </Box>
              )}
              <Box flex={1} minHeight={0} overflow="auto">
                {selectedCode.state === 'skipped' && (
                  <ReasonBoard planId={plan.id} code={selectedCode} kind="unskip" onDone={boardDone} onBack={() => setSelectedId('')} />
                )}
                {selectedCode.state === 'complete' && (
                  <Stack spacing={2}>
                    {plan.scope === 'completion' && selectedCode.close_source === 'confirmed' && !selectedCode.has_closure_report && (
                      <CloseBoard key={selectedCode.item_id} completion linkOnly planId={plan.id} code={selectedCode} onDone={boardDone} onBack={() => setSelectedId('')} />
                    )}
                    <ReasonBoard planId={plan.id} code={selectedCode} kind="reopen" onDone={boardDone} onBack={() => setSelectedId('')} />
                  </Stack>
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
                    <CloseBoard key={selectedCode.item_id} completion={plan.scope === 'completion'} planId={plan.id} code={selectedCode} onDone={boardDone} onBack={() => setSelectedId('')} />
                  )
                )}
              </Box>
            </Box>
          ) : (
            <Box
              sx={{
                border: '1px dashed var(--ops-border-strong)',
                borderRadius: '8px',
                p: 2.5,
                textAlign: 'center',
                bgcolor: 'var(--ops-surface-1)',
              }}
            >
              <Typography sx={{ fontSize: 13.5, fontWeight: 700, mb: 0.5 }}>
                Select a sequence
              </Typography>
              <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }}>
                Its decision board loads here — skip with the three dispositions and credit/write-off choice, finish with
                exact arithmetic printed before confirmation, or restore/reopen. Nothing is written until confirmed.
              </Typography>
            </Box>
          )}
        </Box>
      </Box>

      <Box className="ops2-panel" sx={{ p: 2 }}>
        <Typography className="ops2-section-title" sx={{ mb: 1 }}>Timeline study</Typography>
        <StudyPanel runLabel="Study saved timeline" run={(useAi) => studyTimeline(plan.id, useAi)} />
      </Box>

      {rollup && Number(rollup.totals.slow_progress_hours ?? 0) > 0 && (
        <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }}>
          {fmt(rollup.totals.slow_progress_hours)} h slow progress (SP) — reason for lag, already inside it, never a second subtraction.
        </Typography>
      )}
      {editor && <TimelineEditor plan={plan} onClose={() => setEditor(false)} onSaved={async () => { setReload((n) => n + 1) }} />}
    </OpsShellV2>
  )
}

const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined || value === '' ? null : Number(value)
