import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Box, Button, Chip, CircularProgress, Menu, MenuItem, Pagination, Paper, TextField,
  ToggleButton, ToggleButtonGroup, Typography,
} from '@mui/material'
import {
  AddRounded, ArrowBackRounded, CloudUploadOutlined, ContentPasteRounded, DownloadRounded,
  LinkRounded, SearchRounded, TuneRounded, ViewColumnOutlined,
} from '@mui/icons-material'
import { AgGridReact } from 'ag-grid-react'
import { AllCommunityModule, ModuleRegistry, themeQuartz, type ColDef, type GridApi } from 'ag-grid-community'
import { downloadFile } from '../lib/api'
import { useAuth } from '../context/AuthContext'
import { useColorMode } from '../context/ThemeContext'
import { control, gridThemeParams } from '../designSystem'
import { PageHeading } from '../components/Common'
import { FilterBuilder } from '../components/custom-data/FilterBuilder'
import { DetailRail } from '../components/custom-data/DetailRail'
import { EntityIndex } from '../components/custom-data/EntityIndex'
import { PasteRows } from '../components/custom-data/PasteRows'
import { exportPdf } from '../lib/export'
import {
  exportPath, fetchAllRows, formatValue, getDataset, queryRows,
  type Dataset, type Filter, type Row, type RowsQuery, type Sort,
} from '../lib/customData'

ModuleRegistry.registerModules([AllCommunityModule])

const PAGE_SIZES = [20, 50, 100]

/**
 * The dataset grid (§5.4, figure 04): one dataset, server-paged. Search,
 * filters and sorts all travel to the API so a 250k-row dataset behaves like a
 * 25-row one; the detail rail carries provenance and manual edits, and the
 * entity index carries the match/never-create flow.
 */
export default function CustomDataGrid() {
  const { datasetId = '' } = useParams()
  const { can } = useAuth()
  const navigate = useNavigate()
  const { mode } = useColorMode()

  const [dataset, setDataset] = useState<Dataset | null>(null)
  const [rows, setRows] = useState<Row[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const [search, setSearch] = useState('')
  const [filters, setFilters] = useState<Filter[]>([])
  const [logic, setLogic] = useState<'AND' | 'OR'>('AND')
  const [sorts, setSorts] = useState<Sort[]>([])
  const [includeDeleted, setIncludeDeleted] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [rail, setRail] = useState<{ row: Row | null; mode: 'view' | 'edit' | 'new' } | null>(null)
  const [entitiesOpen, setEntitiesOpen] = useState(false)
  const [linkColumnKey, setLinkColumnKey] = useState('')
  const [columnsMenu, setColumnsMenu] = useState<null | HTMLElement>(null)
  const [hidden, setHidden] = useState<Set<string>>(new Set())
  const [pasteOpen, setPasteOpen] = useState(false)
  const [exportMenu, setExportMenu] = useState<null | HTMLElement>(null)
  const [exporting, setExporting] = useState('')
  const [gridTheme, setGridTheme] = useState(() => themeQuartz.withParams(gridThemeParams(mode)))
  const gridApi = useRef<GridApi<Row> | null>(null)
  const searchTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => { setGridTheme(themeQuartz.withParams(gridThemeParams(mode))) }, [mode])

  const query: RowsQuery = useMemo(() => ({
    page, page_size: pageSize, search, filters, filter_logic: logic, sorts, include_deleted: includeDeleted, deleted_only: includeDeleted,
  }), [page, pageSize, search, filters, logic, sorts, includeDeleted])

  const load = useCallback(async () => {
    if (!datasetId) return
    setLoading(true); setError('')
    try {
      const [meta, pageResult] = await Promise.all([getDataset(datasetId), queryRows(datasetId, query)])
      setDataset(meta)
      setRows(pageResult.items)
      setTotal(pageResult.total)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The dataset could not be loaded')
    } finally {
      setLoading(false)
    }
  }, [datasetId, query])

  useEffect(() => { void load() }, [load])

  const onSearch = (value: string) => {
    setSearch(value)
    setPage(1)
  }
  const scheduleSearch = (value: string) => {
    if (searchTimer.current) clearTimeout(searchTimer.current)
    searchTimer.current = setTimeout(() => onSearch(value), 350)
  }

  const changeFilters = (next: Filter[], nextLogic: 'AND' | 'OR') => {
    setFilters(next); setLogic(nextLogic); setPage(1)
  }

  const columns = dataset?.columns ?? []
  const linkColumns = columns.filter(column => column.link_target)
  const visibleColumns = useMemo<ColDef<Row>[]>(() => {
    const valueCols: ColDef<Row>[] = columns
      .filter(column => column.default_visible || !hidden.has(column.key))
      .map(column => ({
        field: `values.${column.key}` as never,
        headerName: column.label.toUpperCase(),
        minWidth: column.width || 110,
        sortable: column.sortable,
        filter: false,
        valueGetter: ({ data }) => (data ? data.values[column.key] : undefined),
        valueFormatter: ({ value }) => (value === undefined || value === null || value === '' ? '' : formatValue(column, value)),
        comparator: column.data_type === 'number'
          ? (a, b) => (Number(a) || 0) - (Number(b) || 0)
          : column.data_type === 'date' || column.data_type === 'datetime'
            ? (a, b) => String(a ?? '').localeCompare(String(b ?? ''))
            : undefined,
      }))
    const linkCol: ColDef<Row> | null = dataset?.status !== 'archived' && can('custom-data:update') && linkColumns.length
      ? {
          field: '__links' as never, headerName: 'MATCHED', width: 130, sortable: false, filter: false,
          cellRenderer: ({ data }: { data: Row }) => {
            const entries = Object.entries(data?.links ?? {})
            if (!entries.length) return <Typography fontSize={11.5} color="text.secondary">—</Typography>
            return <Box display="flex" gap={.4}>
              {entries.map(([target]) => <Chip key={target} size="small" color="info" variant="outlined"
                label={target === 'wells' ? 'Well' : target === 'rigs' ? 'Rig' : 'Block'}
                onClick={() => { setLinkColumnKey(linkColumns[0].key); setEntitiesOpen(true) }}/>)}
            </Box>
          },
        }
      : null
    const actions: ColDef<Row> = {
      headerName: 'ACTIONS', width: 110, sortable: false, filter: false, pinned: 'right', lockPinned: true,
      cellRenderer: ({ data }: { data: Row }) => data
        ? <Button size="small" onClick={() => setRail({ row: data, mode: 'view' })}>Open</Button>
        : null,
    }
    return [...valueCols, ...(linkCol ? [linkCol] : []), actions]
  }, [columns, hidden, can, linkColumns, dataset?.status])

  // Server-side sorting: ag-grid's sort model IS the query's sort list.
  const onSortChanged = () => {
    const grid = gridApi.current
    if (!grid) return
    const next: Sort[] = []
    for (const state of grid.getColumnState()) {
      if (!state.sort) continue
      const column = columns.find(candidate => `values.${candidate.key}` === state.colId)
      if (column) next.push({ column: column.key, direction: state.sort === 'desc' ? 'desc' : 'asc' })
    }
    setSorts(next)
    setPage(1)
  }

  const runExport = async (kind: 'csv' | 'xlsx' | 'pdf') => {
    if (!dataset) return
    setExporting(kind)
    setError('')
    try {
      if (kind === 'pdf') {
        const all = await fetchAllRows(dataset.id, query)
        const exportCols = columns.map(column => ({
          header: column.label,
          value: (row: unknown) => formatValue(column, (row as Row).values[column.key]),
        }))
        await exportPdf(`${dataset.name}.pdf`, dataset.name, all, exportCols)
      } else {
        await downloadFile(exportPath(dataset.id, kind, query), `${dataset.name}-${kind === 'csv' ? 'grid' : 'grid'}.${kind}`)
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The export could not be produced')
    } finally {
      setExporting('')
      setExportMenu(null)
    }
  }

  const pages = Math.max(1, Math.ceil(total / pageSize))
  const firstLinkColumn = linkColumns[0]

  if (!dataset && loading) {
    return <Box py={8} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={26}/></Box>
  }
  if (!dataset && error) {
    return <>
      <PageHeading eyebrow="Backdated records" title="Dataset not found" subtitle={error}
        action={<Button startIcon={<ArrowBackRounded/>} onClick={() => navigate('/backdated')}>Back to overview</Button>}/>
    </>
  }
  if (!dataset) return null

  return <>
    <PageHeading
      eyebrow="Backdated records"
      title={dataset.name}
      subtitle={dataset.description || `${dataset.row_count.toLocaleString()} rows · ${dataset.column_count} columns · ${dataset.status}`}
      action={<Box display="flex" gap={.75} flexWrap="wrap">
        <Button size="small" startIcon={<ArrowBackRounded sx={{ fontSize: 16 }}/>} onClick={() => navigate('/backdated')}>Overview</Button>
        {can('custom-data:restore') && <Button size="small"
          onClick={() => navigate(`/backdated/datasets/${dataset.id}/deleted`)}>Deleted rows</Button>}
        {can('custom-data:update') && <Button size="small" variant="outlined" startIcon={<TuneRounded sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${dataset.id}/design`)}>Design</Button>}
        {dataset.status !== 'archived' && can('custom-data:import') && <Button size="small" variant="outlined" startIcon={<CloudUploadOutlined sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${dataset.id}/import`)}>Import</Button>}
        {dataset.status !== 'archived' && can('custom-data:create') && <Button size="small" variant="outlined" startIcon={<ContentPasteRounded sx={{ fontSize: 16 }}/>}
          onClick={() => setPasteOpen(true)}>Paste rows</Button>}
        {dataset.status !== 'archived' && can('custom-data:create') && <Button size="small" variant="contained" startIcon={<AddRounded sx={{ fontSize: 16 }}/>}
          onClick={() => setRail({ row: null, mode: 'new' })}>Add row</Button>}
      </Box>}
    />

    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}

    <Paper sx={{ p: 1.25, mb: 1.5, display: 'grid', gap: 1 }}>
      <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
        <TextField size="small" placeholder="Quick search across every column…" value={search}
          sx={{ minWidth: 280, flex: 1, maxWidth: 420 }}
          onChange={event => scheduleSearch(event.target.value)}
          InputProps={{ startAdornment: <SearchRounded sx={{ fontSize: 17, mr: .75, color: 'text.secondary' }}/> }}/>
        <Typography fontSize={12} color="text.secondary" className="tnum">
          {total.toLocaleString()} row{total === 1 ? '' : 's'}{filters.length ? ` · ${filters.length} filter${filters.length === 1 ? '' : 's'}` : ''}
        </Typography>
        <Box flex={1}/>
        <Button size="small" startIcon={<ViewColumnOutlined sx={{ fontSize: 16 }}/>}
          onClick={event => setColumnsMenu(event.currentTarget)}>Columns</Button>
        <Button size="small" startIcon={<DownloadRounded sx={{ fontSize: 16 }}/>} disabled={!can('custom-data:export') || Boolean(exporting)}
          onClick={event => setExportMenu(event.currentTarget)}>
          {exporting ? <CircularProgress size={14}/> : 'Export'}
        </Button>
        {dataset.status !== 'archived' && firstLinkColumn && <Button size="small" startIcon={<LinkRounded sx={{ fontSize: 16 }}/>}
          onClick={() => { setLinkColumnKey(firstLinkColumn.key); setEntitiesOpen(true) }}>
          Entities
        </Button>}
        <ToggleButtonGroup size="small" exclusive value={includeDeleted ? 'deleted' : 'live'}
          onChange={(_event, value) => { if (value) { setIncludeDeleted(value === 'deleted'); setPage(1) } }}>
          <ToggleButton value="live">Live rows</ToggleButton>
          <ToggleButton value="deleted">Deleted</ToggleButton>
        </ToggleButtonGroup>
      </Box>
      <FilterBuilder columns={columns} filters={filters} logic={logic} onChange={changeFilters}/>
      {filters.length > 0 && <Box display="flex" gap={.5} flexWrap="wrap">
        {filters.map((filter, index) => {
          const column = columns.find(candidate => candidate.key === filter.column)
          return <Chip key={index} size="small" variant="outlined"
            label={`${column?.label ?? filter.column}: ${filter.operator} ${filter.value}${filter.value2 ? ` → ${filter.value2}` : ''}`}/>
        })}
      </Box>}
    </Paper>

    <Paper sx={{ height: 'calc(100vh - 320px)', minHeight: 360, display: 'flex', flexDirection: 'column' }}>
      <Box flex={1} minHeight={0}>
        <AgGridReact<Row>
          theme={gridTheme}
          rowData={rows}
          columnDefs={visibleColumns}
          defaultColDef={{ sortable: true, resizable: true, suppressMovable: false }}
          rowHeight={control.gridRow}
          headerHeight={control.gridHeader}
          getRowId={({ data }) => data.id}
          suppressCellFocus
          animateRows={false}
          onGridReady={event => { gridApi.current = event.api }}
          onSortChanged={onSortChanged}
          onRowClicked={event => { if (event.data) setRail({ row: event.data, mode: 'view' }) }}
          loading={loading}
          overlayNoRowsTemplate={filters.length || search
            ? 'No rows match this view.'
            : 'No rows yet — import a file or add one manually.'}
        />
      </Box>
      <Box display="flex" alignItems="center" justifyContent="space-between" px={1.5} py={.75}
        sx={{ borderTop: 1, borderColor: 'divider' }}>
        <Typography fontSize={12} color="text.secondary" className="tnum">
          Page {page} of {pages} · {total.toLocaleString()} rows
        </Typography>
        <Box display="flex" gap={1} alignItems="center">
          <TextField select size="small" value={pageSize} sx={{ width: 90 }}
            onChange={event => { setPageSize(Number(event.target.value)); setPage(1) }}>
            {PAGE_SIZES.map(size => <MenuItem key={size} value={size}>{size}</MenuItem>)}
          </TextField>
          <Pagination count={pages} page={page} onChange={(_event, next) => setPage(next)} size="small"/>
        </Box>
      </Box>
    </Paper>

    <Menu anchorEl={columnsMenu} open={Boolean(columnsMenu)} onClose={() => setColumnsMenu(null)}>
      {columns.map(column => <MenuItem key={column.key} dense
        onClick={() => setHidden(previous => {
          const next = new Set(previous)
          if (next.has(column.key)) next.delete(column.key)
          else next.add(column.key)
          return next
        })}>
        <Box display="flex" alignItems="center" gap={.75} width={200}>
          <Box component="span" sx={{
            width: 12, height: 12, borderRadius: .5, border: 1,
            borderColor: hidden.has(column.key) ? 'divider' : 'primary.main',
            bgcolor: hidden.has(column.key) ? 'transparent' : 'primary.main',
          }}/>
          <Typography fontSize={12.5}>{column.label}</Typography>
        </Box>
      </MenuItem>)}
      <MenuItem dense onClick={() => setHidden(new Set())}>
        <Typography fontSize={12.5} color="primary">Show all columns</Typography>
      </MenuItem>
    </Menu>

    <Menu anchorEl={exportMenu} open={Boolean(exportMenu)} onClose={() => setExportMenu(null)}>
      <MenuItem onClick={() => { void runExport('csv') }}>CSV (server, audited)</MenuItem>
      <MenuItem onClick={() => { void runExport('xlsx') }}>Excel (server, audited)</MenuItem>
      <MenuItem onClick={() => { void runExport('pdf') }}>PDF of this view</MenuItem>
    </Menu>

    {rail && <DetailRail
      dataset={dataset}
      row={rail.row}
      mode={rail.mode}
      onClose={() => setRail(null)}
      onChanged={row => { setRail({ row, mode: 'view' }); void load() }}
      onDeleted={() => { void load() }}
    />}

    <PasteRows
      dataset={dataset}
      open={pasteOpen}
      onClose={() => setPasteOpen(false)}
      onDone={() => { void load() }}
    />

    {entitiesOpen && <EntityIndex
      open={entitiesOpen}
      datasetId={dataset.id}
      column={columns.find(column => column.key === linkColumnKey) ?? firstLinkColumn ?? null}
      onClose={() => setEntitiesOpen(false)}
      onLinked={() => { void load() }}
    />}
  </>
}
