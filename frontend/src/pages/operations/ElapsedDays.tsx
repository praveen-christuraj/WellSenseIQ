/**
 * Elapsed time (Operations) — exact hours and Hamilton-reconciled 3-decimal days
 * by hole section, phase, sub-phase and activity.
 *
 * Defaults to confirmed (submitted/approved) reports only unless "Include draft
 * reports" is switched on. Rejected reports are excluded from totals and counted
 * separately. When scope is omitted and both drilling and completion exist, each
 * scope is rendered in its own section (combined totals carry the unit
 * "well-scope-days"). Reads Operations (ops_*) data only; no cost figure appears
 * here (see docs/operations-costing-decoupling.md).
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
  type OpsElapsedKpis,
  type OpsElapsedRow,
  type OpsScopeReference,
} from '../../lib/operations'
import { WAT_SHORT } from '../../lib/time'

const fmt3 = (value: number | null | undefined) => (value == null ? '—' : Number(value).toFixed(3))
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

function ElapsedKpiStrip({ kpis, prefix }: { kpis: OpsElapsedKpis; prefix?: string }) {
  const dayUnit = kpis.time_unit_label || 'days'
  const hourUnit = kpis.hour_unit_label || 'hours'
  const totalHours = kpis.total_hours ?? kpis.total_days * 24
  return (
    <Box
      data-testid={prefix ? `elapsed-days-kpis-${prefix}` : 'elapsed-days-kpis'}
      sx={{ display: 'grid', gap: 1, gridTemplateColumns: { xs: '1fr 1fr', md: 'repeat(4, 1fr)' }, mb: 1.5 }}
    >
      <Kpi
        label="Elapsed time"
        value={`${fmt3(totalHours)} ${hourUnit === 'hours' ? 'h' : hourUnit}`}
        note={`${fmt3(kpis.total_days)} ${dayUnit} · ${kpis.days_with_logs} day(s) with logs`}
        testId={prefix ? undefined : 'kpi-total-days'}
      />
      <Kpi label="Phases & activities" value={String(kpis.phases)} note={`${kpis.activities} activity(ies) · ${kpis.entries} line(s)`} />
      <Kpi
        label="PT · UPA · NPT share"
        value={`${fmtPct(kpis.pt_share_pct)} · ${fmtPct(kpis.upa_share_pct)} · ${fmtPct(kpis.npt_share_pct)}`}
        note={
          kpis.pt_hours != null
            ? `${fmt3(kpis.pt_hours)} / ${fmt3(kpis.upa_hours)} / ${fmt3(kpis.npt_hours)} h${(kpis.sp_hours ?? 0) > 0 ? ` · SP (of PT): ${fmt3(kpis.sp_hours)} h` : ''}`
            : 'Share of elapsed time'
        }
      />
      <Kpi
        label="First → last log"
        value={kpis.first_date ? `${kpis.first_date}` : '—'}
        note={
          kpis.last_date
            ? `to ${kpis.last_date} · ${kpis.reports} report(s)${(kpis.draft_reports ?? 0) > 0 ? ` (${kpis.draft_reports} draft)` : ''}`
            : 'No logged time'
        }
      />
    </Box>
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
  const [includeDrafts, setIncludeDrafts] = useState(false)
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

  const columns = useMemo<ColDef<OpsElapsedRow & { id: string }>[]>(
    () => [
      { field: 'hole_section_label', headerName: 'HOLE SECTION', minWidth: 165, pinned: 'left', lockPinned: true },
      { field: 'phase_label', headerName: 'PHASE', minWidth: 150 },
      { field: 'sub_phase_label', headerName: 'SUB-PHASE', minWidth: 150 },
      { field: 'activity_label', headerName: 'ACTIVITY', minWidth: 200 },
      { field: 'activity_type', headerName: 'ACTIVITY TYPE', minWidth: 120 },
      { field: 'entries', headerName: 'ENTRIES', minWidth: 92 },
      { field: 'reports', headerName: 'REPORTS', minWidth: 92 },
      {
        field: 'elapsed_hours',
        headerName: 'ELAPSED (H)',
        minWidth: 118,
        valueGetter: (p) => (p.data ? p.data.elapsed_hours ?? p.data.elapsed_days * 24 : null),
        valueFormatter: (p) => fmt3(p.value),
      },
      {
        field: 'elapsed_days',
        headerName: 'ELAPSED (D)',
        minWidth: 118,
        valueFormatter: (p) => fmt3(p.value),
        cellRenderer: (p: { value: number }) => <Tag tone="info">{fmt3(p.value)}</Tag>,
      },
      { field: 'share_pct', headerName: '% OF TOTAL', minWidth: 108, valueFormatter: (p) => fmtPct(p.value) },
      { field: 'pt_hours', headerName: 'PT (H)', minWidth: 95, valueFormatter: (p) => fmt3(p.value) },
      { field: 'pt_days', headerName: 'PT (D)', minWidth: 95, valueFormatter: (p) => fmt3(p.value) },
      { field: 'upa_hours', headerName: 'UPA (H)', minWidth: 95, valueFormatter: (p) => fmt3(p.value) },
      { field: 'upa_days', headerName: 'UPA (D)', minWidth: 95, valueFormatter: (p) => fmt3(p.value) },
      { field: 'npt_hours', headerName: 'NPT (H)', minWidth: 95, valueFormatter: (p) => fmt3(p.value) },
      { field: 'npt_days', headerName: 'NPT (D)', minWidth: 95, valueFormatter: (p) => fmt3(p.value) },
      { field: 'sp_hours', headerName: 'SP OF PT (H)', minWidth: 112, valueFormatter: (p) => fmt3(p.value) },
    ],
    [],
  )

  const kpis = data?.kpis
  const wellCode = data?.well_code ?? ''
  const scopeSections = data?.scope_sections ?? []
  const splitByScope = !scope && scopeSections.length > 1
  const singleTableRows = useMemo(
    () => (data?.rows ?? []).map((row, index) => ({ ...row, id: `${row.scope || 'all'}-${index + 1}` })),
    [data],
  )

  return (
    <OpsShellV2
      eyebrow={`Well Operations${wellCode ? ` · ${wellCode}` : ''} · ${WAT_SHORT}`}
      title="Elapsed time · by phase and activity"
      facts={
        data ? (
          <Typography fontSize={12} color="text.secondary">
            Operations data only. Exact logged hours shown alongside Hamilton-reconciled 3-decimal days (PT + UPA + NPT = elapsed; SP is a non-additive label inside PT). Confirmed reports only unless drafts are toggled on. The Costing module is not reconciled here.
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
        <TextField select size="small" label="Scope" value={scope} onChange={(e) => setScope(e.target.value)} sx={{ minWidth: 195 }}>
          <MenuItem value="">All scopes (separate)</MenuItem>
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

      {includeDrafts && (
        <Alert severity="warning" sx={{ mb: 1.5 }}>
          Provisional view: unsubmitted <strong>draft</strong> and <strong>in-review</strong> reports are included in the figures below. Rejected reports remain excluded.
        </Alert>
      )}
      {kpis && (kpis.rejected_reports ?? 0) > 0 && (
        <Alert severity="info" sx={{ mb: 1.5 }}>
          {kpis.rejected_reports} rejected report{kpis.rejected_reports === 1 ? ' is' : 's are'} excluded from these elapsed totals.
        </Alert>
      )}
      <ErrorMessage message={error} />
      {loading && <CircularProgress size={22} sx={{ my: 1 }} />}

      {!well && !loading && (
        <Alert severity="info">Choose a well to see its elapsed time.</Alert>
      )}

      {kpis && data && (
        <>
          {splitByScope ? (
            <Stack spacing={2.5}>
              <Alert severity="info">
                Drilling and Completion are shown in separate sections below. Combined total across scopes: <strong>{fmt3(kpis.total_hours ?? kpis.total_days * 24)} {kpis.hour_unit_label || 'well-scope-hours'}</strong> ({fmt3(kpis.total_days)} {kpis.time_unit_label || 'well-scope-days'}).
              </Alert>
              {scopeSections.map((section) => (
                <Box key={section.scope}>
                  <Typography variant="subtitle1" fontWeight={700} sx={{ mb: 1, textTransform: 'capitalize' }}>
                    {section.scope} scope
                  </Typography>
                  <ElapsedKpiStrip kpis={section.kpis} prefix={section.scope} />
                  <DataTable
                    rows={section.rows.map((r, i) => ({ ...r, id: `${section.scope}-${i + 1}` }))}
                    columns={columns}
                    rowHeight={44}
                    rowKey="id"
                    exportName={`${data.well_code}-${section.scope}-elapsed-time`}
                    searchPlaceholder={`Search ${section.scope} hole section, phase, sub-phase or activity…`}
                    canExport={mayExport}
                    onExport={auditElapsedDaysExport}
                    columnsControl
                  />
                </Box>
              ))}
            </Stack>
          ) : (
            <>
              <ElapsedKpiStrip kpis={kpis} />
              {kpis.entries === 0 ? (
                <Alert severity="info">
                  No confirmed logged time for {data.well_code} in this window.
                  {!includeDrafts ? ' Enable “Include draft reports” to include unsubmitted drafts.' : ''}
                </Alert>
              ) : (
                <DataTable
                  rows={singleTableRows}
                  columns={columns}
                  rowHeight={44}
                  rowKey="id"
                  exportName={`${data.well_code}-elapsed-time`}
                  searchPlaceholder="Search hole section, phase, sub-phase or activity…"
                  canExport={mayExport}
                  onExport={auditElapsedDaysExport}
                  columnsControl
                />
              )}
            </>
          )}
        </>
      )}
    </OpsShellV2>
  )
}
