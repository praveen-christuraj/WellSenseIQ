import { useCallback, useEffect, useMemo, useState } from 'react'
import { Refresh } from '@mui/icons-material'
import { Alert, Box, Button, Grid, MenuItem, Paper, Stack, Tab, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Tabs, TextField, Typography, useTheme } from '@mui/material'
import type { ColDef, ICellRendererParams } from 'ag-grid-community'
import { ErrorMessage, PageHeading, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { InteractiveChart } from '../components/ui/InteractiveChart'
import { SectionCard } from '../components/ui/SectionCard'
import { useAuth } from '../context/AuthContext'
import { useColorMode } from '../context/ThemeContext'
import { chartPalette } from '../designSystem'
import { api } from '../lib/api'
import { formatAmount } from '../lib/invoiceCalculations'
import { buildQuery, humanize, type AnalyticsData, type ExposureRow } from '../lib/invoiceManagement'

export default function InvoiceReportsAnalytics() {
  const { can } = useAuth()
  const theme = useTheme()
  const { mode } = useColorMode()
  const palette = chartPalette(mode)

  const [currency, setCurrency] = useState('')
  const [tab, setTab] = useState(0)
  const [data, setData] = useState<AnalyticsData | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const res = await api<AnalyticsData>(`/invoice-processing/reports/analytics${buildQuery({ currency_code: currency })}`)
      setData(res)
      if (!currency && res.currency_code) setCurrency(res.currency_code)
    } catch (caught) {
      setError((caught as Error).message)
    } finally {
      setLoading(false)
    }
  }, [currency])

  useEffect(() => { void load() }, [load])

  const trendOption = useMemo(() => ({
    tooltip: { trigger: 'axis' as const },
    legend: { data: ['Received', 'IDVS Created', 'Approved', 'Settled'], textStyle: { color: theme.palette.text.secondary } },
    grid: { left: 42, right: 20, top: 36, bottom: 28 },
    xAxis: { type: 'category' as const, data: (data?.trends ?? []).map(t => t.period), axisLabel: { color: theme.palette.text.secondary, fontSize: 11 } },
    yAxis: { type: 'value' as const, axisLabel: { color: theme.palette.text.secondary } },
    series: [
      { name: 'Received', type: 'line' as const, smooth: true, data: (data?.trends ?? []).map(t => t.received_count), itemStyle: { color: palette.series[0] } },
      { name: 'IDVS Created', type: 'line' as const, smooth: true, data: (data?.trends ?? []).map(t => t.idvs_created_count), itemStyle: { color: palette.series[1] } },
      { name: 'Approved', type: 'line' as const, smooth: true, data: (data?.trends ?? []).map(t => t.approved_count), itemStyle: { color: palette.series[2] } },
      { name: 'Settled', type: 'line' as const, smooth: true, data: (data?.trends ?? []).map(t => t.settled_count), itemStyle: { color: palette.series[3] } },
    ],
  }), [data, palette, theme])

  const bottleneckOption = useMemo(() => ({
    tooltip: { trigger: 'axis' as const },
    grid: { left: 130, right: 24, top: 16, bottom: 28 },
    xAxis: { type: 'value' as const, name: 'Avg Days', axisLabel: { color: theme.palette.text.secondary } },
    yAxis: { type: 'category' as const, data: (data?.bottlenecks ?? []).map(b => b.label), axisLabel: { color: theme.palette.text.secondary, fontSize: 11 } },
    series: [
      { name: 'Avg Days in Stage', type: 'bar' as const, data: (data?.bottlenecks ?? []).map(b => Number(b.avg_days_in_stage)), itemStyle: { color: palette.series[4] } },
    ],
  }), [data, palette, theme])

  const expCols = useMemo<ColDef<ExposureRow>[]>(() => [
    { headerName: 'Code', field: 'dimension_code', width: 110 },
    { headerName: 'Name', field: 'dimension_name', flex: 1, minWidth: 180 },
    ...(tab === 3 ? [{
      headerName: 'Ownership', field: 'category', width: 110,
      cellRenderer: (p: ICellRendererParams<ExposureRow>) => p.data?.category ? <Tag tone={p.data.category === 'own' ? 'info' : 'neutral'}>{humanize(p.data.category)}</Tag> : '—',
    } as ColDef<ExposureRow>] : []),
    { headerName: 'Invoices', field: 'invoice_count', width: 90, type: 'rightAligned' },
    { headerName: 'Original', width: 130, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.original_amount) },
    { headerName: 'Verified', width: 130, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.verified_amount) },
    { headerName: 'Obligation', width: 130, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.obligation_amount) },
    { headerName: 'Verified Paid', width: 130, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.verified_paid_amount) },
    { headerName: 'Outstanding', width: 135, type: 'rightAligned', valueGetter: p => formatAmount(p.data?.outstanding_amount) },
  ], [tab])

  const activeRows = useMemo(() => {
    if (!data) return []
    return [data.by_vendor, data.by_well, data.by_rig, data.by_block, data.by_order, data.by_service_category][tab] ?? []
  }, [data, tab])

  return (
    <Stack spacing={2}>
      <PageHeading
        eyebrow="Invoice Management"
        title="Reports & Analytics"
        subtitle="Volume trends, stage turnaround durations, bottlenecks and O&G operational exposure weighted by validated 100% allocation splits."
        action={
          <Stack direction="row" spacing={1}>
            <TextField select size="small" label="Native Currency" value={currency} onChange={e => setCurrency(e.target.value)} sx={{ minWidth: 135 }}>
              {(data?.available_currencies ?? []).map(c => <MenuItem key={c} value={c}>{c}</MenuItem>)}
            </TextField>
            <Button size="small" variant="outlined" startIcon={<Refresh />} onClick={() => void load()} disabled={loading}>Refresh</Button>
          </Stack>
        }
      />

      {error && <ErrorMessage message={error} />}
      {data && (
        <>
          <Alert severity="info"><Typography sx={{ fontSize: 12 }}>{data.metric_note}</Typography></Alert>
          <Grid container spacing={2}>
            <Grid size={{ xs: 12, lg: 7 }}>
              <SectionCard title="Monthly Lifecycle Volume" bodyPadding={1.5}>
                <InteractiveChart option={trendOption} style={{ height: 260 }} expandTitle="Monthly Lifecycle Volume" />
              </SectionCard>
            </Grid>
            <Grid size={{ xs: 12, lg: 5 }}>
              <SectionCard title="Open Stage Bottlenecks (Avg Days)" bodyPadding={1.5}>
                <InteractiveChart option={bottleneckOption} style={{ height: 260 }} expandTitle="Open Stage Bottlenecks" />
              </SectionCard>
            </Grid>
          </Grid>

          <SectionCard title="Stage Turnaround Metrics (Days)" bodyPadding={0}>
            <TableContainer>
              <Table size="small">
                <TableHead><TableRow><TableCell>Transition</TableCell><TableCell align="right">Samples</TableCell><TableCell align="right">Average</TableCell><TableCell align="right">Min</TableCell><TableCell align="right">Max</TableCell></TableRow></TableHead>
                <TableBody>
                  {data.turnarounds.map(t => (
                    <TableRow key={t.metric}>
                      <TableCell sx={{ fontWeight: 500 }}>{t.label}</TableCell>
                      <TableCell align="right">{t.sample_count}</TableCell>
                      <TableCell align="right">{t.avg_days !== null ? `${Number(t.avg_days).toFixed(1)}d` : '—'}</TableCell>
                      <TableCell align="right">{t.min_days !== null ? `${t.min_days}d` : '—'}</TableCell>
                      <TableCell align="right">{t.max_days !== null ? `${t.max_days}d` : '—'}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </SectionCard>

          <Paper variant="outlined" sx={{ borderRadius: '8px', borderColor: 'divider' }}>
            <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" scrollButtons="auto" sx={{ borderBottom: '1px solid', borderColor: 'divider', px: 1 }}>
              <Tab label="By Vendor" sx={{ textTransform: 'none', fontSize: 12.5 }} />
              <Tab label="By Well" sx={{ textTransform: 'none', fontSize: 12.5 }} />
              <Tab label="By Rig" sx={{ textTransform: 'none', fontSize: 12.5 }} />
              <Tab label="By Block (Own / JV)" sx={{ textTransform: 'none', fontSize: 12.5 }} />
              <Tab label="By PO / SO" sx={{ textTransform: 'none', fontSize: 12.5 }} />
              <Tab label="By Service Category" sx={{ textTransform: 'none', fontSize: 12.5 }} />
            </Tabs>
            <Box sx={{ p: 0 }}>
              <DataTable rows={activeRows} columns={expCols} rowKey="dimension_id" columnsControl exportName={`invoice-exposure-${tab}-${data.currency_code}`} canExport={can('invoice-processing:export')} rowHeight={40} />
            </Box>
          </Paper>
        </>
      )}
    </Stack>
  )
}
