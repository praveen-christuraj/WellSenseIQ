import { useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert,
  Autocomplete,
  Box,
  Button,
  Checkbox,
  Divider,
  FormControlLabel,
  MenuItem,
  Radio,
  RadioGroup,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import {
  closeSequence,
  reopenSequence,
  opsSettingsGet,
  setSequenceState,
  type OpsBlock,
  type OpsReference,
  type OpsReportTimelineCodes,
  type OpsSkipDisposition,
} from '../../../lib/operations'
import { useAuth } from '../../../context/AuthContext'
import { DISPOSITION_EFFECTS, DISPOSITION_LABELS, hours, signed, STATE_LABELS } from './sequenceBudget'
import { lineHours } from './ActivityGrid'
import { formatWatInterval } from '../../../lib/time'
import { SequenceBudgetGauge } from '../v2'
import { ActivityAttribution, type OperationsPathLookup } from '../ActivityAttribution'

/**
 * The inspector rail — everything one line is, beside the grid rather than over it.
 *
 * The block used to be a modal of ~60 controls opened on top of another dialog. Its
 * 25 editable fields are all still here (Appendix C of the rework plan accounts for
 * every one): **13 visible** in seven field pairs, **10 one disclosure below** them
 * under *More fields*, and **2 in the grid** as the inline time popover. Nothing was
 * dropped and nothing was promoted into a second dialog.
 *
 * The rail also carries the two programme facts a line owns:
 *
 * * **after this line** — the sequence's hours including this line's own hours, so a
 *   person can see what assigning it would leave without doing arithmetic;
 * * **the code's outcome, once** — the verdict belongs to the code, never to each of
 *   its lines, and it replaces the rail's content rather than opening a second
 *   scrollbar (see ``InspectorMode``).
 */

export type InspectorMode = 'line' | 'hours' | 'skip' | 'close'

type Patch = Partial<OpsBlock>

function sourceLabel(block: OpsBlock): string {
  const raw = block.source_bbox?.trim() ?? ''
  if (!raw) return block.source_page ? `page ${block.source_page}` : 'manual entry'
  if (/^-?\d+(?:\.\d+)?[,;\s]+-?\d+(?:\.\d+)?[,;\s]+-?\d+(?:\.\d+)?[,;\s]+-?\d+(?:\.\d+)?$/.test(raw)) {
    return `PDF page ${block.source_page || '—'} · source row highlighted`
  }
  return raw
}

function Pair({ children }: { children: React.ReactNode }) {
  return (
    <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: '1fr 1fr' }} gap={1}>
      {children}
    </Box>
  )
}

export function RowInspector({
  block,
  blocks,
  mode,
  editable,
  dirty,
  reportConfirmed,
  reference,
  codes,
  scope,
  attribution,
  savedPlacement,
  onPatch,
  onMode,
  onClose,
  onAction,
}: {
  block: OpsBlock | null
  /** Every line of the report, for the skip form's line selection. */
  blocks: OpsBlock[]
  mode: InspectorMode
  editable: boolean
  dirty: boolean
  reportConfirmed: boolean
  reference: OpsReference | null
  codes: OpsReportTimelineCodes | null
  scope: string
  attribution: OperationsPathLookup
  savedPlacement?: OpsBlock
  onPatch: (patch: Patch) => void
  onMode: (mode: InspectorMode) => void
  onClose: () => void
  /** Called with the server's own summary after a skip or a close. */
  onAction: (message: string) => void
}) {
  const [more, setMore] = useState(false)
  const [reopenError, setReopenError] = useState('')
  const [reopening, setReopening] = useState(false)
  // Every hook runs before the empty state, or the rail would violate the rules of
  // hooks the first time a line is closed.
  const code = useMemo(
    () =>
      block?.timeline_plan_item_id
        ? (codes?.codes ?? []).find((c) => c.item_id === block.timeline_plan_item_id)
        : undefined,
    [block?.timeline_plan_item_id, codes],
  )
  if (!block) {
    return (
      <Box p={2}>
        <Typography variant="body2" color="text.secondary">
          Select a line in the grid to inspect it. Every field and every action lives here, so nothing has to be
          found inside a dialog.
        </Typography>
      </Box>
    )
  }
  const own = lineHours(block)
  const effectiveState = code?.inclusive_state ?? code?.state
  // The picker ledger is confirmed-only. Add this draft's lines once for the
  // inspector preview; submitted lines are already included in the ledger.
  const draftLines = !reportConfirmed && code ? blocks.filter(b => b.timeline_plan_item_id === code.item_id && b.timeline_split_state !== 'split') : []
  const draftHours = draftLines.reduce((sum, b) => sum + (lineHours(b) ?? 0), 0)
  const draftSlow = draftLines.reduce((sum, b) => sum + Number(b.slow_progress_hours ?? 0), 0)
  const after = code?.left_hours != null ? Number(code.left_hours) - draftHours : null
  const subPhases = (reference?.sub_phases ?? []).filter(
    (sp) => !block.phase_id || sp.phase_id === block.phase_id,
  )

  const label = { fontSize: 11.5, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--ops-text-muted)', mb: 0.75 } as const
  const iv = formatWatInterval(block.started_at, block.ended_at, block.duration_minutes)

  return (
    <Stack spacing={1.5} sx={{ p: 2 }}>
      {/* --------------------------------------------------------------- header */}
      <Box display="flex" alignItems="flex-start" gap={1} sx={{ pb: 1.25, borderBottom: '1px solid var(--ops-border)' }}>
        <Box minWidth={0} flex={1}>
          <Typography fontWeight={800} fontSize={14.5} color="var(--ops-text)" noWrap>
            Line {String(block.sequence_no).padStart(2, '0')} · {block.activity_label || block.operation_name || 'Activity'}
          </Typography>
          <Typography className="ops2-mono" sx={{ fontSize: 12.5, color: iv.crossesMidnight ? 'var(--ops-amber)' : 'var(--ops-text-secondary)', mt: 0.35 }}>
            {iv.fullLabel} · {((block.duration_minutes ?? 0) / 60).toFixed(3)} h
          </Typography>
          <Typography sx={{ fontSize: 12, color: 'var(--ops-text-muted)', mt: 0.2 }}>
            {block.phase_label || 'Unphased'}
            {block.timeline_split_state === 'split' ? ' · split between codes' : ''}
            {block.split_group_id && block.split_part && block.split_count
              ? ` · boundary split ${block.split_part}/${block.split_count}`
              : ''}
          </Typography>
        </Box>
        <Button size="small" onClick={onClose} aria-label="Close the inspector">
          Done
        </Button>
      </Box>

      {mode !== 'line' && (
        <Button size="small" onClick={() => onMode('line')} sx={{ alignSelf: 'flex-start' }}>
          ← Back to the line
        </Button>
      )}

      {mode === 'hours' && <HoursReview block={block} />}
      {mode === 'skip' && (
        <SkipPanel
          blocks={blocks}
          code={code}
          codes={codes}
          editable={editable}
          onClosePanel={() => onMode('line')}
          onAction={onAction}
        />
      )}
      {mode === 'close' && (
        <ClosePanel
          key={code?.item_id}
          completion={scope === 'completion'}
          planId={codes?.plan_version_id ?? ''}
          code={code}
          editable={editable}
          onClosePanel={() => onMode('line')}
          onAction={onAction}
        />
      )}

      {mode === 'line' && (
        <>
          {/* ---------------------------------------------- 1. classification */}
          <Box>
            <Typography sx={label}>CLASSIFICATION</Typography>
            <Pair>
              <TextField
                select
                size="small"
                label="Activity"
                disabled={!editable}
                value={block.activity_id ?? ''}
                helperText={block.activity_type ? `Activity type: ${block.activity_type}` : undefined}
                onChange={(e) => {
                  const nextAct = e.target.value || null
                  const chosen = reference?.activities.find((c) => c.id === nextAct)
                  const nextType = chosen?.activity_type
                  // Explicitly choosing the Activity makes this a reviewed edit,
                  // so the backend enforces that an NPT/UPA cause is present on save.
                  const patch: Patch = { activity_id: nextAct, review_state: 'edited' } as Patch
                  if (nextType) {
                    Object.assign(patch, {
                      classification: nextType,
                      activity_type: nextType,
                      classification_source: 'reviewer',
                      is_productive: nextType !== 'NPT',
                      allocation: nextType === 'Planned' ? 'PT' : nextType,
                    })
                  }
                  onPatch(patch)
                }}
              >
                <MenuItem value="">Not assigned</MenuItem>
                {reference?.activities.map((c) => (
                  <MenuItem key={c.id} value={c.id}>
                    {c.label}
                    {c.activity_type && c.activity_type !== 'Planned' ? ` · ${c.activity_type}` : ''}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                select
                size="small"
                label="Allocation"
                disabled={!editable}
                value={block.allocation}
                helperText="Slow progress is recorded under Programme as part of productive time."
                onChange={(e) =>
                  onPatch({
                    allocation: e.target.value as OpsBlock['allocation'],
                    is_productive: e.target.value === 'NPT' ? false : block.is_productive,
                  } as Patch)
                }
              >
                {(block.allocation === 'SP' ? ['PT', 'NPT', 'UPA', 'SP'] : ['PT', 'NPT', 'UPA']).map((c) => (
                  <MenuItem key={c} value={c}>
                    {c}
                  </MenuItem>
                ))}
              </TextField>
            </Pair>
          </Box>

          {scope === 'completion' && code?.progress_target && (
            <TextField fullWidth size="small" type="number" disabled={!editable}
              label={code.progress_unit === 'milestone %' ? 'Verified milestone (%)' : `Cumulative ${code.progress_unit}`}
              value={block.progress_reading ?? ''}
              slotProps={{ htmlInput: { min: 0, max: Number(code.progress_target), step: 0.001 } }}
              helperText={`Total achieved by line end for sequence ${code.sequence_no} across all reports. Target ${Number(code.progress_target)} ${code.progress_unit}. Leave blank if unmeasured.`}
              onChange={e => onPatch({ progress_reading: e.target.value || null })} />
          )}
          {/* ------------------------------------------ 2. placement */}
          <Box>
            <Typography sx={label}>PLACEMENT</Typography>
            {scope === 'drilling' && <Box mb={1}>
              <ActivityAttribution value={block} startedAt={block.started_at} lookup={attribution} editable={editable}
                saved={savedPlacement ?? { path_id: null, section_instance_id: null, hole_section_id: null }}
                sectionLabels={new Map(reference?.hole_sections.map(section => [section.id, section.label]))} onChange={onPatch} />
            </Box>}
            <Pair>
              <TextField
                select
                size="small"
                label="Hole section"
                disabled={!editable || Boolean(block.section_instance_id)}
                value={block.hole_section_id ?? ''}
                helperText={block.section_instance_id ? 'Set by the saved or selected occurrence.' : undefined}
                onChange={(e) => onPatch({ hole_section_id: e.target.value || null } as Patch)}
              >
                <MenuItem value="">Not assigned</MenuItem>
                {block.hole_section_id && !reference?.hole_sections.some(s => s.id === block.hole_section_id) && (
                  <MenuItem value={block.hole_section_id} disabled>{block.hole_section_label || block.hole_section_id}</MenuItem>
                )}
                {reference?.hole_sections.map((c) => (
                  <MenuItem key={c.id} value={c.id}>
                    {c.label}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                select
                size="small"
                label="Phase"
                disabled={!editable}
                value={block.phase_id ?? ''}
                onChange={(e) => {
                  const nextPhase = e.target.value || null
                  // A sub-phase belongs to a phase, so a phase change clears one that
                  // no longer belongs to the new phase.
                  const keep =
                    nextPhase &&
                    (reference?.sub_phases ?? []).some((sp) => sp.id === block.sub_phase_id && sp.phase_id === nextPhase)
                  onPatch({ phase_id: nextPhase, sub_phase_id: keep ? block.sub_phase_id : null } as Patch)
                }}
              >
                <MenuItem value="">Not assigned</MenuItem>
                {reference?.phases.map((c) => (
                  <MenuItem key={c.id} value={c.id}>
                    {c.label}
                  </MenuItem>
                ))}
              </TextField>
            </Pair>
          </Box>

          {/* ------------------------------------ 3. sub-phase and cause */}
          <Box>
            <Typography sx={label}>DETAIL</Typography>
            <Pair>
              <TextField
                select
                size="small"
                label="Sub-phase"
                disabled={!editable || !block.phase_id}
                value={block.sub_phase_id ?? ''}
                helperText={block.phase_id ? undefined : 'Select a phase first.'}
                onChange={(e) => onPatch({ sub_phase_id: e.target.value || null } as Patch)}
              >
                <MenuItem value="">Not assigned</MenuItem>
                {subPhases.map((sp) => (
                  <MenuItem key={sp.id} value={sp.id}>
                    {sp.sub_phase_code} — {sp.sub_phase_name}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                select
                size="small"
                label="Cause"
                disabled={!editable}
                value={block.cause_code}
                required={
                  block.classification === 'NPT' ||
                  block.classification === 'UPA' ||
                  block.allocation === 'NPT' ||
                  block.allocation === 'UPA'
                }
                helperText={
                  block.classification === 'NPT' || block.allocation === 'NPT'
                    ? 'Required for NPT time.'
                    : block.classification === 'UPA' || block.allocation === 'UPA'
                      ? 'Required for UPA time.'
                      : 'Not needed for planned time.'
                }
                onChange={(e) => onPatch({ cause_code: e.target.value } as Patch)}
              >
                <MenuItem value="">Not assigned</MenuItem>
                {reference?.causes.map((c) => (
                  <MenuItem key={c.id} value={c.cause_code}>
                    {c.cause_name} ({c.cause_code})
                  </MenuItem>
                ))}
              </TextField>
            </Pair>
          </Box>

          {/* --------------------------------------------- 4. responsibility */}
          <Box>
            <Typography sx={label}>RESPONSIBILITY</Typography>
            <Pair>
              <TextField
                select
                size="small"
                label="Agency / service vendor"
                disabled={!editable}
                value={block.vendor_id ?? ''}
                onChange={(e) => {
                  const vendor = reference?.vendors.find((v) => v.id === e.target.value)
                  onPatch({
                    vendor_id: vendor?.id ?? null,
                    responsible_party: vendor?.vendor_name ?? block.responsible_party,
                    responsible_agency_id: null,
                  } as Patch)
                }}
              >
                <MenuItem value="">Custom / not linked</MenuItem>
                {reference?.vendors.map((v) => (
                  <MenuItem key={v.id} value={v.id}>
                    {v.vendor_name} ({v.vendor_code})
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                select
                size="small"
                label="Responsible agency label"
                disabled={!editable}
                value={block.responsible_agency_id ?? ''}
                helperText="Independent of the vendor above."
                onChange={(e) => {
                  const agency = reference?.agencies.find((a) => a.id === e.target.value)
                  onPatch({
                    responsible_agency_id: agency?.id ?? null,
                    responsible_party: agency?.agency_name ?? block.responsible_party,
                  } as Patch)
                }}
              >
                <MenuItem value="">Not assigned</MenuItem>
                {reference?.agencies.map((a) => (
                  <MenuItem key={a.id} value={a.id}>
                    {a.agency_name} ({a.agency_code})
                  </MenuItem>
                ))}
              </TextField>
            </Pair>
          </Box>

          {/* -------------------------------------- 5. progress (MD) combined */}
          <Box>
            <Typography sx={label}>PROGRESS</Typography>
            <Pair>
              <TextField
                size="small"
                label="From MD (m)"
                disabled={!editable}
                value={block.depth_from_m ?? ''}
                onChange={(e) => onPatch({ depth_from_m: e.target.value || null } as Patch)}
                helperText={block.depth_to_m ? `to ${block.depth_to_m} m` : undefined}
              />
              <TextField
                size="small"
                label="To MD (m)"
                disabled={!editable}
                value={block.depth_to_m ?? ''}
                onChange={(e) => onPatch({ depth_to_m: e.target.value || null } as Patch)}
              />
            </Pair>
          </Box>

          {/* ------------------------------- 6. hours: rotating and ROP */}
          <Box>
            <Typography sx={label}>HOURS</Typography>
            <Pair>
              <TextField
                size="small"
                label="Rotating hours (h)"
                disabled={!editable}
                value={block.rotating_hours ?? ''}
                onChange={(e) => onPatch({ rotating_hours: e.target.value || null } as Patch)}
              />
              <TextField
                size="small"
                label="ROP (m/h)"
                disabled={!editable || scope === 'completion'}
                value={scope === 'completion' ? 'N/A' : (block.rop_m_per_hr ?? '')}
                onChange={(e) => onPatch({ rop_m_per_hr: e.target.value || null } as Patch)}
              />
            </Pair>
          </Box>

          {/* --------------------------------------- 7. the programme section */}
          <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, p: 1.25 }}>
            <Typography sx={label}>PROGRAMME</Typography>
            <Stack spacing={0.75}>
              <TextField
                select
                size="small"
                label="Sequence code"
                disabled={!editable}
                value={block.timeline_plan_item_id ?? ''}
                onChange={(e) => {
                  const item = (codes?.codes ?? []).find((c) => c.item_id === e.target.value)
                  onPatch({
                    timeline_plan_item_id: item?.item_id ?? null,
                    timeline_code: item ? String(item.sequence_no) : null,
                    timeline_plan_step_no: item?.sequence_no ?? null,
                  } as Patch)
                }}
              >
                <MenuItem value="">Unplanned activity (reads as lag)</MenuItem>
                {(codes?.codes ?? []).map((c) => (
                  <MenuItem key={c.item_id} value={c.item_id} disabled={c.state === 'skipped'}>
                    {c.sequence_no} — {c.description}
                    {c.left_hours !== null ? ` · ${hours(c.left_hours)} h left` : ''}
                    {c.state === 'skipped' ? ' · skipped' : c.state === 'complete' ? ' · finished' : ''}
                  </MenuItem>
                ))}
              </TextField>
              <TextField
                size="small"
                type="number"
                label="Slow progress (hours)"
                value={block.slow_progress_hours ?? ''}
                disabled={!editable || !code || effectiveState === 'complete' || effectiveState === 'skipped' || block.timeline_split_state === 'split' || block.allocation !== 'PT' || !block.is_productive}
                error={Number(block.slow_progress_hours ?? 0) < 0 || (own !== null && Number(block.slow_progress_hours ?? 0) > Number(own.toFixed(3)))}
                slotProps={{ htmlInput: { min: 0, max: own == null ? undefined : Number(own.toFixed(3)), step: '0.001' } }}
                helperText={effectiveState === 'complete' || effectiveState === 'skipped' ? 'Reopen the activity to change slow progress.' : block.timeline_split_state === 'split' ? 'Not available on split lines.' : `Label-only subset of this line’s PT hours, not extra time and not deducted from plan (max ${hours(own)} h). Stored in whole minutes; save the draft to apply.`}
                onChange={(e) => onPatch({ slow_progress_hours: e.target.value || '0' })}
              />
              {code && effectiveState === 'complete' && editable && codes?.plan_version_id && <Button size="small" disabled={reopening || dirty} title={dirty ? "Save your draft before reopening." : undefined} onClick={async () => {
                const note = window.prompt('Enter a reason to reopen this activity:')
                if (!note?.trim()) return
                setReopening(true); setReopenError('')
                try { const result = await reopenSequence(codes.plan_version_id!, code.item_id, note.trim()); onAction(result.summary) }
                catch (error) { setReopenError((error as Error).message) }
                finally { setReopening(false) }
              }}>Reopen activity</Button>}
              {reopenError && <Alert severity="error">{reopenError}</Alert>}
              <Pair>
                <Box>
                  <Typography variant="caption" color="text.secondary" display="block">
                    This line
                  </Typography>
                  <Typography fontSize={13} fontWeight={700}>
                    {hours(own)} h
                  </Typography>
                </Box>
                <Box>
                  <Typography variant="caption" color="text.secondary" display="block">
                    {draftLines.length > 1 ? 'After this report' : 'After this line'}
                  </Typography>
                  <Typography
                    fontSize={13}
                    fontWeight={700}
                    color={after !== null && after < 0 ? 'warning.main' : 'text.primary'}
                  >
                    {code ? `${hours(after)} h left on seq ${code.sequence_no}` : '—'}
                  </Typography>
                </Box>
              </Pair>
              {code && (
                <>
                  <SequenceBudgetGauge
                    plannedHours={code.planned_hours !== null ? Number(code.planned_hours) : null}
                    loggedHours={code.actual_hours != null || draftHours ? Number(code.actual_hours ?? 0) + draftHours : null}
                    leftBefore={code.left_hours != null ? Number(code.left_hours) : null}
                    leftAfter={after}
                    overrunHours={code.overrun_hours ? Number(code.overrun_hours) : null}
                    slowProgressHours={code.slow_progress_hours || draftSlow ? Number(code.slow_progress_hours ?? 0) + draftSlow : null}
                    skipped={effectiveState === 'skipped'}
                    closed={effectiveState === 'complete'}
                  />
                  <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }}>
                    Status: <strong>{STATE_LABELS[effectiveState ?? code.state]}</strong>
                    {code.auto_confirmed ? ' · closed on submission' : ''}
                  </Typography>
                  {effectiveState === 'complete' && (
                    <Alert severity="success" sx={{ py: 0.35 }}>
                      Sequence outcome {signed(code.left_hours)} h — printed once for the whole code, not per line.
                    </Alert>
                  )}
                </>
              )}
              {!codes?.plan_version_id && (
                <Typography variant="caption" color="text.secondary">
                  No baseline programme is active for this well and scope, so no code can be compared.
                </Typography>
              )}
              <Stack direction="row" gap={1} flexWrap="wrap">
                <Button size="small" onClick={() => onMode('hours')} disabled={!block.timeline_plan_item_id}>
                  Sequence figures
                </Button>
                {/* Skip and close decisions belong where the day is reviewed (G11),
                    and they open in this rail — never as a second dialog. */}
                <Button
                  size="small"
                  onClick={() => onMode('skip')}
                  disabled={!codes?.plan_version_id || code?.state === 'skipped'}
                >
                  Skip this activity…
                </Button>
                <Button
                  size="small"
                  onClick={() => onMode('close')}
                  disabled={!codes?.plan_version_id || code?.state === 'complete' || code?.state === 'skipped'}
                >
                  Finish this activity…
                </Button>
              </Stack>
            </Stack>
          </Box>

          {/* ------------------------------------------------------- more fields */}
          <Button size="small" onClick={() => setMore(!more)} aria-expanded={more} sx={{ alignSelf: 'flex-start' }}>
            {more ? 'Fewer fields' : `More fields (${10})`}
          </Button>
          {more && (
            <Stack spacing={1.25}>
              <Pair>
                <TextField
                  select
                  size="small"
                  label="Operations"
                  disabled={!editable}
                  value={block.operation_id ?? ''}
                  onChange={(e) => onPatch({ operation_id: e.target.value || null } as Patch)}
                >
                  <MenuItem value="">Not assigned</MenuItem>
                  {reference?.operations.map((c) => (
                    <MenuItem key={c.id} value={c.id}>
                      {c.operation_name} ({c.operation_code})
                    </MenuItem>
                  ))}
                </TextField>
                <Autocomplete
                  freeSolo
                  disabled={!editable}
                  options={(reference?.phases ?? []).map((c) => c.code)}
                  value={block.phase_raw}
                  onInputChange={(_, value) => onPatch({ phase_raw: value } as Patch)}
                  renderInput={(params) => <TextField {...params} size="small" label="Printed phase token" />}
                />
              </Pair>
              <FormControlLabel
                label="Productive time"
                control={
                  <Checkbox
                    disabled={!editable || block.classification === 'NPT' || block.allocation === 'NPT'}
                    checked={block.is_productive}
                    onChange={(e) => onPatch({ is_productive: e.target.checked } as Patch)}
                  />
                }
              />
              <TextField
                size="small"
                label="NPT / delay reason"
                disabled={!editable}
                value={block.reason}
                onChange={(e) => onPatch({ reason: e.target.value } as Patch)}
              />
              <TextField
                size="small"
                label="Activity narrative"
                multiline
                minRows={2}
                disabled={!editable}
                value={block.narrative}
                onChange={(e) => onPatch({ narrative: e.target.value } as Patch)}
              />
              <Pair>
                <TextField
                  size="small"
                  label="From TVD (m)"
                  disabled={!editable}
                  value={block.tvd_from_m ?? ''}
                  onChange={(e) => onPatch({ tvd_from_m: e.target.value || null } as Patch)}
                />
                <TextField
                  size="small"
                  label="To TVD (m)"
                  disabled={!editable}
                  value={block.tvd_to_m ?? ''}
                  onChange={(e) => onPatch({ tvd_to_m: e.target.value || null } as Patch)}
                />
              </Pair>
              <Pair>
                <TextField
                  size="small"
                  label="Bit depth (m)"
                  disabled={!editable}
                  value={block.bit_depth_m ?? ''}
                  onChange={(e) => onPatch({ bit_depth_m: e.target.value || null } as Patch)}
                />
                <TextField
                  size="small"
                  label="Mud weight (ppg)"
                  disabled={!editable}
                  value={block.mud_weight_ppg ?? ''}
                  onChange={(e) => onPatch({ mud_weight_ppg: e.target.value || null } as Patch)}
                />
              </Pair>
              <TextField
                size="small"
                label="Footage (m)"
                disabled={!editable}
                value={block.footage_m ?? ''}
                onChange={(e) => onPatch({ footage_m: e.target.value || null } as Patch)}
              />
              <Divider />
              <Typography variant="caption" color="text.secondary" display="block">
                Printed codes:{' '}
                {[
                  block.source_activity_label,
                  block.source_phase_label,
                  block.source_operation_label,
                  block.source_mark_label,
                  block.source_cause_label,
                ]
                  .filter(Boolean)
                  .join(' · ') || 'none recorded'}
              </Typography>
              <Typography variant="caption" color="text.secondary" display="block">
                Source: {sourceLabel(block)} · Evidence:{' '}
                {block.classification_evidence || block.classification_source} · Confidence{' '}
                {Number(block.confidence || 0).toFixed(3)}
              </Typography>
              <Typography variant="caption" color="text.secondary" display="block">
                Review note: {block.timeline_note || '—'}
              </Typography>
              <Button
                size="small"
                disabled={!editable}
                onClick={() =>
                  onPatch({
                    timeline_actual_hours:
                      (block as unknown as { timeline_system_actual_hours?: string | null })
                        .timeline_system_actual_hours ?? null,
                    timeline_actual_edited: false,
                  } as Patch)
                }
                sx={{ alignSelf: 'flex-start' }}
              >
                Restore logged hours
              </Button>
            </Stack>
          )}
          <Typography variant="caption" color="text.secondary">
            Changes are held in the draft until you save. Times are edited on the grid’s Time cell.
          </Typography>
        </>
      )}
    </Stack>
  )
}

/** The code's figures, read from the server — no local sums in a verdict. */
function HoursReview({ block }: { block: OpsBlock }) {
  const own = lineHours(block)
  return (
    <Stack spacing={1}>
      <Typography variant="body2">
        This line contributes <strong>{hours(own)} h</strong> to the sequence it logs. The sequence’s outcome —
        planned minus every logged hour — is shown in the programme register and the reports strip, once per
        code; it is never repeated on each of the code’s lines.
      </Typography>
      {block.timeline_basis && (
        <Typography variant="caption" color="text.secondary">
          Basis: {block.timeline_basis}
        </Typography>
      )}
      <Typography variant="caption" color="text.secondary">
        To correct this line’s hours, use the programme register or the hours review on the day; the correction is
        stored on the activity so every later day follows it.
      </Typography>
    </Stack>
  )
}

/**
 * Skip, with its three meanings (§3.4) — **in the rail**, replacing its content.
 *
 * "Skipped" is not one thing. The form prints each disposition's arithmetic before the
 * write so a person chooses the meaning, not the word:
 *
 * * *not needed* releases the plan and requires that nothing was logged to it;
 * * *done inside another sequence* releases the plan and re-codes the chosen lines to
 *   the sequence that did the work;
 * * *time still counts* releases the plan and leaves the chosen lines unplanned, so
 *   their hours read as lag.
 */
function SkipPanel({
  blocks,
  code,
  codes,
  editable,
  onClosePanel,
  onAction,
}: {
  blocks: OpsBlock[]
  code: { item_id: string; sequence_no: number; description: string; state: string; planned_hours: string | null } | undefined
  codes: OpsReportTimelineCodes | null
  editable: boolean
  onClosePanel: () => void
  onAction: (message: string) => void
}) {
  const { can } = useAuth()
  const [disposition, setDisposition] = useState<OpsSkipDisposition>('not_needed')
  const [relief, setRelief] = useState('')
  const [reason, setReason] = useState('')
  // D5/H3: option A carries the credit vs write-off decision on the form itself.
  // The workspace switch only decides where the board starts; the choice is the
  // engineer's and is recorded as their decision, never as a policy side effect.
  const [credit, setCredit] = useState(false)
  const creditTouched = useRef(false)
  useEffect(() => {
    let on = true
    opsSettingsGet()
      .then((s) => {
        if (on && !creditTouched.current && s.sequence_skip_credit_default === 'net') setCredit(true)
      })
      .catch(() => undefined)
    return () => {
      on = false
    }
  }, [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const itemId = code?.item_id ?? ''
  const codedLines = itemId ? blocks.filter((b) => b.timeline_plan_item_id === itemId) : []
  // The pre-ticked set is the code's lines *on this report*; it is seeded once, so a
  // tick a person clears is never silently restored.
  const [chosenLines, setChosenLines] = useState<string[]>(() => codedLines.map((b) => b.id))
  if (!code) {
    return (
      <Alert severity="info">
        This line is not coded to a programme activity, so there is nothing to skip. Assign it to a sequence first —
        the assignment picker shows the budget it would spend.
      </Alert>
    )
  }
  const planned = Number(code.planned_hours ?? 0)
  const lineHoursTotal = codedLines.reduce(
    (sum, b) => sum + (b.timeline_actual_hours ? Number(b.timeline_actual_hours) : (b.duration_minutes ?? 0) / 60),
    0,
  )
  const receivers = (codes?.codes ?? []).filter((c) => c.item_id !== itemId && c.state !== 'skipped')
  const toggle = (id: string) =>
    setChosenLines((current) => (current.includes(id) ? current.filter((x) => x !== id) : [...current, id]))

  const run = async () => {
    setBusy(true)
    setError('')
    try {
      if (reason.trim().length < 3) {
        setError('Say why this activity is skipped. It is kept with the activity and the Audit Log.')
        return
      }
      if (disposition === 'completed_elsewhere' && !relief) {
        setError('Name the sequence the work was actually done under — its hours are moved there.')
        return
      }
      const result = await setSequenceState(codes?.plan_version_id ?? '', itemId, {
        state: 'skipped',
        reason: reason.trim(),
        disposition,
        relief_item_id: disposition === 'completed_elsewhere' ? relief : null,
        block_ids: disposition === 'not_needed' ? [] : chosenLines,
        ...(disposition === 'not_needed' ? { credit } : {}),
      })
      onAction(result.summary)
      onClosePanel()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Stack spacing={1.25}>
      {!can('ops-plan:update') && <Alert severity="info">Skipping an activity requires programme edit access.</Alert>}
      <Typography fontWeight={700} fontSize={13}>
        Skip sequence {code.sequence_no}
      </Typography>
      <Typography variant="caption" color="text.secondary">
        {code.description} · {hours(code.planned_hours)} h planned · {codedLines.length} line(s) on this report
        {codedLines.length ? ` (${lineHoursTotal.toFixed(3)} h)` : ''}
      </Typography>
      <RadioGroup
        value={disposition}
        onChange={(e) => setDisposition(e.target.value as OpsSkipDisposition)}
      >
        {(Object.keys(DISPOSITION_LABELS) as OpsSkipDisposition[]).map((key) => (
          <Box key={key} sx={{ border: '1px solid', borderColor: disposition === key ? 'primary.main' : 'divider', borderRadius: 1.5, p: 1, mb: 0.75 }}>
            <FormControlLabel
              value={key}
              control={<Radio size="small" />}
              disabled={key === 'not_needed' ? codedLines.length > 0 : !can('ops-report:update')}
              label={<Typography fontSize={12.5} fontWeight={700}>{DISPOSITION_LABELS[key]}</Typography>}
            />
            <Typography variant="caption" color="text.secondary" display="block" sx={{ pl: 4 }}>
              {DISPOSITION_EFFECTS[key]}
            </Typography>
            <Typography variant="caption" display="block" sx={{ pl: 4, mt: 0.5 }} color="text.secondary">
              {key === 'not_needed'
                ? codedLines.length
                  ? 'Not available: this activity already has hours logged against it.'
                  : `Releases ${hours(code.planned_hours)} h; every later activity moves ${(planned / 24).toFixed(3)} d earlier on the effective curve.`
                : key === 'completed_elsewhere'
                  ? `Releases ${hours(code.planned_hours)} h and moves ${lineHoursTotal.toFixed(3)} h onto the sequence you name.`
                  : `Releases ${hours(code.planned_hours)} h; ${lineHoursTotal.toFixed(3)} h stay on record as unplanned — a lag of ${(lineHoursTotal / 24).toFixed(3)} d.`}
            </Typography>
          </Box>
        ))}
      </RadioGroup>
      {disposition === 'not_needed' && (
        <Box>
          <Typography sx={{ fontSize: 11.5, fontWeight: 700, letterSpacing: '0.07em', textTransform: 'uppercase', color: 'var(--ops-text-muted)' }} mb={0.5}>
            What happens to the outcome
          </Typography>
          {[
            {
              value: false,
              title: 'Write off the release',
              body: `The ${hours(code.planned_hours)} h leave the plan and the curve moves ${(Number(code.planned_hours ?? 0) / 24).toFixed(3)} d earlier; the outcome is unchanged.`,
            },
            {
              value: true,
              title: 'Credit the release to the outcome',
              body: `The outcome rises by ${hours(code.planned_hours)} h = ${(Number(code.planned_hours ?? 0) / 24).toFixed(3)} d, recorded as your decision in the Audit Log.`,
            },
          ].map((option) => (
            <Box
              key={option.title}
              role="radio"
              aria-checked={credit === option.value}
              tabIndex={0}
              onClick={() => { creditTouched.current = true; setCredit(option.value) }}
              onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); creditTouched.current = true; setCredit(option.value) } }}
              sx={{
                border: '1px solid',
                borderColor: credit === option.value ? 'primary.main' : 'divider',
                borderRadius: 1.5,
                p: 1,
                mb: 0.75,
                cursor: 'pointer',
                '&:focus-visible': { outline: '2px solid', outlineColor: 'primary.main' },
              }}
            >
              <Typography fontSize={12} fontWeight={700}>
                {option.title}
                {option.value === credit && <Box component="span" sx={{ ml: 0.75, color: 'primary.main' }}>●</Box>}
              </Typography>
              <Typography variant="caption" color="text.secondary" display="block">
                {option.body}
              </Typography>
            </Box>
          ))}
        </Box>
      )}
      {disposition === 'completed_elsewhere' && (
        <TextField
          select
          size="small"
          label="Done under sequence"
          value={relief}
          onChange={(e) => setRelief(e.target.value)}
          helperText="Its logged hours rise by the moved lines; it may go over plan from a legal transfer."
        >
          <MenuItem value="">Choose the sequence that did the work…</MenuItem>
          {receivers.map((c) => (
            <MenuItem key={c.item_id} value={c.item_id}>
              {c.sequence_no} — {c.description} · {hours(c.left_hours)} h left
              {c.left_hours !== null && c.left_hours !== undefined && Number(c.left_hours) < 0
                ? ' (over plan)'
                : ''}
            </MenuItem>
          ))}
        </TextField>
      )}
      {disposition !== 'not_needed' && codedLines.length > 0 && (
        <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, p: 1 }}>
          <Typography variant="caption" fontWeight={700} display="block" mb={0.5}>
            Lines that {disposition === 'completed_elsewhere' ? 'move to the receiving sequence' : 'become unplanned'}
          </Typography>
          {codedLines.map((line) => (
            <FormControlLabel
              key={line.id}
              control={
                <Checkbox
                  size="small"
                  checked={chosenLines.includes(line.id)}
                  onChange={() => toggle(line.id)}
                />
              }
              label={
                <Typography variant="caption">
                  #{line.sequence_no} · {line.activity_label || 'activity'} ·{' '}
                  {(line.duration_minutes / 60).toFixed(3)} h
                </Typography>
              }
              sx={{ display: 'flex' }}
            />
          ))}
        </Box>
      )}
      <TextField
        size="small"
        label="Why is the activity skipped?"
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        multiline
        minRows={2}
        required
        helperText="Kept with the activity and written to the Audit Log. Un-skipping clears it."
      />
      {error && <Alert severity="error">{error}</Alert>}
      {!editable && <Alert severity="warning">This report is read-only.</Alert>}
      <Stack direction="row" gap={1} justifyContent="flex-end">
        <Button size="small" onClick={onClosePanel} disabled={busy}>
          Cancel
        </Button>
        <Button size="small" variant="contained" onClick={() => void run()}
          disabled={busy || !editable || !can('ops-plan:update') || (disposition !== 'not_needed' && !can('ops-report:update'))}>
          {busy ? 'Skipping…' : `Skip sequence ${code.sequence_no} · option ${{ not_needed: 'A', completed_elsewhere: 'B', charge_time: 'C' }[disposition]}${disposition === 'not_needed' ? (credit ? ' · credit' : '') : ''}`}
        </Button>
      </Stack>
    </Stack>
  )
}

/**
 * Finish, with the arithmetic printed before the button (§4.3).
 *
 * Closing is the only route to a verdict, and it is an explicit act because 100 h
 * finished in 90 and 100 h burned without finishing the hole are not the same event.
 * The form shows `planned − logged` in hours **and** days, plus the words the outcome
 * will use, including where a lag came from.
 */
function ClosePanel({
  completion,
  planId,
  code,
  editable,
  onClosePanel,
  onAction,
}: {
  completion: boolean
  /** The plan version every close is recorded against. */
  planId: string
  code:
    | {
        item_id: string
        sequence_no: number
        description: string
        state: string
        planned_hours: string | null
        actual_hours: string | null
        slow_progress_hours?: string | null
      }
    | undefined
  editable: boolean
  onClosePanel: () => void
  onAction: (message: string) => void
}) {
  const [note, setNote] = useState('')
  const [reportDate, setReportDate] = useState('')
  const [hoursInput, setHoursInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  if (!code) {
    return (
      <Alert severity="info">
        This line is not coded to a programme activity, so there is nothing to finish. Assign it to a sequence first.
      </Alert>
    )
  }
  const planned = code.planned_hours === null ? null : Number(code.planned_hours)
  const logged = hoursInput.trim() ? Number(hoursInput) : code.actual_hours === null ? null : Number(code.actual_hours)
  const variance = planned !== null && logged !== null ? planned - logged : null
  return (
    <Stack spacing={1.25}>
      <Typography fontWeight={700} fontSize={13}>
        Finish sequence {code.sequence_no}
      </Typography>
      <Typography variant="caption" color="text.secondary">
        {code.description}
      </Typography>
      <Alert severity={variance !== null && variance < 0 ? 'warning' : 'info'} sx={{ py: 0.5 }}>
        {variance === null
          ? 'No comparable hours yet: a finished activity with no hours is a claim, not a record.'
          : variance > 0
            ? `${hours(planned)} h planned − ${hours(logged)} h logged = lead of ${variance.toFixed(3)} h (${(variance / 24).toFixed(3)} d).`
            : variance < 0
              ? `${hours(planned)} h planned − ${hours(logged)} h logged = lag of ${Math.abs(variance).toFixed(3)} h (${(variance / 24).toFixed(3)} d), planned overrun${code.slow_progress_hours && Number(code.slow_progress_hours) > 0 ? ' — flagged slow progress' : ' — no NPT or UPA required'}.`
              : `${hours(planned)} h planned, ${hours(logged)} h logged — exactly on plan.`}
      </Alert>
      {completion && <TextField type="date" size="small" label="Completion report date" InputLabelProps={{ shrink: true }}
          value={reportDate} onChange={(e) => setReportDate(e.target.value)}
          helperText="Confirm the verified report where this activity finished. Leave blank for a closure without historical attribution." />}
      <TextField
        size="small"
        label="Actual hours to close on"
        value={hoursInput}
        placeholder={code.actual_hours ?? ''}
        onChange={(e) => {
          const typed = e.target.value
          if (!/^\d*\.?\d*$/.test(typed)) return
          setHoursInput(typed)
        }}
        helperText="Defaults to the hours logged against it. Change it only with a note saying where the real figure is."
      />
      <TextField
        size="small"
        label="Note"
        value={note}
        onChange={(e) => setNote(e.target.value)}
        multiline
        minRows={2}
        helperText="Kept with the close, so a reader sees on what evidence it was made."
      />
      {error && <Alert severity="error">{error}</Alert>}
      {!editable && <Alert severity="warning">This report is read-only.</Alert>}
      <Stack direction="row" gap={1} justifyContent="flex-end">
        <Button size="small" onClick={onClosePanel} disabled={busy}>
          Cancel
        </Button>
        <Button
          size="small"
          variant="contained"
          disabled={busy || !editable}
          onClick={async () => {
            setBusy(true)
            setError('')
            try {
              const result = await closeSequence(planId, code.item_id, {
                completion_report_date: reportDate || undefined,
                actual_hours: hoursInput.trim() || null,
                note: note.trim(),
              })
              onAction(result.summary)
              onClosePanel()
            } catch (e) {
              setError((e as Error).message)
            } finally {
              setBusy(false)
            }
          }}
        >
          {busy
            ? 'Finishing…'
            : variance === null
              ? `Finish sequence ${code.sequence_no}`
              : `Finish sequence ${code.sequence_no} · ${variance >= 0 ? '+' : '−'}${Math.abs(variance).toFixed(3)} h = ${variance >= 0 ? '+' : '−'}${Math.abs(variance / 24).toFixed(3)} d`}
        </Button>
      </Stack>
    </Stack>
  )
}

export default RowInspector
