/**
 * Demo board — a real-render preview of the Slate & Indigo design layer.
 *
 * Not part of the router or the build's entry graph unless demo.html asks for it.
 * It exists so the design can be looked at (both themes, real components, real
 * MUI/AG Grid) without a backend; `frontend/demo.html` mounts it.
 */
import { useState } from 'react'
import { Box, Button, IconButton, MenuItem, Paper, Stack, TextField, Typography } from '@mui/material'
import { AddRounded, DownloadRounded, FilterListRounded, SearchRounded, TuneRounded } from '@mui/icons-material'
import { PageHeading, Tag } from '../components/Common'
import { SectionCard } from '../components/ui/SectionCard'
import { StatCard } from '../components/ui/StatCard'
import { DatasetState } from '../components/ui/DatasetState'
import { DataTable } from '../components/DataTable'
import { useColorMode } from '../context/ThemeContext'
import { ShellBoard } from './ShellBoard'

type Row = { id: string; well: string; rig: string; line: string; qty: string; amount: number; check: string }

const ROWS: Row[] = [
  { id: '1', well: 'Achara South 4MH', rig: 'Rig 9', line: 'MUD-042 · Barite, 4.20 sg', qty: '84 sx', amount: 34608, check: 'Rate 1.4× usual' },
  { id: '2', well: 'Ogini-34', rig: 'Rig 14', line: 'DRB-006 · PDC bit 8½"', qty: '1 ea', amount: 62000, check: 'Matches PO-2026-118' },
  { id: '3', well: 'Saka Creek-3', rig: 'Rig 15', line: 'FUL-002 · Diesel, AGO', qty: '4,200 L', amount: 5544, check: 'Rate in USD; sheet NGN' },
  { id: '4', well: 'Achara South 4MH', rig: 'Rig 9', line: 'SRV-118 · Directional drilling', qty: '1 day', amount: 48500, check: 'Day rate locked at award' },
  { id: '5', well: 'Akuoyibo-4', rig: 'Rig 12', line: 'TNG-031 · Liner hanger 9⅝"', qty: '2 set', amount: 36800, check: 'Delivered · GRN 2214' },
  { id: '6', well: 'Enyie SW-7ST', rig: 'Rig 5', line: 'MUD-051 · OBM, 1.65 sg', qty: '320 bbl', amount: 41120, check: 'Depth outside 12¼" section' },
]

const money = (value: number) => `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

export default function DemoBoard() {
  const { mode, toggle } = useColorMode()
  const [page, setPage] = useState<'register' | 'states'>('register')
  return <ShellBoard><Box sx={{ px: { xs: 2, sm: 3 }, py: { xs: 2.25, sm: 3 }, maxWidth: 1500 }}>
    <PageHeading
      eyebrow="Daily cost / Register"
      title="Daily cost register — 1,432 lines in scope"
      subtitle="Every posted line for the current scope. This board renders the real components, MUI theme and AG Grid in both themes."
      action={<>
        <Button size="small" variant="outlined" startIcon={<DownloadRounded sx={{ fontSize: 16 }}/>}>Export</Button>
        <Button size="small" variant="contained" startIcon={<AddRounded sx={{ fontSize: 16 }}/>}>New daily sheet</Button>
      </>}
      meta={<>
        <Tag tone="info">Q4 2026</Tag>
        <Tag>All rigs</Tag>
        <Tag tone="warning">Status: needs review</Tag>
        <Typography fontSize={11.5} color="text.secondary" sx={{ ml: .5 }}>1,432 matched · 4 conditions</Typography>
      </>}
    />

    <Stack direction="row" gap={1} sx={{ mb: 2 }}>
      <Button size="small" variant={page === 'register' ? 'contained' : 'text'} onClick={() => setPage('register')}>Register</Button>
      <Button size="small" variant={page === 'states' ? 'contained' : 'text'} onClick={() => setPage('states')}>States &amp; primitives</Button>
      <Box sx={{ flex: 1 }}/>
      <Button size="small" variant="outlined" onClick={toggle}>Switch to {mode === 'light' ? 'dark' : 'light'}</Button>
    </Stack>

    <Box className="stat-grid" sx={{ mb: 2, gridTemplateColumns: { xs: '1fr 1fr', sm: '1fr 1fr', md: 'repeat(4, 1fr)' } }}>
      <StatCard label="Approved AFE" value="$42.8M" hint="3 revisions · approved 12 Sep" tone="info" share={64}/>
      <StatCard label="Committed" value="$31.6M" hint="74% of approved" share={74}/>
      <StatCard label="Spent to 16 Nov" value="$27.4M" hint="▲ 1.8% vs last quarter · 64% of AFE" share={64}/>
      <StatCard label="At risk" value="3 of 12 wells" hint="▲ 1 since 1 Nov" tone="error"/>
    </Box>

    {page === 'register'
      ? <DataTable<Row>
          rows={ROWS}
          rowKey="id"
          exportName="daily-cost-demo"
          canExport={false}
          selectable
          searchPlaceholder="Search lines, wells, codes…"
          rowHeight={44}
          columns={[
            { field: 'well', headerName: 'Well · rig', minWidth: 190, flex: 1.2, cellRenderer: (p: { data: Row }) => <Box>
              <Typography fontSize={12.5} fontWeight={600} noWrap>{p.data.well}</Typography>
              <Typography fontSize={11.5} color="text.secondary" noWrap>{p.data.rig}</Typography>
            </Box> },
            { field: 'line', headerName: 'Cost line', minWidth: 220, flex: 1.4 },
            { field: 'qty', headerName: 'Qty', minWidth: 90, flex: .6, cellStyle: { justifyContent: 'flex-end' } },
            { field: 'amount', headerName: 'Amount', minWidth: 130, flex: .8, valueFormatter: p => money(Number(p.value)), cellStyle: { justifyContent: 'flex-end', fontVariantNumeric: 'tabular-nums' } },
            { field: 'check', headerName: 'Entry check · AFE', minWidth: 230, flex: 1.2 },
          ]}
        />
      : <Box display="grid" gap={2}>
          <SectionCard title="Dataset states — four, always" subtitle="Empty, loading, failed and denied each carry the next step a reader can take." bodyPadding={2}>
            <Box display="grid" gridTemplateColumns={{ xs: '1fr', md: '1fr 1fr' }} gap={2}>
              <DatasetState kind="empty" title="No records match this view" message="Remove a condition to broaden the result. The active filters are listed above." action={<Button size="small" variant="outlined">Reset filters</Button>}/>
              <DatasetState kind="error" title="The query failed" message="Served timed out after 8 s. Narrow the range." action={<Button size="small" variant="outlined">Retry</Button>}/>
            </Box>
          </SectionCard>
          <SectionCard title="Controls and status" subtitle="One action colour; status is a dot plus a word; fields carry label, helper and error." >
            <Box display="grid" gridTemplateColumns={{ xs: '1fr', md: '1fr 1fr' }} gap={2.5}>
              <Box display="grid" gap={2}>
                <TextField size="small" label="Cost line" defaultValue="MUD-042" helperText="Posted at the day's rate."/>
                <TextField size="small" label="Quantity" defaultValue="84" error helperText="Quantity is required."/>
                <Stack direction="row" gap={1} flexWrap="wrap">
                  <Button size="small" variant="contained">Primary</Button>
                  <Button size="small" variant="outlined">Secondary</Button>
                  <Button size="small" variant="text">Tertiary</Button>
                  <Button size="small" variant="contained" color="error">Delete</Button>
                  <Button size="small" variant="contained" disabled>Disabled</Button>
                </Stack>
                <Stack direction="row" gap={.5}>
                  <IconButton size="small" aria-label="Search"><SearchRounded sx={{ fontSize: 17 }}/></IconButton>
                  <IconButton size="small" aria-label="Filter"><FilterListRounded sx={{ fontSize: 17 }}/></IconButton>
                  <IconButton size="small" aria-label="Settings"><TuneRounded sx={{ fontSize: 17 }}/></IconButton>
                </Stack>
                <TextField select size="small" label="Density" defaultValue="comfortable">
                  <MenuItem value="comfortable">Comfortable · 44 px</MenuItem>
                  <MenuItem value="compact">Compact · 36 px</MenuItem>
                </TextField>
              </Box>
              <Box>
                <Typography className="eyebrow" sx={{ mb: 1 }}>Status vocabulary</Typography>
                <Stack direction="row" gap={1} flexWrap="wrap" sx={{ mb: 2 }}>
                  <Tag tone="neutral">Draft</Tag>
                  <Tag tone="info">In progress</Tag>
                  <Tag tone="success">Approved</Tag>
                  <Tag tone="warning">Over plan</Tag>
                  <Tag tone="error">Returned</Tag>
                </Stack>
                <Typography className="eyebrow" sx={{ mb: 1 }}>Surface, hairline</Typography>
                <Paper variant="outlined" sx={{ p: 1.75, borderRadius: '8px' }}>
                  <Typography fontSize={12.5}>A card is <Box component="span" fontWeight={700}>paper on canvas</Box> plus one hairline. No resting shadow; radius 8, not 12.</Typography>
                </Paper>
              </Box>
            </Box>
          </SectionCard>
        </Box>}

    <Typography fontSize={11.5} color="text.secondary" sx={{ mt: 2 }}>
      Demo board · {mode} theme · the same tokens and components the product ships
    </Typography>
  </Box></ShellBoard>
}
