/**
 * The decision boards (figure 14).
 *
 * Skipping is a decision about what happened, so each board prints its own
 * arithmetic before the press — never a modal with prose on it. Three boards
 * live here:
 *
 *   SkipBoard    — the three dispositions (A not needed / B done inside another
 *                  sequence / C time still counts), and for A the credit vs
 *                  write-off choice (decision D5: the workspace switch decides
 *                  where the board starts; the choice is recorded as this
 *                  engineer's decision, never as a policy side effect).
 *   CloseBoard   — "Finish sequence 12 · planned 8.000 h · logged 7.000 h →
 *                  outcome +1.000 h = +0.042 d", printed before the press.
 *   ReasonBoard  — unskip and reopen: one sentence and a reason, nothing else.
 *
 * Every confirm button repeats the choice in its label, so the act is never
 * anonymous and the audit line reads like the screen did.
 */
import { useAuth } from '../../../context/AuthContext'
import { useState } from 'react'
import { Alert, Box, Button, MenuItem, Stack, TextField, Typography } from '@mui/material'
import {
  closeSequence,
  reopenSequence,
  setSequenceState,
  type OpsSkipDisposition,
  type OpsTimelineRollupCode,
} from '../../../lib/operations'
import {
  DISPOSITION_EFFECTS,
  DISPOSITION_LABELS,
  days,
  hours,
  signed,
} from '../report/sequenceBudget'
import { DecisionBoard } from '../console/DecisionBoard'

const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined || value === '' ? null : Number(value)

const fmt = (value: string | number | null | undefined) => {
  if (value === null || value === undefined || value === '') return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed.toFixed(3) : String(value)
}

type BoardProps = {
  planId: string
  code: OpsTimelineRollupCode
  /** Every code on the plan — needed to name the receiving sequence for option B. */
  codes: OpsTimelineRollupCode[]
  /** The workspace default for option A's credit/write-off choice (B5). */
  creditDefault?: 'separate' | 'net'
  onDone: (notice: string) => void
  /** The back link: clears the selection, back to the register. */
  onBack: () => void
}

export function SkipBoard({ planId, code, codes, creditDefault = 'separate', onDone, onBack }: BoardProps) {
  const { can } = useAuth()
  const canEditReport = can('ops-report:update')
  const [disposition, setDisposition] = useState<OpsSkipDisposition>('not_needed')
  const [relief, setRelief] = useState('')
  const [reason, setReason] = useState('')
  // D5: the board starts on write-off unless the workspace says otherwise; the
  // choice is made here, on the screen, and recorded as this engineer's decision.
  const [credit, setCredit] = useState(creditDefault === 'net')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const released = num(code.planned_hours) ?? 0
  const releasedDays = released / 24
  const codedLines = code.line_count
  const optionABlocked = disposition === 'not_needed' && codedLines > 0
  const optionBNeedsRelief = disposition === 'completed_elsewhere' && !relief
  const short = reason.trim().length < 3

  const optionKey: Record<OpsSkipDisposition, string> = { not_needed: 'A', completed_elsewhere: 'B', charge_time: 'C' }
  const option = optionKey[disposition]

  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await setSequenceState(planId, code.item_id, {
        state: 'skipped',
        reason: reason.trim(),
        disposition,
        relief_item_id: disposition === 'completed_elsewhere' ? relief : null,
        block_ids: [],
        ...(disposition === 'not_needed' ? { credit } : {}),
      })
      onDone(result.summary)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (code.state === 'skipped') {
    return (
      <DecisionBoard eyebrow={`SKIP SEQUENCE ${code.sequence_no}`} title={code.description} onBack={onBack} backLabel="Back to the register">
        <Alert severity="info">
          Already skipped{code.skip_reason ? ` — “${code.skip_reason}”` : ''}. Restore it from this row's board to put
          its hours back in scope; nothing about the release is edited in place.
        </Alert>
      </DecisionBoard>
    )
  }

  return (
    <DecisionBoard
      eyebrow={`SKIP SEQUENCE ${code.sequence_no}`}
      title={code.description}
      onBack={onBack}
      backLabel="Back to the register"
      footer={
        <Button
          variant="contained"
          color="warning"
          disabled={busy || short || optionABlocked || optionBNeedsRelief || (!canEditReport && disposition !== 'not_needed')}
          onClick={() => void submit()}
        >
          {busy ? 'Skipping…' : `Skip sequence ${code.sequence_no} · option ${option}`}
        </Button>
      }
    >
      <Stack spacing={1.25}>
        {error && <Alert severity="error">{error}</Alert>}
        {!canEditReport && <Alert severity="info">Moving or clearing logged hours requires daily report edit access.</Alert>}
        <Typography variant="body2" color="text.secondary">
          Its {fmt(code.planned_hours)} planned hours leave the plan's scope and are reported once as{' '}
          <strong>released</strong>; every later activity's effective position moves{' '}
          {releasedDays.toFixed(3)} d earlier. This is a decision about what happened, not a way to remove a lag —
          pick the meaning below.
        </Typography>

        {/* The three meanings, each printing its own effect before it can be picked. */}
        {(Object.keys(DISPOSITION_LABELS) as OpsSkipDisposition[]).map((key) => {
          const blocked = key === 'not_needed' ? codedLines > 0 : !canEditReport
          const selected = disposition === key
          return (
            <Box
              key={key}
              role="radio"
              aria-checked={selected}
              aria-disabled={blocked}
              tabIndex={blocked ? -1 : 0}
              onClick={() => !busy && !blocked && setDisposition(key)}
              onKeyDown={(event) => {
                if (blocked) return
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  setDisposition(key)
                }
              }}
              sx={{
                border: '1px solid',
                borderColor: selected ? 'primary.main' : 'divider',
                borderWidth: selected ? 2 : 1,
                borderRadius: 1.5,
                p: 1.25,
                cursor: blocked ? 'not-allowed' : 'pointer',
                opacity: blocked ? 0.62 : 1,
                outline: 'none',
                '&:focus-visible': { boxShadow: (theme) => `0 0 0 2px ${theme.palette.primary.main}` },
              }}
            >
              <Box display="flex" alignItems="baseline" justifyContent="space-between" gap={1}>
                <Typography fontSize={12.5} fontWeight={800}>
                  {optionKey[key]} · {DISPOSITION_LABELS[key]}
                </Typography>
                <Typography variant="caption" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                  {key === 'not_needed' &&
                    (blocked
                      ? `${codedLines} line(s) coded here`
                      : `releases ${fmt(code.planned_hours)} h · curve ${releasedDays.toFixed(3)} d earlier`)}
                  {key === 'completed_elsewhere' && `releases ${fmt(code.planned_hours)} h · receiver's logged rises`}
                  {key === 'charge_time' && `releases ${fmt(code.planned_hours)} h · lines stay as lag`}
                </Typography>
              </Box>
              <Typography variant="caption" color="text.secondary" display="block" sx={{ mt: 0.5 }}>
                {DISPOSITION_EFFECTS[key]}
              </Typography>
            </Box>
          )
        })}

        {disposition === 'completed_elsewhere' && (
          <TextField
            select
            fullWidth
            label="Done under sequence"
            value={relief}
            onChange={(event) => setRelief(event.target.value)}
            helperText="Its logged hours rise by the transferred lines; it may go over plan from a legal transfer."
          >
            <MenuItem value="">Choose the sequence that did the work…</MenuItem>
            {codes
              .filter((c) => c.item_id !== code.item_id && c.state !== 'skipped')
              .map((c) => (
                <MenuItem key={c.item_id} value={c.item_id}>
                  {c.sequence_no} — {c.description} · {hours(c.left_hours ?? null)} h left
                  {c.left_hours !== null && c.left_hours !== undefined && Number(c.left_hours) < 0 ? ' (over plan)' : ''}
                </MenuItem>
              ))}
          </TextField>
        )}

        {disposition === 'not_needed' && (
          <>
            <Box role="group" aria-label="What happens to the released hours" display="flex" gap={1} flexWrap="wrap">
              {(
                [
                  ['separate', 'Write it off', 'The hours count as vanished plan; the outcome is unchanged.'],
                  ['net', 'Credit it', `The outcome rises by ${fmt(released)} h = ${releasedDays.toFixed(3)} d.`],
                ] as const
              ).map(([value, label, help]) => {
                const selected = (value === 'net') === credit
                return (
                  <Box
                    key={value}
                    role="radio"
                    aria-checked={selected}
                    tabIndex={0}
                    onClick={() => setCredit(value === 'net')}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') {
                        event.preventDefault()
                        setCredit(value === 'net')
                      }
                    }}
                    sx={{
                      flex: 1, minWidth: 150, border: '1px solid', borderRadius: 1.5, p: 1, cursor: 'pointer',
                      borderColor: selected ? 'primary.main' : 'divider', borderWidth: selected ? 2 : 1, outline: 'none',
                      '&:focus-visible': { boxShadow: (theme) => `0 0 0 2px ${theme.palette.primary.main}` },
                    }}
                  >
                    <Typography fontSize={12} fontWeight={800}>{label}</Typography>
                    <Typography variant="caption" color="text.secondary">{help}</Typography>
                  </Box>
                )
              })}
            </Box>
            <Typography variant="caption" color="text.secondary">
              Write-off is the default; the workspace switch only decides where this board starts. Either way the
              choice is written to the Audit Log as your decision, not as a policy side effect.
            </Typography>
            {credit && (
              <Typography variant="caption" color="warning.main" fontWeight={700}>
                Credited: the outcome rises by {fmt(released)} h = {releasedDays.toFixed(3)} d — because you chose
                it, not because the policy says so.
              </Typography>
            )}
          </>
        )}

        {disposition === 'charge_time' && (
          <Alert severity="info">
            The hours on this activity are not moved, because they describe work that really happened. They stay in
            the record as unplanned activity and read as a lag — NPT or UPA only where you allocate them so.
          </Alert>
        )}

        <TextField
          label="Why is the activity skipped?"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
          multiline
          minRows={2}
          fullWidth
          required
          helperText="At least a few words. It is kept with the activity and written to the Audit Log."
        />

        {/* The three numbers if you skip with option A — exact figures, no invention. */}
        {disposition === 'not_needed' && (
          <Box sx={{ borderTop: '1px solid', borderColor: 'divider', pt: 1 }}>
            <Typography variant="caption" sx={{ textTransform: 'uppercase', letterSpacing: '.08em', fontWeight: 700, color: 'text.secondary' }}>
              If you skip with option A
            </Typography>
            <Stack direction="row" gap={2} mt={0.5} flexWrap="wrap">
              <Typography variant="caption" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                Planned in scope: <strong>−{fmt(released)} h</strong>
              </Typography>
              <Typography variant="caption" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                Sequence outcome:{' '}
                {credit ? (
                  <strong>+{fmt(released)} h = +{releasedDays.toFixed(3)} d</strong>
                ) : (
                  'unchanged'
                )}
              </Typography>
              <Typography variant="caption" sx={{ fontVariantNumeric: 'tabular-nums' }}>
                Curve: every later activity moves <strong>{releasedDays.toFixed(3)} d</strong> earlier
              </Typography>
            </Stack>
          </Box>
        )}
      </Stack>
    </DecisionBoard>
  )
}

export function CloseBoard({ planId, code, onDone, onBack, completion, linkOnly }: Pick<BoardProps, 'planId' | 'code' | 'onDone' | 'onBack'> & { completion?: boolean; linkOnly?: boolean }) {
  const [reportDate, setReportDate] = useState('')
  const [actual, setActual] = useState(code.actual_hours ?? '')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const planned = num(code.planned_hours)
  const logged = actual.trim() ? Number(actual) : num(code.actual_hours)
  const outcome = planned !== null && logged !== null && Number.isFinite(logged) ? planned - logged : null

  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await closeSequence(planId, code.item_id, {
        completion_report_date: reportDate || undefined,
        link_only: linkOnly,
        actual_hours: linkOnly ? null : actual.trim() || null,
        note: note.trim(),
      })
      onDone(result.summary)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <DecisionBoard
      eyebrow={linkOnly ? "CONFIRM HISTORICAL CHECKPOINT" : `FINISH SEQUENCE ${code.sequence_no}`}
      title={code.description}
      onBack={onBack}
      backLabel="Back to the register"
      footer={
        <Button variant="contained" disabled={busy || (linkOnly && !reportDate)} onClick={() => void submit()}>
          {linkOnly ? 'Link verified report' : busy
            ? 'Finishing…'
            : outcome === null
              ? `Finish sequence ${code.sequence_no}`
              : `Finish sequence ${code.sequence_no} · outcome ${signed(outcome)} h`}
        </Button>
      }
    >
      <Stack spacing={1.25}>
        {error && <Alert severity="error">{error}</Alert>}
        {completion && <TextField type="date" size="small" label="Completion report date" InputLabelProps={{ shrink: true }}
          value={reportDate} onChange={(e) => setReportDate(e.target.value)}
          helperText={linkOnly ? "Link this closure without changing hours or the original confirmation timestamp." : "Confirm the verified report where this activity finished. Leave blank for a closure without historical attribution."} />}
        {outcome === null ? (
          <Alert severity="warning">
            A finished activity with no comparable hours is a claim, not a record: set the actual hours first.
          </Alert>
        ) : (
          <Alert severity={outcome < 0 ? 'warning' : 'info'}>
            {fmt(code.planned_hours)} h planned − {hours(logged)} h logged = {outcome >= 0 ? 'lead' : 'lag'}{' '}
            <strong>
              {signed(outcome)} h ({days(outcome)} d)
            </strong>
            . That becomes this activity's sequence outcome.
            {outcome < 0 && (
              <Typography variant="caption" component="p" sx={{ mt: 0.5 }}>
                The overrun is enough on its own — no NPT, UPA or cause is required; slow progress is named only
                where it was allocated.
              </Typography>
            )}
            <Typography variant="caption" component="p" sx={{ mt: 0.5 }}>
              Finishing is never inferred from the hours: a job finished in 90 hours and a job abandoned at 100 are
              not the same event.
            </Typography>
          </Alert>
        )}
        <TextField
          disabled={linkOnly}
          label="Actual hours to close on"
          value={actual}
          onChange={(event) => {
            const typed = event.target.value
            if (!/^\d*\.?\d*$/.test(typed)) return
            setActual(typed)
          }}
          helperText="Defaults to the hours logged against it. Change it only with a note saying where the real figure is."
          fullWidth
        />
        <TextField
          label="Note (required if the hours differ from the log)"
          value={note}
          onChange={(event) => setNote(event.target.value)}
          multiline
          minRows={2}
          fullWidth
        />
      </Stack>
    </DecisionBoard>
  )
}

export function ReasonBoard({
  planId,
  code,
  kind,
  onDone,
  onBack,
}: Pick<BoardProps, 'planId' | 'code' | 'onDone' | 'onBack'> & { kind: 'unskip' | 'reopen' }) {
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const short = reason.trim().length < 3

  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      if (kind === 'unskip') {
        const result = await setSequenceState(planId, code.item_id, { state: 'planned', reason: '' })
        onDone(result.summary)
      } else {
        const result = await reopenSequence(planId, code.item_id, reason)
        onDone(result.summary)
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const reopening = kind === 'reopen'
  return (
    <DecisionBoard
      eyebrow={reopening ? `REOPEN SEQUENCE ${code.sequence_no}` : `RESTORE SEQUENCE ${code.sequence_no}`}
      title={code.description}
      onBack={onBack}
      backLabel="Back to the register"
      footer={
        <Button
          variant={reopening ? 'outlined' : 'contained'}
          color={reopening ? 'warning' : 'primary'}
          disabled={busy || (reopening && short)}
          onClick={() => void submit()}
        >
          {busy
            ? 'Working…'
            : reopening
              ? `Reopen sequence ${code.sequence_no}`
              : `Put ${code.sequence_no} back in the plan`}
        </Button>
      }
    >
      <Stack spacing={1.25}>
        {error && <Alert severity="error">{error}</Alert>}
        {reopening ? (
          <Alert severity="warning">
            Reopening withdraws the verdict. The hours stay on the record; the activity goes back to showing progress
            until it is finished again.
          </Alert>
        ) : (
          <Alert severity="info">
            Restoring puts its {fmt(code.planned_hours)} planned hours back in scope and moves every later
            activity's effective position back out. The released-hours line disappears.
          </Alert>
        )}
        {reopening && (
          <TextField
            label="Why is the close withdrawn?"
            value={reason}
            onChange={(event) => setReason(event.target.value)}
            multiline
            minRows={2}
            fullWidth
            required
            helperText="At least a few words. It is kept with the activity and written to the Audit Log."
          />
        )}
      </Stack>
    </DecisionBoard>
  )
}
