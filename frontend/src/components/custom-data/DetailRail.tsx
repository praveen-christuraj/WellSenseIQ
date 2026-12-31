import { useEffect, useMemo, useState } from 'react'
import {
  Alert, Box, Button, Chip, Divider, Drawer, IconButton, MenuItem, TextField, Typography,
} from '@mui/material'
import { CloseRounded, DeleteOutlineRounded, EditOutlined, RestoreRounded, SaveRounded, OpenInNewOutlined } from '@mui/icons-material'
import { api, body } from '../../lib/api'
import { useAuth } from '../../context/AuthContext'
import {
  editValue, formatValue, getRowHistory, parseEditValue,
  type Column, type Dataset, type ImportSummary, type Row, type RowHistory,
} from '../../lib/customData'

const LINK_LABEL: Record<string, string> = { wells: 'Well', rigs: 'Rig', blocks: 'Block' }

/**
 * The detail rail (§5.4): one row, every column, its provenance and its
 * actions. Reading is the default; Edit switches the values into typed inputs
 * and saves through the ordinary row-update endpoint, so an edit is validated
 * and audited exactly like an import.
 */
export function DetailRail({ dataset, row, mode, onClose, onChanged, onDeleted }: {
  dataset: Dataset
  /** The row being viewed; null with mode 'new' opens a blank create form. */
  row: Row | null
  mode: 'view' | 'edit' | 'new'
  onClose: () => void
  onChanged: (row: Row) => void
  onDeleted: () => void
}) {
  const { can } = useAuth()
  const [editing, setEditing] = useState(mode !== 'view')
  const [values, setValues] = useState<Record<string, unknown>>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [batch, setBatch] = useState<ImportSummary | null>(null)
  const [history, setHistory] = useState<RowHistory | null>(null)
  const [conflict, setConflict] = useState(false)

  const columns = dataset.columns
  const open = mode === 'new' || Boolean(row)

  useEffect(() => {
    setEditing(mode !== 'view')
    setError('')
    setConflict(false)
    setHistory(null)
    if (row) {
      void getRowHistory(dataset.id, row.id).then(setHistory).catch(() => setHistory(null))
    }
    const initial: Record<string, unknown> = {}
    if (mode === 'new') {
      columns.forEach(column => { initial[column.key] = column.data_type === 'boolean' ? false : '' })
    } else {
      columns.forEach(column => { initial[column.key] = row?.values[column.key] ?? '' })
    }
    setValues(initial)
    // Provenance: the batch file behind this row, resolved once.
    setBatch(null)
    if (row?.import_batch_id) {
      void api<{ items: ImportSummary[] }>(`/custom-data/datasets/${dataset.id}/imports`)
        .then(result => setBatch(result.items.find(item => item.id === row.import_batch_id) ?? null))
        .catch(() => setBatch(null))
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [row, mode, dataset.id])

  const save = async () => {
    setBusy(true); setError('')
    try {
      const payload = {
        values: Object.fromEntries(columns.map(column => [column.key, parseEditValue(column, editValue(column, values[column.key]))])),
        // Optimistic concurrency: the server refuses the save if the row moved.
        ...(mode !== 'new' && row ? { expected_revision: row.revision } : {}),
      }
      const saved = mode === 'new'
        ? await api<Row>(`/custom-data/datasets/${dataset.id}/rows`, { method: 'POST', body: body(payload) })
        : await api<Row>(`/custom-data/datasets/${dataset.id}/rows/${row!.id}`, { method: 'PUT', body: body(payload) })
      onChanged(saved)
      if (mode === 'new') onClose()
      else setEditing(false)
    } catch (caught) {
      const message = caught instanceof Error ? caught.message : ''
      if (message.includes('revision')) {
        // Someone saved first: keep the draft, offer a reload instead of losing it silently.
        setConflict(true)
      } else {
        setError(message || 'The row could not be saved')
      }
    } finally {
      setBusy(false)
    }
  }

  const reloadRow = async () => {
    if (!row) return
    setBusy(true)
    try {
      const fresh = await api<Row>(`/custom-data/datasets/${dataset.id}/rows/${row.id}`)
      const initial: Record<string, unknown> = {}
      columns.forEach(column => { initial[column.key] = fresh.values[column.key] ?? '' })
      setValues(initial)
      setEditing(false)
      setConflict(false)
      setError('')
      onChanged(fresh)
      void getRowHistory(dataset.id, fresh.id).then(setHistory).catch(() => undefined)
      // The `row` prop lags one render behind the grid reload; the history
      // fetch above already reflects the fresh revision.
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The row could not be reloaded')
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    if (!row) return
    setBusy(true); setError('')
    try {
      await api(`/custom-data/datasets/${dataset.id}/rows/${row.id}?expected_revision=${row.revision}`, { method: 'DELETE' })
      onDeleted()
      onClose()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The row could not be deleted')
    } finally {
      setBusy(false)
    }
  }

  const restore = async () => {
    if (!row) return
    setBusy(true); setError('')
    try {
      const restored = await api<Row>(`/custom-data/datasets/${dataset.id}/rows/${row.id}/restore?expected_revision=${row.revision}`, { method: 'POST' })
      onChanged(restored)
      onClose()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The row could not be restored')    } finally {
      setBusy(false)
    }
  }

  const title = mode === 'new' ? 'New row' : `Row ${row?.row_no ?? ''}`
  const matched = useMemo(() => (row ? Object.entries(row.links) : []), [row])

  return <Drawer anchor="right" open={open} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', sm: 460 }, p: 2 } }}>
    <Box display="flex" alignItems="center" justifyContent="space-between" mb={1}>
      <Box>
        <Typography fontSize={11} fontWeight={700} color="text.secondary" letterSpacing={.6}>{dataset.name.toUpperCase()}</Typography>
        <Typography fontSize={17} fontWeight={750}>{title}</Typography>
      </Box>
      <IconButton onClick={onClose} aria-label="Close"><CloseRounded/></IconButton>
    </Box>

    {error && <Alert severity="error" sx={{ mb: 1.5 }} onClose={() => setError('')}>{error}</Alert>}
    {conflict && <Alert severity="warning" sx={{ mb: 1.5 }}
      action={<Button size="small" disabled={busy} onClick={() => { void reloadRow() }}>Reload latest</Button>}
      onClose={() => setConflict(false)}>
      This row changed since you opened it. Your edits were not saved — reload to see the latest values,
      or close and re-open to keep editing from the newest revision.
    </Alert>}

    {matched.length > 0 && <Box display="flex" gap={.75} mb={1.5} flexWrap="wrap">
      {matched.map(([target, id]) => <Chip
        key={target} size="small" color="info" variant="outlined"
        icon={<OpenInNewOutlined sx={{ fontSize: 14 }}/>}
        label={`${LINK_LABEL[target] ?? target} #${id.slice(0, 8)}`}
        onClick={() => window.open(`/rig-well/${target === 'wells' ? 'wells' : target === 'rigs' ? 'rigs' : 'blocks'}`, '_blank')}
      />)}
    </Box>}

    <Box display="grid" gap={1.25} mb={2}>
      {columns.map(column => editing
        ? <Box key={column.key}>
            <FieldInput column={column} value={values[column.key]}
              onChange={next => setValues(previous => ({ ...previous, [column.key]: next }))}/>
          </Box>
        : <Box key={column.key} display="flex" justifyContent="space-between" gap={2}>
            <Typography fontSize={12} color="text.secondary" minWidth={140}>{column.label}{column.required && ' *'}</Typography>
            <Typography fontSize={13} fontWeight={600} textAlign="right" sx={{ wordBreak: 'break-word' }}>
              {formatValue(column, row?.values[column.key] ?? values[column.key])}
            </Typography>
          </Box>)}
    </Box>

    <Divider sx={{ mb: 1.5 }}/>
    <Box display="grid" gap={.5} mb={2}>
      <Typography fontSize={11} fontWeight={700} color="text.secondary" letterSpacing={.5}>PROVENANCE</Typography>
      <Typography fontSize={12} color="text.secondary">
        Added by {row?.created_by || '—'} · {row ? new Date(row.created_at).toLocaleString() : ''}
      </Typography>
      <Typography fontSize={12} color="text.secondary">
        Last edited by {row?.updated_by || '—'} · {row ? new Date(row.updated_at).toLocaleString() : ''}
      </Typography>
      {row && <Typography fontSize={12} color="text.secondary">
        Revision {history?.revision ?? row.revision ?? 1}
        {row.record_date ? ` · Record date ${row.record_date}` : ''}
        {row.source_file_row ? ` · File row ${row.source_file_row}` : ''}
      </Typography>}
      {batch && <Typography fontSize={12} color="text.secondary">
        Imported from <b>{batch.file_name}</b> ({batch.mode} · {batch.created_by} · {new Date(batch.created_at).toLocaleString()})
      </Typography>}
      {row && !batch && <Typography fontSize={12} color="text.secondary">Entered manually.</Typography>}
    </Box>

    {row && <Box display="grid" gap={.5} mb={2}>
      <Typography fontSize={11} fontWeight={700} color="text.secondary" letterSpacing={.5}>HISTORY</Typography>
      {history === null && <Typography fontSize={12} color="text.secondary">Loading…</Typography>}
      {history !== null && history.entries.length === 0
        && <Typography fontSize={12} color="text.secondary">No audited changes yet — creations and edits appear here.</Typography>}
      {history?.entries.map(entry => <Typography key={entry.id} fontSize={12} color="text.secondary">
        <b>{entry.actor || '—'}</b> · {entry.action} · {entry.summary}{' '}
        <span style={{ whiteSpace: 'nowrap' }}>({new Date(entry.at).toLocaleString()})</span>
      </Typography>)}
    </Box>}

    <Box display="flex" gap={1} flexWrap="wrap">
      {editing
        ? <>
            <Button variant="contained" startIcon={<SaveRounded/>} disabled={busy} onClick={() => { void save() }}>
              {mode === 'new' ? 'Add row' : 'Save changes'}
            </Button>
            {mode === 'edit' && <Button disabled={busy} onClick={() => setEditing(false)}>Cancel</Button>}
          </>
        : <>
            {dataset.status !== 'archived' && !row?.is_deleted && can('custom-data:update') && <Button variant="outlined" startIcon={<EditOutlined/>}
              onClick={() => setEditing(true)}>Edit</Button>}
            {dataset.status !== 'archived' && row?.id && !row.replaced && can('custom-data:delete') && !row.is_deleted && <Button color="error" startIcon={<DeleteOutlineRounded/>}
              disabled={busy} onClick={() => { void remove() }}>Delete</Button>}
            {dataset.status !== 'archived' && row?.id && !row.replaced && can('custom-data:restore') && row.is_deleted && <Button startIcon={<RestoreRounded/>}
              disabled={busy} onClick={() => { void restore() }}>Restore</Button>}
          </>}
    </Box>
  </Drawer>
}

function FieldInput({ column, value, onChange }: { column: Column; value: unknown; onChange: (value: unknown) => void }) {
  const common = { label: column.label, size: 'small' as const, fullWidth: true, required: column.required }
  if (column.data_type === 'boolean') {
    return <TextField select {...common} value={editValue(column, value)} onChange={event => onChange(event.target.value === 'true')}>
      <MenuItem value="true">Yes</MenuItem>
      <MenuItem value="false">No</MenuItem>
    </TextField>
  }
  if (column.data_type === 'select') {
    return <TextField select {...common} value={editValue(column, value)} onChange={event => onChange(event.target.value)}>
      {!column.required && <MenuItem value=""><em>None</em></MenuItem>}
      {column.options.split('\n').map(option => option.trim()).filter(Boolean).map(option =>
        <MenuItem key={option} value={option}>{option}</MenuItem>)}
    </TextField>
  }
  const inputProps = column.data_type === 'number'
    ? { inputMode: 'decimal' as const }
    : column.data_type === 'date'
      ? { placeholder: 'YYYY-MM-DD' }
      : { maxLength: 500 }
  return <TextField {...common} value={editValue(column, value)} inputProps={inputProps}
    onChange={event => onChange(parseEditValue(column, event.target.value))}/>
}
