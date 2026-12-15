import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Refresh } from '@mui/icons-material'
import { Button, Checkbox, FormControlLabel, Grid, MenuItem, Paper, Stack, TextField, Typography, useTheme } from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { InteractiveChart } from '../components/ui/InteractiveChart'
import { SectionCard } from '../components/ui/SectionCard'
import { StageTag, StatusDimensionTag } from '../components/invoice/InvoiceStatusTags'
import { useAuth } from '../context/AuthContext'
import { useColorMode } from '../context/ThemeContext'
import { chartPalette } from '../designSystem'
import { api } from '../lib/api'
import { formatAmount, formatDate } from '../lib/invoiceCalculations'
import {
  AGEING_BASIS_OPTIONS, buildQuery, humanize,
  type AgeingAnalysis, type AgeingBasis, type AgeingItem,
} from '../lib/invoiceManagement'

export default function InvoiceAgeingAnalysis() {
  const navigate = useNavigate()
  const { can } = useAuth()
  const theme = useTheme()
  const { mode } = useColorMode()
  const palette = chartPalette(mode)

  const [basis, setBasis] = useState<AgeingBasis>('due_date')
  const [currency, setCurrency] = useState('')
  const [openOnly, setOpenOnly] = useState(true)
  const [data, setData] = useState<AgeingAnalysis | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const res = await api<AgeingAnalysis>(`/invoice-processing/ageing${buildQuery({ basis, currency_code: currency, open_only: openOnly })}`)
      setData(res)
      if (!currency && res.currency_code) setCurrency(res.currency_code)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [basis, currency, openOnly])

  useEffect(() => { void load() }, [load])

  const basisMeta = AGEING_BASIS_OPTIONS.find(b => b.value === basis)

  const chartOption = useMemo(() => ({
    tooltip: { trigger: 'axis' as const },
    legend: { data: ['Invoice Count', `Outstanding (${data?.currency_code ?? ''})`], textStyle: { color: theme.palette.text.secondary } },
    grid: { left: 48, right: 64, top: 36, bottom: 32 },
    xAxis: { type: 'category' as const, data: (data?.buckets ?? []).map(b => humanize(b.bucket)), axisLabel: { color: theme.palette.text.secondary, fontSize: 11 } },
    yAxis: [
      { type: 'value' as const, name: 'Count', axisLabel: { color: theme.palette.text.secondary } },
      { type: 'value' as const, name: data?.currency_code ?? 'Amount', axisLabel: { color: theme.palette.text.secondary } },
    ],
    series: [
      { name: 'Invoice Count', type: 'bar' as const, data: (data?.buckets ?? []).map(b => b.invoice_count), itemStyle: { color: palette.series[0] } },
      { name: `Outstanding (${data?.currency_code ?? ''})`, type: 'bar' as const, yAxisIndex: 1, data: (data?.buckets ?? []).map(b => Number(b.outstanding_amount)), itemStyle: { color: palette.series[1] } },
    ],
  }), [data, palette, theme])

  const cols = useMemo<ColDef<AgeingItem>[]>(() => [
    {
      headerName: 'Tracking #', field: 'tracking_number', width: 145,
      cellRenderer: (p: ICellRendererParams<AgeingItem>) => p.data ? <Button size="small" variant="text" onClick={() => navigate(`/invoice-processing/canonical/${p.data!.canonical_invoice_id}`)} sx={{ fontSize: 12, textTransform: 'none', p: 0 }}>{p.data.tracking_number}</Button> : null,
    },
    { headerName: 'Invoice #', field: 'invoice_number', width: 135 },
    { headerName: 'Vendor', field: 'vendor_name', flex: 1, minWidth: 160 },
    { headerName: 'Bucket', field: 'bucket', width: 145, cellRenderer: (p: ICellRendererParams<AgeingItem>) => p.data ? <Tag tone={p.data.bucket === '90+' || p.data.bucket === '61-90' ? 'error' : p.data.bucket === 'due_date_unknown' || p.data.bucket === 'unknown' ? 'neutral' : 'info'}>{humanize(p.data.bucket)}</Tag> : null },
    { headerName: 'Reference Date', field: 'reference_date', width: 120, valueFormatter: p => formatDate(p.value) },
    { headerName: 'Age (days)', field: 'age_days', width: 100, type: 'rightAligned', valueFormatter: p => p.value === null || p.value === undefined ? 'Unknown' : String(p.value) },
    { headerName: 'Due Status', field: 'due_status', width: 135, cellRenderer: (p: ICellRendererParams<AgeingItem>) => p.data ? <StatusDimensionTag dimension="due" value={p.data.due_status} /> : null },
    { headerName: 'Stage', field: 'lifecycle_stage', width: 140, cellRenderer: (p: ICellRendererParams<AgeingItem>) => p.data ? <StageTag value={p.data.lifecycle_stage} /> : null },
    { headerName: 'Original', width: 125, type: 'rightAligned', valueGetter: p => p.data?.original_amount ? formatAmount(p.data.original_amount) : '—' },
    { headerName: 'Outstanding', width: 130, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.outstanding_amount) },
  ], [navigate])

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Ageing Analysis"
        subtitle="Five distinct ageing bases calculated strictly in native currency, keeping unconfirmed/unknown due dates separate from Not Due."
        action={<Button size="small" variant="outlined" startIcon={<Refresh />} onClick={() => void load()} disabled={loading}>Refresh</Button>}
      />

      {error && <ErrorMessage message={error} />}

      <Paper variant="outlined" sx={{ p: 1.5, borderRadius: '8px', borderColor: 'divider' }}>
        <Grid container spacing={1.5} alignItems="center">
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField select fullWidth size="small" label="Ageing Basis" value={basis} onChange={e => setBasis(e.target.value as AgeingBasis)}>
              {AGEING_BASIS_OPTIONS.map(o => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField select fullWidth size="small" label="Currency" value={currency} onChange={e => setCurrency(e.target.value)}>
              {(data?.available_currencies ?? []).map(c => <MenuItem key={c} value={c}>{c}</MenuItem>)}
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <FormControlLabel control={<Checkbox size="small" checked={openOnly} onChange={e => setOpenOnly(e.target.checked)} />} label={<Typography sx={{ fontSize: 12 }}>Open invoices only</Typography>} />
          </Grid>
          <Grid size={{ xs: 12, md: 4 }}>
            <Typography sx={{ fontSize: 12, color: 'text.secondary' }}>{basisMeta?.description}</Typography>
          </Grid>
        </Grid>
      </Paper>

      {data && (
        <>
          <SectionCard title={`Ageing Distribution — ${basisMeta?.label ?? basis} (${data.currency_code || 'No currency'})`} subtitle={`As of ${formatDate(data.as_of)}`} bodyPadding={1.5}>
            <InteractiveChart option={chartOption} style={{ height: 280 }} expandTitle="Invoice Ageing Distribution" />
          </SectionCard>
          <SectionCard title={`Aged Invoices (${data.items.length})`} bodyPadding={0}>
            <DataTable rows={data.items} columns={cols} rowKey="canonical_invoice_id" columnsControl exportName={`ageing-${basis}-${data.currency_code}`} canExport={can('invoice-processing:export')} rowHeight={40} />
          </SectionCard>
        </>
      )}
    </Stack>
  )
}
