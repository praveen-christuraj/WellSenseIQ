/**
 * Command Centre — RigFloor Telemetry & Spatial Command (`.ops-v2`).
 *
 * Full-bleed operational cockpit wired to the exact dashboard, scope reference,
 * sequence summary, and submit readiness endpoints. Eliminates fleet-mode dead
 * space by rendering interactive well-scope launchers, daily trend telemetry,
 * and downtime breakdowns alongside active-well sequence gauges.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  Alert,
  Box,
  Button,
  Chip,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import { ErrorMessage } from '../../components/Common'
import {
  OpsAllocationBadge,
  OpsKpiTile,
  OpsShellV2,
  OpsStatusBadge,
  SequenceBudgetGauge,
  TourTimelineBar,
  useOpsScopeContext,
} from '../../components/operations/v2'
import { RestoreCautions } from '../../components/ui/Caution'
import { useAuth } from '../../context/AuthContext'
import {
  opsDashboard,
  reportSequenceSummary,
  submitReadiness,
  type OpsDashboard,
  type OpsReport,
  type OpsReportSequenceSummary,
  type OpsSubmitReadiness,
} from '../../lib/operations'
import { STATE_LABELS } from '../../components/operations/report/sequenceBudget'
import { formatTourWindow, formatWatAudit, formatWatDisplayDate, WAT_SHORT, watTodayIso } from '../../lib/time'

const CAUTION_PAGE = 'operations-command-centre'

const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined || value === '' ? null : Number(value)

export default function CommandCentre() {
  const { can } = useAuth()
  const {
    reference: ref,
    rigId: rig,
    wellId: well,
    scope,
    selectedWell,
    setRigId: setRig,
    setWellId: setWell,
    setScope,
  } = useOpsScopeContext({ syncUrl: true })

  const [data, setData] = useState<OpsDashboard | null>(null)
  const [summary, setSummary] = useState<OpsReportSequenceSummary | null>(null)
  const [error, setError] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')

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

  const todaySplit = useMemo(() => {
    if (!todayReport) return null
    const split = { PT: 0, SP: 0, NPT: 0, UPA: 0, other: 0 }
    let logged = 0
    for (const block of todayReport.blocks ?? []) {
      if (block.is_deleted) continue
      logged += block.duration_minutes
      const key =
        block.allocation === 'PT' || block.allocation === 'SP' || block.allocation === 'NPT' || block.allocation === 'UPA'
          ? block.allocation
          : 'other'
      split[key] += block.duration_minutes
      if (key !== 'SP') split.SP += Number(block.slow_progress_hours ?? 0) * 60
    }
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
          { key: 'overrun', label: 'Planned overrun', color: 'var(--ops-cyan)', value: num(provenance.overrun) ?? 0 },
          { key: 'sp', label: 'Slow progress (SP)', color: 'var(--ops-amber)', value: num(provenance.sp) ?? 0 },
          { key: 'npt', label: 'NPT', color: 'var(--ops-crimson)', value: num(provenance.npt) ?? 0 },
          {
            key: 'upa',
            label: 'UPA / unplanned',
            color: 'var(--ops-violet)',
            value: (num(provenance.upa) ?? 0) + (num(provenance.other) ?? 0),
          },
        ] as const
      )
    : []
  const provTotal = provRows.reduce((sum, r) => sum + r.value, 0)
  const planPath = summary?.plan_version_id ? `/operations/plans/${summary.plan_version_id}` : null

  const fleetWells = useMemo(() => {
    const list = ref?.wells ?? []
    return rig ? list.filter((w) => w.rig_id === rig) : list
  }, [ref, rig])

  const loggedSpark = useMemo(() => trend.slice(-14).map((t) => t.logged_hours), [trend])
  const nptSpark = useMemo(() => trend.slice(-14).map((t) => t.npt_hours + t.upa_hours), [trend])

  return (
    <OpsShellV2
      eyebrow={`Well Operations · Command Centre · ${WAT_SHORT}`}
      title="Command centre"
      scopeControl={{
        reference: ref,
        rigId: rig,
        wellId: well,
        scope,
        onRigChange: setRig,
        onWellChange: setWell,
        onScopeChange: setScope,
        allowAllScope: true,
      }}
      facts={
        well && scope ? (
          <>
            <span>{selectedWell?.display_name ?? 'Well'}</span>
            <span>·</span>
            <strong style={{ textTransform: 'capitalize' }}>{scope}</strong>
            <span>·</span>
            <span>Active programme &amp; tour telemetry follow this context</span>
          </>
        ) : (
          <span>Fleet telemetry mode — select a well &amp; scope above or click a rig card below to enter single-well programme view.</span>
        )
      }
      actions={
        <>
          {can('ops-report:read') && (
            <>
              <Button
                variant="outlined"
                size="small"
                component={Link}
                to={`/operations/summary${well ? `?well=${encodeURIComponent(well)}${scope ? `&scope=${encodeURIComponent(scope)}` : ''}` : ''}`}
              >
                Sequence ledger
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
          <Button
            variant="outlined"
            size="small"
            component={Link}
            to={`/operations/calculation${well && scope ? `?well=${encodeURIComponent(well)}&scope=${encodeURIComponent(scope)}` : ''}`}
          >
            How this is calculated
          </Button>
        </>
      }
    >
      <RestoreCautions page={CAUTION_PAGE} />
      {error && <ErrorMessage message={error} />}

      {/* Date Range Strip (WAT) */}
      <Box
        display="flex"
        alignItems="center"
        justifyContent="space-between"
        flexWrap="wrap"
        gap={1.25}
        sx={{
          px: 1.5,
          py: 1,
          borderRadius: '8px',
          bgcolor: 'var(--ops-surface-1)',
          border: '1px solid var(--ops-border)',
        }}
      >
        <Typography className="ops2-eyebrow">Window Filter (WAT Date)</Typography>
        <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
          <TextField
            size="small"
            type="date"
            label="From (WAT)"
            value={from}
            onChange={(e) => setFrom(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
            sx={{ width: 165 }}
          />
          <TextField
            size="small"
            type="date"
            label="To (WAT)"
            value={to}
            onChange={(e) => setTo(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
            sx={{ width: 165 }}
          />
          {(from || to) && (
            <Button
              size="small"
              onClick={() => {
                setFrom('')
                setTo('')
              }}
            >
              Clear dates
            </Button>
          )}
        </Stack>
      </Box>

      {/* Top 5 Telemetry KPIs */}
      {k && (
        <Box
          display="grid"
          gap={1.5}
          gridTemplateColumns={{ xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(5, minmax(0, 1fr))' }}
        >
          <OpsKpiTile
            label="Reports in scope"
            value={String(k.total_reports)}
            badge={k.reports_awaiting_review ? `${k.reports_awaiting_review} review` : 'Clear'}
            accent={k.reports_awaiting_review ? 'amber' : 'emerald'}
            detail={`${k.wells_covered} of ${k.wells_total || k.wells_covered} wells reporting`}
          />
          <OpsKpiTile
            label="Verified hours"
            value={k.total_logged_hours.toFixed(2)}
            unit="h"
            accent="cyan"
            sparkValues={loggedSpark}
            detail={`${k.planned_hours} PT · ${k.npt_hours} NPT · ${k.upa_hours} UPA`}
          />
          <OpsKpiTile
            label="Schedule position"
            value={k.lag_days === null ? '—' : `${k.lag_days >= 0 ? '+' : ''}${k.lag_days}`}
            unit={k.lag_days === null ? '' : 'd'}
            accent={k.lag_days === null ? 'neutral' : k.lag_days < 0 ? 'crimson' : 'emerald'}
            badge={k.lag_days === null ? 'No checkpoint' : k.lag_days < 0 ? 'Behind curve' : k.lag_days > 0 ? 'Ahead' : 'On baseline'}
            detail={[k.schedule_position_basis, k.schedule_position_source].filter(Boolean).join(" · ") || "No comparable programme checkpoint"}
          />
          <OpsKpiTile
            label="Productive share"
            value={String(k.productive_pct)}
            unit="%"
            accent={k.npt_pct > 10 ? 'amber' : 'emerald'}
            sparkValues={nptSpark}
            detail={`${k.npt_pct}% NPT of confirmed hours`}
          />
          <OpsKpiTile
            label="Weighted ROP"
            value={scope === 'completion' ? 'N/A' : k.avg_rop === null ? '—' : String(k.avg_rop)}
            unit={scope === 'completion' || k.avg_rop === null ? '' : 'm/h'}
            accent="violet"
            detail={scope === 'completion' ? 'Not applicable to completion' : 'Rotating hours basis'}
          />
        </Box>
      )}

      {/* Main 12-Column Telemetry Workspace */}
      <Box
        display="grid"
        gap={2}
        gridTemplateColumns={{ xs: 'minmax(0,1fr)', xl: 'minmax(0,7fr) minmax(0,5fr)' }}
        alignItems="start"
      >
        {/* LEFT COLUMN */}
        <Stack spacing={2} minWidth={0}>
          {well && scope ? (
            <>
              {/* Programme Bars */}
              <Box className="ops2-panel">
                <Box className="ops2-panel-head">
                  <Box>
                    <Typography className="ops2-eyebrow">Programme · {summary?.plan_label || 'Active baseline'}</Typography>
                    <Typography className="ops2-section-title">Hours budget by sequence</Typography>
                  </Box>
                  {planPath && (
                    <Button size="small" variant="outlined" component={Link} to={planPath}>
                      Open decision board →
                    </Button>
                  )}
                </Box>
                <Box sx={{ p: 1.75, maxHeight: 380, overflow: 'auto' }}>
                  {summary === null ? (
                    <Typography sx={{ color: 'var(--ops-text-secondary)' }}>Loading programme budgets…</Typography>
                  ) : codes.length === 0 ? (
                    <Typography sx={{ color: 'var(--ops-text-secondary)' }}>
                      {summary.message || 'No active baseline programme found for this well and scope.'}
                    </Typography>
                  ) : (
                    <Stack spacing={1.25}>
                      {codes.map((code) => {
                        const logged = num(code.logged_hours)
                        const planned = num(code.planned_hours)
                        const left = num(code.left_hours)
                        return (
                          <Box
                            key={code.item_id}
                            component={Link}
                            to={planPath ? `${planPath}?code=${encodeURIComponent(code.item_id)}` : '/operations/plans'}
                            sx={{
                              display: 'grid',
                              gridTemplateColumns: '42px minmax(0, 1fr) auto',
                              gap: 1.25,
                              alignItems: 'center',
                              textDecoration: 'none',
                              color: 'inherit',
                              p: 0.75,
                              borderRadius: '6px',
                              border: '1px solid var(--ops-border)',
                              bgcolor: 'var(--ops-surface-2)',
                              '&:hover': { borderColor: 'var(--ops-cyan)', bgcolor: 'var(--ops-hover)' },
                            }}
                          >
                            <Typography className="ops2-mono" sx={{ fontWeight: 800, fontSize: 13, color: 'var(--ops-cyan)', textAlign: 'center' }}>
                              {String(code.sequence_no).padStart(2, '0')}
                            </Typography>
                            <Box minWidth={0}>
                              <Typography sx={{ fontSize: 12.5, fontWeight: 700, mb: 0.5 }} noWrap>
                                {code.description}
                              </Typography>
                              <SequenceBudgetGauge
                                plannedHours={planned}
                                loggedHours={logged}
                                skipped={code.state === 'skipped'}
                                closed={code.state === 'complete'}
                              />
                            </Box>
                            <Box textAlign="right" sx={{ minWidth: 94 }}>
                              <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }}>
                                {code.state === 'skipped'
                                  ? 'Released'
                                  : code.outcome_hours !== null && code.outcome_hours !== undefined
                                    ? `${Number(code.outcome_hours) >= 0 ? '+' : ''}${Number(code.outcome_hours).toFixed(2)} h`
                                    : `${left?.toFixed(2) ?? '—'} h left`}
                              </Typography>
                              <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)' }}>
                                {STATE_LABELS[code.state] ?? code.state}
                              </Typography>
                            </Box>
                          </Box>
                        )
                      })}
                    </Stack>
                  )}
                </Box>
              </Box>

              {/* Sequence Ledger Table */}
              <Box className="ops2-panel">
                <Box className="ops2-panel-head">
                  <Box>
                    <Typography className="ops2-eyebrow">Sequence Ledger</Typography>
                    <Typography className="ops2-section-title">Remaining hours &amp; finished outcomes</Typography>
                  </Box>
                  {can('ops-report:read') && (
                    <Button
                      size="small"
                      variant="outlined"
                      component={Link}
                      to={`/operations/summary${well ? `?well=${encodeURIComponent(well)}${scope ? `&scope=${encodeURIComponent(scope)}` : ''}` : ''}`}
                    >
                      Open full month →
                    </Button>
                  )}
                </Box>
                <Box sx={{ overflowX: 'auto' }}>
                  <table className="ops2-table">
                    <thead>
                      <tr>
                        <th style={{ width: 52 }}>Seq</th>
                        <th style={{ minWidth: 190 }}>Activity</th>
                        <th className="num">Plan (h)</th>
                        <th className="num">Logged (h)</th>
                        <th className="num">Left (h)</th>
                        <th className="num">Outcome (h)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {codes.length === 0 ? (
                        <tr>
                          <td colSpan={6} style={{ color: 'var(--ops-text-muted)' }}>
                            No baseline sequences active for this well and scope.
                          </td>
                        </tr>
                      ) : (
                        codes.slice(0, 12).map((code) => {
                          const left = num(code.left_hours)
                          const variance = num(code.outcome_hours)
                          return (
                            <tr key={code.item_id}>
                              <td className="ops2-mono" style={{ fontWeight: 700 }}>{String(code.sequence_no).padStart(2, '0')}</td>
                              <td>
                                <Typography sx={{ fontSize: 12.5, fontWeight: 700 }} noWrap title={code.description}>
                                  {code.description}
                                </Typography>
                                <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)' }}>
                                  {STATE_LABELS[code.state] ?? code.state}
                                </Typography>
                              </td>
                              <td className="num">{num(code.planned_hours)?.toFixed(2) ?? '—'}</td>
                              <td className="num">{num(code.logged_hours)?.toFixed(2) ?? '—'}</td>
                              <td
                                className="num"
                                style={{
                                  color: left !== null && left < 0 ? 'var(--ops-amber)' : undefined,
                                  fontWeight: left !== null && left < 0 ? 700 : 500,
                                }}
                              >
                                {left === null ? '—' : `${left >= 0 ? '' : '−'}${Math.abs(left).toFixed(2)}`}
                              </td>
                              <td
                                className="num"
                                style={{
                                  fontWeight: variance !== null ? 700 : 400,
                                  color:
                                    variance === null
                                      ? 'var(--ops-text-muted)'
                                      : variance >= 0
                                        ? 'var(--ops-emerald)'
                                        : 'var(--ops-crimson)',
                                }}
                              >
                                {variance === null ? 'Open' : `${variance >= 0 ? '+' : ''}${variance.toFixed(2)}`}
                              </td>
                            </tr>
                          )
                        })
                      )}
                    </tbody>
                  </table>
                </Box>
              </Box>
            </>
          ) : (
            <>
              {/* Fleet Active Well Cards — Zero empty whitespace */}
              <Box className="ops2-panel">
                <Box className="ops2-panel-head">
                  <Box>
                    <Typography className="ops2-eyebrow">Fleet Wells</Typography>
                    <Typography className="ops2-section-title">Select a well &amp; scope for programme telemetry</Typography>
                  </Box>
                  <Typography className="ops2-mono" sx={{ fontSize: 12, color: 'var(--ops-text-muted)' }}>
                    {fleetWells.length} well{fleetWells.length === 1 ? '' : 's'}
                  </Typography>
                </Box>
                <Box
                  sx={{
                    p: 1.75,
                    display: 'grid',
                    gap: 1.25,
                    gridTemplateColumns: { xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))' },
                  }}
                >
                  {fleetWells.map((w) => {
                    const rigObj = ref?.rigs.find((r) => r.id === w.rig_id)
                    return (
                      <Box
                        key={w.id}
                        sx={{
                          p: 1.5,
                          borderRadius: '8px',
                          bgcolor: 'var(--ops-surface-2)',
                          border: '1px solid var(--ops-border)',
                          display: 'flex',
                          flexDirection: 'column',
                          justifyContent: 'space-between',
                          gap: 1,
                        }}
                      >
                        <Box>
                          <Typography className="ops2-eyebrow">{rigObj?.rig_code || 'Rig unassigned'}</Typography>
                          <Typography sx={{ fontSize: 14.5, fontWeight: 800, mt: 0.25 }}>{w.well_code}</Typography>
                          <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }} noWrap>
                            {w.well_name}
                          </Typography>
                        </Box>
                        <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
                          {w.drilling_available && (
                            <Button
                              size="small"
                              variant="outlined"
                              onClick={() => {
                                setWell(w.id)
                                setScope('drilling')
                              }}
                            >
                              Drilling cockpit
                            </Button>
                          )}
                          {w.completion_available && (
                            <Button
                              size="small"
                              variant="outlined"
                              onClick={() => {
                                setWell(w.id)
                                setScope('completion')
                              }}
                            >
                              Completion cockpit
                            </Button>
                          )}
                        </Stack>
                      </Box>
                    )
                  })}
                  {fleetWells.length === 0 && (
                    <Typography sx={{ color: 'var(--ops-text-secondary)' }}>
                      No configured wells match the current rig filter.
                    </Typography>
                  )}
                </Box>
              </Box>

              {/* Daily Trend Telemetry Bars */}
              <Box className="ops2-panel">
                <Box className="ops2-panel-head">
                  <Box>
                    <Typography className="ops2-eyebrow">Daily Telemetry</Typography>
                    <Typography className="ops2-section-title">Logged vs NPT &amp; UPA by WAT date</Typography>
                  </Box>
                </Box>
                <Box sx={{ p: 1.75 }}>
                  {trend.length === 0 ? (
                    <Typography sx={{ color: 'var(--ops-text-secondary)' }}>No daily trend points in this window.</Typography>
                  ) : (
                    <Stack spacing={1}>
                      {trend.slice(-10).map((row) => {
                        const logged = row.logged_hours || 0
                        const npt = row.npt_hours || 0
                        const upa = row.upa_hours || 0
                        const pt = Math.max(0, logged - npt - upa)
                        return (
                          <Box
                            key={row.date}
                            sx={{
                              display: 'grid',
                              gridTemplateColumns: '130px minmax(0, 1fr) 92px',
                              gap: 1.25,
                              alignItems: 'center',
                            }}
                          >
                            <Typography className="ops2-mono" sx={{ fontSize: 12 }}>
                              {formatWatDisplayDate(row.date, false) || row.date}
                            </Typography>
                            <Box
                              sx={{
                                height: 10,
                                borderRadius: 99,
                                overflow: 'hidden',
                                display: 'flex',
                                bgcolor: 'var(--ops-surface-3)',
                              }}
                            >
                              {pt > 0 && <Box sx={{ width: `${(pt / Math.max(logged, 24)) * 100}%`, bgcolor: 'var(--ops-cyan)' }} />}
                              {npt > 0 && <Box sx={{ width: `${(npt / Math.max(logged, 24)) * 100}%`, bgcolor: 'var(--ops-crimson)' }} />}
                              {upa > 0 && <Box sx={{ width: `${(upa / Math.max(logged, 24)) * 100}%`, bgcolor: 'var(--ops-violet)' }} />}
                            </Box>
                            <Typography className="ops2-mono" sx={{ fontSize: 12, textAlign: 'right', fontWeight: 700 }}>
                              {logged.toFixed(1)} h
                            </Typography>
                          </Box>
                        )
                      })}
                    </Stack>
                  )}
                </Box>
              </Box>
            </>
          )}
        </Stack>

        {/* RIGHT COLUMN */}
        <Stack spacing={2} minWidth={0}>
          {/* Today's Tour Card */}
          <Box className="ops2-panel">
            <Box className="ops2-panel-head">
              <Box>
                <Typography className="ops2-eyebrow">Today · {formatWatDisplayDate(today) || today}</Typography>
                <Typography className="ops2-section-title">Current 24-hour tour</Typography>
              </Box>
              {todayReport && <OpsStatusBadge status={todayReport.status} />}
            </Box>
            <Box sx={{ p: 1.75 }}>
              {todayReport ? (
                <Stack spacing={1.5}>
                  <Box display="flex" justifyContent="space-between" alignItems="baseline" flexWrap="wrap" gap={1}>
                    <Typography className="ops2-mono" sx={{ fontSize: 24, fontWeight: 800 }}>
                      {((todaySplit?.logged ?? 0) / 60).toFixed(2)} <Box component="span" sx={{ fontSize: 13, fontWeight: 600, color: 'var(--ops-text-muted)' }}>/ 24.00 h</Box>
                    </Typography>
                    <Typography className="ops2-mono" sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }}>
                      {formatTourWindow(todayReport.period_start_at, todayReport.period_end_at, todayReport.report_date)}
                    </Typography>
                  </Box>

                  <TourTimelineBar
                    blocks={todayReport.blocks ?? []}
                    periodStart={todayReport.period_start_at}
                    periodEnd={todayReport.period_end_at}
                    reportDate={todayReport.report_date}
                  />

                  <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
                    {(['PT', 'SP', 'NPT', 'UPA'] as const).map((key) => (
                      <Chip
                        key={key}
                        size="small"
                        variant="outlined"
                        label={`${key === 'SP' ? 'SP (of PT)' : key}: ${((todaySplit?.split[key] ?? 0) / 60).toFixed(2)} h`}
                        className="ops2-mono"
                      />
                    ))}
                    {(todayReport.unaccounted_minutes ?? 0) > 0 && (
                      <Chip
                        size="small"
                        label={`Gap: ${((todayReport.unaccounted_minutes ?? 0) / 60).toFixed(2)} h`}
                        sx={{ bgcolor: 'var(--ops-amber-soft)', color: 'var(--ops-amber)', border: '1px solid var(--ops-amber)' }}
                      />
                    )}
                  </Stack>

                  {['draft', 'in_review', 'rejected'].includes(todayReport.status) && (
                    <Box sx={{ pt: 1, borderTop: '1px solid var(--ops-border)' }}>
                      <Typography className="ops2-eyebrow" sx={{ mb: 0.5 }}>Submit readiness</Typography>
                      {readiness === null ? (
                        <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-muted)' }}>Checking readiness…</Typography>
                      ) : readiness.ready ? (
                        <Typography sx={{ fontSize: 12.5, color: 'var(--ops-emerald)', fontWeight: 700 }}>
                          All checks pass — ready to submit.
                        </Typography>
                      ) : (
                        <Box component="ul" sx={{ m: 0, pl: 2.25 }}>
                          {readiness.blockers.slice(0, 4).map((b) => (
                            <Typography key={b} component="li" sx={{ fontSize: 12, color: 'var(--ops-amber)' }}>
                              {b}
                            </Typography>
                          ))}
                        </Box>
                      )}
                    </Box>
                  )}

                  <Button size="small" variant="contained" component={Link} to={`/operations/reports/${todayReport.id}`} sx={{ alignSelf: 'flex-start' }}>
                    Open today’s report →
                  </Button>
                </Stack>
              ) : (
                <Stack spacing={1}>
                  <Typography sx={{ fontSize: 13, color: 'var(--ops-text-secondary)' }}>
                    No report opened for today{well ? ' on this well' : ''}. Logged hours today: {todayTrend?.logged_hours?.toFixed(2) ?? '0.00'} h.
                  </Typography>
                  <Button size="small" variant="outlined" component={Link} to="/operations/reports" sx={{ alignSelf: 'flex-start' }}>
                    Open daily reports register →
                  </Button>
                </Stack>
              )}
            </Box>
          </Box>

          {/* Lag Provenance OR Fleet Downtime Breakdown */}
          {well && scope ? (
            <Box className="ops2-panel">
              <Box className="ops2-panel-head">
                <Box>
                  <Typography className="ops2-eyebrow">Lag Provenance</Typography>
                  <Typography className="ops2-section-title">What accounts for lost hours</Typography>
                </Box>
              </Box>
              <Box sx={{ p: 1.75 }}>
                {provRows.length === 0 || provTotal <= 0 ? (
                  <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }}>
                    No lag recorded in confirmed sequences yet — either the programme is on schedule or sequences remain open.
                  </Typography>
                ) : (
                  <Stack spacing={1.25}>
                    <Box
                      display="flex"
                      sx={{ height: 14, borderRadius: '6px', overflow: 'hidden', border: '1px solid var(--ops-border)' }}
                      role="img"
                      aria-label={`Lag decomposition: ${provRows.map((r) => `${r.label} ${r.value.toFixed(2)} h`).join(', ')}`}
                    >
                      {provRows.map((row) =>
                        row.value > 0 ? (
                          <Box key={row.key} sx={{ width: `${(row.value / provTotal) * 100}%`, bgcolor: row.color }} />
                        ) : null,
                      )}
                    </Box>
                    {provRows.map((row) => (
                      <Box key={row.key} display="flex" justifyContent="space-between" alignItems="center">
                        <Stack direction="row" spacing={0.75} alignItems="center">
                          <Box sx={{ width: 9, height: 9, borderRadius: '2px', bgcolor: row.color }} />
                          <Typography sx={{ fontSize: 12.5 }}>{row.label}</Typography>
                        </Stack>
                        <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }}>
                          {row.value.toFixed(3)} h
                        </Typography>
                      </Box>
                    ))}
                  </Stack>
                )}
              </Box>
            </Box>
          ) : (
            <Box className="ops2-panel">
              <Box className="ops2-panel-head">
                <Box>
                  <Typography className="ops2-eyebrow">Downtime Attribution</Typography>
                  <Typography className="ops2-section-title">Top NPT causes &amp; agencies</Typography>
                </Box>
              </Box>
              <Box sx={{ p: 1.75 }}>
                {(data?.npt_by_code?.length ?? 0) === 0 ? (
                  <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }}>
                    No NPT hours recorded across this filter window.
                  </Typography>
                ) : (
                  <Stack spacing={1}>
                    {data?.npt_by_code.slice(0, 6).map((item) => (
                      <Box key={item.code} display="flex" justifyContent="space-between" alignItems="center" gap={1}>
                        <Box minWidth={0}>
                          <Typography sx={{ fontSize: 12.5, fontWeight: 700 }} noWrap>
                            {item.code} · {item.name}
                          </Typography>
                        </Box>
                        <OpsAllocationBadge allocation="NPT" compact />
                        <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }}>
                          {item.hours.toFixed(2)} h
                        </Typography>
                      </Box>
                    ))}
                  </Stack>
                )}
              </Box>
            </Box>
          )}
        </Stack>
      </Box>

      {/* Missing Daily Logs Banner */}
      {Boolean(data?.missing_reports.length) && (
        <Alert severity="warning">
          <Typography fontWeight={700} fontSize={13} mb={0.5}>
            Missing daily logs ({data?.missing_reports.length})
          </Typography>
          <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
            {data?.missing_reports.slice(0, 8).map((g) => (
              <Chip
                key={`${g.well_code}-${g.date}-${g.scope}`}
                size="small"
                variant="outlined"
                label={`${formatWatDisplayDate(g.date, false) || g.date} · ${g.well_code} (${g.scope})`}
              />
            ))}
          </Stack>
        </Alert>
      )}

      {/* Recent Reports Queue */}
      {can('ops-report:read') && (
        <Box className="ops2-panel">
          <Box className="ops2-panel-head">
            <Box>
              <Typography className="ops2-eyebrow">Report Queue</Typography>
              <Typography className="ops2-section-title">Recent daily reports (WAT)</Typography>
            </Box>
            <Button size="small" variant="outlined" component={Link} to="/operations/reports">
              Open register →
            </Button>
          </Box>
          <Box sx={{ overflowX: 'auto' }}>
            <table className="ops2-table">
              <thead>
                <tr>
                  <th>Report Date (WAT)</th>
                  <th>Tour Window</th>
                  <th>Rig · Well</th>
                  <th>Scope · Type</th>
                  <th>Status</th>
                  <th>Updated</th>
                  <th className="num">Action</th>
                </tr>
              </thead>
              <tbody>
                {(data?.recent_reports ?? []).length === 0 ? (
                  <tr>
                    <td colSpan={7} style={{ color: 'var(--ops-text-muted)' }}>
                      No daily reports match this selection.
                    </td>
                  </tr>
                ) : (
                  (data?.recent_reports ?? []).map((r) => {
                    const aud = formatWatAudit(r.approved_at || r.submitted_at || r.updated_at)
                    return (
                      <tr key={r.id}>
                        <td className="ops2-mono" style={{ fontWeight: 700, whiteSpace: 'nowrap' }}>
                          {formatWatDisplayDate(r.report_date) || r.report_date}
                        </td>
                        <td className="ops2-mono" style={{ fontSize: 12, color: 'var(--ops-text-secondary)', whiteSpace: 'nowrap' }}>
                          {formatTourWindow(r.period_start_at, r.period_end_at, r.report_date)}
                        </td>
                        <td style={{ fontWeight: 600 }}>
                          {r.rig_code_snapshot || '—'} · {r.well_code_snapshot}
                        </td>
                        <td style={{ textTransform: 'capitalize' }}>
                          {r.scope} · {r.report_type} {r.report_no_text}
                        </td>
                        <td>
                          <OpsStatusBadge status={r.status} />
                        </td>
                        <td className="ops2-mono" style={{ fontSize: 12, color: 'var(--ops-text-muted)', whiteSpace: 'nowrap' }}>
                          {aud.primary}
                        </td>
                        <td className="num">
                          <Button component={Link} to={`/operations/reports/${r.id}`} size="small" variant="outlined">
                            Open report
                          </Button>
                        </td>
                      </tr>
                    )
                  })
                )}
              </tbody>
            </table>
          </Box>
        </Box>
      )}
    </OpsShellV2>
  )
}
