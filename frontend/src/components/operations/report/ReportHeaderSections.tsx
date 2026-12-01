import { Box, FormControlLabel, MenuItem, Switch, TextField, Typography } from '@mui/material'
import type { OpsReport } from '../../../lib/operations'
import { WAT_LABEL, fromWatDateTimeInput, toWatDateTimeInput } from '../../../lib/time'

/**
 * The report's own header: measurements, wellbore, period and narratives.
 *
 * These are the fields that belong to the **day**, not to a line, so they keep their
 * own surface (the route's “Details” tab) and the activity workspace next to them does
 * not have to carry them. Nothing here changed meaning; the props are the same ones the
 * page already held, passed down so the page itself only loads, guards, saves and
 * submits.
 */
export function ReportHeaderSections({
  report,
  header,
  editable,
  narratives,
  narUseAi,
  narBusy,
  dirty,
  onHeader,
  onNarUseAi,
  onNarratives,
  onApplyNarratives,
}: {
  report: OpsReport
  header: Partial<OpsReport>
  editable: boolean
  narratives: {
    operation_summary?: string
    forward_plan?: string
    hse_summary?: string
    engineering_brief?: string
    ai_used?: boolean
    ai_model?: string
  } | null
  narUseAi: boolean
  narBusy: boolean
  dirty: boolean
  onHeader: (patch: Partial<OpsReport>) => void
  onNarUseAi: (value: boolean) => void
  onNarratives: () => void
  onApplyNarratives: () => void
}) {
  const h = (field: keyof OpsReport) => (field in header ? header[field] : report[field]) as string | number | null

  const num = (key: keyof OpsReport, label: string, helper?: string) => (
    <TextField
      key={key}
      size="small"
      label={label}
      helperText={helper}
      disabled={!editable}
      value={h(key) ?? ''}
      onChange={(e) => {
        const raw = e.target.value
        if (key === 'day_number' || key === 'pob_count') onHeader({ [key]: raw ? Number(raw) : null })
        else onHeader({ [key]: raw || null })
      }}
    />
  )
  const text = (key: keyof OpsReport, label: string) => (
    <TextField
      key={key}
      size="small"
      label={label}
      disabled={!editable}
      value={h(key) ?? ''}
      onChange={(e) => onHeader({ [key]: e.target.value })}
    />
  )

  return (
    <Box display="grid" gap={2} gridTemplateColumns={{ xs: 'minmax(0,1fr)', lg: 'minmax(0,3fr) minmax(0,2fr)' }}>
      <Box display="grid" gap={2}>
        <Section title="Depths (MD & TVD) & drilling performance">
          <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: 'repeat(3,minmax(0,1fr))' }} gap={1.5}>
            {num('depth_start_m', 'Starting MD (m)')}
            {num('depth_end_m', 'Closing MD (m)')}
            {num('progress_m', 'Daily progress (m)')}
            {num('tvd_start_m', 'Starting TVD (m)')}
            {num('tvd_m', 'Closing TVD (m)', report.tvd_source ? `Basis: ${report.tvd_source}` : undefined)}
            {num('bit_depth_m', 'Bit depth (m)')}
            {num('md_auth_m', 'Authorized TD MD (m)')}
            {num('rotating_hours', 'Rotating hours (h)')}
            {num('cum_rotating_hours', 'Cum. rotating hours (h)')}
            <TextField
              size="small"
              type="date"
              label="Spud date"
              slotProps={{ inputLabel: { shrink: true } }}
              disabled={!editable}
              value={h('spud_date') ?? ''}
              onChange={(e) => onHeader({ spud_date: e.target.value || null })}
            />
            {num('dfs_days', 'Days from spud (DFS)')}
            {num('est_days', 'Authorized / est. days')}
            {num('day_number', 'Day number')}
            {text('datum', 'Depth datum (e.g. RKB/RT)')}
            {num('pob_count', 'Personnel on board (POB)')}
          </Box>
        </Section>

        <Section title="Wellbore, casing, drilling fluid & BHA">
          <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: 'repeat(3,minmax(0,1fr))' }} gap={1.5}>
            {text('hole_section_text', 'Hole section')}
            {num('hole_size_in', 'Hole size (in)')}
            {num('last_casing_size_in', 'Last casing OD (in)')}
            {num('last_casing_depth_m', 'Last casing shoe MD (m)')}
            {text('mud_type', 'Mud / fluid type')}
            {num('mud_weight_ppg', 'Mud weight (ppg)')}
            {num('mud_viscosity_sec', 'Funnel viscosity (s/qt)')}
            {num('mud_pv_cp', 'Plastic viscosity PV (cP)')}
            {num('mud_yp_lbf', 'Yield point YP (lbf/100ft²)')}
          </Box>
          <Box display="grid" gap={1.5} mt={1.5}>
            <TextField
              size="small"
              label="BHA / completion string summary"
              disabled={!editable}
              value={h('bha_summary') ?? ''}
              onChange={(e) => onHeader({ bha_summary: e.target.value })}
            />
            <TextField
              size="small"
              label="Current status at report cut-off"
              disabled={!editable}
              value={h('current_status') ?? ''}
              onChange={(e) => onHeader({ current_status: e.target.value })}
            />
          </Box>
        </Section>

        <Section title={`Report metadata, period (${WAT_LABEL}) & narratives`}>
          <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1fr 1fr' }} gap={1.5}>
            {text('report_no_text', 'Report no.')}
            {text('event_code', 'Event code')}
            {text('customer', 'Operator / customer')}
            {text('project', 'Project')}
            {text('block_text', 'Block / concession')}
            {text('site', 'Site / field / well position')}
            {text('uwi', 'UWI')}
            {text('supervisor', 'Rig supervisor')}
            {text('engineer', 'Well engineer')}
            {(['period_start_at', 'period_end_at'] as const).map((key) => (
              <TextField
                key={key}
                label={key === 'period_start_at' ? `Period start (${WAT_LABEL})` : `Period end (${WAT_LABEL})`}
                type="datetime-local"
                size="small"
                slotProps={{ inputLabel: { shrink: true } }}
                disabled={!editable}
                value={toWatDateTimeInput(h(key) as string)}
                onChange={(e) => {
                  const iso = fromWatDateTimeInput(e.target.value)
                  if (iso) onHeader({ [key]: iso })
                }}
              />
            ))}
            {report.plan_checkpoints.length > 0 && (
              <TextField
                sx={{ gridColumn: '1 / -1' }}
                select
                size="small"
                label="Last completed programme activity"
                value={(header.completed_plan_item_id ?? report.completed_plan_item_id ?? '') as string}
                disabled={!editable}
                onChange={(e) => onHeader({ completed_plan_item_id: e.target.value || null })}
                helperText="Confirm a checkpoint for the schedule position when depth stays constant (casing, testing, completion work)."
              >
                <MenuItem value="">Compare at measured depth</MenuItem>
                {report.plan_checkpoints.map((c) => (
                  <MenuItem key={c.id} value={c.id}>
                    {c.description}
                  </MenuItem>
                ))}
              </TextField>
            )}
            {(
              [
                ['operation_summary', '24-hour operation summary'],
                ['forward_plan', '24-hour forecast / planned operations'],
                ['hse_summary', 'HSE & safety summary'],
                ['remarks', 'Engineer remarks'],
              ] as const
            ).map(([key, label]) => (
              <TextField
                key={key}
                sx={{ gridColumn: '1 / -1' }}
                label={label}
                multiline
                minRows={2}
                size="small"
                disabled={!editable}
                value={h(key) ?? ''}
                onChange={(e) => onHeader({ [key]: e.target.value })}
              />
            ))}
          </Box>
        </Section>
      </Box>

      <Section title="AI D&C narrative generator">
        <Typography variant="caption" color="text.secondary" display="block" mb={1}>
          Generated from this report’s saved data only. The wording is shown for review and never used in a
          calculation.
        </Typography>
        <Box display="grid" gap={1.25}>
          <FormControlLabel
            control={
              <Switch size="small" checked={narUseAi} onChange={(_, value) => onNarUseAi(value)} disabled={narBusy} />
            }
            label={<Typography fontSize={12.5}>Offline AI (Ollama)</Typography>}
          />
          <Box>
            <button
              type="button"
              onClick={onNarratives}
              disabled={narBusy || dirty}
              style={{
                border: '1px solid var(--wcp-control-border, #B9C6D8)',
                background: 'transparent',
                borderRadius: 6,
                padding: '6px 12px',
                fontSize: 12.5,
                cursor: narBusy || dirty ? 'not-allowed' : 'pointer',
              }}
            >
              {narBusy ? 'Drafting…' : 'Generate narratives'}
            </button>
          </Box>
          {dirty && (
            <Typography variant="caption" color="text.secondary">
              Save current edits first so the generator reads your latest measurements and blocks.
            </Typography>
          )}
          {narratives && (
            <Box sx={{ p: 1.25, border: '1px solid', borderColor: 'divider', borderRadius: 1.5 }}>
              <Typography variant="caption" color="text.secondary" display="block" mb={0.75}>
                {narratives.ai_used ? `Offline AI · ${narratives.ai_model}` : 'Rule-based D&C draft'}
              </Typography>
              {narratives.operation_summary && (
                <Typography variant="caption" display="block" mb={0.5}>
                  <strong>24-HR SUMMARY</strong> {narratives.operation_summary}
                </Typography>
              )}
              {narratives.forward_plan && (
                <Typography variant="caption" display="block" mb={0.5}>
                  <strong>24-HR FORECAST</strong> {narratives.forward_plan}
                </Typography>
              )}
              {narratives.hse_summary && (
                <Typography variant="caption" display="block" mb={0.5}>
                  <strong>HSE SUMMARY</strong> {narratives.hse_summary}
                </Typography>
              )}
              {editable && (
                <button
                  type="button"
                  onClick={onApplyNarratives}
                  style={{ marginTop: 8, fontSize: 12, background: 'none', border: 'none', cursor: 'pointer' }}
                >
                  Apply to draft fields
                </button>
              )}
            </Box>
          )}
        </Box>
      </Section>
    </Box>
  )
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, p: 1.75, bgcolor: 'background.paper' }}>
      <Typography fontWeight={800} fontSize={13} mb={1.25}>
        {title}
      </Typography>
      {children}
    </Box>
  )
}

export default ReportHeaderSections
