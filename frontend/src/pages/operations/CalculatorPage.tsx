/**
 * The calculation, on one page (figure 15).
 *
 * The confusion about this module has always been about the *model*, not the
 * data: two things shared the name "lag", SP was invisible, and the budget's
 * carry-forward was nobody's screen. This page states the model once — the
 * three questions, the worked example, the four sources of lag, the house
 * rules — and then shows the open well's own numbers, so a question becomes
 * "check this figure" instead of an argument.
 */
import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Box, Button, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { ArrowBackRounded } from '@mui/icons-material'
import { useNavigate } from 'react-router-dom'
import {
  OpsConsoleFrame,
  OpsPageHeader,
  OpsWorkArea,
} from '../../components/operations/console'
import {
  opsScopeReference,
  reportSequenceSummary,
  type OpsReportSequenceSummary,
  type OpsScopeReference,
} from '../../lib/operations'

const mono = { fontFamily: 'var(--wcp-font-mono)', fontVariantNumeric: 'tabular-nums' } as const
const num = (value: string | number | null | undefined): number | null =>
  value === null || value === undefined || value === '' ? null : Number(value)

const EXAMPLE: Array<{ step: string; figure: string; note: string }> = [
  { step: 'Sequence 12 is planned', figure: '8.000 h', note: 'planned — the budget the work was allowed' },
  { step: 'Line: circulation', figure: '3.000 h', note: 'logged → left on the code: 5.000 h' },
  { step: 'Line: trip out', figure: '4.000 h', note: 'logged → left on the code: 1.000 h' },
  { step: 'The sequence finishes', figure: '+1.000 h = +0.042 d', note: '8.000 − 7.000 = lead. Printed once, for the whole code.' },
]

const SOURCES: Array<{ source: string; owner: string; arithmetic: string }> = [
  {
    source: 'Planned overrun',
    owner: 'Inferred from hours',
    arithmetic: 'A finished sequence logged over plan. A 10.000 h activity closed at 12.000 h is −2.000 h with no NPT, no UPA and no cause required.',
  },
  {
    source: 'Slow progress (SP)',
    owner: 'The engineer, as an allocation',
    arithmetic: 'A label on hours already inside the sum. Flagging the 2.000 h changes the reason, never the size.',
  },
  {
    source: 'NPT',
    owner: 'The engineer, as an allocation',
    arithmetic: 'Never inferred from a narrative, ever.',
  },
  {
    source: 'UPA / other unplanned',
    owner: 'The engineer, by leaving hours uncoded or allocating UPA',
    arithmetic: 'Raises actual while planned stays put, so it can only lag.',
  },
]

export default function CalculatorPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const [ref, setRef] = useState<OpsScopeReference | null>(null)
  const [rig, setRig] = useState(searchParams.get('rig') ?? '')
  const [well, setWell] = useState(searchParams.get('well') ?? '')
  const [scope, setScope] = useState(searchParams.get('scope') ?? '')
  const [summary, setSummary] = useState<OpsReportSequenceSummary | null>(null)
  const [summaryError, setSummaryError] = useState('')

  useEffect(() => {
    opsScopeReference()
      .then(setRef)
      .catch(() => {})
  }, [])

  useEffect(() => {
    let current = true
    setSummary(null)
    setSummaryError('')
    if (!well || !scope) return () => { current = false }
    reportSequenceSummary(well, scope)
      .then((s) => { if (current) setSummary(s) })
      .catch((e: unknown) => { if (current) setSummaryError((e as Error).message) })
    return () => { current = false }
  }, [well, scope])

  const provenance = summary?.totals?.provenance ?? null
  const buckets = provenance
    ? ([
        ['Planned overrun', num(provenance.overrun) ?? 0],
        ['Slow progress (label)', num(provenance.sp) ?? 0],
        ['NPT', num(provenance.npt) ?? 0],
        ['UPA / other', (num(provenance.upa) ?? 0) + (num(provenance.other) ?? 0)],
      ] as Array<[string, number]>)
    : []
  const bucketTotal = buckets.slice(0, 1).reduce((s, [, v]) => s + v, 0) + buckets.slice(2).reduce((s, [, v]) => s + v, 0)

  return (
    <OpsConsoleFrame>
      <OpsPageHeader
        eyebrow="Well Operations · The calculation"
        title="The calculation, on one page"
        facts="hours ÷ 24 · three decimals · nothing nets twice · SP is a label, never a subtraction"
        actions={
          <Button size="small" startIcon={<ArrowBackRounded />} onClick={() => navigate(-1)}>
            Back
          </Button>
        }
      />
      <OpsWorkArea sx={{ maxWidth: 1080 }}>
        <Stack spacing={2}>
          {/* ------------------------------- 1 · three questions */}
          <Box component="section">
            <Typography variant="overline" color="text.secondary">1 · Three numbers, three questions</Typography>
            <Box display="grid" gap={1.25} sx={{ gridTemplateColumns: { xs: 'minmax(0,1fr)', md: 'repeat(3, minmax(0,1fr))' }, mt: 0.5 }}>
              {(
                [
                  ['Does this line fit in that sequence?', 'the budget', 'planned · logged · left before · this line · left after', 'grid cell · rail · picker · ledger row'],
                  ['Did the finished work cost its hours?', 'the sequence outcome', 'lead / lag, once per finished sequence, ÷ 24 for days', 'programme register · ledger · rail'],
                  ['Where is the well against the curve?', 'schedule position', 'days, from elapsed vs planned cumulative — from the last confirmed checkpoint', 'command centre · programme · analytics'],
                ] as const
              ).map(([question, name, figures, where]) => (
                <Box key={name} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, p: 1.5, bgcolor: 'background.paper' }}>
                  <Typography fontSize={11} color="text.secondary">{question}</Typography>
                  <Typography fontSize={15} fontWeight={800} mt={0.25}>{name}</Typography>
                  <Typography variant="caption" color="text.secondary" display="block" mt={0.5}>{figures}</Typography>
                  <Typography variant="caption" sx={{ ...mono, display: 'block', mt: 0.5, fontSize: 9.5 }} color="text.secondary">prints on: {where}</Typography>
                </Box>
              ))}
            </Box>
          </Box>

          {/* ------------------------------- 2 · worked example */}
          <Box component="section">
            <Typography variant="overline" color="text.secondary">2 · Your example, worked</Typography>
            <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, overflow: 'hidden', mt: 0.5 }}>
              {EXAMPLE.map(({ step, figure, note }) => (
                <Box key={step} display="flex" alignItems="baseline" gap={2} sx={{ px: 1.5, py: 1, borderBottom: '1px solid', borderColor: 'divider', '&:last-child': { borderBottom: 0 } }}>
                  <Typography fontSize={11.5} sx={{ flex: 1 }}>{step}</Typography>
                  <Typography className="ops-num" sx={{ ...mono, fontWeight: 700, whiteSpace: 'nowrap' }}>{figure}</Typography>
                  <Typography variant="caption" color="text.secondary" sx={{ width: 260, display: { xs: 'none', md: 'block' } }}>{note}</Typography>
                </Box>
              ))}
              <Box sx={{ px: 1.5, py: 1, bgcolor: 'action.hover' }}>
                <Typography variant="caption">
                  The 1.000 h left on sequence 12 stays on sequence 12 until it finishes or is skipped — it is visible, countable, and it becomes{' '}
                  <strong>+1.000 h of lead</strong> the moment the sequence is finished. Nothing moves to sequence 14. If 12 is skipped instead, the
                  1.000 h is <strong>released</strong> and reported once; every later activity's effective position moves <strong>0.042 d</strong> earlier.
                </Typography>
              </Box>
            </Box>
          </Box>

          {/* ------------------------------- 3 · four sources */}
          <Box component="section">
            <Typography variant="overline" color="text.secondary">3 · Where lag comes from — and who owns each</Typography>
            <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, overflow: 'hidden', mt: 0.5 }}>
              {SOURCES.map(({ source, owner, arithmetic }) => (
                <Box key={source} display="grid" gap={1} sx={{ gridTemplateColumns: { xs: 'minmax(0,1fr)', md: '220px 200px minmax(0,1fr)' }, px: 1.5, py: 1, borderBottom: '1px solid', borderColor: 'divider', '&:last-child': { borderBottom: 0 } }}>
                  <Typography fontSize={11.5} fontWeight={700}>{source}</Typography>
                  <Typography variant="caption" color="text.secondary">{owner}</Typography>
                  <Typography variant="caption">{arithmetic}</Typography>
                </Box>
              ))}
              <Box sx={{ px: 1.5, py: 1, bgcolor: 'action.hover' }}>
                <Typography variant="caption" sx={mono}>
                  realised outcome = lead − planned overrun − unplanned (NPT + UPA + other)
                </Typography>
                <Typography variant="caption" color="text.secondary" display="block">
                  SP appears beside that line as “of which X.XXX h flagged slow progress” — never as a fifth subtraction.
                </Typography>
              </Box>
            </Box>
          </Box>

          {/* ------------------------------- 4 · the well's own figures */}
          <Box component="section">
            <Typography variant="overline" color="text.secondary">4 · Your well, right now</Typography>
            <Box display="grid" gap={1.5} sx={{ gridTemplateColumns: { xs: '1fr', sm: 'repeat(3,minmax(0,1fr))' }, mt: 0.5, mb: 1 }}>
              <TextField select size="small" label="Rig" value={rig} onChange={(e) => { setRig(e.target.value); setWell('') }}>
                <MenuItem value="">All rigs</MenuItem>
                {ref?.rigs.map((r) => <MenuItem key={r.id} value={r.id}>{r.display_name}</MenuItem>)}
              </TextField>
              <TextField select size="small" label="Well" value={well} onChange={(e) => setWell(e.target.value)}>
                <MenuItem value="">All wells</MenuItem>
                {ref?.wells.filter((w) => !rig || w.rig_id === rig).map((w) => <MenuItem key={w.id} value={w.id}>{w.display_name}</MenuItem>)}
              </TextField>
              <TextField select size="small" label="Scope" value={scope} onChange={(e) => setScope(e.target.value)}>
                <MenuItem value="">Both</MenuItem>
                <MenuItem value="drilling">Drilling</MenuItem>
                <MenuItem value="completion">Completion</MenuItem>
              </TextField>
            </Box>
            {summaryError && <Typography variant="caption" color="warning.main">The programme could not be read: {summaryError}</Typography>}
            {!well || !scope ? (
              <Typography variant="body2" color="text.secondary">Pick one well and one scope — the decomposition is per programme, never mixed across wells.</Typography>
            ) : !summary ? (
              <Typography variant="body2" color="text.secondary">Reading the programme…</Typography>
            ) : summary.totals === null ? (
              <Typography variant="body2" color="text.secondary">{summary.message || 'No baseline programme is active for this well and scope.'}</Typography>
            ) : (
              <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, p: 1.5, bgcolor: 'background.paper' }}>
                <Box display="flex" gap={2.5} flexWrap="wrap">
                  <Box>
                    <Typography variant="caption" color="text.secondary">Planned in scope</Typography>
                    <Typography className="ops-num" sx={{ ...mono, fontSize: 18, fontWeight: 800 }}>{Number(summary.totals.planned_in_scope ?? 0).toFixed(3)} h</Typography>
                  </Box>
                  <Box>
                    <Typography variant="caption" color="text.secondary">Sequence outcome (finished)</Typography>
                    <Typography className="ops-num" sx={{ ...mono, fontSize: 18, fontWeight: 800 }}>
                      {summary.totals.closed_code_count === 0 ? 'no verdict yet' : `${Number(summary.totals.realised_variance ?? 0) >= 0 ? '+' : ''}${Number(summary.totals.realised_variance ?? 0).toFixed(3)} h (${Number(summary.totals.realised_variance_days ?? 0).toFixed(3)} d)`}
                    </Typography>
                  </Box>
                  <Box>
                    <Typography variant="caption" color="text.secondary">Schedule position</Typography>
                    <Typography className="ops-num" sx={{ ...mono, fontSize: 18, fontWeight: 800 }}>
                      {summary.schedule_position_days === null ? 'no checkpoint' : `${Number(summary.schedule_position_days) >= 0 ? '+' : ''}${Number(summary.schedule_position_days).toFixed(3)} d`}
                    </Typography>
                  </Box>
                </Box>
                {buckets.length > 0 && (
                  <Box mt={1.5}>
                    <Typography variant="caption" color="text.secondary" sx={{ textTransform: 'uppercase', letterSpacing: '.08em', fontWeight: 700 }}>
                      Where the lag came from (confirmed record)
                    </Typography>
                    <Stack spacing={0.25} mt={0.5}>
                      {buckets.map(([label, value]) => (
                        <Box key={label} display="flex" justifyContent="space-between" gap={2}>
                          <Typography variant="caption">{label}</Typography>
                          <Typography variant="caption" sx={mono}>{value.toFixed(3)} h</Typography>
                        </Box>
                      ))}
                      <Box display="flex" justifyContent="space-between" gap={2} sx={{ borderTop: '1px solid', borderColor: 'divider', pt: 0.5, mt: 0.5 }}>
                        <Typography variant="caption" fontWeight={700}>Overrun + unplanned (the lag)</Typography>
                        <Typography variant="caption" sx={{ ...mono, fontWeight: 700 }}>{bucketTotal.toFixed(3)} h</Typography>
                      </Box>
                    </Stack>
                  </Box>
                )}
              </Box>
            )}
          </Box>

          {/* ------------------------------- 5 · house rules */}
          <Box component="section">
            <Typography variant="overline" color="text.secondary">5 · House rules</Typography>
            <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, p: 1.5, bgcolor: 'background.paper' }}>
              {[
                'hours ÷ 24 converts days. Nothing else converts: no 8 h shifts, no duty rotations.',
                'Three decimals everywhere. A displayed 1.000 h is exactly one hour, not a rounded 1.',
                'The budget carries forward inside its own sequence until it finishes or is skipped. Nothing is silently moved to “the next one”.',
                'Skipped means three things, chosen explicitly: not needed (A), done inside another sequence (B), time still counts (C). A may also credit the outcome — your decision, not a policy.',
                'Drafts never enter confirmed totals. Reopening withdraws a verdict and keeps the hours.',
                'SP changes the reason, never the size. NPT and UPA are statements the engineer makes; planned overrun is inferred from hours.',
                'No number is ever printed without its unit, and no figure is printed without the question it answers.',
              ].map((rule) => (
                <Typography key={rule} variant="body2" sx={{ display: 'flex', gap: 1, py: 0.35 }}>
                  <Box component="span" sx={{ color: 'text.secondary' }}>—</Box>
                  {rule}
                </Typography>
              ))}
            </Box>
          </Box>
        </Stack>
      </OpsWorkArea>
    </OpsConsoleFrame>
  )
}
