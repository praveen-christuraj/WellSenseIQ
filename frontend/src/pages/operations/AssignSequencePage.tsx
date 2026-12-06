/**
 * Assign a sequence — the full page (figure 13, decision D3).
 *
 * A sequence is a budget that carries forward. This page prints, for every
 * candidate code, the six figures the decision is about — planned · logged ·
 * left before · this line · left after · spend — before anything is written,
 * so the answer to "does this line fit?" is found by scanning, never by
 * selecting-then-previewing. B1 supplies `selection_hours` and `left_after`
 * per code for the current selection; no second round-trip is needed.
 *
 * Keyboard: ↑/↓ move the focus between enabled rows · Enter applies to the
 * focused row · Esc cancels back to the report.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  Box, Button, InputAdornment, MenuItem, TextField, Typography,
} from '@mui/material'
import { SearchRounded, ArrowBackRounded, CheckRounded } from '@mui/icons-material'
import { ErrorMessage } from '../../components/Common'
import {
  OpsShellV2,
  SequenceBudgetGauge,
} from '../../components/operations/v2'
import { useAuth } from '../../context/AuthContext'
import {
  applyTimelineCodes, getReport, reportTimelineCodes,
  type OpsReport, type OpsReportTimelineCodes, type OpsTimelineCode,
} from '../../lib/operations'
import { formatWatDisplayDate, formatWatInterval } from '../../lib/time'
import { hours, STATE_LABELS } from '../../components/operations/report/sequenceBudget'

type Segment = 'open' | 'finished' | 'skipped'

const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined || value === '' ? null : Number(value)

const isOpen = (state: string) => state === 'not_started' || state === 'in_progress' || state === 'overrun_open'

export default function AssignSequencePage() {
  const { id, reportId } = useParams<{ id: string; reportId: string }>()
  const reportKey = id ?? reportId ?? ''
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const { can } = useAuth()
  const canEdit = can('ops-report:update')

  const blockIds = useMemo(() => (params.get('blocks') ?? '').split(',').map((s) => s.trim()).filter(Boolean), [params])
  const [report, setReport] = useState<OpsReport | null>(null)
  const [codes, setCodes] = useState<OpsReportTimelineCodes | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [filter, setFilter] = useState('')
  const [segment, setSegment] = useState<Segment>('open')
  const [sort, setSort] = useState<'programme' | 'left'>('programme')
  const [focusedId, setFocusedId] = useState<string>('')
  const [focusInitialized, setFocusInitialized] = useState(false)

  const blocks = useMemo(
    () => (report?.blocks ?? []).filter((block) => blockIds.includes(block.id) && !block.is_deleted),
    [report, blockIds],
  )
  const single = blocks.length === 1

  /** Client fallback for the selection's hours; the server figure wins when present. */
  const clientSelection = useMemo(
    () => blocks.reduce((sum, block) => {
      const edited = block.timeline_actual_hours ? Number(block.timeline_actual_hours) : null
      return sum + (edited !== null && Number.isFinite(edited) ? edited : block.duration_minutes / 60)
    }, 0),
    [blocks],
  )

  useEffect(() => {
    let cancelled = false
    setError('')
    setFocusInitialized(false)
    setFocusedId('')
    setReport(null)
    setCodes(null)
    getReport(reportKey)
      .then((r: OpsReport) => { if (!cancelled) setReport(r) })
      .catch((e: unknown) => { if (!cancelled) setError((e as Error).message) })
    if (blockIds.length) {
      reportTimelineCodes(reportKey, blockIds)
        .then((payload) => { if (!cancelled) setCodes(payload) })
        .catch((e: unknown) => { if (!cancelled) setError((e as Error).message) })
    }
    return () => { cancelled = true }
  }, [reportKey, blockIds])

  const selection = useMemo(() => {
    const server = (codes?.codes.find((c) => c.selection_hours != null)?.selection_hours) ?? null
    return server !== null ? Number(server) : clientSelection
  }, [codes, clientSelection])

  const rows = useMemo(() => {
    const all = (codes?.codes ?? []).slice()
    all.sort((a, b) => (sort === 'programme' ? a.sequence_no - b.sequence_no : (num(b.left_hours) ?? -1e9) - (num(a.left_hours) ?? -1e9)))
    const needle = filter.trim().toLowerCase()
    return all.filter((code) => {
      const bucket: Segment = code.state === 'skipped' ? 'skipped' : code.state === 'complete' ? 'finished' : 'open'
      if (bucket !== segment) return false
      if (!needle) return true
      return String(code.sequence_no).includes(needle) || code.description.toLowerCase().includes(needle)
    })
  }, [codes, filter, segment, sort])

  const enable = (code: OpsTimelineCode) => code.state !== 'skipped' && code.state !== 'complete'
  const focused = useMemo(
    () => rows.find((code) => code.item_id === focusedId) ?? null,
    [rows, focusedId],
  )
  // Restore the saved assignment when reopening the picker. For a multi-line
  // selection, preselect only when every line has the same single code; a split
  // or mixed selection must never be misrepresented as one saved code.
  useEffect(() => {
    if (!report || !codes) return
    if (!focusInitialized) {
      const assignedIds = blocks.map((block) => {
        if (block.timeline_split_state === 'split') return null
        return block.timeline_plan_item_id
          ?? codes.codes.find((code) => String(code.sequence_no) === String(block.timeline_code ?? ''))?.item_id
          ?? null
      })
      const sameAssigned = assignedIds.length > 0
        && assignedIds[0]
        && assignedIds.every((itemId) => itemId === assignedIds[0])
        ? assignedIds[0]
        : null
      const saved = sameAssigned ? rows.find((code) => code.item_id === sameAssigned && enable(code)) : null
      const first = rows.find(enable)
      setFocusedId(saved?.item_id ?? first?.item_id ?? '')
      setFocusInitialized(true)
      return
    }
    // Keep the focus on an enabled row as filters change.
    if (focused && enable(focused)) return
    const first = rows.find(enable)
    setFocusedId(first?.item_id ?? '')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, report, codes, blocks, focused, focusInitialized])

  const counts = useMemo(() => {
    const all = codes?.codes ?? []
    return {
      open: all.filter((c) => isOpen(c.state)).length,
      finished: all.filter((c) => c.state === 'complete').length,
      skipped: all.filter((c) => c.state === 'skipped').length,
    }
  }, [codes])

  const singleIv = single ? formatWatInterval(blocks[0]?.started_at, blocks[0]?.ended_at, blocks[0]?.duration_minutes) : null
  const lineDetail = single
    ? `${singleIv?.fullLabel || '—'} · allocation ${blocks[0]?.allocation} · currently coded to sequence ${blocks[0]?.timeline_code ?? 'none (unplanned)'}`
    : `${blocks.length} lines selected · ${selection.toFixed(3)} h in total · assigned together to one sequence`

  const apply = useCallback(async () => {
    if (!focused || busy || !canEdit) return
    setBusy(true)
    setError('')
    try {
      await applyTimelineCodes({ block_ids: blockIds, item_id: focused.item_id })
      navigate(`/operations/reports/${reportKey}`, { replace: true })
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }, [focused, busy, canEdit, blockIds, navigate, reportKey])

  // Keyboard: ↑/↓ move focus, Enter applies, Esc cancels.
  const rowRefs = useMemo(() => new Map<string, HTMLTableRowElement>(), [])
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (target && /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName) && target.getAttribute('data-no-arrow') === null) return
      if (event.key === 'Escape') { navigate(`/operations/reports/${reportKey}`); return }
      if (event.key === 'Enter' && focused) { event.preventDefault(); void apply(); return }
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        const enabled = rows.filter(enable)
        if (!enabled.length) return
        const index = enabled.findIndex((code) => code.item_id === focusedId)
        const next = event.key === 'ArrowDown'
          ? enabled[Math.min(enabled.length - 1, (index < 0 ? -1 : index) + 1)]
          : enabled[Math.max(0, (index < 0 ? enabled.length : index) - 1)]
        if (next) { event.preventDefault(); setFocusedId(next.item_id); rowRefs.get(next.item_id)?.scrollIntoView({ block: 'nearest' }) }
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [rows, focused, focusedId, apply, navigate, reportKey, rowRefs])

  const leftBefore = (code: OpsTimelineCode) => num(code.left_hours)
  const leftAfterOf = (code: OpsTimelineCode): number | null => {
    const after = code.left_after_hours
    if (after !== null && after !== undefined) return Number(after)
    const before = leftBefore(code)
    return before === null ? null : before - selection
  }

  const issueFor = (code: OpsTimelineCode): { text: string; tone: 'warn' | 'error' } | null => {
    const before = leftBefore(code), after = leftAfterOf(code)
    if (before !== null && before < 0) return { text: `already over plan — a further line deepens it, it does not create it`, tone: 'warn' }
    if (after !== null && after < 0) return { text: `under the pointer — assigning would overrun this sequence by ${Math.abs(after).toFixed(3)} h`, tone: 'error' }
    if (after !== null && after >= 0 && after < 1) return { text: `this would leave under an hour`, tone: 'warn' }
    return null
  }

  const planned = focused ? num(focused.planned_hours) : null
  const logged = focused ? num(focused.actual_hours) : null
  const afterTotal = logged !== null ? logged + selection : null
  const overBy = afterTotal !== null && planned !== null ? afterTotal - planned : null
  const beforeYouApply = focused
    ? overBy !== null && overBy > 0
      ? `Sequence ${focused.sequence_no} · ${hours(planned)} h planned · ${hours(logged)} h logged · this line ${selection.toFixed(3)} h gives ${afterTotal!.toFixed(3)} h logged, ${overBy.toFixed(3)} h over plan.`
      : `Sequence ${focused.sequence_no} · ${hours(planned)} h planned · ${hours(logged)} h logged · this line ${selection.toFixed(3)} h → ${afterTotal !== null ? afterTotal.toFixed(3) : '—'} h logged, ${leftAfterOf(focused) !== null ? `${leftAfterOf(focused)!.toFixed(3)} h left` : 'left unknown'}.`
    : ''

  return (
    <OpsShellV2
      eyebrow={`Well Operations · ${report?.well_code_snapshot || '…'} · Sequence Assignment`}
      title={`Assign a sequence · ${blocks.length} ${single ? 'line' : 'lines'} · ${selection.toFixed(3)} h`}
      facts={
        <>
          <span>Daily report {report?.report_no_text || reportKey}</span>
          <span>·</span>
          <span className="ops2-mono">{formatWatDisplayDate(report?.report_date) || report?.report_date || '—'} (WAT)</span>
          <span>·</span>
          <span>Each sequence is a budget; assigned lines spend it and remaining hours carry forward.</span>
        </>
      }
      actions={
        <>
          <Button variant="outlined" onClick={() => navigate(`/operations/reports/${reportKey}`)} startIcon={<ArrowBackRounded sx={{ fontSize: 16 }} />}>
            Back to report
          </Button>
          <Button
            variant="contained"
            disabled={!canEdit || busy || !focused}
            onClick={() => void apply()}
            startIcon={<CheckRounded sx={{ fontSize: 16 }} />}
          >
            Assign {selection.toFixed(3)} h to sequence {focused?.sequence_no ?? '—'}
          </Button>
        </>
      }
    >
      {error && <ErrorMessage message={error} />}

      {/* Context strip — the line, the hours, the consequence. */}
      <Box
        sx={{
          display: 'grid',
          gridTemplateColumns: { xs: '1fr', md: 'minmax(0,2fr) repeat(3, minmax(0,1fr))' },
          border: '1px solid var(--ops-border)',
          borderRadius: '8px',
          overflow: 'hidden',
          bgcolor: 'var(--ops-surface-1)',
        }}
      >
        <Box sx={{ p: 1.5, borderRight: { md: '1px solid var(--ops-border)' } }}>
          <Typography className="ops2-eyebrow">{single ? 'Target line' : 'Target lines'}</Typography>
          <Typography sx={{ fontSize: 13.5, fontWeight: 700, mt: 0.4 }} noWrap title={single ? blocks[0]?.narrative : undefined}>
            {single ? (blocks[0]?.narrative || blocks[0]?.activity_label || `Line ${blocks[0]?.sequence_no}`) : `${blocks.length} lines`}
          </Typography>
          <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)', mt: 0.35 }}>
            {lineDetail}
          </Typography>
        </Box>
        {[
          ['Hours to assign', `${selection.toFixed(3)} h`],
          ['Selected sequence', focused ? `Seq ${focused.sequence_no} (${hours(planned)} h plan)` : '—'],
          ['Write mode', 'Preview until applied'],
        ].map(([label, value], index) => (
          <Box
            key={label}
            sx={{
              p: 1.5,
              borderLeft: { md: index > 0 ? '1px solid var(--ops-border)' : 0 },
              borderTop: { xs: '1px solid var(--ops-border)', md: 0 },
            }}
          >
            <Typography className="ops2-eyebrow">{label}</Typography>
            <Typography className="ops2-mono" sx={{ fontSize: 13.5, fontWeight: 700, mt: 0.4 }}>
              {value}
            </Typography>
          </Box>
        ))}
      </Box>

      {/* Toolbar */}
      <Box display="flex" alignItems="center" gap={1.25} flexWrap="wrap">
        <TextField
          size="small"
          placeholder="Search sequence no. or activity…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchRounded sx={{ fontSize: 18 }} /></InputAdornment> } }}
          sx={{ width: { xs: '100%', sm: 280 } }}
        />
        <Box role="group" aria-label="Which sequences to list" sx={{ display: 'inline-flex', border: '1px solid var(--ops-border-strong)', borderRadius: '6px', overflow: 'hidden' }}>
          {([
            ['open', `Open · ${counts.open}`],
            ['finished', `Finished · ${counts.finished}`],
            ['skipped', `Skipped · ${counts.skipped}`],
          ] as [Segment, string][]).map(([value, label]) => (
            <Button
              key={value}
              size="small"
              variant={segment === value ? 'contained' : 'text'}
              onClick={() => setSegment(value)}
              sx={{ borderRadius: 0, minWidth: 98, fontWeight: 700 }}
              disableElevation
            >
              {label}
            </Button>
          ))}
        </Box>
        <Box sx={{ flex: 1 }} />
        <TextField
          select
          size="small"
          value={sort}
          onChange={(e) => setSort(e.target.value as 'programme' | 'left')}
          label="Sort order"
          sx={{ width: 185 }}
        >
          <MenuItem value="programme">Programme order</MenuItem>
          <MenuItem value="left">Most hours left first</MenuItem>
        </TextField>
      </Box>

      {/* Candidate Sequences Table */}
      <Box className="ops2-panel">
        <Box className="ops2-panel-head">
          <Box>
            <Typography className="ops2-eyebrow">Baseline Programme</Typography>
            <Typography className="ops2-section-title">Select the sequence this line spends</Typography>
          </Box>
          <Typography className="ops2-mono" sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }}>
            ↑/↓ move · Enter applies · Esc returns
          </Typography>
        </Box>
        <Box sx={{ overflowX: 'auto' }}>
          <table className="ops2-table">
            <thead>
              <tr>
                <th style={{ width: 64 }}>Seq</th>
                <th style={{ minWidth: 240 }}>Activity</th>
                <th className="num" style={{ width: 96 }}>Planned</th>
                <th className="num" style={{ width: 96 }}>Logged</th>
                <th className="num" style={{ width: 108 }}>Left before</th>
                <th className="num" style={{ width: 98 }}>This line</th>
                <th className="num" style={{ width: 108 }}>Left after</th>
                <th style={{ minWidth: 240 }}>Budget impact</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((code) => {
                const enabled = enable(code)
                const selected = code.item_id === focusedId
                const after = leftAfterOf(code)
                const before = leftBefore(code)
                const issue = enabled ? issueFor(code) : null
                return (
                  <tr
                    key={code.item_id}
                    ref={(el) => { if (el) rowRefs.set(code.item_id, el) }}
                    tabIndex={enabled ? 0 : -1}
                    aria-selected={selected}
                    onClick={() => enabled && setFocusedId(code.item_id)}
                    onKeyDown={(event) => { if (enabled && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); setFocusedId(code.item_id) } }}
                    className={`${selected ? 'is-selected' : ''} ${!enabled ? 'is-disabled' : ''}`}
                    style={{
                      cursor: enabled ? 'pointer' : 'not-allowed',
                      borderLeft: selected ? '3px solid var(--ops-cyan)' : '3px solid transparent',
                      outline: 'none',
                    }}
                  >
                    <td className="ops2-mono" style={{ fontWeight: 700 }}>{String(code.sequence_no).padStart(2, '0')}</td>
                    <td>
                      <Typography sx={{ fontSize: 13, fontWeight: 700, lineHeight: 1.35 }}>{code.description}</Typography>
                      {code.is_skipped ? (
                        <Typography sx={{ fontSize: 11.5, color: 'var(--ops-crimson)', mt: 0.25 }}>
                          Skipped · {hours(code.saved_planned_hours ?? code.planned_hours)} h released
                        </Typography>
                      ) : code.state === 'complete' ? (
                        <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)', mt: 0.25 }}>
                          Finished · reopen first to add hours
                        </Typography>
                      ) : issue ? (
                        <Typography sx={{ fontSize: 11.5, color: issue.tone === 'error' ? 'var(--ops-crimson)' : 'var(--ops-amber)', mt: 0.25 }}>
                          {issue.text}
                        </Typography>
                      ) : (
                        <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-secondary)', mt: 0.25 }}>
                          {STATE_LABELS[code.state]}
                        </Typography>
                      )}
                    </td>
                    <td className="num">{hours(code.planned_hours)}</td>
                    <td className="num">{hours(code.actual_hours)}</td>
                    <td className="num">{code.is_skipped ? 'released' : hours(before)}</td>
                    <td className="num" style={{ fontWeight: selected ? 800 : 500, color: selected ? 'var(--ops-cyan)' : undefined }}>
                      {enabled ? selection.toFixed(3) : '—'}
                    </td>
                    <td
                      className="num"
                      style={{
                        color: after !== null && after < 0 ? 'var(--ops-crimson)' : undefined,
                        fontWeight: after !== null && after < 0 ? 700 : 500,
                      }}
                    >
                      {code.is_skipped || after === null ? '—' : after.toFixed(3)}
                    </td>
                    <td>
                      <SequenceBudgetGauge
                        plannedHours={num(code.planned_hours)}
                        loggedHours={num(code.actual_hours)}
                        previewHours={enabled ? selection : 0}
                        skipped={code.is_skipped}
                        closed={code.state === 'complete'}
                      />
                    </td>
                  </tr>
                )
              })}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={8}>
                    <Box py={4} textAlign="center" color="var(--ops-text-secondary)">
                      No sequence matches “{filter}” in this segment.
                    </Box>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </Box>
      </Box>

      {/* Before you apply */}
      {focused && (
        <Box className="ops2-panel-elevated" sx={{ p: 1.75 }}>
          <Typography className="ops2-eyebrow">Before you apply</Typography>
          <Typography sx={{ fontSize: 13.5, fontWeight: 700, mt: 0.4 }}>{beforeYouApply}</Typography>
          <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)', mt: 0.4 }}>
            An overrun stays “over plan, still open” until the sequence is finished; it is never NPT or UPA unless allocated on the activity row itself.
          </Typography>
        </Box>
      )}
    </OpsShellV2>
  )
}
