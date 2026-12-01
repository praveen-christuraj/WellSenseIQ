import { Box, Chip, Divider, Stack, Typography } from '@mui/material'
import type { OpsReportTimelineCodes } from '../../../lib/operations'
import { hours, signed, days, outcomeSentence, STATE_LABELS } from './sequenceBudget'

/**
 * The programme, as this report’s lines see it — the small strip above the grid.
 *
 * It prints the **three numbers, each named for its own question** (§3.1), which is
 * the whole cure for the module having two things called "lead / lag":
 *
 * | Question | Figure printed here |
 * | --- | --- |
 * | Does this line fit in that sequence? | the code's **budget** (planned · logged · left) |
 * | Are we ahead or behind the programme today? | **schedule position**, in days |
 * | Did the work we finished cost what the programme allowed? | **sequence outcome**, once per code |
 *
 * It also prints where any lag came from — planned overrun, slow progress, NPT, UPA —
 * and states that those buckets are a *label* on the lag, never a second subtraction.
 */
export function ProgrammeRail({ codes }: { codes: OpsReportTimelineCodes | null }) {
  if (!codes || !codes.plan_version_id) {
    return (
      <Box
        sx={{
          px: 2,
          py: 1.25,
          borderRadius: '8px',
          border: '1px solid var(--ops-border)',
          bgcolor: 'var(--ops-surface-1)',
        }}
      >
        <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }}>
          No baseline programme is active for this well and scope, so nothing can be coded and no outcome exists.
          Every hour on this report reads as unplanned activity — a lag — until a timeline is activated.
        </Typography>
      </Box>
    )
  }
  const totals = codes.totals
  const outcome = outcomeSentence(totals?.realised_variance, totals?.closed_code_count ?? 0, totals?.outcome_basis)
  const position = codes.schedule_position_days
  const closed = totals?.closed_code_count ?? 0
  const open = totals?.open_code_count ?? 0
  const lag = outcome.label.startsWith('Lag')
  const lead = outcome.label.startsWith('Lead')

  return (
    <Box
      sx={{
        px: 2,
        py: 1.15,
        borderRadius: '8px',
        border: '1px solid var(--ops-border)',
        bgcolor: 'var(--ops-surface-1)',
        display: 'flex',
        gap: 1,
        alignItems: 'center',
        flexWrap: 'wrap',
      }}
    >
      <Chip
        size="small"
        variant="outlined"
        label={`Programme ${codes.plan_label} · ${codes.plan_status}`}
        sx={{ borderColor: 'var(--ops-border-strong)', color: 'var(--ops-text)' }}
      />
      <Chip
        size="small"
        variant="outlined"
        label={`${closed} finished · ${open} open · ${totals?.skipped_count ?? 0} skipped`}
        sx={{ borderColor: 'var(--ops-border)', color: 'var(--ops-text-secondary)' }}
      />
      <Chip
        size="small"
        label={`Sequence outcome: ${outcome.label}`}
        title={`${outcome.detail} — the verdict belongs to the finished codes, once each.`}
        sx={{
          bgcolor: lag ? 'var(--ops-amber-soft)' : lead ? 'var(--ops-emerald-soft)' : 'var(--ops-surface-3)',
          color: lag ? 'var(--ops-amber)' : lead ? 'var(--ops-emerald)' : 'var(--ops-text-secondary)',
          border: '1px solid',
          borderColor: lag ? 'var(--ops-amber)' : lead ? 'var(--ops-emerald)' : 'var(--ops-border)',
        }}
      />
      <Chip
        size="small"
        variant="outlined"
        label={
          position === null || position === undefined
            ? 'Schedule position: no confirmed checkpoint'
            : `Schedule position: ${signed(position)} d`
        }
        title="A different question from the outcome: where the well is against the curve today."
        sx={{ borderColor: 'var(--ops-border)', color: 'var(--ops-text)' }}
      />
      {totals?.slow_progress_hours && Number(totals.slow_progress_hours) !== 0 && (
        <Chip
          size="small"
          label={`${hours(totals.slow_progress_hours)} h SP`}
          title="Already inside the lag: SP names the reason, it is never added twice."
          sx={{ bgcolor: 'var(--ops-amber-soft)', color: 'var(--ops-amber)', border: '1px solid var(--ops-amber)' }}
        />
      )}
      {totals?.planned_released && Number(totals.planned_released) !== 0 && (
        <Chip
          size="small"
          variant="outlined"
          label={`${hours(totals.planned_released)} h released`}
          sx={{ borderColor: 'var(--ops-border)', color: 'var(--ops-text-secondary)' }}
        />
      )}
      {totals?.unplanned_hours && Number(totals.unplanned_hours) !== 0 && (
        <Chip
          size="small"
          label={`${hours(totals.unplanned_hours)} h unplanned (lag)`}
          sx={{ bgcolor: 'var(--ops-violet-soft)', color: 'var(--ops-violet)', border: '1px solid var(--ops-violet)' }}
        />
      )}
      {!closed && !open && (
        <Typography sx={{ fontSize: 12, color: 'var(--ops-text-muted)' }}>
          Nothing has started on this programme yet.
        </Typography>
      )}
    </Box>
  )
}

/**
 * One code, in the register and in the grouped report view: the same eight figures,
 * with the verdict stated once and the disposition of a skip in words.
 */
export function CodeLine({
  sequenceNo,
  description,
  planned,
  logged,
  left,
  state,
  outcome,
  comparison,
  provenance,
  onOpen,
}: {
  sequenceNo: number
  description: string
  planned: string | null
  logged: string | null
  left: string | null
  state: string
  outcome: string | null
  comparison: string
  provenance?: string
  onOpen?: () => void
}) {
  return (
    <Box
      role={onOpen ? 'button' : undefined}
      tabIndex={onOpen ? 0 : undefined}
      onClick={onOpen}
      onKeyDown={(e) => {
        if (onOpen && (e.key === 'Enter' || e.key === ' ')) onOpen()
      }}
      sx={{
        display: 'grid',
        gridTemplateColumns: { xs: 'minmax(0,1fr)', md: 'minmax(0,2fr) repeat(4, 118px)' },
        gap: 1,
        alignItems: 'center',
        px: 1.5,
        py: 0.9,
        borderTop: '1px solid',
        borderColor: 'divider',
        cursor: onOpen ? 'pointer' : 'default',
      }}
    >
      <Box minWidth={0}>
        <Typography fontSize={12.5} fontWeight={700} noWrap title={description}>
          {sequenceNo} — {description}
        </Typography>
        <Typography variant="caption" color="text.secondary" noWrap>
          {STATE_LABELS[state as keyof typeof STATE_LABELS] ?? state}
          {provenance ? ` · ${provenance}` : ''}
        </Typography>
      </Box>
      <Typography fontSize={12.5}>{hours(planned)}</Typography>
      <Typography fontSize={12.5}>{hours(logged)}</Typography>
      <Typography fontSize={12.5} color={left !== null && Number(left) < 0 ? 'warning.main' : 'text.primary'}>
        {hours(left)}
      </Typography>
      <Typography
        fontSize={12.5}
        fontWeight={700}
        color={comparison === 'ahead' ? 'success.main' : comparison === 'behind' ? 'warning.main' : 'text.secondary'}
      >
        {state === 'complete'
          ? `${signed(outcome)} h · ${days(outcome)} d`
          : state === 'skipped'
            ? 'Released'
            : 'No verdict yet'}
      </Typography>
    </Box>
  )
}

/** The three provenance buckets, spelled out where the outcome is printed. */
export function ProvenanceLegend({ visible }: { visible: boolean }) {
  if (!visible) return null
  return (
    <Box sx={{ px: 1.5, py: 1 }}>
      <Divider sx={{ mb: 1 }} />
      <Stack direction="row" gap={2} flexWrap="wrap">
        <Typography variant="caption" color="text.secondary">
          <strong>Planned overrun</strong> — logged more than planned on a productive line. Inferred from hours;
          no cause required.
        </Typography>
        <Typography variant="caption" color="text.secondary">
          <strong>Slow progress (SP)</strong> — the engineer’s designation on productive hours, whether or not the activity is over plan; never
          added twice.
        </Typography>
        <Typography variant="caption" color="text.secondary">
          <strong>NPT / UPA</strong> — only ever what the engineer allocated. Unplanned hours raise actual and can
          only lag.
        </Typography>
      </Stack>
    </Box>
  )
}

export default ProgrammeRail
