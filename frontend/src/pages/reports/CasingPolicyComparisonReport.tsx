/**
 * Casing & completion policy comparison (Phase D, plan §4).
 *
 * One tab per configuration scope. The summary lists every policy of that scope
 * (plus Not assigned). Selecting a policy opens its wells: rig, planned and actual
 * days, planned and actual cost. Every figure is computed by the API; this page only
 * formats. Amounts stay per currency, and a null figure means the caller cannot
 * read that source.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link as RouterLink } from 'react-router-dom'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { AccountTreeOutlined, ArrowBackRounded, RefreshRounded } from '@mui/icons-material'
import { Box, Button, CircularProgress, FormControlLabel, Paper, Stack, Switch, Tab, Tabs, TextField, Typography } from '@mui/material'
import { DataTable } from '../../components/DataTable'
import { ErrorMessage, PageHeading } from '../../components/Common'
import { Caution, RestoreCautions } from '../../components/ui/Caution'
import { SectionCard } from '../../components/ui/SectionCard'
import { StatCard } from '../../components/ui/StatCard'
import { useAuth } from '../../context/AuthContext'
import {
  auditCasingPolicyExport,
  getCasingPolicyComparison,
  type CasingPolicyComparison,
  type CasingPolicyScope,
  type CasingPolicySummary,
  type CasingPolicyWell,
  type CurrencyAmount,
} from '../../lib/casingPolicyReport'

const CAUTION_PAGE = 'casing-policy-comparison'
const NONE_KEY = '__none__'

const fmtDays = (value: string | null | undefined) => (
  value == null ? '—' : Number(value).toLocaleString(undefined, { minimumFractionDigits: 3, maximumFractionDigits: 3 })
)
const fmtPct = (value: string | null | undefined) => (value == null ? '—' : `${Number(value).toFixed(1)}%`)

/** Per-currency amounts, never summed across currencies. Null means the figure is hidden for this user. */
function money(list: CurrencyAmount[] | null | undefined, pending = false, signed = false): string {
  if (list === null || list === undefined) return 'Not available'
  if (list.length === 0) return '—'
  const text = list.map(item => {
    const value = Number(item.amount)
    const shown = value.toLocaleString(undefined, { minimumFractionDigits: 3, maximumFractionDigits: 3 })
    return `${item.currency} ${signed && value > 0 ? '+' : ''}${shown}`
  }).join(' · ')
  return pending ? `${text} (pending conversion)` : text
}

const fmtDate = (value: string | null) => (value ? new Date(`${value}T00:00:00`).toLocaleDateString() : '—')

function StatusCaution() {
  return <Caution cautionKey="currency-and-scope" page={CAUTION_PAGE} severity="info" icon={false} sx={{ mb: 2 }}>
    Amounts are grouped by currency and never added across currencies. Utilisation is shown only when a row has one currency.
    Actual days are exact elapsed time from each well's spud instant, at three decimals.
    Actual cost includes LIH and unplanned-section cost. Both are also shown on their own ("of which").
    Mud reconciliation is counted in the Drilling scope. LIH has no draft state, so the draft switch does not change it.
  </Caution>
}

export default function CasingPolicyComparisonReport() {
  const { can } = useAuth()
  const [scope, setScope] = useState<CasingPolicyScope>('drilling')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [includeDraft, setIncludeDraft] = useState(true)
  const [data, setData] = useState<CasingPolicyComparison | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)

  const canExport = can('rig-well:export')

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setError('')
    getCasingPolicyComparison({ scope, from: from || undefined, to: to || undefined, include_draft: includeDraft })
      .then(result => { if (!cancelled) setData(result) })
      .catch(err => { if (!cancelled) setError(err instanceof Error ? err.message : 'The report could not be loaded.') })
      .finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [scope, from, to, includeDraft, refreshKey])

  useEffect(() => { setSelected(null) }, [scope])

  const policies = data?.policies ?? []
  const wells = data?.wells ?? []
  const drillWells = useMemo(
    () => (selected == null ? [] : wells.filter(row => (row.policy_id ?? NONE_KEY) === selected)),
    [wells, selected],
  )
  const selectedPolicy = policies.find(row => (row.policy_id ?? NONE_KEY) === selected) ?? null
  const scopeLabel = scope === 'drilling' ? 'Drilling' : 'Completion'

  const auditExport = (kind: 'csv' | 'xlsx' | 'pdf', count: number) => (
    auditCasingPolicyExport(scope, kind, count, includeDraft).then(() => undefined)
  )

  const summaryColumns = useMemo<ColDef<CasingPolicySummary>[]>(() => [
    {
      headerName: 'POLICY CODE', field: 'policy_code', minWidth: 130,
      valueFormatter: params => params.value || '—',
    },
    { headerName: 'POLICY NAME', field: 'policy_name', minWidth: 210, flex: 1.2 },
    { headerName: 'WELLS', field: 'well_count', minWidth: 90 },
    { headerName: 'RIGS', field: 'rig_count', minWidth: 85 },
    { headerName: 'PLANNED DAYS', field: 'planned_days', minWidth: 135, valueFormatter: params => fmtDays(params.value) },
    {
      headerName: 'ACTUAL DAYS', field: 'actual_days', minWidth: 135,
      headerTooltip: 'Sum of exact actual days over the wells that have spud or cost dates. A blank means none do.',
      valueFormatter: params => fmtDays(params.value),
    },
    {
      headerName: 'DAYS VARIANCE', field: 'days_variance', minWidth: 140,
      headerTooltip: 'Actual less planned, summed over the wells that have actual days.',
      valueFormatter: params => (params.value == null ? '—' : fmtDays(params.value)),
    },
    { headerName: 'AVG ACTUAL / WELL', field: 'average_actual_days', minWidth: 160, valueFormatter: params => fmtDays(params.value) },
    {
      headerName: 'PLANNED COST', field: 'planned_amounts', minWidth: 190,
      valueGetter: params => money(params.data?.planned_amounts, params.data?.cost_pending),
    },
    { headerName: 'ACTUAL COST', field: 'raw_actual_amounts', minWidth: 190, valueGetter: params => money(params.data?.raw_actual_amounts ?? params.data?.actual_amounts), headerTooltip: 'Pure recorded daily cost plus LIH (before reconciliations)' },
    { headerName: 'RECONCILED COST', field: 'actual_amounts', minWidth: 195, valueGetter: params => money(params.data?.reconciled_amounts ?? params.data?.actual_amounts), headerTooltip: 'Final effective cost including Mud and Services & Consumables reconciliations plus LIH' },
    { headerName: 'OF WHICH LIH', field: 'lih_amounts', minWidth: 170, valueGetter: params => money(params.data?.lih_amounts), headerTooltip: 'LIH cost, already included in actual cost' },
    { headerName: 'OF WHICH UNPLANNED', field: 'unplanned_amounts', minWidth: 190, valueGetter: params => money(params.data?.unplanned_amounts), headerTooltip: 'Unplanned-section services and consumables, already included in actual cost. The AFE is unchanged.' },
    { headerName: 'VARIANCE', field: 'variance_amounts', minWidth: 190, valueGetter: params => money(params.data?.variance_amounts, false, true) },
    { headerName: 'UTILISATION', field: 'utilisation_pct', minWidth: 130, valueFormatter: params => fmtPct(params.value) },
  ], [])

  const wellColumns = useMemo<ColDef<CasingPolicyWell>[]>(() => [
    { headerName: 'RIG', field: 'rig_name', minWidth: 140 },
    { headerName: 'BLOCK', field: 'block_name', minWidth: 120 },
    {
      headerName: 'WELL', field: 'well_code', minWidth: 170, flex: 1,
      cellRenderer: (params: ICellRendererParams<CasingPolicyWell> & { value: string }) => {
        const row = params.data
        if (!row) return null
        return <Button component={RouterLink} to={`/daily-cost/analysis/${row.well_id}`} size="small" sx={{ justifyContent: 'flex-start', px: 0, minWidth: 0, fontWeight: 700 }}>
          {row.well_code}{row.well_name ? ` · ${row.well_name}` : ''}
        </Button>
      },
    },
    { headerName: 'STATUS', field: 'well_status', minWidth: 120, valueFormatter: params => String(params.value || '').replace(/_/g, ' ') },
    { headerName: 'PLANNED DAYS', field: 'planned_days', minWidth: 135, valueFormatter: params => fmtDays(params.value) },
    {
      headerName: 'ADJ. PLANNED DAYS', field: 'adjusted_planned_days', minWidth: 160,
      headerTooltip: 'Shown when an approved plan adjustment changes the configured days.',
      valueFormatter: params => fmtDays(params.value),
    },
    {
      headerName: 'ACTUAL DAYS', field: 'actual_days', minWidth: 140,
      headerTooltip: 'Exact elapsed days from spud to the last cost date (or progress completion), at three decimals.',
      valueFormatter: params => fmtDays(params.value),
    },
    { headerName: 'DAYS VARIANCE', field: 'days_variance', minWidth: 140, valueFormatter: params => (params.value == null ? '—' : fmtDays(params.value)) },
    { headerName: 'PLANNED COST', field: 'planned_amounts', minWidth: 190, valueGetter: params => money(params.data?.planned_amounts, params.data?.cost_pending) },
    { headerName: 'ACTUAL COST', field: 'raw_actual_amounts', minWidth: 190, valueGetter: params => money(params.data?.raw_actual_amounts ?? params.data?.actual_amounts), headerTooltip: 'Pure recorded daily cost plus LIH (before reconciliations)' },
    { headerName: 'RECONCILED COST', field: 'actual_amounts', minWidth: 195, valueGetter: params => money(params.data?.reconciled_amounts ?? params.data?.actual_amounts), headerTooltip: 'Final effective cost including Mud and Services & Consumables reconciliations plus LIH' },
    { headerName: 'OF WHICH LIH', field: 'lih_amounts', minWidth: 170, valueGetter: params => money(params.data?.lih_amounts), headerTooltip: 'LIH cost, already included in actual cost' },
    { headerName: 'OF WHICH UNPLANNED', field: 'unplanned_amounts', minWidth: 190, valueGetter: params => money(params.data?.unplanned_amounts), headerTooltip: 'Unplanned-section services and consumables, already included in actual cost. The AFE is unchanged.' },
    { headerName: 'COST VARIANCE', field: 'variance_amounts', minWidth: 190, valueGetter: params => money(params.data?.variance_amounts, false, true) },
    { headerName: 'UTILISATION', field: 'utilisation_pct', minWidth: 130, valueFormatter: params => fmtPct(params.value) },
    { headerName: 'FIRST COST', field: 'first_cost_date', minWidth: 130, valueFormatter: params => fmtDate(params.value) },
    { headerName: 'LAST COST', field: 'last_cost_date', minWidth: 130, valueFormatter: params => fmtDate(params.value) },
  ], [])

  const policiesInUse = policies.filter(row => row.policy_id && row.well_count > 0).length
  const notAssigned = policies.find(row => row.policy_id === null)?.well_count ?? 0

  return <>
    <PageHeading
      eyebrow="REPORTS / CASING & COMPLETION POLICIES"
      title="Casing & completion policy comparison"
      subtitle="Wells, days and cost per policy over time. Select a policy to see its wells, with rig, planned and actual days, and planned and actual cost."
      action={<Box display="flex" gap={1} flexWrap="wrap">
        <Button component={RouterLink} to="/reports" variant="outlined" startIcon={<ArrowBackRounded/>}>Reports</Button>
        <Button variant="outlined" startIcon={<RefreshRounded/>} onClick={() => setRefreshKey(value => value + 1)} disabled={loading}>{loading ? 'Refreshing…' : 'Refresh'}</Button>
      </Box>}
    />
    {error && <ErrorMessage message={error}/>}
    <RestoreCautions page={CAUTION_PAGE}/>
    <StatusCaution/>

    <Paper variant="outlined" sx={{ borderRadius: 1.5, mb: 2 }}>
      <Tabs value={scope} onChange={(_, value: CasingPolicyScope) => setScope(value)} sx={{ px: 1 }}>
        <Tab value="drilling" label="Casing policy (Drilling)"/>
        <Tab value="completion" label="Completion policy (Completion)"/>
      </Tabs>
    </Paper>

    <Stack direction={{ xs: 'column', md: 'row' }} gap={1.5} alignItems={{ md: 'center' }} mb={2} flexWrap="wrap">
      <TextField label="From" type="date" size="small" value={from} onChange={event => setFrom(event.target.value)} InputLabelProps={{ shrink: true }} sx={{ minWidth: 170 }}/>
      <TextField label="To" type="date" size="small" value={to} onChange={event => setTo(event.target.value)} InputLabelProps={{ shrink: true }} sx={{ minWidth: 170 }}/>
      <FormControlLabel control={<Switch checked={includeDraft} onChange={(_, checked) => setIncludeDraft(checked)}/>} label="Include draft entries"/>
    </Stack>

    <Box display="grid" gridTemplateColumns={{ xs: '1fr', sm: 'repeat(3, minmax(0, 1fr))' }} gap={1.5} mb={2}>
      <StatCard label="Wells in scope" value={loading ? '—' : wells.length.toLocaleString()} hint={`${scopeLabel} scope, live wells`} icon={<AccountTreeOutlined/>}/>
      <StatCard label="Policies in use" value={loading ? '—' : policiesInUse.toLocaleString()} hint="Policies assigned to at least one well"/>
      <StatCard label="Not assigned" value={loading ? '—' : notAssigned.toLocaleString()} hint="Wells with no policy for this scope" tone={notAssigned > 0 ? 'warning' : 'default'}/>
    </Box>

    {loading && !data
      ? <Paper variant="outlined" sx={{ minHeight: 220, display: 'grid', placeItems: 'center', borderRadius: 1.5 }}><CircularProgress size={28}/></Paper>
      : wells.length === 0
        ? <Paper variant="outlined" sx={{ p: 3, textAlign: 'center', borderRadius: 1.5 }}>
            <Typography color="text.secondary">No wells carry a {scopeLabel} scope yet.</Typography>
          </Paper>
        : <SectionCard
            title={`Policies · ${scopeLabel}`}
            subtitle="Select a row to list its wells."
            meta={selectedPolicy ? <Typography fontSize={11.5} color="text.secondary">Selected: {selectedPolicy.policy_code || selectedPolicy.policy_name}</Typography> : undefined}
          >
            <DataTable<CasingPolicySummary>
              rows={policies}
              columns={summaryColumns}
              rowKey={row => row.policy_id ?? NONE_KEY}
              exportName={`casing-policy-${scope}`}
              searchPlaceholder="Search policies..."
              canExport={canExport}
              onExport={(kind, count) => auditExport(kind, count)}
              onRowClicked={row => setSelected(row.policy_id ?? NONE_KEY)}
              fillHeight={false}
            />
          </SectionCard>}

    {selected != null && data && <Box mt={2}>
      <SectionCard
        title={`Wells on ${selectedPolicy?.policy_name || selectedPolicy?.policy_code || 'policy'}`}
        subtitle={`${drillWells.length.toLocaleString()} well(s). Select a well to open its cost analysis.`}
        action={<Button size="small" onClick={() => setSelected(null)}>Clear selection</Button>}
      >
        {drillWells.length === 0
          ? <Typography color="text.secondary">No wells on this policy for the {scopeLabel} scope.</Typography>
          : <DataTable<CasingPolicyWell>
              rows={drillWells}
              columns={wellColumns}
              rowKey="well_id"
              exportName={`casing-policy-${scope}-wells`}
              searchPlaceholder="Search wells..."
              canExport={canExport}
              onExport={(kind, count) => auditExport(kind, count)}
              fillHeight={false}
            />}
      </SectionCard>
    </Box>}

    {!canExport && <Typography color="text.secondary" fontSize={11.5} sx={{ mt: 1.2 }}>
      Export needs export permission for the well register.
    </Typography>}
  </>
}

