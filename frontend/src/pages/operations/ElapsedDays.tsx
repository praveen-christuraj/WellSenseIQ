/**
 * Elapsed days (Operations) — elapsed days by hole section, phase, sub-phase and activity.
 *
 * Days only (D6). Elapsed days = logged block time ÷ 24 h, NPT and UPA included (D5).
 * Confirmed reports only unless "Include draft reports" is on. Reads the Operations
 * (ops_*) data only; no cost figure appears here (see docs/operations-costing-decoupling.md).
 */
import { useEffect, useMemo, useState } from 'react'
import { Alert, Box, CircularProgress, FormControlLabel, MenuItem, Paper, Stack, Switch, TextField, Typography } from '@mui/material'
import type { ColDef } from 'ag-grid-community'
import { ErrorMessage, Tag } from '../../components/Common'
import { DataTable } from '../../components/DataTable'
import { OpsShellV2 } from '../../components/operations/v2'
import { useAuth } from '../../context/AuthContext'
import {
  auditElapsedDaysExport,
  getElapsedDays,
  opsScopeReference,
  type OpsElapsedDays,
  type OpsElapsedRow,
  type OpsScopeReference,
} from '../../lib/operations'
import { WAT_SHORT } from '../../lib/time'

const fmtDays = (value: number | null | undefined) => (value == null ? '—' : Number(value).toFixed(3))
const fmtPct = (value: number | null | undefined) => (value == null ? '—' : `${Number(value).toFixed(1)}%`)

function Kpi({ label, value, note, testId }: { label: string; value: string; note?: string; testId?: string }) {
  return (
    <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 1.5, minWidth: 0 }} data-testid={testId}>
      <Typography color="text.secondary" fontSize={10.5} fontWeight={800} letterSpacing={0.7} textTransform="uppercase">
        {label}
      </Typography>
      <Typography fontSize={21} fontWeight={800} my={0.4} className="tnum">{value}</Typography>
      {note && <Typography color="text.secondary" fontSize={11.5}>{note}</Typography>}
    </Paper>
  )
}

export default function OperationsElapsedDays() {
  const { can } = useAuth()
  const [ref, setRef] = useState<OpsScopeReference | null>(null)
  const [rig, setRig] = useState('')
  const [well, setWell] = useState('')
  const [scope, setScope] = useState('')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [includeDrafts, setIncludeDrafts] = useState(true)
  const [data, setData] = useState<OpsElapsedDays | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const mayExport = can('ops-report:export') || can('ops-analytics:export')

  useEffect(() => {
    opsScopeReference()
      .then((loaded) => {
        setRef(loaded)
        setWell((current) => (current && loaded.wells.some((w) => w.id === current) ? current : loaded.wells[0]?.id ?? ''))
      })
      .catch((e) => setError((e as Error).message))
  }, [])

  const wells = useMemo(() => (ref?.wells ?? []).filter((w) => !rig || w.rig_id === rig), [ref, rig])

  useEffect(() => {
    if (!well) {
      setData(null)
      return
    }
    let cancelled = false
    setLoading(true)
    setError('')
    getElapsedDays({ well_id: well, scope, from, to, include_drafts: includeDrafts })
      .then((loaded) => !cancelled && setData(loaded))
      .catch((e) => !cancelled && setError((e as Error).message))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [well, scope, from, to, includeDrafts])

  // Each group is one row; the id is its position, since the same activity recurs across sections.
  const tableRows = useMemo(
    () => (data?.rows ?? []).map((row, index) => ({ ...row, id: String(index + 1) })),
    [data],
  )

  const columns = useMemo<ColDef<OpsElapsedRow & { id: string }>[]>(
    () => [
      { field: 'hole_section_label', headerName: 'HOLE SECTION', minWidth: 170, pinned: 'left', lockPinned: true },
      { field: 'phase_label', headerName: 'PHASE', minWidth: 160 },
      { field: 'sub_phase_label', headerName: 'SUB-PHASE', minWidth: 160 },
      { field: 'activity_label', headerName: 'ACTIVITY', minWidth: 210 },
      { field: 'activity_type', headerName: 'ACTIVITY TYPE', minWidth: 125 },
      { field: 'entries', headerName: 'ENTRIES', minWidth: 105 },
      { field: 'reports', headerName: 'REPORTS', minWidth: 105 },
      {
        field: 'elapsed_days',
        headerName: 'ELAPSED DAYS',
        minWidth: 135,
        valueFormatter: (p) => fmtDays(p.value),
        cellRenderer: (p: { value: number }) => <Tag tone="info">{fmtDays(p.value)}</Tag>,
      },
      { field: 'share_pct', headerName: '% OF TOTAL', minWidth: 115, valueFormatter: (p) => fmtPct(p.value) },
      { field: 'pt_days', headerName: 'PT DAYS', minWidth: 105, valueFormatter: (p) => fmtDays(p.value) },
      { field: 'upa_days', headerName: 'UPA DAYS', minWidth: 110, valueFormatter: (p) => fmtDays(p.value) },
      { field: 'npt_days', headerName: 'NPT DAYS', minWidth: 110, valueFormatter: (p) => fmtDays(p.value) },
    ],
    [],
  )

  const kpis = data?.kpis
  const wellCode = data?.well_code ?? ''

  return (
    <OpsShellV2
      eyebrow={`Well Operations${wellCode ? ` · ${wellCode}` : ''} · ${WAT_SHORT}`}
      title="Elapsed days · by phase and activity"
      facts={
        data ? (
          <Typography fontSize={12} color="text.secondary">
            Operations data only. Days = logged time ÷ 24 h, PT, UPA and NPT included. The Costing module has its own Elapsed Hours page and is not reconciled here.
          </Typography>
        ) : undefined
      }
    >
      <Stack
        direction="row"
        spacing={1.25}
        flexWrap="wrap"
        alignItems="center"
        useFlexGap
        sx={{ p: 1.25, mb: 1.5, borderRadius: '8px', bgcolor: 'var(--ops-surface-1)', border: '1px solid var(--ops-border)' }}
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
            const nextWells = (ref?.wells ?? []).filter((w) => !nextRig || w.rig_id === nextRig)
            if (!nextWells.some((w) => w.id === well)) setWell(nextWells[0]?.id ?? '')
          }}
        >
          <MenuItem value="">All rigs</MenuItem>
          {ref?.rigs.map((r) => (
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
          label="From (WAT)"
          slotProps={{ inputLabel: { shrink: true } }}
          value={from}
          onChange={(e) => setFrom(e.target.value)}
          sx={{ width: 158 }}
        />
        <TextField
          size="small"
          type="date"
          label="To (WAT)"
          slotProps={{ inputLabel: { shrink: true } }}
          value={to}
          onChange={(e) => setTo(e.target.value)}
          sx={{ width: 158 }}
        />
        <FormControlLabel
          control={<Switch size="small" checked={includeDrafts} onChange={(_, v) => setIncludeDrafts(v)} />}
          label={<Typography fontSize={12.5}>Include draft reports</Typography>}
          sx={{ ml: 0.5 }}
        />
      </Stack>

      <ErrorMessage message={error} />
      {loading && <CircularProgress size={22} sx={{ my: 1 }} />}

      {!well && !loading && (
        <Alert severity="info">Choose a well to see its elapsed days.</Alert>
      )}

      {kpis && data && (
        <>
          <Box
            data-testid="elapsed-days-kpis"
            sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' }, mb: 1.5 }}
          >
            <Kpi label="Elapsed days" value={fmtDays(kpis.total_days)} note={`${kpis.days_with_logs} day(s) with logs`} testId="kpi-total-days" />
            <Kpi label="Phases" value={String(kpis.phases)} note={`${kpis.activities} activity(ies)`} />
            <Kpi
              label="PT · UPA · NPT share"
              value={`${fmtPct(kpis.pt_share_pct)} · ${fmtPct(kpis.upa_share_pct)} · ${fmtPct(kpis.npt_share_pct)}`}
              note="Share of elapsed days"
            />
            <Kpi
              label="First → last log"
              value={kpis.first_date ? `${kpis.first_date}` : '—'}
              note={kpis.last_date ? `to ${kpis.last_date} · ${kpis.reports} report(s)` : 'No logged time'}
            />
          </Box>

          {kpis.entries === 0 ? (
            <Alert severity="info">
              No logged time for {data.well_code} in this window.
              {!includeDrafts ? ' Enable “Include draft reports” to count drafts.' : ''}
            </Alert>
          ) : (
            <DataTable
              rows={tableRows}
              columns={columns}
              rowHeight={44}
              rowKey="id"
              exportName={`${data.well_code}-elapsed-days`}
              searchPlaceholder="Search hole section, phase, sub-phase or activity…"
              canExport={mayExport}
              onExport={auditElapsedDaysExport}
              columnsControl
            />
          )}
        </>
      )}
    </OpsShellV2>
  )
}
