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
  OpsConsoleFrame, OpsPageHeader, OpsWorkArea, Workbench, BudgetBar, SpendCaption, Eyebrow,
} from '../../components/operations/console'
import { useAuth } from '../../context/AuthContext'
import {
  applyTimelineCodes, getReport, reportTimelineCodes,
  type OpsReport, type OpsReportTimelineCodes, type OpsTimelineCode,
} from '../../lib/operations'
import { hours, STATE_LABELS } from '../../components/operations/report/sequenceBudget'

type Segment = 'open' | 'finished' | 'skipped'

const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined || value === '' ? null : Number(value)

const isOpen = (state: string) => state === 'not_started' || state === 'in_progress' || state === 'overrun_open'
const fmtDay = (iso: string | null | undefined) => {
  if (!iso) return ''
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso.slice(0, 10) : date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })
}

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
  // Keep the focus on an enabled row as filters change.
  useEffect(() => {
    if (focused && enable(focused)) return
    const first = rows.find(enable)
    setFocusedId(first?.item_id ?? '')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows])

  const counts = useMemo(() => {
    const all = codes?.codes ?? []
    return {
      open: all.filter((c) => isOpen(c.state)).length,
      finished: all.filter((c) => c.state === 'complete').length,
      skipped: all.filter((c) => c.state === 'skipped').length,
    }
  }, [codes])

  const lineDetail = single
    ? `${fmtDay(blocks[0]?.started_at)}–${fmtDay(blocks[0]?.ended_at)} · ${selection.toFixed(3)} h · allocation ${blocks[0]?.allocation} · currently coded to sequence ${blocks[0]?.timeline_code ?? 'no code'}`
    : `${blocks.length} lines selected · ${selection.toFixed(3)} h in total · they will be coded to the same sequence`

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
    <OpsConsoleFrame>
      <OpsPageHeader
        eyebrow={<>Well Operations · {report?.well_code_snapshot || '…'} · Daily reports</>}
        title={<>Assign a sequence · {blocks.length} {single ? 'line' : 'lines'} · {selection.toFixed(3)} h</>}
        facts={<>Daily report {report?.report_no_text || reportKey} · {fmtDay(report?.report_date)} · the sequence is a budget; every line spends it, and what is left stays on the sequence</>}
        actions={
          <>
            <Button variant="outlined" onClick={() => navigate(`/operations/reports/${reportKey}`)} startIcon={<ArrowBackRounded sx={{ fontSize: 16 }} />}>
              Cancel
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
      />
      <OpsWorkArea sx={{ display: 'flex', flexDirection: 'column', gap: 1.25 }}>
        {error && <ErrorMessage message={error} />}
        {/* Context strip — the line, the hours, the consequence. */}
        <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr', md: 'minmax(0,2fr) minmax(0,1fr) minmax(0,1fr) minmax(0,1fr)' }, gap: 0, border: '1px solid', borderColor: 'divider', borderRadius: 2, overflow: 'hidden', bgcolor: 'background.paper' }}>
          <Box sx={{ p: 1.25, borderRight: { md: '1px solid' }, borderColor: 'divider' }}>
            <Eyebrow>{single ? 'The line this applies to' : 'The lines this applies to'}</Eyebrow>
            <Typography sx={{ fontSize: 12, fontWeight: 750, lineHeight: 1.35, mt: 0.25 }} noWrap title={single ? blocks[0]?.narrative : undefined}>
              {single ? (blocks[0]?.narrative || `Line ${blocks[0]?.sequence_no}`) : `${blocks.length} lines`}
            </Typography>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.25, fontSize: 9.5 }}>
              {lineDetail}
            </Typography>
          </Box>
          {[
            ['This line', `${selection.toFixed(3)} h`],
            ['After assigning', focused ? `sequence ${focused.sequence_no} at ${hours(planned)} h` : '—'],
            ['Changes', 'nothing until you apply'],
          ].map(([label, value], index) => (
            <Box key={label} sx={{ p: 1.25, borderLeft: { md: '1px solid' }, borderColor: 'divider', borderTop: { xs: index ? '1px solid' : 0, md: 0 } }}>
              <Eyebrow>{label}</Eyebrow>
              <Typography sx={{ fontSize: 12, fontWeight: 750, mt: 0.25, fontFamily: label === 'This line' ? 'var(--wcp-font-mono)' : undefined }}>
                {value}
              </Typography>
            </Box>
          ))}
        </Box>

        {/* Toolbar — search, segmented state filter, group/sort captions. */}
        <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
          <TextField
            size="small"
            placeholder="Search 12, casing, cement…"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            slotProps={{ input: { startAdornment: <InputAdornment position="start"><SearchRounded sx={{ fontSize: 18 }} /></InputAdornment> } }}
            sx={{ width: 260 }}
          />
          <Box role="group" aria-label="Which sequences to list" sx={{ display: 'inline-flex', border: '1px solid', borderColor: 'divider', borderRadius: 1, overflow: 'hidden' }}>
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
                sx={{ borderRadius: 0, minWidth: 92, fontWeight: 700 }}
                disableElevation
              >
                {label}
              </Button>
            ))}
          </Box>
          <Box sx={{ flex: 1 }} />
          <Typography variant="caption" color="text.secondary" sx={{ fontSize: 9.5 }}>
            Grouped by programme order
          </Typography>
          <TextField
            select
            size="small"
            value={sort}
            onChange={(e) => setSort(e.target.value as 'programme' | 'left')}
            label="Sort"
            sx={{ width: 170 }}
          >
            <MenuItem value="programme">programme order</MenuItem>
            <MenuItem value="left">most left first</MenuItem>
          </TextField>
        </Box>

        {/* The candidate rows — six figures each, before anything is written. */}
        <Workbench
          eyebrow="The programme · pick the sequence this line spends"
          columns={[
            { header: 'Seq', width: 56 },
            { header: 'Activity', minWidth: 220 },
            { header: 'Planned', align: 'right', width: 92 },
            { header: 'Logged', align: 'right', width: 92 },
            { header: 'Left before', align: 'right', width: 100 },
            { header: 'This line', align: 'right', width: 96 },
            { header: 'Left after', align: 'right', width: 100 },
            { header: 'Spend', width: 190 },
          ]}
          sx={{ flex: 1, minHeight: 220 }}
          footer={
            <>
              <Box>Nothing is written until you apply. A skipped or finished sequence is disabled with its reason.</Box>
              <Box sx={{ fontFamily: 'var(--wcp-font-mono)' }}>Enter applies to the focused row · Esc cancels</Box>
            </>
          }
        >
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
                  className={`ops-stateful${selected ? ' ops-row-selected' : ''}${!enabled ? ' ops-row-disabled' : ''}`}
                  style={{
                    cursor: enabled ? 'pointer' : 'not-allowed',
                    borderLeft: selected ? '3px solid var(--wcp-primary, #15515B)' : '3px solid transparent',
                    outline: 'none',
                  }}
                >
                  <td><Box component="span" className="ops-mono" sx={{ fontWeight: 700 }}>{String(code.sequence_no).padStart(2, '0')}</Box></td>
                  <td>
                    <Box sx={{ fontSize: 10.5, fontWeight: 600, lineHeight: 1.3 }}>{code.description}</Box>
                    {code.is_skipped ? (
                      <Box sx={{ fontSize: 8.6, color: 'error.main', mt: 0.125 }}>
                        skipped · {hours(code.saved_planned_hours ?? code.planned_hours)} h released to the curve
                      </Box>
                    ) : code.state === 'complete' ? (
                      <Box sx={{ fontSize: 8.6, color: 'text.secondary', mt: 0.125 }}>finished · reopen it first</Box>
                    ) : issue ? (
                      <Box sx={{ fontSize: 8.6, color: issue.tone === 'error' ? 'error.main' : 'warning.main', mt: 0.125 }}>{issue.text}</Box>
                    ) : (
                      <Box sx={{ fontSize: 8.6, color: 'text.secondary', mt: 0.125 }}>{STATE_LABELS[code.state]}</Box>
                    )}
                  </td>
                  <td align="right"><Box className="ops-mono">{hours(code.planned_hours)}</Box></td>
                  <td align="right"><Box className="ops-mono">{hours(code.actual_hours)}</Box></td>
                  <td align="right"><Box className="ops-mono">{code.is_skipped ? 'released' : hours(before)}</Box></td>
                  <td align="right">
                    {selected && enabled && single ? (
                      <Box
                        component="input"
                        readOnly
                        value={selection.toFixed(3)}
                        aria-label="This line's hours"
                        data-no-arrow
                        sx={{
                          width: 64, textAlign: 'right', fontFamily: 'var(--wcp-font-mono)', fontSize: 9.6,
                          px: 0.5, py: 0.125, border: '1px solid', borderColor: 'primary.main', borderRadius: 1, bgcolor: 'background.paper',
                        }}
                      />
                    ) : (
                      <Box className="ops-mono">{enabled ? selection.toFixed(3) : '—'}</Box>
                    )}
                  </td>
                  <td align="right">
                    <Box className="ops-mono" sx={{ color: after !== null && after < 0 ? 'error.main' : undefined, fontWeight: after !== null && after < 0 ? 700 : 400 }}>
                      {code.is_skipped || after === null ? (code.is_skipped ? '—' : '—') : after.toFixed(3)}
                    </Box>
                  </td>
                  <td>
                    <BudgetBar planned={num(code.planned_hours)} logged={num(code.actual_hours)} thisLine={enabled ? selection : 0} released={code.is_skipped} />
                    <SpendCaption planned={num(code.planned_hours)} logged={num(code.actual_hours)} />
                  </td>
                </tr>
              )
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={8}>
                  <Box px={1.5} py={3} textAlign="center" color="text.secondary" fontSize={11}>
                    No sequence matches “{filter}” in this view.
                  </Box>
                </td>
              </tr>
            )}
          </tbody>
        </Workbench>

        {/* Before you apply — the arithmetic in one sentence. */}
        {focused && (
          <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', px: 1.5, py: 1 }}>
            <Eyebrow>Before you apply</Eyebrow>
            <Typography sx={{ fontSize: 11.5, fontWeight: 700, mt: 0.25 }}>{beforeYouApply}</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.25, fontSize: 9.5 }}>
              The overrun stays “over plan, still open” until you mark the sequence finished; it is never a lead, and it is not NPT or UPA unless you allocate the excess that way on the line — slow progress is a reason, not a second number.
            </Typography>
          </Box>
        )}
      </OpsWorkArea>
    </OpsConsoleFrame>
  )
}
