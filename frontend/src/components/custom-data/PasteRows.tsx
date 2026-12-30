import { useMemo, useState } from 'react'
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import { api, body } from '../../lib/api'
import { parseEditValue, type Column, type Dataset } from '../../lib/customData'

const MAX_PASTE_ROWS = 500

type Candidate = {
  rowNo: number
  values: Record<string, unknown>
  problems: string[]
}

/**
 * Paste multi-row entry (§5.1.4): pasted tab-separated rows are mapped onto
 * the dataset's columns, previewed with per-row problems, then written one by
 * one through the ordinary create endpoint — so every pasted row is validated
 * and audited exactly like a typed one. Large loads belong in the importer.
 */
export function PasteRows({ dataset, open, onClose, onDone }: {
  dataset: Dataset
  open: boolean
  onClose: () => void
  onDone: () => void
}) {
  const [text, setText] = useState('')
  const [stage, setStage] = useState<'paste' | 'preview' | 'result'>('paste')
  const [busy, setBusy] = useState(false)
  const [failures, setFailures] = useState<{ row: number; problem: string }[]>([])
  const [imported, setImported] = useState(0)

  const parsed = useMemo(() => parsePaste(text, dataset.columns), [text, dataset.columns])
  const columns = dataset.columns
  const previewColumns = columns.filter(column => parsed.mapping[column.key] !== undefined).slice(0, 6)

  const close = () => {
    if (busy) return
    setStage('paste')
    setText('')
    setFailures([])
    setImported(0)
    onClose()
  }

  const commit = async () => {
    setBusy(true)
    const failed: { row: number; problem: string }[] = []
    let done = 0
    for (const candidate of parsed.rows) {
      if (candidate.problems.length) {
        failed.push({ row: candidate.rowNo, problem: candidate.problems.join('; ') })
        continue
      }
      try {
        await api(`/custom-data/datasets/${dataset.id}/rows`, {
          method: 'POST', body: body({ values: candidate.values }),
        })
        done += 1
      } catch (caught) {
        failed.push({
          row: candidate.rowNo,
          problem: caught instanceof Error ? caught.message : 'The row could not be added',
        })
      }
    }
    setImported(done)
    setFailures(failed)
    setStage('result')
    setBusy(false)
    onDone()
  }

  return <Dialog open={open} onClose={close} fullWidth maxWidth="md">
    <DialogTitle>Paste rows into {dataset.name}</DialogTitle>
    <DialogContent dividers>
      {stage === 'paste' && <Box display="grid" gap={1.5}>
        <Typography fontSize={12.5} color="text.secondary">
          Paste tab-separated rows copied from Excel or Sheets. The first row must be the header — headers are
          matched to column labels or keys. Up to {MAX_PASTE_ROWS} rows at a time; use Import for larger files.
        </Typography>
        <TextField
          multiline minRows={8} maxRows={16} fullWidth placeholder={'Well\tSpud Date\tPlanned Days\nW1\t2016-03-14\t45'}
          value={text} onChange={event => setText(event.target.value)}
          inputProps={{ 'aria-label': 'Pasted rows' }}
        />
        {text.trim() && parsed.rows.length === 0 && <Alert severity="warning">
          No data rows found under the header.
        </Alert>}
        {parsed.ignoredHeaders.length > 0 && <Alert severity="info">
          Ignored headers (no matching column): {parsed.ignoredHeaders.join(', ')}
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
          Rows with problems are skipped below; fix them in the paste or add them manually.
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
        {parsed.rows.length > 50 && <Typography fontSize={12} color="text.secondary">
          Showing the first 50 of {parsed.rows.length} rows.
        </Typography>}
      </Box>}

      {stage === 'result' && <Box display="grid" gap={1.5}>
        <Alert severity={failures.length ? 'warning' : 'success'}>
          {imported} row{imported === 1 ? '' : 's'} added
          {failures.length ? `, ${failures.length} refused (see below)` : ''}.
        </Alert>
        {failures.length > 0 && <Box sx={{ maxHeight: 260, overflow: 'auto', border: 1, borderColor: 'divider', borderRadius: 1 }}>
          <Table size="small" stickyHeader>
            <TableHead><TableRow>
              <TableCell sx={{ fontWeight: 700, width: 60 }}>ROW</TableCell>
              <TableCell sx={{ fontWeight: 700 }}>PROBLEM</TableCell>
            </TableRow></TableHead>
            <TableBody>
              {failures.map((failure, index) => <TableRow key={index}>
                <TableCell className="tnum">{failure.row}</TableCell>
                <TableCell sx={{ fontSize: 12.5 }}>{failure.problem}</TableCell>
              </TableRow>)}
            </TableBody>
          </Table>
        </Box>}
      </Box>}
    </DialogContent>
    <DialogActions>
      {stage === 'paste' && <>
        <Button onClick={close}>Cancel</Button>
        <Button variant="contained" disabled={!parsed.rows.length} onClick={() => setStage('preview')}>
          Preview {parsed.rows.length} row{parsed.rows.length === 1 ? '' : 's'}
        </Button>
      </>}
      {stage === 'preview' && <>
        <Button disabled={busy} onClick={() => setStage('paste')}>Back</Button>
        <Button variant="contained" disabled={busy} onClick={() => { void commit() }}>
          {busy ? 'Adding…' : 'Add the ready rows'}
        </Button>
      </>}
      {stage === 'result' && <Button variant="contained" onClick={close}>Done</Button>}
    </DialogActions>
  </Dialog>
}


function splitLine(line: string): string[] {
  if (line.includes('\t')) return line.split('\t')
  // Minimal CSV fallback for comma pastes (no quoted-cell handling needed for
  // a quick entry aid; the importer is the path for real files).
  return line.split(',')
}

function parsePaste(text: string, columns: Column[]): {
  mapping: Record<string, string>
  ignoredHeaders: string[]
  rows: Candidate[]
} {
  const lines = text.split(/\r\n|\r|\n/).filter(line => line.trim().length > 0)
  if (lines.length < 2) return { mapping: {}, ignoredHeaders: [], rows: [] }
  const headers = splitLine(lines[0]).map(header => header.trim())
  const byLabelOrKey = new Map<string, Column>()
  columns.forEach(column => {
    byLabelOrKey.set(column.key.toLowerCase(), column)
    byLabelOrKey.set(column.label.toLowerCase(), column)
  })
  const mapping: Record<string, string> = {}
  const ignoredHeaders: string[] = []
  headers.forEach(header => {
    const column = byLabelOrKey.get(header.toLowerCase())
    if (column && mapping[column.key] === undefined) mapping[column.key] = header
    else ignoredHeaders.push(header)
  })
  const mappedColumns = columns.filter(column => mapping[column.key] !== undefined)
  const headerIndex = new Map(mappedColumns.map(column => [column.key, headers.indexOf(mapping[column.key])]))
  const rows: Candidate[] = lines.slice(1, MAX_PASTE_ROWS + 1).map((line, index) => {
    const cells = splitLine(line)
    const values: Record<string, unknown> = {}
    const problems: string[] = []
    for (const column of mappedColumns) {
      const raw = cells[headerIndex.get(column.key) ?? -1] ?? ''
      values[column.key] = parseEditValue(column, raw)
      if (column.required && String(raw).trim() === '') problems.push(`${column.label} is required`)
    }
    for (const column of columns) {
      if (column.required && mapping[column.key] === undefined) {
        problems.push(`${column.label} is required but has no pasted column`)
      }
    }
    return { rowNo: index + 2, values, problems: Array.from(new Set(problems)) }
  })
  return { mapping, ignoredHeaders, rows }
}
