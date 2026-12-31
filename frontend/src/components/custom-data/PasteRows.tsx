import { useMemo, useState } from 'react'
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import { api, body } from '../../lib/api'
import { type Column, type Dataset } from '../../lib/customData'

const MAX_PASTE_ROWS = 500

type Candidate = {
  rowNo: number
  values: Record<string, unknown>
  problems: string[]
}

export function PasteRows({ dataset, open, onClose, onDone }: {
  dataset: Dataset
  open: boolean
  onClose: () => void
  onDone: () => void
}) {
  const [text, setText] = useState('')
  const [stage, setStage] = useState<'paste' | 'preview' | 'result'>('paste')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [token, setToken] = useState('')
  const [imported, setImported] = useState(0)

  const parsed = useMemo(() => parsePaste(text, dataset.columns), [text, dataset.columns])
  const columns = dataset.columns
  const previewColumns = columns.filter(column => parsed.mapping[column.key] !== undefined).slice(0, 6)

  const close = () => {
    if (busy) return
    if (text.trim() && stage !== 'result' && !window.confirm('Discard the pasted rows?')) return
    setStage('paste')
    setText('')
    setError('')
    setToken('')
    setImported(0)
    onClose()
  }

  const commit = async () => {
    setBusy(true)
    setError('')
    try {
      const result = await api<{ imported_rows: number }>(`/custom-data/datasets/${dataset.id}/rows/paste`, {
        method: 'POST', body: body({ rows: parsed.rows.map(candidate => candidate.values),
          expected_schema_version: dataset.schema_version, token }),
      })
      setImported(result.imported_rows)
      setStage('result')
      onDone()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Unable to confirm paste. Retry with the same rows.')
    } finally {
      setBusy(false)
    }
  }

  return <Dialog open={open} onClose={close} fullWidth maxWidth="md">
    <DialogTitle>Paste rows into {dataset.name}</DialogTitle>
    <DialogContent dividers>
      {error && <Alert severity="error">{error}</Alert>}
      {stage === 'paste' && <Box display="grid" gap={1.5}>
        <Typography fontSize={12.5} color="text.secondary">
          Paste tab-separated rows copied from Excel or Sheets. The first row must be the header — headers are
          matched to column labels or keys. Up to {MAX_PASTE_ROWS} rows at a time; use Import for larger files.
        </Typography>
        <TextField
          multiline minRows={8} maxRows={16} fullWidth placeholder={'Well\tSpud Date\tPlanned Days\nW1\t2016-03-14\t45'}
          value={text} onChange={event => {
            setText(event.target.value)
            setError('')
            setToken(Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16).padStart(8, '0')).join(''))
          }}
          inputProps={{ 'aria-label': 'Pasted rows' }}
        />
        {text.trim() && parsed.rows.length === 0 && !parsed.ignoredHeaders.length && <Alert severity="warning">
          No data rows found under the header.
        </Alert>}
        {parsed.ignoredHeaders.length > 0 && <Alert severity="info">
          Resolve these issues before continuing. {parsed.ignoredHeaders.join(', ')}
        </Alert>}
      </Box>}

      {stage === 'preview' && <Box display="grid" gap={1.5}>
        <Box display="flex" gap={1} flexWrap="wrap">
          <Chip color="success" label={`${parsed.rows.filter(row => !row.problems.length).length} row(s) ready`}/>
          <Chip color={parsed.rows.some(row => row.problems.length) ? 'error' : 'default'}
            label={`${parsed.rows.filter(row => row.problems.length).length} with problems`}/>
          <Chip variant="outlined" label={`${parsed.rows.length} pasted`}/>
        </Box>
        {parsed.rows.filter(row => row.problems.length).length > 0 && <Alert severity="warning">
          Correct all rows before adding this batch.
        </Alert>}
        <Box sx={{ maxHeight: 300, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 1 }}>
          <Table size="small" stickyHeader>
            <TableHead>
              <TableRow>
                <TableCell sx={{ fontWeight: 700, width: 50 }}>ROW</TableCell>
                {previewColumns.map(column => <TableCell key={column.key} sx={{ fontWeight: 700 }}>{column.label}</TableCell>)}
                <TableCell sx={{ fontWeight: 700 }}>PROBLEM</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {parsed.rows.slice(0, 50).map(candidate => <TableRow key={candidate.rowNo}>
                <TableCell className="tnum">{candidate.rowNo}</TableCell>
                {previewColumns.map(column => <TableCell key={column.key} sx={{ fontSize: 12.5 }}>
                  {String(candidate.values[column.key] ?? '') || '—'}
                </TableCell>)}
                <TableCell sx={{ fontSize: 12.5, color: candidate.problems.length ? 'error.main' : 'text.secondary' }}>
                  {candidate.problems.join('; ') || '—'}
                </TableCell>
              </TableRow>)}
            </TableBody>
          </Table>
        </Box>
        {parsed.rows.slice(50).filter(row => row.problems.length).map(row =>
          <Typography key={row.rowNo} color="error">Row {row.rowNo} · {row.problems.join(', ')}</Typography>)}
        {parsed.rows.length > 50 && <Typography fontSize={12} color="text.secondary">
          Showing the first 50 of {parsed.rows.length} rows.
        </Typography>}
      </Box>}

      {stage === 'result' && <Alert severity="success">{imported} rows added.</Alert>}
    </DialogContent>
    <DialogActions>
      {stage === 'paste' && <>
        <Button onClick={close}>Cancel</Button>
        <Button variant="contained" disabled={!parsed.rows.length || Boolean(parsed.ignoredHeaders.length)} onClick={() => setStage('preview')}>
          Preview {parsed.rows.length} row{parsed.rows.length === 1 ? '' : 's'}
        </Button>
      </>}
      {stage === 'preview' && <>
        <Button disabled={busy} onClick={() => setStage('paste')}>Back</Button>
        <Button variant="contained" disabled={busy || parsed.rows.some(row => row.problems.length > 0)} onClick={() => { void commit() }}>
          {busy ? 'Adding…' : 'Add all rows'}
        </Button>
      </>}
      {stage === 'result' && <Button variant="contained" onClick={close}>Done</Button>}
    </DialogActions>
  </Dialog>
}


function parsePaste(text: string, columns: Column[]): {
  mapping: Record<string, string>
  ignoredHeaders: string[]
  rows: Candidate[]
} {
  const lines = text.split(/\r\n|\r|\n/).filter(line => line.trim().length > 0)
  if (lines.length < 2) return { mapping: {}, ignoredHeaders: [], rows: [] }
  if (lines.length > MAX_PASTE_ROWS + 1) return { mapping: {}, ignoredHeaders: ['Too many rows. Use Import for more than 500 rows.'], rows: [] }
  const delimiter = lines[0].includes('\t') ? '\t' : ','
  const headers = lines[0].split(delimiter).map(header => header.trim())
  const byLabelOrKey = new Map<string, Column | null>()
  columns.forEach(column => {
    for (const name of new Set([column.key.toLowerCase(), column.label.toLowerCase()])) {
      byLabelOrKey.set(name, byLabelOrKey.has(name) ? null : column)
    }
  })
  const mapping: Record<string, string> = {}
  const ignoredHeaders: string[] = []
  headers.forEach(header => {
    const column = byLabelOrKey.get(header.toLowerCase())
    if (column && mapping[column.key] === undefined) mapping[column.key] = header
    else ignoredHeaders.push(`Unknown or duplicate header: ${header || '(blank)'}`)
  })
  const mappedColumns = columns.filter(column => mapping[column.key] !== undefined)
  const headerIndex = new Map(mappedColumns.map(column => [column.key, headers.indexOf(mapping[column.key])]))
  const rows: Candidate[] = lines.slice(1).map((line, index) => {
    const cells = line.split(delimiter)
    const values: Record<string, unknown> = {}
    const problems: string[] = []
    if (cells.length !== headers.length) problems.push('Column count differs from header')
    if (line.includes('"')) problems.push('Use file import for quoted fields')
    for (const column of mappedColumns) {
      const raw = cells[headerIndex.get(column.key) ?? -1] ?? ''
      values[column.key] = raw
      if ((column.required || column.is_key) && String(raw).trim() === '') problems.push(`${column.label} is required`)
    }
    for (const column of columns) {
      if ((column.required || column.is_key) && mapping[column.key] === undefined) {
        problems.push(`${column.label} is required but has no pasted column`)
      }
    }
    return { rowNo: index + 2, values, problems: Array.from(new Set(problems)) }
  })
  return { mapping, ignoredHeaders, rows }
}
