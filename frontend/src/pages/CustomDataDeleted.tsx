import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Box, Button, Chip, CircularProgress, IconButton, Paper, Table, TableBody, TableCell, TableHead, TableRow,
  TablePagination, Tooltip, Typography,
} from '@mui/material'
import { ArrowBackRounded, RestoreRounded } from '@mui/icons-material'
import { useAuth } from '../context/AuthContext'
import { PageHeading } from '../components/Common'
import { formatValue, getDataset, queryRows, restoreRow, type Column, type Row } from '../lib/customData'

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

  const [page, setPage] = useState(0)
  const [size, setSize] = useState(50)
  const [total, setTotal] = useState(0)
  const [archived, setArchived] = useState(false)
  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [meta, deleted] = await Promise.all([
        getDataset(datasetId),
        queryRows(datasetId, {
          page: page + 1, page_size: size, deleted_only: true, search: '', filters: [], filter_logic: 'AND',
          sorts: [], include_deleted: true,
        }),
      ])
      setColumns(meta.columns)
      setDatasetName(meta.name)
      setArchived(meta.status === 'archived')
      setTotal(deleted.total)
      setRows(deleted.items)
      if (page && !deleted.items.length) setPage(page - 1)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Deleted entries could not be loaded')
    } finally {
      setLoading(false)
    }
  }, [datasetId, page, size])

  useEffect(() => { void load() }, [load])

  const previewColumns = columns.filter(column => column.default_visible).slice(0, 5)

  const restore = async (row: Row) => {
    setBusy(row.id); setError('')
    try {
      await restoreRow(datasetId, row.id, row.revision)
      setNotice('Row restored — it is back in the grid.')
      void load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The row could not be restored')
    } finally {
      setBusy('')
    }
  }

  return <>
    <PageHeading
      eyebrow="Backdated records"
      title={`Deleted entries — ${datasetName}`}
      subtitle="Rows removed from this dataset rest here. Recover replaced batches through Import history."
      action={<Button size="small" startIcon={<ArrowBackRounded sx={{ fontSize: 16 }}/>}
        onClick={() => navigate(`/backdated/datasets/${datasetId}`)}>Back to grid</Button>}
    />

    {notice && <Alert severity="success" sx={{ mb: 2 }} onClose={() => setNotice('')}>{notice}</Alert>}
    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}

    {(archived || !can('custom-data:restore')) && <Alert severity="info" sx={{ mb: 2 }}>
      Restoring requires an editable dataset and restore permission.
    </Alert>}

    <Paper sx={{ p: 1.5 }}>
      <Typography fontSize={12.5} fontWeight={700} mb={1}>
        {rows.length === 0 ? 'NO DELETED ROWS' : `${rows.length} DELETED ROW${rows.length === 1 ? '' : 'S'} on this page`}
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
                      {!archived && !row.replaced && can('custom-data:restore') && <Tooltip title="Restore this row">
                        <span>
                          <IconButton size="small" disabled={busy === row.id}
                            onClick={() => { void restore(row) }}>
                            <RestoreRounded sx={{ fontSize: 17 }}/>
                          </IconButton>
                        </span>
                      </Tooltip>}
                      {row.replaced && <Chip size="small" label="Replaced"/>}
                    </TableCell>
                  </TableRow>)}
                </TableBody>
              </Table>
            </Box>}
      <Box display="flex" gap={1} mt={1} alignItems="center" flexWrap="wrap">
        <Chip size="small" variant="outlined" label="restore keeps every value"/>

        <Typography fontSize={11.5} color="text.secondary">
          Deleting never touches the well, rig or block a row was matched to.
        </Typography>
      </Box>
      <TablePagination component="div" count={total} page={page} rowsPerPage={size}
        rowsPerPageOptions={[20, 50, 100]} onPageChange={(_, next) => setPage(next)}
        onRowsPerPageChange={event => { setSize(Number(event.target.value)); setPage(0) }}/>
    </Paper>
  </>
}
