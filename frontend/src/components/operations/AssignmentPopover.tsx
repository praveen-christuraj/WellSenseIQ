import { useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Chip,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  InputAdornment,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import {
  applyTimelineCodes,
  clearTimelineCodes,
  previewTimelineCodes,
  splitTimelineCodes,
  type OpsBlock,
  type OpsReportTimelineCodes,
  type OpsSequenceState,
  type OpsTimelineCode,
} from '../../lib/operations'
import { budgetSentence, hours, STATE_LABELS } from './report/sequenceBudget'

/**
 * Assign daily-report lines to a programme sequence — **with the budget on screen**.
 *
 * This is the fix for the confusion the rework plan calls G1/G2. A sequence is not a
 * label, it is a budget that carries forward: it has planned hours, hours already
 * logged against it from every day, hours left, and hours left *after this line*.
 * The picker prints all five before anything is written, so "does this line fit in
 * sequence 12?" is answerable without doing arithmetic in your head.
 *
 * Rules the screen states rather than implies:
 *
 * * open lines first — they are the ones new work belongs to;
 * * a skipped or finished code is visible but disabled, with the reason: its verdict
 *   is already a fact and a fresh line would rewrite it;
 * * an overrun is not an error and not an event: the footer says "would overrun by
 *   0.500 h" in words, because the hours are real whether or not they fit;
 * * a split shares one line's hours between codes, and any remainder stays visibly
 *   unplanned instead of being attributed to a third activity at random;
 * * clearing a code is offered, and says its cost: the hours read as lag.
 *
 * It is a dialog rather than a bare popover because it can be opened for one line
 * (from the grid or the rail) or for a checked selection (bulk), and both deserve the
 * same arithmetic. It never nests inside another scroller.
 */

type Mode = 'assign' | 'split'

const ORDER = (state: OpsSequenceState): number =>
  state === 'not_started' || state === 'in_progress' || state === 'overrun_open' ? 0 : 1

function bar(planned: number | null, logged: number | null) {
  if (planned === null || planned <= 0) return 0
  return Math.max(0, Math.min(100, ((logged ?? 0) / planned) * 100))
}

export function AssignmentPopover({
  open,
  codes,
  blocks,
  canEdit,
  title,
  onClose,
  onApplied,
}: {
  open: boolean
  /** The programme and its codes, with their carried-forward budgets. */
  codes: OpsReportTimelineCodes | null
  blocks: OpsBlock[]
  canEdit: boolean
  /** What the selection is, for the dialog's own heading. */
  title?: string
  onClose: () => void
  onApplied: (message: string) => void
}) {
  const [itemId, setItemId] = useState('')
  const [filter, setFilter] = useState('')
  const [mode, setMode] = useState<Mode>('assign')
  const [splitHours, setSplitHours] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open) return
    setItemId('')
    setFilter('')
    setMode('assign')
    setSplitHours({})
    setError('')
  }, [open])

  const blockIds = useMemo(() => blocks.map((b) => b.id), [blocks])
  const single = blocks.length === 1

  /** This line's own logged hours, which a split may not exceed. */
  const lineHours = useMemo(() => {
    if (!single) return null
    const block = blocks[0] as unknown as { timeline_actual_hours?: string | null; duration_minutes?: number }
    if (block.timeline_actual_hours) return Number(block.timeline_actual_hours)
    if (typeof block.duration_minutes === 'number') return block.duration_minutes / 60
    return null
  }, [blocks, single])

  /** Hours the selection is about to add to one code. */
  const selectionHours = useMemo(() => {
    let total = 0
    for (const block of blocks) {
      const raw = (block as unknown as { timeline_actual_hours?: string | null }).timeline_actual_hours
      const value = raw !== null && raw !== undefined ? Number(raw) : (block.duration_minutes ?? 0) / 60
      if (Number.isFinite(value)) total += value
    }
    return total
  }, [blocks])

  const rows = useMemo(() => {
    const list = (codes?.codes ?? []).slice()
    // Open lines first, then by programme order: new work belongs to what is live.
    list.sort((a, b) => ORDER(a.state) - ORDER(b.state) || a.sequence_no - b.sequence_no)
    const needle = filter.trim().toLowerCase()
    if (!needle) return list
    return list.filter(
      (c) => String(c.sequence_no).includes(needle) || c.description.toLowerCase().includes(needle),
    )
  }, [codes, filter])

  const chosen = useMemo(
    () => (codes ? (codes.codes.find((c) => c.item_id === itemId) ?? null) : null),
    [codes, itemId],
  )

  const number = (value: string | null | undefined): number | null =>
    value === null || value === undefined || value === '' ? null : Number(value)

  const leftBefore = chosen ? number(chosen.left_hours) : null
  const leftAfter = leftBefore === null ? null : leftBefore - (mode === 'split' ? allocated() : selectionHours)

  function allocated(): number {
    return Object.values(splitHours).reduce((sum, value) => sum + (Number(value) || 0), 0)
  }

  const blocked = chosen?.state === 'skipped' || chosen?.state === 'complete'
  const noBaseline = codes !== null && !codes.plan_version_id

  const run = async (action: 'apply' | 'split' | 'clear') => {
    setBusy(true)
    setError('')
    try {
      if (action === 'clear') {
        const result = await clearTimelineCodes({ block_ids: blockIds, acknowledge_unplanned: true })
        onApplied(result.summary)
        onClose()
        return
      }
      if (action === 'split') {
        if (!single) return
        const allocations = Object.entries(splitHours)
          .map(([id, value]) => ({ item_id: id, hours: (value || '').trim() }))
          .filter((row) => row.hours !== '' && Number(row.hours) > 0)
        if (!allocations.length) {
          setError('Allocate at least one hour to a sequence code.')
          return
        }
        const result = await splitTimelineCodes({ block_id: blocks[0].id, allocations })
        onApplied(result.summary)
        onClose()
        return
      }
      if (!chosen) return
      const result = await applyTimelineCodes({ block_ids: blockIds, item_id: chosen.item_id })
      onApplied(result.summary)
      onClose()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  // The preview is the *server's* arithmetic. Reading it once, on an explicit click,
  // keeps the dialog from inventing a number the write would not produce.
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof previewTimelineCodes>> | null>(null)
  useEffect(() => {
    setPreview(null)
  }, [itemId, mode])

  return (
    <Dialog
      open={open}
      onClose={onClose}
      disableEscapeKeyDown
      fullWidth
      maxWidth="md"
      aria-labelledby="assignment-title"
    >
      <DialogTitle id="assignment-title" sx={{ pb: 1 }}>
        <Box component="span" sx={{ display: 'block', fontSize: 17, fontWeight: 800 }}>
          {title ?? 'Assign a sequence'}
        </Box>
        <Box component="span" sx={{ display: 'block', fontSize: 12.5, color: 'text.secondary', mt: 0.5 }}>
          A sequence is a budget that carries forward: every logged hour spends it, and what is left stays on
          that sequence until it is closed. Nothing is written until you apply.
        </Box>
      </DialogTitle>
      <DialogContent sx={{ pt: 1 }}>
        <Stack spacing={1.75}>
          {error && <Alert severity="error">{error}</Alert>}
          {noBaseline && (
            <Alert severity="warning">
              This report has no baseline programme, so there is no budget to compare against. Activate a timeline
              for the well and scope first.
            </Alert>
          )}
          {codes && codes.plan_version_id && (
            <>
              <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
                <Chip
                  size="small"
                  variant="outlined"
                  label={`Programme: ${codes.plan_label} · ${codes.plan_status}`}
                />
                <Chip size="small" variant="outlined" label={`${blocks.length} line(s) selected`} />
                {single && (
                  <Button size="small" onClick={() => setMode(mode === 'split' ? 'assign' : 'split')}>
                    {mode === 'split' ? 'Assign the whole line instead' : 'This line did two activities…'}
                  </Button>
                )}
                {!canEdit && <Chip size="small" color="warning" label="Read-only" />}
              </Box>

              {mode === 'assign' ? (
                <>
                  <TextField
                    size="small"
                    label="Filter programme lines"
                    placeholder="Sequence no. or description…"
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                  />

                  <Box
                    sx={{
                      border: 1,
                      borderColor: 'divider',
                      borderRadius: 2,
                      // The one scroll region in this dialog: the list. The footer and
                      // the selected line's arithmetic stay pinned below it.
                      maxHeight: 320,
                      overflow: 'auto',
                    }}
                  >
                    {rows.map((code) => {
                      const planned = number(code.planned_hours)
                      const logged = number(code.actual_hours)
                      const left = number(code.left_hours)
                      const after = left === null ? null : left - selectionHours
                      const disabled = code.state === 'skipped' || code.state === 'complete'
                      const selected = code.item_id === itemId
                      return (
                        <Box
                          key={code.item_id}
                          role="button"
                          tabIndex={disabled ? -1 : 0}
                          aria-label={`Sequence ${code.sequence_no}: ${code.description}`}
                          aria-pressed={selected}
                          onClick={() => {
                            if (!disabled) setItemId(code.item_id)
                          }}
                          onKeyDown={(e) => {
                            if (disabled) return
                            if (e.key === 'Enter' || e.key === ' ') setItemId(code.item_id)
                          }}
                          sx={{
                            display: 'grid',
                            gridTemplateColumns: {
                              xs: 'minmax(0,1fr)',
                              sm: 'minmax(0,1.6fr) repeat(4, 86px)',
                            },
                            gap: 1,
                            alignItems: 'center',
                            px: 1.25,
                            py: 0.9,
                            cursor: disabled ? 'not-allowed' : 'pointer',
                            opacity: disabled ? 0.55 : 1,
                            borderBottom: '1px solid',
                            borderColor: 'divider',
                            bgcolor: selected ? 'action.selected' : 'transparent',
                            '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main' },
                          }}
                        >
                          <Box minWidth={0}>
                            <Typography fontSize={12.5} fontWeight={700} noWrap title={code.description}>
                              {code.sequence_no} — {code.description}
                            </Typography>
                            <Typography variant="caption" color="text.secondary">
                              {STATE_LABELS[code.state]}
                              {code.auto_confirmed ? ' · closed on submission' : ''}
                              {code.state === 'skipped' && code.skip_disposition
                                ? ` · ${
                                    code.skip_disposition === 'not_needed'
                                      ? 'not needed'
                                      : code.skip_disposition === 'completed_elsewhere'
                                        ? 'done inside another sequence'
                                        : 'time still counts'
                                  }`
                                : ''}
                            </Typography>
                            {/* A mini budget bar: "nearly spent" is visible before the digits are read. */}
                            <Box
                              sx={{
                                mt: 0.4,
                                height: 4,
                                borderRadius: 1,
                                bgcolor: 'action.hover',
                                overflow: 'hidden',
                              }}
                              aria-hidden
                            >
                              <Box
                                sx={{
                                  width: `${bar(planned, logged)}%`,
                                  height: '100%',
                                  bgcolor: (logged ?? 0) > (planned ?? 0) ? 'warning.main' : 'primary.main',
                                }}
                              />
                            </Box>
                          </Box>
                          {[
                            ['Budget', planned],
                            ['Logged', logged],
                            ['Left', left],
                          ].map(([label, value]) => (
                            <Box key={String(label)}>
                              <Typography variant="caption" color="text.secondary" display="block">
                                {label}
                              </Typography>
                              <Typography fontSize={12.5}>{hours(value as number | null)}</Typography>
                            </Box>
                          ))}
                          <Box>
                            <Typography variant="caption" color="text.secondary" display="block">
                              After
                            </Typography>
                            <Typography
                              fontSize={12.5}
                              fontWeight={700}
                              color={after !== null && after < 0 ? 'warning.main' : 'text.primary'}
                            >
                              {hours(after)}
                            </Typography>
                          </Box>
                        </Box>
                      )
                    })}
                    {rows.length === 0 && (
                      <Box px={1.5} py={2.5}>
                        <Typography variant="body2" color="text.secondary">
                          No programme line matches “{filter}”.
                        </Typography>
                      </Box>
                    )}
                  </Box>

                  {chosen && (
                    <Alert severity={blocked ? 'warning' : leftAfter !== null && leftAfter < 0 ? 'warning' : 'info'} sx={{ py: 0.5 }}>
                      {blocked
                        ? chosen.state === 'skipped'
                          ? `Sequence ${chosen.sequence_no} is skipped — ${hours(chosen.saved_planned_hours ?? chosen.planned_hours)} h released. Un-skip it on the programme first.`
                          : `Sequence ${chosen.sequence_no} is finished — its verdict is already a fact. Reopen it deliberately if the hours belong there.`
                        : budgetSentence({
                            sequenceNo: chosen.sequence_no,
                            planned: chosen.planned_hours,
                            logged: chosen.actual_hours,
                            thisLine: selectionHours,
                            leftAfter,
                          })}
                      {!blocked && chosen.slow_progress_hours && Number(chosen.slow_progress_hours) > 0 && (
                        <Typography variant="caption" component="p">
                          {hours(chosen.slow_progress_hours)} h on this sequence are already flagged slow progress
                          (SP) — the reason for its overrun, not a second lag.
                        </Typography>
                      )}
                    </Alert>
                  )}
                </>
              ) : (
                <>
                  <Alert severity="info" sx={{ py: 0.5 }}>
                    One line can genuinely do two programme activities. Allocate its hours between them — the total
                    may not exceed {lineHours === null ? 'the hours it logged' : `${lineHours.toFixed(3)} h this line logged`}
                    , and anything left unallocated stays visibly unplanned.
                  </Alert>
                  <Box sx={{ maxHeight: 300, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 2 }}>
                    {rows.map((code: OpsTimelineCode) => {
                      const disabled = code.state === 'skipped' || code.state === 'complete'
                      return (
                        <Box
                          key={code.item_id}
                          display="flex"
                          alignItems="center"
                          gap={1}
                          px={1.5}
                          py={0.75}
                          sx={{ borderBottom: '1px solid', borderColor: 'divider' }}
                        >
                          <Box minWidth={0} flex={1}>
                            <Typography variant="caption" fontWeight={700} noWrap display="block">
                              {code.sequence_no} — {code.description}
                            </Typography>
                            <Typography variant="caption" color="text.secondary">
                              planned {hours(code.planned_hours)} h · logged {hours(code.actual_hours)} h · left{' '}
                              {hours(code.left_hours)} h · {STATE_LABELS[code.state]}
                            </Typography>
                          </Box>
                          <TextField
                            size="small"
                            label="Hours"
                            value={splitHours[code.item_id] ?? ''}
                            disabled={!canEdit || busy || disabled}
                            onChange={(e) => {
                              const typed = e.target.value
                              if (!/^\d*\.?\d*$/.test(typed)) return
                              setSplitHours((current) => ({ ...current, [code.item_id]: typed }))
                            }}
                            slotProps={{ input: { endAdornment: <InputAdornment position="end">h</InputAdornment> } }}
                            sx={{ width: 118 }}
                          />
                        </Box>
                      )
                    })}
                  </Box>
                  {lineHours !== null && (
                    <Typography variant="caption" color="text.secondary">
                      Allocated {allocated().toFixed(3)} of {lineHours.toFixed(3)} h · the rest stays unplanned and
                      reads as lag.
                    </Typography>
                  )}
                </>
              )}

              {preview && (
                <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 2, p: 1.25 }}>
                  <Typography variant="caption" fontWeight={700} display="block" mb={0.5}>
                    What applying will write · code {preview.sequence_no}
                  </Typography>
                  <Typography variant="caption" color="text.secondary" display="block">
                    left before {hours(preview.left_before)} h · this selection {hours(selectionHours)} h · left after{' '}
                    {hours(preview.left_after)} h
                    {preview.overrun_hours ? ` · ${hours(preview.overrun_hours)} h over plan` : ''}
                  </Typography>
                  {preview.lines.map((line) => (
                    <Typography key={line.block_id} variant="caption" component="p" color="text.secondary">
                      #{line.sequence_no} — {line.before ? `re-tag from ${line.before}` : 'untagged'} → {line.after}
                      {line.narrative ? ` · ${line.narrative.slice(0, 80)}` : ''}
                    </Typography>
                  ))}
                  {preview.warnings.map((warning) => (
                    <Typography key={warning} variant="caption" component="p" color="warning.main">
                      {warning}
                    </Typography>
                  ))}
                </Box>
              )}
            </>
          )}
          {!codes && <Typography variant="body2">Loading the baseline programme…</Typography>}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, py: 1.5, gap: 1, borderTop: '1px solid', borderColor: 'divider' }}>
        <Button
          size="small"
          color="warning"
          disabled={!canEdit || busy || !blocks.length}
          onClick={() => void run('clear')}
          sx={{ mr: 'auto' }}
        >
          Clear the code (hours become unplanned)
        </Button>
        <Button
          size="small"
          disabled={busy || !chosen || mode === 'split'}
          onClick={() =>
            chosen &&
            void previewTimelineCodes({ block_ids: blockIds, item_id: chosen.item_id })
              .then(setPreview)
              .catch((e: unknown) => setError((e as Error).message))
          }
        >
          Preview
        </Button>
        <Button onClick={onClose} color="inherit" disabled={busy}>
          Cancel
        </Button>
        <Button
          variant="contained"
          disabled={!canEdit || busy || noBaseline || (mode === 'split' ? !single : !chosen || blocked)}
          onClick={() => void run(mode === 'split' ? 'split' : 'apply')}
        >
          {mode === 'split'
            ? 'Split the line between codes'
            : chosen
              ? `Assign to sequence ${chosen.sequence_no}`
              : 'Assign'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export default AssignmentPopover
