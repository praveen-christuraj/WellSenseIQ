/**
 * Elapsed Hours (Costing) — elapsed days per date, hole section, phase and activity.
 *
 * Sits in Daily Cost before Well Cost Analysis. Days only (D6): hour-booked Day Rate
 * service lines are hours ÷ 24, day-booked lines are taken as entered, and one-time
 * charges contribute nothing. Costing data only; the Operations "Elapsed days" page is
 * a separate calculation from ops_* and the two are not reconciled here.
 */
import { useEffect, useMemo, useState } from 'react'
import { Alert, Box, CircularProgress, FormControlLabel, MenuItem, Paper, Stack, Switch, TextField, Typography } from '@mui/material'
import type { ColDef } from 'ag-grid-community'
import { DataTable } from '../components/DataTable'
import { ErrorMessage, PageHeading } from '../components/Common'
import { useAuth } from '../context/AuthContext'
import { api } from '../lib/api'
import {
  auditDailyCostElapsedExport,
  displayDate,
  getDailyCostElapsedHours,
  type DailyCostElapsed,
  type DailyCostElapsedRow,
  type DailyCostReference,
} from '../lib/dailyCost'

const fmtDays = (value: number | null | undefined) => (value == null ? '—' : Number(value).toFixed(3))
const fmtDepth = (value: number | null | undefined) => (value == null ? '—' : Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 }))

function Kpi({ label, value, note, tone, testId }: { label: string; value: string; note?: string; tone?: 'warning'; testId?: string }) {
  return (
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 1.5, minWidth: 0 }} data-testid={testId}>
      <Typography color="text.secondary" fontSize={10.5} fontWeight={800} letterSpacing={0.7} textTransform="uppercase">
        {label}
      </Typography>
      <Typography fontSize={21} fontWeight={800} my={0.4} className="tnum" color={tone === 'warning' ? 'warning.main' : 'text.primary'}>
        {value}
      </Typography>
      {note && <Typography color="text.secondary" fontSize={11.5}>{note}</Typography>}
    </Paper>
  )
}

export default function DailyCostElapsedHours() {
  const { can } = useAuth()
  const [reference, setReference] = useState<DailyCostReference | null>(null)
  const [rig, setRig] = useState('')
  const [well, setWell] = useState('')
  const [scope, setScope] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [includeDraft, setIncludeDraft] = useState(true)
  const [data, setData] = useState<DailyCostElapsed | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const mayExport = can('daily-cost:export')

  useEffect(() => {
    api<DailyCostReference>('/daily-cost/reference', { silent: true })
      .then((loaded) => {
        setReference(loaded)
        setWell((current) => (current && loaded.wells.some((w) => w.id === current) ? current : loaded.wells[0]?.id ?? ''))
      })
      .catch((e) => setError((e as Error).message))
  }, [])

  const wells = useMemo(() => (reference?.wells ?? []).filter((w) => !rig || w.rig_id === rig), [reference, rig])

  useEffect(() => {
    if (!well) {
      setData(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setError('')
    getDailyCostElapsedHours({ well_id: well, scope, from, to, include_draft: includeDraft })
      .then((loaded) => !cancelled && setData(loaded))
      .catch((e) => !cancelled && setError((e as Error).message))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [well, scope, from, to, includeDraft])

  // One table row per date × section × phase × activity; the id is the position.
  const tableRows = useMemo(
    () => (data?.rows ?? []).map((row, index) => ({ ...row, id: String(index + 1) })),
    [data],
  )

  const columns = useMemo<ColDef<DailyCostElapsedRow & { id: string }>[]>(
    () => [
      { field: 'date', headerName: 'DATE', minWidth: 120, pinned: 'left', lockPinned: true, valueFormatter: (p) => displayDate(p.value) },
      { field: 'depth_m', headerName: 'DEPTH (M)', minWidth: 110, valueFormatter: (p) => fmtDepth(p.value) },
      { field: 'hole_section_label', headerName: 'HOLE SECTION', minWidth: 160 },
      { field: 'phase_label', headerName: 'PHASE', minWidth: 160 },
      {
        field: 'activity_sub_label',
        headerName: 'ACTIVITY & SUB ACTIVITY',
        minWidth: 320,
        flex: 1,
        cellRenderer: (p: { data?: DailyCostElapsedRow; value: string }) =>
          p.data?.no_activity ? <Typography component="span" color="text.secondary" fontStyle="italic" fontSize={13}>{p.data.activity_sub_label}</Typography> : p.value,
      },
      {
        field: 'elapsed_days',
        headerName: 'ELAPSED DAYS',
        minWidth: 135,
        valueFormatter: (p) => fmtDays(p.value),
      },
    ],
    [],
  )

  const kpis = data?.kpis
  return (
    <>
      <PageHeading
        eyebrow="DAILY COST MANAGEMENT / ELAPSED HOURS"
        title="Elapsed hours"
        subtitle="Elapsed days per date, hole section, phase and activity, from the Costing service lines. Days only: hour-booked Day Rate lines ÷ 24, day-booked lines as entered. The Operations module calculates elapsed days separately."
      />

      <Stack
        direction="row"
        spacing={1.25}
        flexWrap="wrap"
        alignItems="center"
        useFlexGap
        sx={{ p: 1.25, mb: 1.5, borderRadius: '8px', bgcolor: 'background.paper', border: 1, borderColor: 'divider' }}
      >
        <TextField
          select
          size="small"
          label="Rig"
          value={rig}
          sx={{ minWidth: 155 }}
          onChange={(e) => {
            const nextRig = e.target.value
            setRig(nextRig)
            const nextWells = (reference?.wells ?? []).filter((w) => !nextRig || w.rig_id === nextRig)
            if (!nextWells.some((w) => w.id === well)) setWell(nextWells[0]?.id ?? '')
          }}
        >
          <MenuItem value="">All rigs</MenuItem>
          {reference?.rigs.map((r) => (
            <MenuItem key={r.id} value={r.id}>{r.display_name}</MenuItem>
          ))}
        </TextField>
        <TextField select size="small" label="Well" value={well} disabled={!wells.length} onChange={(e) => setWell(e.target.value)} sx={{ minWidth: 175 }}>
          {wells.map((w) => (
            <MenuItem key={w.id} value={w.id}>{w.display_name}</MenuItem>
          ))}
        </TextField>
        <TextField select size="small" label="Scope" value={scope} onChange={(e) => setScope(e.target.value)} sx={{ minWidth: 175 }}>
          <MenuItem value="">Drilling &amp; Completion</MenuItem>
          <MenuItem value="drilling">Drilling</MenuItem>
          <MenuItem value="completion">Completion</MenuItem>
        </TextField>
        <TextField
          size="small"
          type="date"
          label="From"
          slotProps={{ inputLabel: { shrink: true } }}
          value={from}
          onChange={(e) => setFrom(e.target.value)}
          sx={{ width: 158 }}
        />
        <TextField
          size="small"
          type="date"
          label="To"
          slotProps={{ inputLabel: { shrink: true } }}
          value={to}
          onChange={(e) => setTo(e.target.value)}
          sx={{ width: 158 }}
        />
        <FormControlLabel
          control={<Switch size="small" checked={includeDraft} onChange={(_, v) => setIncludeDraft(v)} />}
          label={<Typography fontSize={12.5}>Include draft sheets</Typography>}
          sx={{ ml: 0.5 }}
        />
      </Stack>

      <ErrorMessage message={error} />
      {loading && <CircularProgress size={22} sx={{ my: 1 }} />}
      {!well && !loading && <Alert severity="info">Choose a well to see its elapsed days.</Alert>}

      {kpis && data && (
        <>
          <Box
            data-testid="costing-elapsed-kpis"
            sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' }, mb: 1.5 }}
          >
            <Kpi label="Elapsed days" value={fmtDays(kpis.total_days)} note={`${kpis.days_with_allocation} allocated day(s)`} testId="costing-kpi-total-days" />
            <Kpi label="Average per allocated day" value={fmtDays(kpis.avg_days_per_allocated_day)} note="Days ÷ allocated days" />
            <Kpi
              label="Planned · UPA · NPT"
              value={`${fmtDays(kpis.planned_days)} · ${fmtDays(kpis.upa_days)} · ${fmtDays(kpis.npt_days)}`}
              note="Days by classification"
            />
            <Kpi label="Sections · phases · activities" value={`${kpis.sections} · ${kpis.phases} · ${kpis.activities}`} />
            <Kpi
              label="Partly allocated days"
              value={String(kpis.partial_days)}
              note="Allocated less than 1.000 day"
              tone={kpis.partial_days > 0 ? 'warning' : undefined}
            />
            <Kpi
              label="Days with no activity"
              value={String(kpis.no_activity_days)}
              note="Sheet dates with no service allocation"
              tone={kpis.no_activity_days > 0 ? 'warning' : undefined}
            />
          </Box>

          {tableRows.length === 0 ? (
            <Alert severity="info">
              No daily cost sheets for {data.well_code} in this window.
              {!includeDraft ? ' Enable “Include draft sheets” to count drafts.' : ''}
            </Alert>
          ) : (
            <DataTable
              rows={tableRows}
              columns={columns}
              rowHeight={44}
              rowKey="id"
              exportName={`${data.well_code}-elapsed-hours`}
              searchPlaceholder="Search section, phase, activity or sub-activity…"
              canExport={mayExport}
              onExport={auditDailyCostElapsedExport}
              columnsControl
            />
          )}
        </>
      )}
    </>
  )
}
