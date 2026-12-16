import { useEffect, useState } from 'react'
import { Alert, Box, Button, FormControlLabel, MenuItem, Switch, TextField, Typography } from '@mui/material'
import { ErrorMessage, useUnsavedChangesGuard } from '../../components/Common'
import { OpsShellV2 } from '../../components/operations/v2'
import { SectionCard } from '../../components/ui/SectionCard'
import { useAuth } from '../../context/AuthContext'
import { opsSettingsGet, opsSettingsPut, type OpsSettings } from '../../lib/operations'
import { WAT_LABEL } from '../../lib/time'

export default function OperationsSettings() {
  const { can } = useAuth(),
    write = can('ops-settings:update')
  const [draft, setDraft] = useState<OpsSettings | null>(null),
    [types, setTypes] = useState(''),
    [dirty, setDirty] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [notice, setNotice] = useState('')
  const reset = (s: OpsSettings) => {
    setDraft(s)
    setTypes(s.document_types.join('\n'))
    setDirty(false)
  }
  useEffect(() => {
    opsSettingsGet()
      .then(reset)
      .catch((e) => setError(e.message))
  }, [])
  const change = (patch: Partial<OpsSettings>) => {
    if (draft) {
      setDirty(true)
      setDraft({ ...draft, ...patch })
    }
  }
  const save = async () => {
    if (!draft || !write) return false
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const { id, organization_id, created_at, updated_at, ...settings } = draft
      reset(
        await opsSettingsPut({
          ...settings,
          document_types: types
            .split('\n')
            .map((s) => s.trim())
            .filter(Boolean),
        }),
      )
      setNotice('Operations settings saved.')
      return true
    } catch (e) {
      setError((e as Error).message)
      return false
    } finally {
      setBusy(false)
    }
  }
  const guard = useUnsavedChangesGuard({ when: dirty, onSave: save })
  return (
    <OpsShellV2
      eyebrow={`Well Operations · Configuration · ${WAT_LABEL}`}
      title="Operations settings"
      facts="Workspace defaults for daily report intake, verification, tour boundaries & sequence outcome rules · independent of costing"
      actions={
        write && (
          <Button variant="contained" size="small" onClick={save} disabled={!dirty || busy}>
            Save settings
          </Button>
        )
      }
    >
      {guard}
      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success">{notice}</Alert>}
      {draft && (
        <>
          <SectionCard title="Document vault">
            <Box display="grid" gap={2} gridTemplateColumns={{ xs: '1fr', md: '2fr 1fr' }}>
              <TextField
                label="Document types · one per line"
                multiline
                minRows={4}
                value={types}
                disabled={!write}
                onChange={(e) => {
                  setTypes(e.target.value)
                  setDirty(true)
                }}
                helperText="Remove a type to retire it for new uploads. Filed documents keep their original labels."
              />
              <TextField
                label="Maximum file size (MB)"
                type="number"
                value={draft.document_max_mb}
                disabled={!write}
                onChange={(e) => change({ document_max_mb: Number(e.target.value) })}
              />
            </Box>
          </SectionCard>
          <SectionCard
            title="Reporting period"
            subtitle="All timestamps across WellSenseIQ default to West Africa Time (Africa/Lagos, WAT UTC+1:00)."
          >
            <Box display="grid" gap={2} gridTemplateColumns={{ xs: '1fr', md: 'repeat(3,minmax(0,1fr))' }}>
              <TextField
                label="Operating timezone"
                value={draft.operating_timezone}
                disabled={!write}
                helperText="Default: Africa/Lagos (WAT, UTC+1:00)."
                onChange={(e) => change({ operating_timezone: e.target.value })}
              />
              <TextField
                type="number"
                label="Day boundary hour (0–23 local)"
                value={draft.day_boundary_hour}
                disabled={!write}
                onChange={(e) => change({ day_boundary_hour: Number(e.target.value) })}
              />
              <TextField
                type="number"
                label="Completeness tolerance (minutes)"
                value={draft.completeness_tolerance_minutes}
                disabled={!write}
                onChange={(e) => change({ completeness_tolerance_minutes: Number(e.target.value) })}
              />
            </Box>
          </SectionCard>
          <SectionCard title="Reporting defaults">
            <Box display="flex" flexWrap="wrap" gap={2}>
              {(
                [
                  ['tour_pattern', 'Tour pattern', ['single_24h', 'day_night_12h']],
                  ['default_depth_unit', 'Preferred source depth unit', ['m', 'ft']],
                  ['default_rop_basis', 'Preferred ROP basis', ['rotating', 'drilling']],
                ] as const
              ).map(([k, title, opts]) => (
                <TextField
                  key={k}
                  select
                  sx={{ minWidth: 170 }}
                  label={title}
                  value={draft[k]}
                  disabled={!write}
                  onChange={(e) => change({ [k]: e.target.value })}
                >
                  {opts.map((o) => (
                    <MenuItem key={o} value={o}>
                      {o}
                    </MenuItem>
                  ))}
                </TextField>
              ))}
              <TextField
                type="number"
                label="Maximum daily hours"
                value={draft.max_daily_hours}
                disabled={!write}
                slotProps={{ htmlInput: { min: 1, max: 24, step: 0.5 } }}
                helperText="1 to 24 hours per operating day. Entries crossing the day boundary split onto the next day."
                onChange={(e) => {
                  const v = Number(e.target.value)
                  if (!Number.isNaN(v)) change({ max_daily_hours: Math.min(24, Math.max(1, v)) })
                }}
              />
            </Box>
          </SectionCard>
          <SectionCard
            title="Sequence outcome"
            subtitle="What a sequence-code comparison means in this workspace. A finished activity has an outcome — lead or lag against its budget, from the finished hours only. Schedule position (where the well is against the curve) is a different number and is printed separately. Every choice here is shown beside the figure it produces, so two months are never compared across a silent change of rule."
          >
            <Box display="grid" gap={2} gridTemplateColumns={{ xs: '1fr', md: 'repeat(3,minmax(0,1fr))' }}>
              <TextField
                select
                label="Hours with no sequence code"
                value={draft.sequence_uncoded_policy}
                disabled={!write}
                onChange={(e) =>
                  change({ sequence_uncoded_policy: e.target.value as OpsSettings['sequence_uncoded_policy'] })
                }
                helperText="Unplanned Activity has no planned hours, so it can only read as lag. Excluding it flatters the month."
              >
                <MenuItem value="lag">Unplanned Activity — reads as lag</MenuItem>
                <MenuItem value="exclude">Show, but do not count against the verdict</MenuItem>
              </TextField>
              <TextField
                select
                label="Non-productive time"
                value={draft.sequence_npt_policy}
                disabled={!write}
                onChange={(e) => change({ sequence_npt_policy: e.target.value as OpsSettings['sequence_npt_policy'] })}
                helperText="Whether NPT hours count against the sequence outcome."
              >
                <MenuItem value="include">Count NPT against the outcome</MenuItem>
                <MenuItem value="exclude">Show NPT, exclude it from the outcome</MenuItem>
              </TextField>
              <TextField
                select
                label="Skipped activities"
                value={draft.sequence_skipped_credit}
                disabled={!write}
                onChange={(e) =>
                  change({ sequence_skipped_credit: e.target.value as OpsSettings['sequence_skipped_credit'] })
                }
                helperText="Skipped hours are always reported as released. This says whether they also move the outcome."
              >
                <MenuItem value="separate">Report as saved, do not net into the verdict</MenuItem>
                <MenuItem value="net">Net the saved hours into the verdict</MenuItem>
              </TextField>
              <TextField
                select
                label="Skip credit on the decision board"
                value={draft.sequence_skip_credit_default}
                disabled={!write}
                onChange={(e) =>
                  change({
                    sequence_skip_credit_default: e.target.value as OpsSettings['sequence_skip_credit_default'],
                  })
                }
                helperText="What the skip board opens on. Write-off claims nothing nobody chose; credit counts the released hours as lead. The engineer still decides, skip by skip."
              >
                <MenuItem value="separate">Write off — the board opens on write-off, credit offered beside it</MenuItem>
                <MenuItem value="net">Credit — the board opens on crediting the released hours</MenuItem>
              </TextField>
              <TextField
                type="number"
                label="Auto-close suggestion (%)"
                value={Number(draft.sequence_auto_close_tolerance_pct)}
                disabled={!write}
                onChange={(e) =>
                  change({ sequence_auto_close_tolerance_pct: String(Math.max(0, Number(e.target.value) || 0)) })
                }
                helperText="How far over plan an activity may be before closing it is suggested."
              />
            </Box>
            <Box display="grid" mt={1}>
              {(
                [
                  [
                    'sequence_auto_confirm_overrun',
                    'Finish an over-planned activity when the report accepting those hours is submitted',
                    'On by default. Submitting the report that confirms the overrun closes the activity as finished by the submission (recorded as such in the Audit Log), so the month has an outcome instead of an activity left open. A draft never closes anything.',
                  ],
                  [
                    'sequence_auto_close',
                    'Close activities automatically once they exceed the tolerance',
                    'Off by default. A plan of 100 h finished in 90 and a plan of 100 h where 100 h were burned without finishing the hole are not the same event.',
                  ],
                  [
                    'sequence_require_code_on_submit',
                    'Require a sequence code (or an Unplanned Activity reason) before submitting',
                    'The refusal names every uncoded line instead of submitting work the programme cannot account for.',
                  ],
                  [
                    'sequence_current_run_only',
                    'Only the current revision of a report votes',
                    'A superseded revision is history: it is shown, but it never moves a figure that was signed.',
                  ],
                ] as const
              ).map(([k, label, hint]) => (
                <Box key={k}>
                  <FormControlLabel
                    label={label}
                    control={
                      <Switch checked={draft[k]} disabled={!write} onChange={(e) => change({ [k]: e.target.checked })} />
                    }
                  />
                  <Typography variant="caption" color="text.secondary" display="block" sx={{ ml: 6, mb: 1 }}>
                    {hint}
                  </Typography>
                </Box>
              ))}
            </Box>
            <Box display="grid" mt={1} gridTemplateColumns={{ xs: '1fr', sm: 'minmax(0,340px)' }}>
              <TextField
                select
                label="Lag provenance beside the outcome"
                value={draft.sequence_lag_provenance}
                disabled={!write}
                onChange={(e) =>
                  change({ sequence_lag_provenance: e.target.value as OpsSettings['sequence_lag_provenance'] })
                }
                helperText={
                  draft.sequence_lag_provenance === 'shown'
                    ? 'The outcome is printed with the split that produced it: planned overrun, slow progress (SP), NPT and UPA. The buckets label the lag and never add to it.'
                    : 'Only the outcome is printed. The buckets are still computed and exported, so nothing is lost — the screen just says less.'
                }
              >
                <MenuItem value="shown">Shown — print the split with the outcome</MenuItem>
                <MenuItem value="hidden">Hidden — print the outcome alone</MenuItem>
              </TextField>
            </Box>
          </SectionCard>
          <SectionCard title="Submission checks">
            <Box display="grid">
              {(
                [
                  ['require_operations', 'Require an Operations code for NPT and UPA time'],
                  ['require_npt_agency', 'Require a responsible agency or vendor for NPT and UPA'],
                  ['require_npt_reason', 'Require a reason for NPT and UPA'],
                ] as const
              ).map(([k, l]) => (
                <FormControlLabel
                  key={k}
                  label={l}
                  control={
                    <Switch checked={draft[k]} disabled={!write} onChange={(e) => change({ [k]: e.target.checked })} />
                  }
                />
              ))}
            </Box>
          </SectionCard>
        </>
      )}
    </OpsShellV2>
  )
}
