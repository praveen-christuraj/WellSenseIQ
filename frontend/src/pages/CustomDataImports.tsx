import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, Paper, Table, TableBody, TableCell, TableHead, TableRow, Tooltip, Typography,
} from '@mui/material'
import {
  ArrowBackRounded, CloudUploadOutlined, DeleteOutlineRounded, DownloadRounded, RefreshRounded,
} from '@mui/icons-material'
import { api, downloadFile } from '../lib/api'
import { useAuth } from '../context/AuthContext'
import { PageHeading } from '../components/Common'
import { getDataset, listImports, type ImportMode, type ImportSummary } from '../lib/customData'

const STATUS_TONE: Record<string, 'default' | 'info' | 'warning' | 'error' | 'success'> = {
  rolled_back: 'info', committed: 'success', partial: 'warning', blocked: 'error', failed: 'error', preview: 'default',
}

/**
 * The import history (§5.4): every committed batch with its counts, its
 * problems and a re-download of the rejected rows — so an interrupted import
 * never loses the report of what was refused.
 */
export default function CustomDataImports() {
  const { datasetId = '' } = useParams()
  const { can } = useAuth()
  const navigate = useNavigate()
  const [batches, setBatches] = useState<ImportSummary[]>([])
  const [datasetName, setDatasetName] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [target, setTarget] = useState<ImportSummary | null>(null)
  const [restoring, setRestoring] = useState(false)
  const [downloading, setDownloading] = useState('')

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [meta, list] = await Promise.all([getDataset(datasetId), listImports(datasetId)])
      setDatasetName(meta.name)
      // Preview batches are the working set of the review screen; the history
      // shows what actually landed.
      setBatches(list.items.filter(batch => batch.status !== 'preview'))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The import history could not be loaded')
    } finally {
      setLoading(false)
    }
  }, [datasetId])

  useEffect(() => { void load() }, [load])

  const restore = async () => {
    if (!target || restoring) return
    setRestoring(true)
    try {
      await api(`/custom-data/datasets/${datasetId}/imports/${target.id}/restore`, { method: 'POST' })
      await load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Recovery failed')
    } finally {
      setTarget(null)
      setRestoring(false)
    }
  }

  const errorsLink = (batch: ImportSummary) =>
    `/custom-data/datasets/${datasetId}/imports/${batch.id}/errors.csv`

  return <>
    <Dialog open={Boolean(target)} onClose={() => { if (!restoring) setTarget(null) }}>
      <DialogTitle>Undo replacement of {datasetName}?</DialogTitle>
      <DialogContent>
        This restores {target?.deleted_rows} previous rows and archives {target?.imported_rows} rows from {target?.file_name}.
        If the records or schema have changed since this import, recovery will stop without overwriting those changes.
      </DialogContent>
      <DialogActions>
        <Button disabled={restoring} onClick={() => setTarget(null)}>Cancel</Button>
        <Button disabled={restoring} variant="contained" onClick={() => void restore()}>Restore previous rows</Button>
      </DialogActions>
    </Dialog>
    <PageHeading
      eyebrow="Backdated records"
      title={`Import history — ${datasetName}`}
      subtitle="Every committed batch: what it imported, what it skipped and a fresh download of the rows it refused."
      action={<Box display="flex" gap={.75}>
        <Button size="small" startIcon={<ArrowBackRounded sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${datasetId}`)}>Back to grid</Button>
        {can('custom-data:import') && <Button size="small" variant="contained"
          startIcon={<CloudUploadOutlined sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${datasetId}/import`)}>New import</Button>}
      </Box>}
    />

    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}

    <Paper sx={{ p: 1.5 }}>
      <Box display="flex" justifyContent="space-between" alignItems="center" mb={1}>
        <Typography fontSize={12.5} fontWeight={700}>BATCHES</Typography>
        <Tooltip title="Refresh">
          <IconButton size="small" onClick={() => { void load() }}><RefreshRounded sx={{ fontSize: 17 }}/></IconButton>
        </Tooltip>
      </Box>
      {loading
        ? <Box py={5} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={24}/></Box>
        : batches.length === 0
          ? <Typography fontSize={12.5} color="text.secondary" py={3}>
              Nothing imported yet — open the import screen and choose a file.
            </Typography>
          : <Box sx={{ overflow: 'auto', maxHeight: 'calc(100vh - 300px)' }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 700 }}>FILE</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>MODE</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>STATUS</TableCell>
                    <TableCell sx={{ fontWeight: 700 }} align="right">ROWS IN FILE</TableCell>
                    <TableCell sx={{ fontWeight: 700 }} align="right">IMPORTED</TableCell>
                    <TableCell sx={{ fontWeight: 700 }} align="right">UNCHANGED</TableCell>
                    <TableCell sx={{ fontWeight: 700 }} align="right">DELETED</TableCell>
                    <TableCell sx={{ fontWeight: 700 }} align="right">SKIPPED</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>WHEN</TableCell>
                    <TableCell/>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {batches.map(batch => <TableRow key={batch.id} hover>
                    <TableCell>
                      <Typography fontSize={12.5} fontWeight={650} noWrap maxWidth={220} title={batch.file_name}>
                        {batch.file_name}
                      </Typography>
                    </TableCell>
                    <TableCell><Chip size="small" variant="outlined" label={batch.mode as ImportMode}/></TableCell>
                    <TableCell>
                      <Chip size="small" color={STATUS_TONE[batch.status] ?? 'default'} label={batch.status}/>
                    </TableCell>
                    <TableCell align="right" className="tnum">{batch.total_rows}</TableCell>
                    <TableCell align="right" className="tnum">{batch.imported_rows}</TableCell>
                    <TableCell align="right" className="tnum">{batch.unchanged_rows || 0}</TableCell>
                    <TableCell align="right" className="tnum">{batch.deleted_rows || 0}</TableCell>
                    <TableCell align="right" className="tnum">{batch.skipped_rows}</TableCell>
                    <TableCell>
                      <Typography fontSize={12} color="text.secondary">
                        {new Date(batch.created_at).toLocaleString()}
                      </Typography>
                    </TableCell>
                    <TableCell align="right">
                      {batch.recoverable && can('custom-data:replace') && can('custom-data:restore') && can('custom-data:import') &&
                        <Button size="small" onClick={() => setTarget(batch)}>Undo replacement</Button>}
                      {batch.skipped_rows > 0 && <Tooltip title="Download the problem rows (CSV)">
                        <span>
                          <IconButton size="small" disabled={downloading === batch.id}
                            onClick={async () => {
                              setDownloading(batch.id)
                              try {
                                await downloadFile(errorsLink(batch), `${batch.file_name}-problems.csv`)
                              } catch (caught) {
                                setError(caught instanceof Error ? caught.message : 'The file could not be downloaded')
                              } finally {
                                setDownloading('')
                              }
                            }}>
                            {downloading === batch.id ? <CircularProgress size={15}/> : <DownloadRounded sx={{ fontSize: 17 }}/>}
                          </IconButton>
                        </span>
                      </Tooltip>}
                    </TableCell>
                  </TableRow>)}
                </TableBody>
              </Table>
            </Box>}
      {batches.some(batch => batch.skipped_rows > 0) && <Box mt={1} display="flex" gap={1} alignItems="center">
        <DeleteOutlineRounded sx={{ fontSize: 15, color: 'text.secondary' }}/>
        <Typography fontSize={11.5} color="text.secondary">
          Skipped rows never entered the dataset — download them, fix the source file and re-import in append mode.
        </Typography>
      </Box>}
    </Paper>
  </>
}
