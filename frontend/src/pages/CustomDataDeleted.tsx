import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Box, Button, Chip, CircularProgress, IconButton, Paper, Table, TableBody, TableCell, TableHead, TableRow,
  Tooltip, Typography,
} from '@mui/material'
import { ArrowBackRounded, DeleteForeverRounded, RestoreRounded } from '@mui/icons-material'
import { api } from '../lib/api'
import { useAuth } from '../context/AuthContext'
import { PageHeading } from '../components/Common'
import { formatValue, getDataset, queryRows, restoreRow, type Column, type Row } from '../lib/customData'

/**
 * Deleted entries (§5.5, figure 06): a protected place, visible only with
 * delete rights, where a row is recoverable — until someone purges it for
 * good. Deleting a row never removes a well, rig or block.
 */
export default function CustomDataDeleted() {
  const { datasetId = '' } = useParams()
  const { can } = useAuth()
  const navigate = useNavigate()
  const [columns, setColumns] = useState<Column[]>([])
  const [datasetName, setDatasetName] = useState('')
  const [rows, setRows] = useState<Row[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [notice, setNotice] = useState('')

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [meta, deleted] = await Promise.all([
        getDataset(datasetId),
        queryRows(datasetId, {
          page: 1, page_size: 100, search: '', filters: [], filter_logic: 'AND',
          sorts: [], include_deleted: true,
        }),
      ])
      setColumns(meta.columns)
      setDatasetName(meta.name)
      // The API has no deleted-only mode: include_deleted returns both sides,
      // so this page keeps only the ones carrying the tombstone.
      setRows(deleted.items.filter(item => item.is_deleted))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Deleted entries could not be loaded')
    } finally {
      setLoading(false)
    }
  }, [datasetId])

  useEffect(() => { void load() }, [load])

  const previewColumns = columns.filter(column => column.default_visible).slice(0, 5)

  const restore = async (row: Row) => {
    setBusy(row.id); setError('')
    try {
      await restoreRow(datasetId, row.id)
      setNotice('Row restored — it is back in the grid.')
      void load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The row could not be restored')
    } finally {
      setBusy('')
    }
  }

  const purge = async (row: Row) => {
    const preview = previewColumns.map(column => `${column.label}: ${formatValue(column, row.values[column.key])}`).join('\n')
    const message = 'Purge this row permanently?\n\nThe row and its values are removed from the workspace for good. '
      + 'No well, rig or block is touched by this action.'
    if (!window.confirm(`${message}\n\n${preview}`)) return
    setBusy(row.id); setError('')
    try {
      await api(`/custom-data/datasets/${datasetId}/rows/${row.id}/permanent`, { method: 'DELETE' })
      setNotice('Row purged permanently.')
      void load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The row could not be purged')
    } finally {
      setBusy('')
    }
  }

  return <>
    <PageHeading
      eyebrow="Backdated records"
      title={`Deleted entries — ${datasetName}`}
      subtitle="Rows removed from this dataset rest here. Restore brings them back with their values intact; purge removes them for good and asks for confirmation with the row's values shown."
      action={<Button size="small" startIcon={<ArrowBackRounded sx={{ fontSize: 16 }}/>}
        onClick={() => navigate(`/backdated/datasets/${datasetId}`)}>Back to grid</Button>}
    />

    {notice && <Alert severity="success" sx={{ mb: 2 }} onClose={() => setNotice('')}>{notice}</Alert>}
    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}

    {!can('custom-data:delete') && <Alert severity="info" sx={{ mb: 2 }}>
      You can see what was deleted, but restoring and purging need the delete permission.
    </Alert>}

    <Paper sx={{ p: 1.5 }}>
      <Typography fontSize={12.5} fontWeight={700} mb={1}>
        {rows.length === 0 ? 'NO DELETED ROWS' : `${rows.length} DELETED ROW${rows.length === 1 ? '' : 'S'} (newest first)`}
      </Typography>
      {loading
        ? <Box py={5} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={24}/></Box>
        : rows.length === 0
          ? <Typography fontSize={12.5} color="text.secondary" py={2}>
              Nothing deleted in this dataset.
            </Typography>
          : <Box sx={{ overflow: 'auto', maxHeight: 'calc(100vh - 320px)' }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 700, width: 70 }}>ROW</TableCell>
                    {previewColumns.map(column => <TableCell key={column.key} sx={{ fontWeight: 700 }}>
                      {column.label.toUpperCase()}
                    </TableCell>)}
                    <TableCell sx={{ fontWeight: 700 }}>DELETED</TableCell>
                    <TableCell sx={{ fontWeight: 700 }} align="right">ACTIONS</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {rows.map(row => <TableRow key={row.id} hover>
                    <TableCell className="tnum" sx={{ fontSize: 12.5 }}>{row.row_no}</TableCell>
                    {previewColumns.map(column => <TableCell key={column.key} title={formatValue(column, row.values[column.key])}
                      sx={{ fontSize: 12.5, maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {formatValue(column, row.values[column.key])}
                    </TableCell>)}
                    <TableCell>
                      <Typography fontSize={12} color="text.secondary">
                        {new Date(row.updated_at).toLocaleString()}
                      </Typography>
                    </TableCell>
                    <TableCell align="right" sx={{ whiteSpace: 'nowrap' }}>
                      {can('custom-data:restore') && <Tooltip title="Restore this row">
                        <span>
                          <IconButton size="small" disabled={busy === row.id}
                            onClick={() => { void restore(row) }}>
                            <RestoreRounded sx={{ fontSize: 17 }}/>
                          </IconButton>
                        </span>
                      </Tooltip>}
                      {can('custom-data:delete') && <Tooltip title="Purge permanently">
                        <span>
                          <IconButton size="small" color="error" disabled={busy === row.id}
                            onClick={() => { void purge(row) }}>
                            <DeleteForeverRounded sx={{ fontSize: 17 }}/>
                          </IconButton>
                        </span>
                      </Tooltip>}
                    </TableCell>
                  </TableRow>)}
                </TableBody>
              </Table>
            </Box>}
      <Box display="flex" gap={1} mt={1} alignItems="center" flexWrap="wrap">
        <Chip size="small" variant="outlined" label="restore keeps every value"/>
        <Chip size="small" variant="outlined" color="warning" label="purge is final and confirmed"/>
        <Typography fontSize={11.5} color="text.secondary">
          Deleting never touches the well, rig or block a row was matched to.
        </Typography>
      </Box>
    </Paper>
  </>
}
