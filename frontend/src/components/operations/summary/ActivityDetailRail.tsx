import { Box, Divider, Paper, Stack, Typography } from '@mui/material'
import type { OpsSummaryActivity } from '../../../lib/operations'

const GROUPS: [string, (keyof OpsSummaryActivity)[]][] = [
  ['Time & report', ['report_date', 'report_type', 'report_no', 'report_status', 'scope', 'day_number', 'start_wat', 'end_wat', 'duration_minutes', 'duration_hours', 'cum_hours', 'cum_days']],
  ['Depth & performance', ['hole_section_label', 'depth_from_m', 'depth_to_m', 'tvd_from_m', 'tvd_to_m', 'bit_depth_m', 'footage_m', 'rotating_hours', 'rop_m_per_hr', 'mud_weight_ppg']],
  ['Classification & code', ['phase_label', 'sub_phase_label', 'activity_label', 'activity_type', 'classification', 'allocation', 'is_productive', 'operation_code', 'operation_name', 'operations']],
  ['Agency & cause', ['responsible_party', 'responsible_agency_label', 'cause', 'cause_code', 'reason']],
  ['Narrative & review', ['narrative', 'review_state']],
]
const used = new Set<string>(GROUPS.flatMap(([, keys]) => keys))
const label = (key: string) => key.replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
const text = (value: unknown) => value == null || value === '' ? '—' : typeof value === 'boolean' ? (value ? 'Yes' : 'No') : String(value)

/** All stored fields remain inspectable, including future additive API fields. */
export function ActivityDetailRail({ activity }: { activity: OpsSummaryActivity | null }) {
  return <Paper component="aside" aria-label="Activity detail" variant="outlined" sx={{ p: 2, minWidth: 0, position: 'sticky', top: 16, maxHeight: 'min(78vh, 900px)', overflowY: 'auto', borderColor: 'var(--ops-border)' }}>
    {!activity ? <Typography color="text.secondary" fontSize={13}>Choose a line to read every stored field. Use ↑ and ↓ to move through the log.</Typography> : <>
      <Typography variant="subtitle1" fontWeight={700}>Line {activity.line_no} · {activity.report_date}</Typography>
      <Typography color="text.secondary" fontSize={12} mb={1.5}>From {activity.start_wat} to {activity.end_wat}</Typography>
      {[...GROUPS, ['Other recorded fields', Object.keys(activity).filter(k => !used.has(k) && !['id', 'report_id'].includes(k)) as (keyof OpsSummaryActivity)[]] as [string, (keyof OpsSummaryActivity)[]]].map(([heading, keys]) => keys.length > 0 && <Box key={heading} mb={2}>
        <Divider sx={{ mb: 1 }} /><Typography fontWeight={700} fontSize={12} mb={1}>{heading}</Typography>
        <Stack spacing={0.8}>{keys.map(key => <Box key={key} sx={{ display: 'grid', gridTemplateColumns: 'minmax(110px, .7fr) minmax(0, 1fr)', gap: 1 }}>
          <Typography color="text.secondary" fontSize={12}>{label(key)}</Typography>
          <Typography fontSize={12} whiteSpace="pre-wrap" sx={{ overflowWrap: "anywhere" }}>{text(activity[key])}</Typography>
        </Box>)}</Stack>
      </Box>)}
    </>}
  </Paper>
}
