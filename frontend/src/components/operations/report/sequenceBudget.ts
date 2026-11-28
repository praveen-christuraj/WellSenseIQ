import type { OpsSequenceState, OpsSkipDisposition } from '../../../lib/operations'

/**
 * The vocabulary of the sequence budget, in one place.
 *
 * Three numbers answer three different questions and are never mixed (rework plan
 * §3.1). Every surface that prints one of them imports its name from here, so the
 * dashboard, the programme register and the report say the same words.
 */

/** Hours and days, three decimals — the workspace's stored precision. */
export function hours(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed.toFixed(3) : '—'
}

export function days(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  const parsed = Number(value)
  return Number.isFinite(parsed) ? (parsed / 24).toFixed(3) : '—'
}

/** A signed figure: ``+1.000`` / ``−2.000`` / ``0.000``. */
export function signed(value: string | number | null | undefined): string {
  const parsed = value === null || value === undefined || value === '' ? null : Number(value)
  if (parsed === null || !Number.isFinite(parsed)) return '—'
  return `${parsed > 0 ? '+' : parsed < 0 ? '−' : ''}${Math.abs(parsed).toFixed(3)}`
}

export const STATE_LABELS: Record<OpsSequenceState, string> = {
  not_started: 'not started',
  in_progress: 'in progress',
  overrun_open: 'over plan, still open',
  complete: 'finished',
  skipped: 'skipped',
}

/** What a skip means, in the words the form and the register use. */
export const DISPOSITION_LABELS: Record<OpsSkipDisposition, string> = {
  not_needed: 'Not needed',
  completed_elsewhere: 'Done inside another sequence',
  charge_time: 'Skipped, time still counts',
}

export const DISPOSITION_EFFECTS: Record<OpsSkipDisposition, string> = {
  not_needed:
    'The planned hours leave the plan and are reported once as released. Every later activity’s effective position moves earlier by that time. No line may be coded to it.',
  completed_elsewhere:
    'The planned hours are released and the coded lines are re-coded to the sequence that did the work, whose logged hours rise by theirs. That sequence may go over plan from a legal transfer.',
  charge_time:
    'The planned hours are released and the coded lines stay on record as unplanned activity, so their hours read as lag — NPT or UPA only where you allocate them so.',
}

/** True only for a code an engineer (or the policy, on a submission) has finished. */
export function hasVerdict(state: string | undefined | null): boolean {
  return state === 'complete'
}

/**
 * The sequence outcome in words, with the rule that produced it printed beside the
 * number, because "no verdict yet" and "on plan" are different statements.
 */
export function outcomeSentence(
  variance: string | number | null | undefined,
  closedCount: number,
  basis?: string,
): { label: string; detail: string } {
  if (!closedCount) {
    return {
      label: 'No outcome yet',
      detail: 'No activity is finished, so there is nothing to compare — that is not a zero.',
    }
  }
  const parsed = variance === null || variance === undefined || variance === '' ? null : Number(variance)
  if (parsed === null || !Number.isFinite(parsed)) {
    return { label: 'No outcome yet', detail: 'The finished activities carry no comparable hours.' }
  }
  const rule =
    basis === 'plus_released'
      ? 'includes the hours released by skipped activities'
      : basis === 'npt_excluded'
        ? 'NPT hours are shown, not subtracted'
        : basis === 'uncoded_excluded'
          ? 'uncoded hours are shown, not subtracted'
          : 'finished activities less unplanned hours'
  if (parsed > 0) return { label: `Lead ${signed(parsed)} h`, detail: `${days(parsed)} d · ${rule}` }
  if (parsed < 0) return { label: `Lag ${signed(parsed)} h`, detail: `${days(parsed)} d · ${rule}` }
  return { label: 'On plan', detail: `0.000 d · ${rule}` }
}

/**
 * The picker's "would overrun by" arithmetic, in one sentence (§4.2).
 *
 * The footer of the assignment popover restates exactly this before the write, so a
 * person can read the sentence and know what the number will be.
 */
export function budgetSentence(args: {
  sequenceNo: number
  planned: string | number | null | undefined
  logged: string | number | null | undefined
  thisLine: string | number | null | undefined
  leftAfter: string | number | null | undefined
}): string {
  const { sequenceNo, planned, logged, thisLine, leftAfter } = args
  const num = (v: string | number | null | undefined) =>
    v === null || v === undefined || v === '' || !Number.isFinite(Number(v)) ? null : Number(v)
  const after = num(leftAfter)
  const thisHours = num(thisLine)
  const before = num(logged)
  const total = before !== null && thisHours !== null ? before + thisHours : null
  // One sentence, in the words the picker's footer uses, so the arithmetic can be read
  // rather than re-done: "8.000 h planned · 6.500 h logged · this line 2.000 h → 8.500 h".
  let sentence = `Sequence ${sequenceNo} · ${hours(num(planned))} h planned · ${hours(before)} h logged`
  if (thisHours !== null) sentence += ` · this line ${thisHours.toFixed(3)} h`
  if (total !== null) sentence += ` → ${total.toFixed(3)} h`
  if (after === null) return `${sentence}.`
  if (after < 0) return `${sentence}, ${Math.abs(after).toFixed(3)} h over plan.`
  return `${sentence}, ${after.toFixed(3)} h left.`
}
