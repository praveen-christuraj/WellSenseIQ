import {
  Alert, Box, Button, Chip, MenuItem, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import { CheckCircleOutlineRounded, ErrorOutlineRounded } from '@mui/icons-material'
import { formatValue, MODES, type Column, type ImportCommitResult, type ImportMode, type ImportPreview } from '../../lib/customData'

const DATE_ORDERS = [
  { value: 'dmy', label: 'Day / Month / Year (14/03/2016)' },
  { value: 'mdy', label: 'Month / Day / Year (03/14/2016)' },
  { value: 'iso', label: 'Year-Month-Day (2016-03-14)' },
]

/**
 * The mapping step (§5.3, figure 03): every file header is pointed at a
 * dataset column (or ignored), the date order is chosen once for the file, and
 * the validation preview shows exactly what will happen before anything is
 * written.
 */
export function ImportMapping({ preview, columns, mapping, dateOrder, mode, errorPolicy, hasKey, hasRows,
  onMapping, onDateOrder, onMode, onErrorPolicy }: {
  preview: ImportPreview
  columns: Column[]
  mapping: Record<string, string>
  dateOrder: string
  mode: ImportMode
  errorPolicy: 'skip' | 'block'
  hasKey: boolean
  hasRows: boolean
  onMapping: (mapping: Record<string, string>) => void
  onDateOrder: (order: string) => void
  onMode: (mode: ImportMode) => void
  onErrorPolicy: (policy: 'skip' | 'block') => void
}) {
  const usedKeys = new Set(Object.values(mapping).filter(Boolean))
  const sampleColumns = columns.filter(column => Object.values(mapping).includes(column.key)).slice(0, 6)

  return <Box display="grid" gap={2}>
    {preview.same_file_warning && <Alert severity="warning">{preview.same_file_warning}</Alert>}

    <Box display="flex" gap={1} flexWrap="wrap">
      <Chip color={preview.error_rows ? 'warning' : 'success'} label={`${preview.valid_rows} valid rows`}/>
      <Chip color={preview.error_rows ? 'error' : 'default'} label={`${preview.error_rows} row${preview.error_rows === 1 ? '' : 's'} with problems`}/>
      {preview.duplicate_rows > 0 && <Chip color="warning" label={`${preview.duplicate_rows} duplicate key${preview.duplicate_rows === 1 ? '' : 's'} in file`}/>}
      <Chip variant="outlined" label={`${preview.total_rows} rows in file`}/>
    </Box>

    <Box>
      <Typography fontSize={12.5} fontWeight={700} mb={1}>HEADER MAPPING</Typography>
      <Box sx={{ maxHeight: 260, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 1 }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 700 }}>FILE HEADER</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>DATASET COLUMN</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {preview.headers.map(header => <TableRow key={header}>
              <TableCell sx={{ fontFamily: 'monospace', fontSize: 12.5 }}>{header}</TableCell>
              <TableCell>
                <TextField select size="small" value={mapping[header] ?? ''} sx={{ minWidth: 220 }}
                  onChange={event => onMapping({ ...mapping, [header]: event.target.value })}>
                  <MenuItem value=""><em>Ignore this column</em></MenuItem>
                  {columns.map(column => <MenuItem key={column.key} value={column.key}
                    disabled={column.key !== (mapping[header] ?? '') && usedKeys.has(column.key)}>
                    {column.label} ({column.key}){column.required ? ' *' : ''}
                  </MenuItem>)}
                </TextField>
              </TableCell>
            </TableRow>)}
          </TableBody>
        </Table>
      </Box>
    </Box>

    <Box display="flex" gap={2} flexWrap="wrap" alignItems="flex-start">
      <TextField select size="small" label="Date order in this file" value={dateOrder} sx={{ minWidth: 300 }}
        onChange={event => onDateOrder(event.target.value)}>
        {DATE_ORDERS.map(order => <MenuItem key={order.value} value={order.value}>{order.label}</MenuItem>)}
      </TextField>
      <TextField select size="small" label="Rows with problems" disabled={mode === 'replace'} value={errorPolicy} sx={{ minWidth: 280 }}
        onChange={event => onErrorPolicy(event.target.value as 'skip' | 'block')}>
        <MenuItem value="skip">Import valid rows, report the skipped ones</MenuItem>
        <MenuItem value="block">Block until the file is fixed</MenuItem>
      </TextField>
    </Box>

    <Box>
      <Typography fontSize={12.5} fontWeight={700} mb={1}>MODE</Typography>
      <Box display="flex" gap={1} flexWrap="wrap">
        {MODES.map(item => {
          const disabled = (item.value === 'update' || item.value === 'upsert') && !hasKey
          return <Button key={item.value} size="small" variant={mode === item.value ? 'contained' : 'outlined'}
            disabled={disabled}
            onClick={() => onMode(item.value)}>
            {item.label}
          </Button>
        })}
      </Box>
      <Typography fontSize={11.5} color="text.secondary" mt={.75}>
        {!hasKey
          ? 'Update by key and Upsert need a key column — mark one in the designer first.'
          : MODES.find(item => item.value === mode)?.help}
        {mode === 'replace' && hasRows ? ' This archives the current rows for recovery — it needs the replace permission and an explicit confirmation.' : ''}
      </Typography>
    </Box>

    {preview.errors.length > 0 && <Box>
      <Typography fontSize={12.5} fontWeight={700} mb={1} display="flex" alignItems="center" gap={.5}>
        <ErrorOutlineRounded sx={{ fontSize: 16, color: 'warning.main' }}/> PROBLEMS (first {preview.errors.length})
      </Typography>
      <Box sx={{ maxHeight: 220, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 1 }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 700, width: 70 }}>ROW</TableCell>
              <TableCell sx={{ fontWeight: 700, width: 140 }}>COLUMN</TableCell>
              <TableCell sx={{ fontWeight: 700, width: 140 }}>VALUE</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>PROBLEM</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {preview.errors.map((error, index) => <TableRow key={index}>
              <TableCell className="tnum">{error.row}</TableCell>
              <TableCell>{error.label || error.column || '—'}</TableCell>
              <TableCell sx={{ fontFamily: 'monospace', fontSize: 12 }}>{error.value || '—'}</TableCell>
              <TableCell sx={{ fontSize: 12.5 }}>{error.problem}</TableCell>
            </TableRow>)}
          </TableBody>
        </Table>
      </Box>
    </Box>}

    {preview.sample.length > 0 && <Box>
      <Typography fontSize={12.5} fontWeight={700} mb={1} display="flex" alignItems="center" gap={.5}>
        <CheckCircleOutlineRounded sx={{ fontSize: 16, color: 'success.main' }}/> SAMPLE (first {preview.sample.length} valid rows)
      </Typography>
      <Box sx={{ maxHeight: 220, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 1 }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell sx={{ fontWeight: 700, width: 60 }}>ROW</TableCell>
              {sampleColumns.map(column => <TableCell key={column.key} sx={{ fontWeight: 700 }}>{column.label}</TableCell>)}
            </TableRow>
          </TableHead>
          <TableBody>
            {preview.sample.map(item => <TableRow key={item.row}>
              <TableCell className="tnum">{item.row}</TableCell>
              {sampleColumns.map(column => <TableCell key={column.key} sx={{ fontSize: 12.5 }}>
                {formatValue(column, item.values[column.key])}
              </TableCell>)}
            </TableRow>)}
          </TableBody>
        </Table>
      </Box>
    </Box>}
  </Box>
}

/** The commit result card: what landed, what did not, and where to go next. */
export function ImportResult({ result, columns }: { result: ImportCommitResult; columns: Column[] }) {
  return <Box display="grid" gap={1.5}>
    <Alert severity={result.errors.length ? 'warning' : 'success'}>
      <Typography fontSize={13} fontWeight={700}>
        {result.imported_rows} row{result.imported_rows === 1 ? '' : 's'} imported
        {result.unchanged_rows ? `, ${result.unchanged_rows} unchanged` : ''}
        {result.deleted_rows ? `, ${result.deleted_rows} replaced` : ''}
        {result.replayed ? ', replayed result (no rows written twice)' : ''}
        {result.skipped_rows ? `, ${result.skipped_rows} skipped` : ''}
        {result.links_matched ? `, ${result.links_matched} value${result.links_matched === 1 ? '' : 's'} matched to existing entities` : ''}
      </Typography>
      <Typography fontSize={12} color="text.secondary" mt={.25}>
        Batch {result.import_id.slice(0, 8)} · {result.mode} · {result.status}
      </Typography>
    </Alert>
    {result.errors.length > 0 && <Box sx={{ maxHeight: 240, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 1 }}>
      <Table size="small" stickyHeader>
        <TableHead>
          <TableRow>
            <TableCell sx={{ fontWeight: 700, width: 70 }}>ROW</TableCell>
            <TableCell sx={{ fontWeight: 700 }}>PROBLEM</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {result.errors.map((error, index) => <TableRow key={index}>
            <TableCell className="tnum">{error.row}</TableCell>
            <TableCell sx={{ fontSize: 12.5 }}>
              {error.label ? `${error.label}: ` : ''}{error.problem}
              {error.value ? ` (${error.value})` : ''}
            </TableCell>
          </TableRow>)}
        </TableBody>
      </Table>
    </Box>}
    {columns.length === 0 && <Typography fontSize={12} color="text.secondary">—</Typography>}
  </Box>
}
