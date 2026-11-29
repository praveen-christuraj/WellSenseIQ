/**
 * The command centre (figure 11) — the operations dashboard, rebuilt.
 *
 * Five question-shaped answers on top, then the four things this well answers
 * before anyone opens a report: the programme as bars, today hours of 24,
 * the lag decomposed by owner, and the report queue. Nothing here is new
 * arithmetic — every figure comes from the ledger the report and the
 * programme read; this page only lays it out so the four questions answer on
 * one screen.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Box, Button, Chip, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { ErrorMessage } from '../../components/Common'
import {
  BudgetBar,
  KpiCard,
  KpiDelta,
  OpsConsoleFrame,
  OpsPageHeader,
  OpsWorkArea,
  Workbench,
} from '../../components/operations/console'
import { Caution, RestoreCautions } from '../../components/ui/Caution'
import { useAuth } from '../../context/AuthContext'
import {
  opsDashboard,
  opsScopeReference,
  reportSequenceSummary,
  submitReadiness,
  type OpsDashboard,
  type OpsReport,
  type OpsReportSequenceSummary,
  type OpsScopeReference,
  type OpsSubmitReadiness,
} from '../../lib/operations'
import { STATE_LABELS } from '../../components/operations/report/sequenceBudget'
import { WAT_LABEL, watTodayIso } from '../../lib/time'

const CAUTION_PAGE = 'operations-command-centre'

const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined || value === '' ? null : Number(value)

const mono = { fontFamily: 'var(--wcp-font-mono)', fontVariantNumeric: 'tabular-nums' } as const

export default function CommandCentre() {
  const { can } = useAuth()
  const [ref, setRef] = useState<OpsScopeReference | null>(null)
  const [data, setData] = useState<OpsDashboard | null>(null)
  const [summary, setSummary] = useState<OpsReportSequenceSummary | null>(null)
  const [error, setError] = useState('')
  const [rig, setRig] = useState('')
  const [well, setWell] = useState('')
  const [scope, setScope] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')

  useEffect(() => {
    opsScopeReference()
      .then(setRef)
      .catch((e: unknown) => setError((e as Error).message))
  }, [])

  useEffect(() => {
    let current = true
    setError('')
    setData(null)
    opsDashboard({ rig_id: rig, well_id: well, scope, from, to })
      .then((d) => {
        if (current) setData(d)
      })
      .catch((e: unknown) => {
        if (current) setError((e as Error).message)
      })
    return () => {
      current = false
    }
  }, [well, rig, scope, from, to])

  // The programme figures follow the filtered well + scope; fleet view shows a caution.
  useEffect(() => {
    let current = true
    setSummary(null)
    if (!well || !scope) return () => { current = false }
    reportSequenceSummary(well, scope)
      .then((s) => {
        if (current) setSummary(s)
      })
      .catch(() => {
        if (current) setSummary(null)
      })
    return () => {
      current = false
    }
  }, [well, scope])

  // Today's report, if one was opened for the filtered well + scope.
  const today = watTodayIso()
  const todayReport: OpsReport | null = useMemo(() => {
    if (!data) return null
    return (
      data.recent_reports.find(
        (r) => r.report_date === today && (!well || r.well_id === well) && (!scope || r.scope === scope),
      ) ?? null
    )
  }, [data, today, well, scope])

  const [readiness, setReadiness] = useState<OpsSubmitReadiness | null>(null)
  useEffect(() => {
    let current = true
    setReadiness(null)
    if (!todayReport || !['draft', 'in_review', 'rejected'].includes(todayReport.status)) return () => { current = false }
    submitReadiness(todayReport.id)
      .then((r) => {
        if (current) setReadiness(r)
      })
      .catch(() => {})
    return () => {
      current = false
    }
  }, [todayReport?.id, todayReport?.status])

  /** Today's split by allocation, from the day's own lines (never inferred). */
  const todaySplit = useMemo(() => {
    if (!todayReport) return null
    const split = { PT: 0, SP: 0, NPT: 0, UPA: 0, other: 0 }
    for (const block of todayReport.blocks ?? []) {
      if (block.is_deleted) continue
      const key = block.allocation === 'PT' || block.allocation === 'SP' || block.allocation === 'NPT' || block.allocation === 'UPA'
        ? block.allocation
        : 'other'
      split[key] += block.duration_minutes
    }
    const logged = Object.values(split).reduce((a, b) => a + b, 0)
    return { split, logged }
  }, [todayReport])

  const k = data?.kpis
  const trend = data?.daily_trend ?? []
  const todayTrend = trend.find((t) => t.date === today)
  const codes = summary?.codes ?? []
  const totals = summary?.totals
  const provenance = totals?.provenance ?? null
  const provRows = provenance
    ? (
        [
          ['Planned overrun', num(provenance.overrun) ?? 0],
          ['Slow progress', num(provenance.sp) ?? 0],
          ['NPT', num(provenance.npt) ?? 0],
          ['UPA / other unplanned', (num(provenance.upa) ?? 0) + (num(provenance.other) ?? 0)],
        ] as const
      )
    : []
  const provTotal = provRows.reduce((sum, [, v]) => sum + v, 0)

  const planPath = summary?.plan_version_id ? `/operations/plans/${summary.plan_version_id}` : null

  return (
    <OpsConsoleFrame>
      <OpsPageHeader
        eyebrow={<>Well Operations · Command centre · {WAT_LABEL}</>}
        title="Command centre"
        facts={
          well && scope
            ? `${ref?.wells.find((w) => w.id === well)?.display_name ?? 'Well'} · ${scope} · the figures below follow this filter`
            : 'Fleet view — pick one well and one scope for the programme panels'
        }
        actions={
          <>
            {can('ops-report:read') && (
              <>
                <Button variant="outlined" size="small" component={Link} to={`/operations/summary${well ? `?well=${encodeURIComponent(well)}${scope ? `&scope=${encodeURIComponent(scope)}` : ''}` : ''}`}>
                  Operation summary
                </Button>
                <Button variant="contained" size="small" component={Link} to="/operations/reports">
                  Daily reports
                </Button>
              </>
            )}
            {can('ops-plan:read') && (
              <Button variant="outlined" size="small" component={Link} to="/operations/plans">
                Plans &amp; timeline
              </Button>
            )}
            {can('ops-analytics:read') && (
              <Button variant="outlined" size="small" component={Link} to="/operations/analytics">
                Analytics
              </Button>
            )}
            <Button variant="outlined" size="small" component={Link} to={`/operations/calculation${well && scope ? `?well=${encodeURIComponent(well)}&scope=${encodeURIComponent(scope)}` : ''}`}>
              How this is calculated
            </Button>
          </>
        }
      />
      <OpsWorkArea>
        {error && <ErrorMessage message={error} />}
        <RestoreCautions page={CAUTION_PAGE} />

        {/* ---------------------------------------------------- scope picker */}
        <Box
          display="grid"
          gap={1.5}
          gridTemplateColumns={{ xs: '1fr', sm: 'repeat(2,minmax(0,1fr))', lg: 'repeat(5,minmax(0,1fr))' }}
          sx={{ mb: 1.5 }}
        >
          <TextField select size="small" label="Rig" value={rig} onChange={(e) => { setRig(e.target.value); setWell('') }}>
            <MenuItem value="">All rigs</MenuItem>
            {ref?.rigs.map((r) => (
              <MenuItem key={r.id} value={r.id}>{r.display_name}</MenuItem>
            ))}
          </TextField>
          <TextField select size="small" label="Well" value={well} onChange={(e) => setWell(e.target.value)}>
            <MenuItem value="">All wells</MenuItem>
            {ref?.wells.filter((w) => !rig || w.rig_id === rig).map((w) => (
              <MenuItem key={w.id} value={w.id}>{w.display_name}</MenuItem>
            ))}
          </TextField>
          <TextField select size="small" label="Scope" value={scope} onChange={(e) => setScope(e.target.value)}>
            <MenuItem value="">Both</MenuItem>
            <MenuItem value="drilling">Drilling</MenuItem>
            <MenuItem value="completion">Completion</MenuItem>
          </TextField>
          <TextField size="small" type="date" label="From" value={from} onChange={(e) => setFrom(e.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
          <TextField size="small" type="date" label="To" value={to} onChange={(e) => setTo(e.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
        </Box>

        {/* ------------------------------------------- the four answers */}
        {k && (
          <Box
            display="grid"
            gap={1.25}
            sx={{
              gridTemplateColumns: { xs: 'repeat(2, minmax(0,1fr))', lg: 'repeat(5, minmax(0,1fr))' },
              mb: 1.5,
            }}
          >
            <KpiCard
              label="Reports"
              value={String(k.total_reports)}
              caption={<KpiDelta tone={k.reports_awaiting_review ? 'behind' : 'on'}>{k.reports_awaiting_review} awaiting review</KpiDelta>}
              foot={`${k.wells_covered} wells reporting`}
            />
            <KpiCard
              label="Verified hours"
              value={k.total_logged_hours.toFixed(3)}
              unit="h"
              caption={<KpiDelta tone="neutral">{k.planned_hours} planned · {k.npt_hours} NPT · {k.upa_hours} UPA</KpiDelta>}
              foot="submitted & approved"
            />
            {/* The renamed figure (B6): where the well is against the curve, never
                a sequence outcome — the two used to share the name “lag”. */}
            <KpiCard
              label="Schedule position"
              value={k.lag_days === null ? '—' : String(k.lag_days)}
              unit="d"
              tone={k.lag_days === null ? 'neutral' : k.lag_days < 0 ? 'warning' : 'success'}
              caption={<KpiDelta tone={k.lag_days === null ? 'neutral' : k.lag_days < 0 ? 'behind' : 'ahead'}>{k.lag_days === null ? 'no checkpoint' : k.lag_days < 0 ? 'behind the curve' : 'ahead of the curve'}</KpiDelta>}
              foot="not a sequence outcome"
            />
            <KpiCard
              label="Productive time"
              value={String(k.productive_pct)}
              unit="%"
              caption={<KpiDelta tone="neutral">{k.npt_pct}% NPT of logged</KpiDelta>}
              foot="of logged hours"
            />
            <KpiCard
              label="Weighted ROP"
              value={scope === 'completion' ? 'N/A' : k.avg_rop === null ? '—' : String(k.avg_rop)}
              unit={scope === 'completion' ? '' : 'm/h'}
              caption={<KpiDelta tone="neutral">{scope === 'completion' ? 'not applicable to completion' : `${k.productive_pct}% productive`}</KpiDelta>}
              foot="rotating basis"
            />
          </Box>
        )}

        <Box display="grid" gap={1.5} sx={{ gridTemplateColumns: { xs: 'minmax(0,1fr)', xl: 'minmax(0,3fr) minmax(0,2fr)' }, alignItems: 'start' }}>
          <Stack spacing={1.5} sx={{ minWidth: 0 }}>
            {/* -------------------------------- programme strip + ledger */}
            {well && scope ? (
              <Box className="ops-console-panel" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', overflow: 'hidden' }}>
                <Box className="ops-panel-head" sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', px: 1.5, py: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
                  <Box>
                    <Box className="ops-eyebrow">Programme · {summary?.plan_label || 'baseline'}</Box>
                    <Typography fontSize={11} fontWeight={700}>The plan as hours, sequence by sequence</Typography>
                  </Box>
                  {planPath && (
                    <Button size="small" variant="outlined" component={Link} to={planPath} sx={{ fontSize: 10.5 }}>
                      Open the register →
                    </Button>
                  )}
                </Box>
                <Box sx={{ maxHeight: 300, overflow: 'auto', px: 1.5, py: 1 }}>
                  {summary === null ? (
                    <Typography variant="caption" color="text.secondary">Reading the programme…</Typography>
                  ) : codes.length === 0 ? (
                    <Typography variant="caption" color="text.secondary">{summary.message || 'No baseline programme is active for this well and scope.'}</Typography>
                  ) : (
                    <Stack spacing={0.75}>
                      {codes.map((code) => (
                        <Box
                          key={code.item_id}
                          component={Link}
                          to={planPath ? `${planPath}?code=${encodeURIComponent(code.item_id)}` : '/operations/plans'}
                          aria-label={`Sequence ${code.sequence_no}: ${code.description}. Logged ${num(code.logged_hours) ?? 0} of ${num(code.planned_hours) ?? 0} h. Open its decision board.`}
                          sx={{
                            display: 'grid',
                            gridTemplateColumns: '34px minmax(0,1fr) auto',
                            gap: 1,
                            alignItems: 'center',
                            textDecoration: 'none',
                            color: 'inherit',
                            p: 0.5,
                            borderRadius: 1,
                            '&:hover': { bgcolor: 'action.hover' },
                            '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main' },
                          }}
                        >
                          <Typography className="ops-num" sx={{ ...mono, fontWeight: 700, fontSize: 11 }}>{code.sequence_no}</Typography>
                          <Box minWidth={0}>
                            <BudgetBar
                              planned={num(code.planned_hours)}
                              logged={num(code.logged_hours)}
                              released={code.state === 'skipped'}
                              height={9}
                              title={`${code.description} — planned ${num(code.planned_hours) ?? 0} h, logged ${num(code.logged_hours) ?? 0} h`}
                            />
                            <Typography variant="caption" color="text.secondary" noWrap>
                              {code.description}
                            </Typography>
                          </Box>
                          <Typography className="ops-num" sx={{ ...mono, fontSize: 9, color: 'text.secondary', whiteSpace: 'nowrap' }}>
                            {code.state === 'skipped'
                              ? 'released'
                              : code.outcome_hours !== null && code.outcome_hours !== undefined
                                ? `${Number(code.outcome_hours) >= 0 ? '+' : ''}${Number(code.outcome_hours).toFixed(3)} h`
                                : `${num(code.left_hours)?.toFixed(3) ?? '—'} h left`}
                          </Typography>
                        </Box>
                      ))}
                    </Stack>
                  )}
                </Box>
                <Box className="ops-footer-strip" sx={{ px: 1.5, py: 0.75, borderTop: '1px solid', borderColor: 'divider' }}>
                  <Typography variant="caption" color="text.secondary">
                    Hours per sequence across confirmed reports · hatch = skipped · red = over plan · click any bar for its decision board
                  </Typography>
                </Box>
              </Box>
            ) : (
              <Caution cautionKey="programme-scope" page={CAUTION_PAGE} severity="info" icon={false}>
                Select one well and one scope to see its baseline programme — the sequences, their budgets and what the lag is
                made of. The fleet view does not mix wells into one programme.
              </Caution>
            )}

            {/* -------------------------------- ledger by sequence */}
            <Workbench
              eyebrow="Sequence ledger"
              title="Remaining hours and outcomes, per sequence"
              actions={
                can('ops-report:read') && (
                  <Button size="small" variant="outlined" component={Link} to={`/operations/summary${well ? `?well=${encodeURIComponent(well)}${scope ? `&scope=${encodeURIComponent(scope)}` : ''}` : ''}`} sx={{ fontSize: 10.5 }}>
                    The month in full →
                  </Button>
                )
              }
              columns={[
                { header: 'Seq', width: 48 },
                { header: 'Sequence', minWidth: 150 },
                { header: 'Plan', align: 'right', width: 70 },
                { header: 'Logged', align: 'right', width: 70 },
                { header: 'Left', align: 'right', width: 82 },
                { header: 'Spend', width: 110 },
                { header: 'Outcome', align: 'right', width: 84 },
              ]}
              footer={
                <Typography variant="caption" color="text.secondary">
                  Outcomes exist only for finished sequences — until then the row prints the budget still owed, not a verdict.
                  Drafts never enter these figures.
                </Typography>
              }
            >
              <tbody>
                {codes.length === 0 ? (
                  <tr><td colSpan={7}><Typography variant="caption" color="text.secondary" sx={{ display: 'block', py: 1 }}>
                    {well && scope ? 'No active baseline programme — nothing to code against yet.' : 'Pick a well and a scope to read its programme.'}
                  </Typography></td></tr>
                ) : (
                  codes.slice(0, 10).map((code) => {
                    const left = num(code.left_hours)
                    const variance = num(code.outcome_hours)
                    return (
                      <tr key={code.item_id}>
                        <td className="ops-num" style={{ ...mono, fontWeight: 700 }}>{code.sequence_no}</td>
                        <td>
                          <Typography fontSize={11} fontWeight={600} noWrap title={code.description}>{code.description}</Typography>
                          <Typography variant="caption" color="text.secondary">{STATE_LABELS[code.state] ?? code.state}</Typography>
                        </td>
                        <td className="ops-num" style={mono}>{num(code.planned_hours)?.toFixed(3) ?? '—'}</td>
                        <td className="ops-num" style={mono}>{num(code.logged_hours)?.toFixed(3) ?? '—'}</td>
                        <td className="ops-num" style={{ ...mono, color: left !== null && left < 0 ? 'var(--mui-palette-warning-main, inherit)' : undefined, fontWeight: left !== null && left < 0 ? 700 : 400 }}>
                          {left === null ? '—' : `${left >= 0 ? '' : '−'}${Math.abs(left).toFixed(3)}`}
                        </td>
                        <td><BudgetBar planned={num(code.planned_hours)} logged={num(code.logged_hours)} released={code.state === 'skipped'} height={6} /></td>
                        <td className="ops-num" style={{ ...mono, fontWeight: variance !== null ? 700 : 400 }}>
                          {variance === null || variance === undefined ? '—' : `${variance >= 0 ? '+' : ''}${variance.toFixed(3)}`}
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </Workbench>
          </Stack>

          <Stack spacing={1.5} sx={{ minWidth: 0 }}>
            {/* -------------------------------- today */}
            <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', overflow: 'hidden' }}>
              <Box className="ops-panel-head" sx={{ px: 1.5, py: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
                <Box className="ops-eyebrow">Today · {today}</Box>
                <Typography fontSize={11} fontWeight={700}>The day so far</Typography>
              </Box>
              <Box sx={{ px: 1.5, py: 1.25 }}>
                {todayReport ? (
                  <>
                    <Box display="flex" alignItems="baseline" gap={1} flexWrap="wrap">
                      <Typography className="ops-num" sx={{ ...mono, fontSize: 22, fontWeight: 800 }}>
                        {((todaySplit?.logged ?? 0) / 60).toFixed(3)}
                      </Typography>
                      <Typography variant="caption" color="text.secondary">of 24.000 h today · {todayReport.report_type} {todayReport.report_no_text} · {todayReport.status}</Typography>
                    </Box>
                    <Box mt={1} sx={{ maxWidth: 320 }}>
                      <BudgetBar planned={1440} logged={todaySplit?.logged ?? 0} height={8} title={`Logged ${((todaySplit?.logged ?? 0) / 60).toFixed(3)} h of a 24 h day`} />
                    </Box>
                    <Stack direction="row" gap={0.5} mt={1} flexWrap="wrap">
                      {(['PT', 'SP', 'NPT', 'UPA'] as const).map((key) => (
                        <Chip key={key} size="small" variant="outlined" label={`${key}: ${((todaySplit?.split[key] ?? 0) / 60).toFixed(3)} h`} sx={{ fontSize: 10 }} />
                      ))}
                      {(todayReport.unaccounted_minutes ?? 0) > 0 && (
                        <Chip size="small" color="warning" variant="outlined" label={`Unaccounted: ${((todayReport.unaccounted_minutes ?? 0) / 60).toFixed(3)} h`} sx={{ fontSize: 10 }} />
                      )}
                    </Stack>
                    {/* The same checklist the report shows, before anyone is surprised at submit. */}
                    {todayReport && ['draft', 'in_review', 'rejected'].includes(todayReport.status) && (
                      <Box mt={1.25}>
                        <Typography variant="caption" sx={{ textTransform: 'uppercase', letterSpacing: '.08em', fontWeight: 700, color: 'text.secondary' }}>
                          Ready to submit?
                        </Typography>
                        {readiness === null ? (
                          <Typography variant="caption" color="text.secondary" display="block">Checking…</Typography>
                        ) : readiness.ready ? (
                          <Typography variant="caption" color="success.main" fontWeight={700} display="block">
                            Nothing is missing — the report can be submitted.
                          </Typography>
                        ) : (
                          <Box component="ul" sx={{ m: '2px 0 0', pl: 2.25 }}>
                            {readiness.blockers.slice(0, 5).map((blocker) => (
                              <Typography key={blocker} component="li" variant="caption" color="warning.main">
                                {blocker}
                              </Typography>
                            ))}
                            {readiness.blockers.length > 5 && (
                              <Typography component="li" variant="caption" color="text.secondary">
                                +{readiness.blockers.length - 5} more — open the report to see them all.
                              </Typography>
                            )}
                          </Box>
                        )}
                        <Button size="small" component={Link} to={`/operations/reports/${todayReport.id}`} sx={{ mt: 0.5, fontSize: 10.5 }}>
                          Open the report →
                        </Button>
                      </Box>
                    )}
                  </>
                ) : (
                  <>
                    <Typography variant="body2" color="text.secondary">
                      No report for today{well ? ' on this well' : ''} yet — hours logged today: {todayTrend?.logged_hours?.toFixed(3) ?? '—'} h.
                    </Typography>
                    <Button size="small" variant="outlined" component={Link} to="/operations/reports" sx={{ mt: 0.75, fontSize: 10.5 }}>
                      Open the register →
                    </Button>
                  </>
                )}
              </Box>
            </Box>

            {/* --------------------- what the lag is made of */}
            <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', overflow: 'hidden' }}>
              <Box className="ops-panel-head" sx={{ px: 1.5, py: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
                <Box className="ops-eyebrow">The lag, decomposed</Box>
                <Typography fontSize={11} fontWeight={700}>Who owns the lost hours</Typography>
              </Box>
              <Box sx={{ px: 1.5, py: 1.25 }}>
                {provRows.length === 0 || provTotal <= 0 ? (
                  <Typography variant="caption" color="text.secondary">
                    {well && scope ? 'No lag recorded in the confirmed record — either the plan is holding or nothing has finished yet.' : 'Pick a well and a scope to read the decomposition.'}
                  </Typography>
                ) : (
                  <>
                    <Box display="flex" sx={{ height: 14, borderRadius: 1, overflow: 'hidden', border: '1px solid', borderColor: 'divider' }} role="img" aria-label={`Lag decomposition: ${provRows.map(([l, v]) => `${l} ${v.toFixed(3)} h`).join(', ')}`}>
                      {provRows.map(([label, value], index) =>
                        value > 0 ? (
                          <Box
                            key={label}
                            className={`ops-lag-${['overrun', 'sp', 'npt', 'upa'][index]}`}
                            sx={{ width: `${(value / provTotal) * 100}%` }}
                          />
                        ) : null,
                      )}
                    </Box>
                    <Stack spacing={0.5} mt={1}>
                      {provRows.map(([label, value]) => (
                        <Box key={label} display="flex" justifyContent="space-between" gap={1}>
                          <Typography variant="caption">{label}</Typography>
                          <Typography variant="caption" sx={{ ...mono, color: value > 0 ? 'text.primary' : 'text.secondary' }}>
                            {value.toFixed(3)} h
                          </Typography>
                        </Box>
                      ))}
                    </Stack>
                    <Typography variant="caption" color="text.secondary" display="block" mt={1}>
                      SP is a label on hours already inside the lag — it names the reason, it is never added twice.
                      Only the last three buckets are statements a person makes; planned overrun is inferred from the hours.
                    </Typography>
                  </>
                )}
              </Box>
            </Box>
          </Stack>
        </Box>

        {/* -------------------------------- missing + recent */}
        {Boolean(data?.missing_reports.length) && (
          <Box mt={1.5} sx={{ border: '1px solid', borderColor: 'warning.main', borderRadius: 2, p: 1.25 }}>
            <Typography variant="caption" sx={{ textTransform: 'uppercase', letterSpacing: '.08em', fontWeight: 700 }} color="warning.main">
              Missing daily logs
            </Typography>
            {data?.missing_reports.slice(0, 8).map((g) => (
              <Typography key={`${g.well_code}-${g.date}-${g.scope}`} variant="body2">
                {g.date} · {g.well_code} / {g.scope}
              </Typography>
            ))}
          </Box>
        )}
        {can('ops-report:read') && (
          <Box mt={1.5} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper' }}>
            <Box className="ops-panel-head" sx={{ px: 1.5, py: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
              <Box className="ops-eyebrow">The queue</Box>
              <Typography fontSize={11} fontWeight={700}>Recent reports</Typography>
            </Box>
            {(data?.recent_reports ?? []).length ? (
              (data?.recent_reports ?? []).map((r) => (
                <Box
                  key={r.id}
                  py={1}
                  px={1.5}
                  display="flex"
                  alignItems="center"
                  gap={1}
                  flexWrap="wrap"
                  justifyContent="space-between"
                  sx={{ borderBottom: 1, borderColor: 'divider', '&:last-child': { borderBottom: 0 } }}
                >
                  <Typography variant="body2">
                    {r.report_date} · {r.rig_code_snapshot} / {r.well_code_snapshot} · {r.scope} · {r.report_type}{' '}
                    {r.report_no_text} · {r.status}
                  </Typography>
                  <Button component={Link} to={`/operations/reports/${r.id}`} size="small">
                    Open report
                  </Button>
                </Box>
              ))
            ) : (
              <Box px={1.5} py={1}><Typography variant="caption" color="text.secondary">No reports in this selection.</Typography></Box>
            )}
          </Box>
        )}
      </OpsWorkArea>
    </OpsConsoleFrame>
  )
}
