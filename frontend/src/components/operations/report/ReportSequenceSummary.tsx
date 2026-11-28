import { Alert, Box, Chip, Stack, Typography } from '@mui/material'
import type { OpsReportSequenceSummary } from '../../../lib/operations'
import { hours, signed, days, outcomeSentence, STATE_LABELS } from './sequenceBudget'

/**
 * The month, grouped by programme activity (figure / §4.4).
 *
 * The flat register is a list of days; a month cannot be read from it without opening
 * each report. This view answers the programme question in one screen: one row per
 * sequence with its budget, its logged hours, what is left, its outcome and its state,
 * a row for the hours nobody could code, and a totals strip that prints **sequence
 * outcome and schedule position side by side** — deliberately separate, because they
 * are different measurements that used to share one label (G7).
 *
 * It never edits and never replaces the flat register: the same rows, filters,
 * pagination and exports stay exactly where they are. A draft report's hours are
 * excluded here, as everywhere else — a number that can change when someone types is
 * not a month's result.
 */
export function ReportSequenceSummary({ summary }: { summary: OpsReportSequenceSummary | null }) {
  if (!summary) {
    return (
      <Box px={1.5} py={3}>
        <Typography variant="body2" color="text.secondary" role="status">
          Reading the programme…
        </Typography>
      </Box>
    )
  }
  if (!summary.plan_version_id) {
    return (
      <Alert severity="info" sx={{ m: 1.5 }}>
        {summary.message || 'No baseline programme is active for this well and scope, so the month has no programme view.'}
      </Alert>
    )
  }
  const totals = summary.totals
  const outcome = outcomeSentence(totals?.realised_variance, totals?.closed_code_count ?? 0, totals?.outcome_basis)
  const position = summary.schedule_position_days
  const grid = { xs: 'minmax(0,1fr)', md: 'minmax(0,2fr) repeat(4, 110px) 150px' }

  return (
    <Box>
      {/* The totals strip: two questions, two names, never one number. */}
      <Box display="flex" gap={1} flexWrap="wrap" alignItems="center" px={1.5} py={1.25}>
        <Chip size="small" variant="outlined" label={`Programme ${summary.plan_label} · ${summary.plan_status}`} />
        <Chip
          size="small"
          color={outcome.label.startsWith('Lag') ? 'warning' : outcome.label.startsWith('Lead') ? 'success' : 'default'}
          label={`Sequence outcome: ${outcome.label}`}
          title={outcome.detail}
        />
        <Chip
          size="small"
          variant="outlined"
          label={
            position === null
              ? 'Schedule position: no confirmed checkpoint'
              : `Schedule position: ${signed(position)} d`
          }
          title={summary.schedule_position_basis || 'Where the well is against the programme curve today.'}
        />
        <Chip
          size="small"
          variant="outlined"
          label={`${totals?.closed_code_count ?? 0} finished · ${totals?.open_code_count ?? 0} open · ${totals?.skipped_count ?? 0} skipped`}
        />
        {summary.unplanned && summary.unplanned.actual_hours ? (
          <Chip
            size="small"
            variant="outlined"
            color="warning"
            label={`${hours(summary.unplanned.actual_hours)} h unplanned — reads as lag`}
          />
        ) : null}
      </Box>

      <Box sx={{ overflowX: 'auto' }}>
        <Box sx={{ minWidth: 720 }}>
          <Box
            display="grid"
            gridTemplateColumns={grid}
            gap={1}
            px={1.5}
            py={0.9}
            sx={{ bgcolor: 'background.default', borderTop: '1px solid', borderBottom: '1px solid', borderColor: 'divider' }}
          >
            {['Programme activity', 'Budget (h)', 'Logged (h)', 'Left (h)', 'Overrun (h)', 'Sequence outcome'].map(
              (label) => (
                <Typography key={label} variant="caption" fontWeight={700} color="text.secondary">
                  {label}
                </Typography>
              ),
            )}
          </Box>
          {summary.codes.map((code) => (
            <Box
              key={code.item_id}
              display="grid"
              gridTemplateColumns={grid}
              gap={1}
              px={1.5}
              py={0.9}
              sx={{
                borderBottom: '1px solid',
                borderColor: 'divider',
                opacity: code.state === 'skipped' ? 0.65 : 1,
              }}
            >
              <Box minWidth={0}>
                <Typography fontSize={12.5} fontWeight={700} noWrap title={code.description}>
                  {code.sequence_no} — {code.description}
                </Typography>
                <Typography variant="caption" color="text.secondary" noWrap>
                  {STATE_LABELS[code.state] ?? code.state}
                  {code.auto_confirmed ? ' · closed on submission' : ''}
                  {code.skip_disposition === 'not_needed'
                    ? ' · not needed'
                    : code.skip_disposition === 'completed_elsewhere'
                      ? ' · done inside another sequence'
                      : code.skip_disposition === 'charge_time'
                        ? ' · time still counts'
                        : ''}
                  {code.line_count ? ` · ${code.line_count} line(s)` : ''}
                </Typography>
              </Box>
              <Typography fontSize={12.5}>{hours(code.planned_hours)}</Typography>
              <Typography fontSize={12.5}>{hours(code.logged_hours)}</Typography>
              <Typography fontSize={12.5} color={code.left_hours !== null && code.left_hours < 0 ? 'warning.main' : 'text.primary'}>
                {hours(code.left_hours)}
              </Typography>
              <Typography fontSize={12.5} color={code.overrun_hours ? 'warning.main' : 'text.secondary'}>
                {code.overrun_hours ? hours(code.overrun_hours) : '—'}
              </Typography>
              <Box minWidth={0}>
                <Typography
                  fontSize={12.5}
                  fontWeight={700}
                  color={
                    code.state !== 'complete'
                      ? 'text.secondary'
                      : code.comparison === 'ahead'
                        ? 'success.main'
                        : code.comparison === 'behind'
                          ? 'warning.main'
                          : 'text.primary'
                  }
                >
                  {code.state === 'skipped'
                    ? 'Released'
                    : code.state === 'complete' && code.outcome_hours !== null
                      ? `${signed(code.outcome_hours)} h · ${days(code.outcome_hours)} d`
                      : 'No verdict yet'}
                </Typography>
                {code.slow_progress_hours && code.slow_progress_hours > 0 && (
                  <Typography variant="caption" color="warning.main" noWrap display="block">
                    {hours(code.slow_progress_hours)} h slow progress
                  </Typography>
                )}
              </Box>
            </Box>
          ))}

          {summary.unplanned && (
            <Box
              display="grid"
              gridTemplateColumns={grid}
              gap={1}
              px={1.5}
              py={0.9}
              sx={{ bgcolor: 'warning.lighter', borderBottom: '1px solid', borderColor: 'divider' }}
            >
              <Box minWidth={0}>
                <Typography fontSize={12.5} fontWeight={700}>
                  Unplanned activity — no sequence code
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  {summary.unplanned.line_count} line(s)
                  {summary.unplanned.npt_hours ? ` · ${hours(summary.unplanned.npt_hours)} h NPT` : ''}
                  {summary.unplanned.upa_hours ? ` · ${hours(summary.unplanned.upa_hours)} h UPA` : ''}
                  {summary.unplanned.sp_hours ? ` · ${hours(summary.unplanned.sp_hours)} h SP` : ''}
                </Typography>
              </Box>
              <Typography fontSize={12.5} color="text.secondary">
                —
              </Typography>
              <Typography fontSize={12.5}>{hours(summary.unplanned.actual_hours)}</Typography>
              <Typography fontSize={12.5} color="text.secondary">
                —
              </Typography>
              <Typography fontSize={12.5} color="text.secondary">
                —
              </Typography>
              <Typography fontSize={12.5} fontWeight={700} color="warning.main">
                {hours(summary.unplanned.actual_hours)} h · {days(summary.unplanned.actual_hours)} d
              </Typography>
            </Box>
          )}
        </Box>
      </Box>

      <Stack spacing={0.5} px={1.5} py={1.25}>
        <Typography variant="caption" color="text.secondary">
          Budget is planned hours; left is planned − every confirmed hour logged against the activity, and it stays
          on that activity until it is finished or skipped. A sequence outcome exists only once an activity is
          finished, and it is printed once here rather than on each of its lines.
        </Typography>
        <Typography variant="caption" color="text.secondary">
          Hours ÷ 24 is the only conversion. Slow progress is the reason for a lag, not a second lag; NPT and UPA
          appear only where the engineer allocated them.
        </Typography>
      </Stack>
    </Box>
  )
}

export default ReportSequenceSummary
