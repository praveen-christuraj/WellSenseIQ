import { useCallback, useDeferredValue, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Alert, Box, Button, Checkbox, Chip, Collapse, Divider, IconButton, InputAdornment, Menu, MenuItem, Paper, TextField, Tooltip, Typography } from '@mui/material'
import { AddRounded, CloseRounded, DensityMediumRounded, DensitySmallRounded, DownloadRounded, FilterListRounded, SearchRounded, UploadRounded, ViewColumnOutlined } from '@mui/icons-material'
import { AgGridReact } from 'ag-grid-react'
import { AllCommunityModule, ModuleRegistry, themeQuartz, type ColDef, type GridApi } from 'ag-grid-community'
import { useColorMode } from '../context/ThemeContext'
import { control, gridThemeParams, motion } from '../designSystem'
import { DatasetState, ResetFiltersAction } from './ui/DatasetState'
import { exportColumns, exportCsv, exportPdf, exportXlsx } from '../lib/export'
import { watTodayIso } from '../lib/time'
ModuleRegistry.registerModules([AllCommunityModule])

type FieldKind = 'text' | 'date' | 'number' | 'boolean'
type FieldDef = { field: string; label: string; kind: FieldKind }
type Rule = { id: number; field: string; op: string; value: string; valueTo: string }
type RuleLogic = 'all' | 'any'
const OPS_BY_KIND: Record<FieldKind, string[]> = {
  text: ['contains', 'equals', 'starts with', 'ends with', 'is empty', 'is not empty'],
  date: ['on', 'before', 'after', 'between', 'is empty', 'is not empty'],
  number: ['equals', 'greater than', 'greater than or equal', 'less than', 'less than or equal', 'between', 'is empty', 'is not empty'],
  boolean: ['equals', 'is empty', 'is not empty'],
}

/**
 * Row-action columns follow one convention across every register: the header is
 * `ACTIONS` (the Database Browser's row link uses `OPEN`). DataTable freezes
 * that column to the right edge of the grid, so its buttons stay on screen
 * while the data columns scroll underneath. A page that sets its own `pinned`
 * (including `pinned: null` to opt out) is left untouched.
 */
const ACTION_HEADERS = new Set(['ACTIONS', 'OPEN'])
function pinActionColumns<T extends object>(columns: ColDef<T>[]): ColDef<T>[] {
  return columns.map(column => {
    const header = typeof column.headerName === 'string' ? column.headerName.trim().toUpperCase() : ''
    if (!ACTION_HEADERS.has(header) || column.pinned !== undefined) return column
    return { ...column, pinned: 'right' as const, lockPinned: true, suppressMovable: true, flex: 0 }
  })
}

/** Space kept free under a full-page grid so its bottom edge clears the fold. */
const FILL_BOTTOM_GAP = 20
/** A full-page grid never collapses below this, even on a short viewport. */
const FILL_MIN_HEIGHT = 288

function fieldDefs<T extends object>(columns: ColDef<T>[], rows: T[]): FieldDef[] {
  return columns
    .filter(c => c.field && c.headerName && c.headerName.toUpperCase() !== 'ACTIONS')
    .map(c => {
      const field = c.field as string
      const samples = rows.slice(0, 30).map(row => (row as Record<string, unknown>)[field]).filter(value => value !== null && value !== undefined && value !== '')
      const numericName = /(^|_)(amount|cost|rate|quantity|qty|depth|days|hours|percent|variance|total|budget|count|price|value|balance|meterage|duration)(_|$)/i.test(field)
      const numericStrings = samples.length > 0 && samples.every(value => typeof value === 'number' || (typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value))))
      const kind: FieldKind = /(_at|_date|date$|_on$)/i.test(field) || c.filter === 'agDateColumnFilter'
        ? 'date'
        : samples.some(value => typeof value === 'boolean') || field === 'is_active'
          ? 'boolean'
          : (c.filter === 'agNumberColumnFilter' || (numericName && numericStrings))
            ? 'number'
            : 'text'
      return { field, label: c.headerName as string, kind }
    })
}

export function DataTable<T extends object>({ rows, columns, rowKey = 'id', searchPlaceholder = 'Search records...', exportName = 'export', onImport, canExport = true, selectable = false, onSelectionChange, onExport, selectionResetKey, exportSelected = false, fillHeight = false, fillReserve = 0, isRowSelectable, columnsControl = false, rowHeight, onRowClicked, emptyAction }: {
  rows: T[]
  columns: ColDef<T>[]
  // Field that uniquely identifies a row, or a function that builds one from a row record.
  rowKey?: string | ((row: T) => string)
  searchPlaceholder?: string
  exportName?: string
  onImport?: () => void
  canExport?: boolean
  selectable?: boolean
  onSelectionChange?: (selectedRows: T[]) => void
  onExport?: (kind: 'csv' | 'xlsx' | 'pdf', recordCount: number) => Promise<void> | void
  /** Change this value to clear any current row selection in the grid. */
  selectionResetKey?: number | string
  /** Optionally export checked rows rather than the whole filtered view. */
  exportSelected?: boolean
  /**
   * Stretch the grid so its bottom edge meets the bottom of the page instead of
   * sizing to the row count. Use on pages whose only (or last) content is this
   * table — the registers (Rigs, Wells, Vendors, …). Leave it off where several
   * tables stack on one page (AFE estimate, daily cost sheet), where it would
   * push the following tables down by a whole screen each.
   */
  fillHeight?: boolean
  /** Extra pixels kept free below a `fillHeight` grid, e.g. for a footnote line under the table. */
  fillReserve?: number
  /** Rows for which the selection checkbox is hidden/disabled (e.g. a synthetic totals row). */
  isRowSelectable?: (row: T) => boolean
  /**
   * Add a “Columns” control to the toolbar: a menu of checkboxes that shows and
   * hides grid columns. Pinning and export are unaffected — exports carry every
   * column, so a hidden column can never silently vanish from a file.
   */
  columnsControl?: boolean
  /** Optional override for grid row height when columns render rich 2-line content. */
  rowHeight?: number
  /** Optional callback fired when a row is clicked. */
  onRowClicked?: (row: T) => void
  /** Optional next step shown when the table has no rows at all (e.g. “New well”). */
  emptyAction?: ReactNode
}) {
  const { mode } = useColorMode()
  const gridApi = useRef<GridApi<T> | null>(null)
  const gridWrapRef = useRef<HTMLDivElement | null>(null)
  const [fillPx, setFillPx] = useState<number | null>(null)
  const [search, setSearch] = useState('')
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [rules, setRules] = useState<Rule[]>([])
  const [ruleLogic, setRuleLogic] = useState<RuleLogic>('all')
  const [dateField, setDateField] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const [exportAnchor, setExportAnchor] = useState<null | HTMLElement>(null)
  const [columnsAnchor, setColumnsAnchor] = useState<null | HTMLElement>(null)
  const [hiddenFields, setHiddenFields] = useState<ReadonlySet<string>>(() => new Set())
  const [exportBusy, setExportBusy] = useState(false)
  const [pendingAudit, setPendingAudit] = useState<{ send: () => Promise<void> | void } | null>(null)
  const [exportError, setExportError] = useState('')
  const [pageSize, setPageSize] = useState(20)
  // Row density is a per-browser preference, shared by every register: 42px
  // comfortable or 34px compact. The grid header stays 36px in both.
  const [density, setDensity] = useState<'comfortable' | 'compact'>(() => {
    try { return localStorage.getItem('wcp-grid-density') === 'compact' ? 'compact' : 'comfortable' } catch { return 'comfortable' }
  })
  const changeDensity = (next: 'comfortable' | 'compact') => {
    setDensity(next)
    try { localStorage.setItem('wcp-grid-density', next) } catch { /* storage may be unavailable */ }
  }
  const effectiveRowHeight = rowHeight ?? (density === 'compact' ? control.gridRowCompact : control.gridRow)

  useEffect(() => {
    if (selectable && selectionResetKey !== undefined) gridApi.current?.deselectAll()
  }, [selectable, selectionResetKey])

  // Full-page height: size the grid so its bottom edge (in document space)
  // lands at the bottom of the first screenful, leaving FILL_BOTTOM_GAP +
  // fillReserve free. The app now draws at 1:1, but the element's effective zoom
  // is still measured rather than assumed, so viewport measurements are converted
  // back to layout pixels correctly if a density zoom is ever reintroduced.
  // Re-measures on window resize, after the filters panel finishes collapsing,
  // and whenever the page grows or shrinks above the grid (notices, banners).
  useLayoutEffect(() => {
    if (!fillHeight) return
    const wrap = gridWrapRef.current
    if (!wrap) return
    let frame = 0
    const measure = () => {
      const rect = wrap.getBoundingClientRect()
      if (!rect.height || !wrap.offsetHeight) return
      const zoom = rect.height / wrap.offsetHeight || 1
      const documentTop = rect.top + window.scrollY
      const available = (window.innerHeight - documentTop) / zoom - FILL_BOTTOM_GAP - fillReserve
      const next = Math.max(FILL_MIN_HEIGHT, Math.round(available))
      setFillPx(previous => (previous === next ? previous : next))
    }
    const schedule = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(measure)
    }
    schedule()
    // The filters Collapse animates for 260ms; measure again once it settles.
    const settle = window.setTimeout(schedule, 350)
    window.addEventListener('resize', schedule)
    const observer = typeof ResizeObserver !== 'undefined' && document.body ? new ResizeObserver(schedule) : null
    if (observer && document.body) observer.observe(document.body)
    return () => {
      cancelAnimationFrame(frame)
      window.clearTimeout(settle)
      window.removeEventListener('resize', schedule)
      observer?.disconnect()
    }
  }, [fillHeight, fillReserve, filtersOpen])

  const fields = useMemo(() => fieldDefs(columns, rows), [columns, rows])
  const dateFields = useMemo(() => fields.filter(f => f.kind === 'date'), [fields])
  const exportCols = useMemo(() => exportColumns(columns), [columns])
  const activeRules = useMemo(() => rules.filter(rule =>
    rule.op === 'is empty' || rule.op === 'is not empty' || (rule.value.trim() && (rule.op !== 'between' || rule.valueTo.trim())),
  ), [rules])
  const activeFilters = activeRules.length + (dateField && (dateFrom || dateTo) ? 1 : 0)
  const invalidDateRange = Boolean(dateField && dateFrom && dateTo && dateFrom > dateTo)

  const rawValue = (row: T, field: string) => (row as Record<string, unknown>)[field]

  // Quick search reads every column of every row, which is the most expensive
  // thing this component does. The searchable text of each row is therefore
  // built once per rows/columns change (memoised, in one pass), and the search
  // itself is deferred so a keystroke paints immediately and the filtered view
  // follows in the same frame instead of blocking the input.
  //
  // Filter rules and the date range keep their own memo: the grid has to know
  // how many rows matched *before* it can size itself, so that path stays
  // synchronous and only search is deferred.
  const rowText = useMemo(
    () => rows.map(row => exportCols.map(col => col.value(row).toLowerCase()).join('\u0001')),
    [rows, exportCols],
  )
  const deferredSearch = useDeferredValue(search)
  const searchNeedle = deferredSearch.trim().toLowerCase()

  const matchesRule = (row: T, rule: Rule) => {
    const raw = rawValue(row, rule.field)
    const text = String(raw ?? '').trim()
    if (rule.op === 'is empty') return text === ''
    if (rule.op === 'is not empty') return text !== ''
    if (!rule.value.trim()) return true
    if (!text) return false

    const field = fields.find(item => item.field === rule.field)
    if (field?.kind === 'number') {
      const value = Number(raw)
      const target = Number(rule.value)
      if (!Number.isFinite(value) || !Number.isFinite(target)) return false
      if (rule.op === 'greater than') return value > target
      if (rule.op === 'greater than or equal') return value >= target
      if (rule.op === 'less than') return value < target
      if (rule.op === 'less than or equal') return value <= target
      if (rule.op === 'between') {
        const upper = Number(rule.valueTo)
        return Number.isFinite(upper) && value >= target && value <= upper
      }
      return value === target
    }

    if (field?.kind === 'date') {
      const timestamp = raw instanceof Date ? raw.getTime() : typeof raw === 'number' ? raw : Date.parse(String(raw))
      if (!Number.isFinite(timestamp)) return false
      const day = new Date(timestamp).toISOString().slice(0, 10)
      if (rule.op === 'on') return day === rule.value
      if (rule.op === 'before') return day < rule.value
      if (rule.op === 'after') return day > rule.value
      if (rule.op === 'between') return Boolean(rule.valueTo) && day >= rule.value && day <= rule.valueTo
    }

    const value = text.toLocaleLowerCase()
    const target = rule.value.trim().toLocaleLowerCase()
    if (rule.op === 'contains') return value.includes(target)
    if (rule.op === 'equals') return value === target
    if (rule.op === 'starts with') return value.startsWith(target)
    if (rule.op === 'ends with') return value.endsWith(target)
    return true
  }

  const matchesRules = useCallback((row: T) => {
    const rulesMatch = activeRules.length === 0 || (ruleLogic === 'all'
      ? activeRules.every(rule => matchesRule(row, rule))
      : activeRules.some(rule => matchesRule(row, rule)))
    if (!rulesMatch) return false
    if (dateField && (dateFrom || dateTo)) {
      const value = rawValue(row, dateField)
      if (!value) return false
      const day = new Date(value as string).getTime()
      if (!Number.isFinite(day)) return false
      if (dateFrom && day < new Date(`${dateFrom}T00:00:00`).getTime()) return false
      if (dateTo && day > new Date(`${dateTo}T23:59:59.999`).getTime()) return false
    }
    return true
  }, [activeRules, ruleLogic, fields, dateField, dateFrom, dateTo])

  const visible = useMemo(() => {
    const matched: T[] = []
    for (let index = 0; index < rows.length; index += 1) {
      if (searchNeedle && !rowText[index].includes(searchNeedle)) continue
      if (matchesRules(rows[index])) matched.push(rows[index])
    }
    return matched
  }, [rows, rowText, searchNeedle, matchesRules])

  // Filtering starts the result set at page one so users never land on an empty
  // later page after narrowing the list.
  useEffect(() => {
    gridApi.current?.paginationGoToFirstPage()
  }, [searchNeedle, rules, ruleLogic, dateField, dateFrom, dateTo])

  // Grid skin comes from the shared design tokens, so it always matches the MUI theme.
  const gridTheme = useMemo(() => themeQuartz.withParams(gridThemeParams(mode)), [mode])
  // Only the grid sees the pinned copy; search/filter/export keep the page's columns.
  const gridColumns = useMemo(
    // `hide` declared on the defs keeps the Columns control consistent when the
    // grid re-applies its definitions (tab switches, column-set changes).
    () => pinActionColumns(columns).map(c => typeof c.field === 'string' && hiddenFields.has(c.field) ? { ...c, hide: true } : c),
    [columns, hiddenFields],
  )
  // AG Grid draws the header and the pagination bar inside the same box as the
  // rows, so a content-sized grid needs room for both (the pagination bar is
  // ~44px at the shared grid spacing) on top of the rows it can show.
  const gridChrome = control.gridHeader + 44
  const contentHeight = Math.min(720, Math.max(260, gridChrome + Math.min(visible.length, pageSize) * effectiveRowHeight))
  const gridHeight = fillHeight ? fillPx ?? contentHeight : contentHeight

  // The Columns control hides grid columns only; pinning and exports are untouched.
  const toggleable = useMemo(
    () => columns.filter(c => typeof c.field === 'string' && c.field && (c.headerName ?? '').toUpperCase() !== 'ACTIONS'),
    [columns],
  )
  const toggleField = (field: string) => {
    setHiddenFields(current => {
      const next = new Set(current)
      const hide = !next.has(field)
      if (hide) next.add(field)
      else next.delete(field)
      gridApi.current?.setColumnsVisible([field], !hide)
      return next
    })
  }
  const showAllColumns = () => {
    const fields = toggleable.map(c => c.field as string)
    gridApi.current?.setColumnsVisible(fields, true)
    setHiddenFields(new Set())
  }

  const sendAudit = async (send: () => Promise<void> | void) => {
    setExportBusy(true)
    try {
      await send()
      setPendingAudit(null)
    } catch {
      setPendingAudit({ send })
    } finally {
      setExportBusy(false)
    }
  }

  const doExport = async (kind: 'csv' | 'xlsx' | 'pdf') => {
    setExportAnchor(null)
    if (pendingAudit || exportBusy) return
    setExportBusy(true)
    setExportError('')
    const stamp = watTodayIso()
    const name = `${exportName}-${stamp}`
    try {
      const checked = exportSelected ? new Set(gridApi.current?.getSelectedRows()) : null
      const output = checked?.size ? visible.filter(row => checked.has(row)) : visible
      if (kind === 'csv') exportCsv(`${name}.csv`, output, exportCols)
      if (kind === 'xlsx') await exportXlsx(`${name}.xlsx`, output, exportCols)
      if (kind === 'pdf') await exportPdf(`${name}.pdf`, exportName, output, exportCols)
      // A receipt is written only after the client file generator succeeds.
      if (onExport) {
        const count = output.length
        await sendAudit(() => onExport(kind, count))
      }
    } catch (error) {
      setExportError(error instanceof Error ? error.message : 'Export could not be completed')
    } finally {
      setExportBusy(false)
    }
  }

  const updateRule = (id: number, patch: Partial<Rule>) => setRules(rs => rs.map(r => r.id === id ? { ...r, ...patch } : r))
  // A filter needs a real column. Tables whose cells are all computed expose no
  // field, so the button is disabled below rather than adding a rule whose column
  // select would have nothing to offer.
  const addRule = () => {
    const field = fields[0]
    setRules(rs => [...rs, {
      id: Date.now(),
      field: field?.field ?? '',
      op: field?.kind === 'number' ? 'equals' : field?.kind === 'date' ? 'on' : 'contains',
      value: '',
      valueTo: '',
    }])
  }
  const clearFilters = () => { setRules([]); setRuleLogic('all'); setDateField(''); setDateFrom(''); setDateTo('') }

  const searchActive = Boolean(search.trim())
  const filterChips: { key: string; label: string; onDelete: () => void }[] = [
    ...(ruleLogic === 'any' && activeRules.length > 1 ? [{ key: 'rule-logic', label: 'Match any condition', onDelete: () => setRuleLogic('all') }] : []),
    ...activeRules.map(rule => ({
      key: `rule-${rule.id}`,
      label: `${fields.find(field => field.field === rule.field)?.label ?? rule.field} ${rule.op}${rule.value ? ` ${rule.op === 'between' ? `${rule.value} → ${rule.valueTo}` : `“${rule.value}”`}` : ''}`,
      onDelete: () => setRules(list => list.filter(item => item.id !== rule.id)),
    })),
    ...(dateField && (dateFrom || dateTo) ? [{
      key: 'date-range',
      label: `${fields.find(f => f.field === dateField)?.label ?? 'Date'} ${dateFrom || 'start'} → ${dateTo || 'today'}`,
      onDelete: () => { setDateField(''); setDateFrom(''); setDateTo('') },
    }] : []),
  ]
  return <Paper variant="outlined" elevation={0} sx={{ borderColor: 'divider', overflow: 'hidden', borderRadius: '8px', bgcolor: 'background.paper' }}>
    {/* Fiori tool-header: the query lives on an inset band directly above the rows it governs. */}
    <Box sx={{ px: 1.5, py: 1.1, borderBottom: '1px solid', borderColor: 'divider', bgcolor: 'background.default' }}>
      <Box display="flex" justifyContent="space-between" alignItems="center" gap={1.5} flexWrap="wrap">
        <Box display="flex" alignItems="center" gap={1} flexWrap="wrap" sx={{ flex: 1, minWidth: 0 }}>
          <TextField
            placeholder={searchPlaceholder} aria-label={searchPlaceholder} value={search}
            onChange={e => setSearch(e.target.value)} size="small"
            sx={{ width: { xs: '100%', sm: 280 }, '& .MuiOutlinedInput-root': { bgcolor: 'background.paper' } }}
            InputProps={{
              startAdornment: <InputAdornment position="start"><SearchRounded sx={{ color: 'text.secondary', fontSize: 17 }}/></InputAdornment>,
              endAdornment: searchActive ? <InputAdornment position="end"><IconButton size="small" aria-label="Clear search" onClick={() => setSearch('')}><CloseRounded sx={{ fontSize: 16 }}/></IconButton></InputAdornment> : undefined,
            }}
          />
          <Button size="small" startIcon={<FilterListRounded sx={{ fontSize: 18 }}/>} onClick={() => setFiltersOpen(o => !o)} color={activeFilters ? 'primary' : 'inherit'} variant={activeFilters ? 'outlined' : 'text'} aria-expanded={filtersOpen} sx={{ fontWeight: 650 }}>Filters{activeFilters ? ` · ${activeFilters}` : ''}</Button>
          <Box sx={{ display: 'flex', alignItems: 'center', border: '1px solid', borderColor: 'divider', borderRadius: 1, p: .15, bgcolor: 'background.paper' }}>
            <Tooltip title="Comfortable rows (44 px)">
              <IconButton size="small" aria-label="Comfortable row density" aria-pressed={density === 'comfortable'} onClick={() => changeDensity('comfortable')} sx={{ color: density === 'comfortable' ? 'primary.main' : 'text.secondary', bgcolor: density === 'comfortable' ? 'action.selected' : 'transparent', borderRadius: .75 }}>
                <DensityMediumRounded sx={{ fontSize: 18 }}/>
              </IconButton>
            </Tooltip>
            <Tooltip title="Compact rows (36 px)">
              <IconButton size="small" aria-label="Compact row density" aria-pressed={density === 'compact'} onClick={() => changeDensity('compact')} sx={{ color: density === 'compact' ? 'primary.main' : 'text.secondary', bgcolor: density === 'compact' ? 'action.selected' : 'transparent', borderRadius: .75 }}>
                <DensitySmallRounded sx={{ fontSize: 18 }}/>
              </IconButton>
            </Tooltip>
          </Box>
          {columnsControl && <Button size="small" startIcon={<ViewColumnOutlined sx={{ fontSize: 18 }}/>} onClick={e => setColumnsAnchor(e.currentTarget)} color="inherit" aria-haspopup="menu" aria-expanded={!!columnsAnchor} sx={{ fontWeight: 650 }}>Columns{hiddenFields.size ? ` · ${hiddenFields.size} hidden` : ''}</Button>}
          {columnsControl && <Menu anchorEl={columnsAnchor} open={!!columnsAnchor} onClose={() => setColumnsAnchor(null)} PaperProps={{ sx: { maxHeight: 420, width: 320 } }}>
            <Box px={2} py={1} display="flex" justifyContent="space-between" alignItems="center" gap={1}>
              <Typography variant="caption" sx={{ textTransform: 'uppercase', letterSpacing: '.08em', fontWeight: 700 }} color="text.secondary">Visible columns</Typography>
              <Button size="small" color="inherit" onClick={showAllColumns} sx={{ minWidth: 0, fontSize: 11.5 }}>Show all</Button>
            </Box>
            <Divider />
            {toggleable.map(c => {
              const field = c.field as string
              const checked = !hiddenFields.has(field)
              return (
                <MenuItem key={field} dense onClick={() => toggleField(field)} sx={{ gap: 1.25 }}>
                  <Checkbox size="small" edge="start" checked={checked} tabIndex={-1} disableRipple inputProps={{ 'aria-label': `Show ${c.headerName}` }} sx={{ p: 0.25 }} />
                  <Typography fontSize={12} noWrap>{c.headerName}</Typography>
                </MenuItem>
              )
            })}
            <Divider />
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', px: 2, py: 1 }}>Exports always carry every column.</Typography>
          </Menu>}
          {onImport && <Button size="small" color="inherit" startIcon={<UploadRounded sx={{ fontSize: 18 }}/>} onClick={onImport}>Import</Button>}
          {canExport && <Button disabled={exportBusy || !!pendingAudit} size="small" color="inherit" startIcon={<DownloadRounded sx={{ fontSize: 18 }}/>} onClick={e => setExportAnchor(e.currentTarget)}>Export</Button>}
          {canExport && <Menu anchorEl={exportAnchor} open={!!exportAnchor} onClose={() => setExportAnchor(null)}>
            <MenuItem onClick={() => doExport('csv')}>Export as CSV (.csv)</MenuItem>
            <MenuItem onClick={() => doExport('xlsx')}>Export as Excel (.xlsx)</MenuItem>
            <MenuItem onClick={() => doExport('pdf')}>Export as PDF (.pdf)</MenuItem>
          </Menu>}
        </Box>
        <Typography fontSize={11.5} color="text.secondary" className="tnum" aria-live="polite" sx={{ whiteSpace: 'nowrap' }}>
          <Box component="span" sx={{ color: 'text.primary', fontWeight: 700 }}>{visible.length.toLocaleString()}</Box> of {rows.length.toLocaleString()} {rows.length === 1 ? 'record' : 'records'}
        </Typography>
      </Box>
      {(filterChips.length > 0 || searchActive) && <Box display="flex" alignItems="center" gap={.75} flexWrap="wrap" sx={{ mt: 1 }}>
        <Typography sx={{ fontSize: 11.5, fontWeight: 700, letterSpacing: '.08em', textTransform: 'uppercase', color: 'text.secondary' }}>Active</Typography>
        {searchActive && <Chip size="small" label={`Search: ${search.trim()}`} onDelete={() => setSearch('')} sx={{ height: 22, fontSize: 10.5, bgcolor: 'background.paper', border: '1px solid', borderColor: 'divider' }}/>}
        {filterChips.map(chip => <Chip key={chip.key} size="small" label={chip.label} onDelete={chip.onDelete} sx={{ height: 22, fontSize: 10.5, bgcolor: 'background.paper', border: '1px solid', borderColor: 'divider' }}/>)}
        <Button size="small" color="inherit" onClick={() => { setSearch(''); clearFilters() }} sx={{ minWidth: 0, py: 0, fontSize: 11.5 }}>Clear all</Button>
      </Box>}
    </Box>
    {pendingAudit && canExport && <Alert severity="warning" sx={{ mx: 1.75, mt: 1.25 }} action={<>
      <Button disabled={exportBusy} onClick={() => void sendAudit(pendingAudit.send)}>Retry receipt</Button>
      <Button disabled={exportBusy} onClick={() => setPendingAudit(null)}>Dismiss</Button>
    </>}>
      File generated. Audit confirmation failed. Retrying only sends the receipt and may duplicate an entry if the response was lost.
    </Alert>}
    {exportError && <Alert severity="error" onClose={() => setExportError('')} sx={{ mx: 1.75, mt: 1.25 }}>{exportError}</Alert>}
    <Collapse in={filtersOpen} unmountOnExit timeout={Number.parseInt(motion.enterDuration, 10)}>
      <Box sx={{ px: 1.5, py: 1.5, borderBottom: '1px solid', borderColor: 'divider', bgcolor: 'background.default' }}>
        <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: '8px', p: 1.75, bgcolor: 'background.paper' }}>
          <Box display="flex" justifyContent="space-between" alignItems="center" mb={1.5}>
            <Typography fontWeight={700} fontSize={11} textTransform="uppercase" letterSpacing={0.8} color="text.secondary">Filter conditions</Typography>
            <Box display="flex" gap={1}>
              {fields.length > 0 && <Button size="small" startIcon={<AddRounded sx={{ fontSize: 16 }}/>} onClick={addRule}>Add condition</Button>}
              {(rules.length > 0 || dateField) && <Button size="small" color="inherit" startIcon={<CloseRounded sx={{ fontSize: 16 }}/>} onClick={clearFilters}>Clear all</Button>}
            </Box>
          </Box>
          {rules.length === 0 && <Typography fontSize={12} color="text.secondary" mb={1.5}>No conditions. Quick search above covers all columns; add conditions for precise filtering.</Typography>}
          {activeRules.length > 1 && <Box display="flex" alignItems="center" gap={1} mb={1.5}>
            <TextField select size="small" label="Match" value={ruleLogic} onChange={event => setRuleLogic(event.target.value as RuleLogic)} sx={{ minWidth: 210 }}>
              <MenuItem value="all">All conditions must match</MenuItem>
              <MenuItem value="any">Any condition may match</MenuItem>
            </TextField>
            <Typography fontSize={11.5} color="text.secondary">Choose how these conditions work together. The date range still applies.</Typography>
          </Box>}
          {rules.map(rule => {
            const kind = fields.find(field => field.field === rule.field)?.kind ?? 'text'
            const operators = OPS_BY_KIND[kind]
            const invalidRange = rule.op === 'between' && Boolean(rule.value && rule.valueTo) &&
              (kind === 'number' ? Number(rule.value) > Number(rule.valueTo) : kind === 'date' && rule.value > rule.valueTo)
            return <Box key={rule.id} display="flex" gap={1} alignItems="center" flexWrap="wrap" mb={1}>
              <TextField select size="small" label="Column" value={rule.field} onChange={event => {
                const nextField = fields.find(field => field.field === event.target.value)
                const nextKind = nextField?.kind ?? 'text'
                updateRule(rule.id, {
                  field: event.target.value,
                  op: nextKind === 'number' ? 'equals' : nextKind === 'date' ? 'on' : 'contains',
                  value: '', valueTo: '',
                })
              }} sx={{ minWidth: 150 }}>
                {/* A stored rule can outlive the column it named (a tab change, a
                    narrower table). Offer the current columns plus that stale value,
                    so the select is never empty and the rule stays removable. */}
                {!fields.some(f => f.field === rule.field) && rule.field && (
                  <MenuItem value={rule.field}>{rule.field}</MenuItem>
                )}
                {fields.map(f => <MenuItem key={f.field} value={f.field}>{f.label}</MenuItem>)}
              </TextField>
              <TextField select size="small" label="Operator" value={rule.op} onChange={event => updateRule(rule.id, { op: event.target.value, value: '', valueTo: '' })} sx={{ minWidth: 150 }}>
                {operators.map(op => <MenuItem key={op} value={op}>{op}</MenuItem>)}
              </TextField>
              {rule.op !== 'is empty' && rule.op !== 'is not empty' && (kind === 'boolean'
                ? <TextField select size="small" label="Value" value={rule.value} onChange={event => updateRule(rule.id, { value: event.target.value })} sx={{ minWidth: 130 }}>
                    <MenuItem value="true">Yes</MenuItem><MenuItem value="false">No</MenuItem>
                  </TextField>
                : <>
                    <TextField
                      size="small"
                      type={kind === 'number' ? 'number' : kind === 'date' ? 'date' : 'text'}
                      label={rule.op === 'between' ? 'From' : 'Value'}
                      value={rule.value}
                      onChange={event => updateRule(rule.id, { value: event.target.value })}
                      inputProps={kind === 'number' ? { step: 'any' } : undefined}
                      InputLabelProps={kind === 'date' ? { shrink: true } : undefined}
                      error={invalidRange}
                      sx={{ minWidth: 150 }}
                    />
                    {rule.op === 'between' && <TextField
                      size="small"
                      type={kind === 'number' ? 'number' : kind === 'date' ? 'date' : 'text'}
                      label="To"
                      value={rule.valueTo}
                      onChange={event => updateRule(rule.id, { valueTo: event.target.value })}
                      inputProps={kind === 'number' ? { step: 'any' } : undefined}
                      InputLabelProps={kind === 'date' ? { shrink: true } : undefined}
                      error={invalidRange}
                      helperText={invalidRange ? 'End must be on or after the start.' : undefined}
                      sx={{ minWidth: 150 }}
                    />}
                  </>
              )}
              <IconButton size="small" aria-label="Remove condition" onClick={() => setRules(rs => rs.filter(item => item.id !== rule.id))}><CloseRounded sx={{ fontSize: 17 }}/></IconButton>
            </Box>
          })}
          <Divider sx={{ my: 2 }}/>
          <Typography fontWeight={800} fontSize={12} textTransform="uppercase" letterSpacing={0.8} mb={1.5}>Date &amp; date range</Typography>
          <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
            <TextField select size="small" label="Date column" value={dateField} onChange={e => setDateField(e.target.value)} sx={{ minWidth: 170 }}>
              <MenuItem value="">None</MenuItem>
              {dateFields.map(f => <MenuItem key={f.field} value={f.field}>{f.label}</MenuItem>)}
            </TextField>
            <TextField size="small" type="date" label="From" value={dateFrom} onChange={e => setDateFrom(e.target.value)} disabled={!dateField} error={invalidDateRange} InputLabelProps={{ shrink: true }}/>
            <Typography color="text.secondary" fontSize={12}>to</Typography>
            <TextField size="small" type="date" label="To" value={dateTo} onChange={e => setDateTo(e.target.value)} disabled={!dateField} error={invalidDateRange} helperText={invalidDateRange ? 'End must be on or after the start.' : undefined} InputLabelProps={{ shrink: true }}/>
          </Box>
        </Box>
      </Box>
    </Collapse>
    <Box ref={gridWrapRef} sx={{ height: gridHeight, width: '100%' }}>
      {visible.length === 0 ? <Box sx={{ height: '100%', display: 'grid', placeItems: 'center', px: 2, py: 3 }}>
        <DatasetState
          kind="empty"
          title={rows.length === 0 ? 'No records to show yet' : 'No records match this view'}
          message={rows.length === 0
            ? 'Records appear here once they exist in this workspace. Nothing has been filtered out.'
            : 'Remove a search term or condition to broaden the result. The active filters are listed above.'}
          action={rows.length === 0
            ? emptyAction
            : <ResetFiltersAction onReset={() => { setSearch(''); clearFilters() }}/>}
        />
      </Box> : <>
      {/* AG Grid positions popups from viewport measurements; body keeps them out of the application root's coordinate space. */}
      <AgGridReact<T>
        theme={gridTheme}
        onGridReady={event => { gridApi.current = event.api }}
        rowData={visible}
        columnDefs={gridColumns}
        defaultColDef={{ sortable: true, resizable: true, flex: 1, minWidth: 120 }}
        rowHeight={effectiveRowHeight}
        headerHeight={control.gridHeader}
        onRowClicked={onRowClicked ? (e => { if (e.data) onRowClicked(e.data as T) }) : undefined}
        pagination
        paginationPageSize={pageSize}
        paginationPageSizeSelector={[20, 50, 100]}
        popupParent={typeof document === 'undefined' ? null : document.body}
        onPaginationChanged={e => setPageSize(e.api.paginationGetPageSize())}
        rowSelection={selectable ? { mode: 'multiRow', checkboxes: true, headerCheckbox: true, selectAll: 'filtered' } : undefined}
        onSelectionChanged={event => onSelectionChange?.(event.api.getSelectedRows())}
        isRowSelectable={isRowSelectable ? (p => isRowSelectable(p.data as T)) : undefined}
        getRowId={p => {
          const data = p.data as Record<string, unknown>
          const value = typeof rowKey === 'function' ? (rowKey as (row: T) => string)(p.data as T) : data[rowKey]
          return String(value ?? '')
        }}
        suppressCellFocus
      />
      </>}
    </Box>
  </Paper>
}
