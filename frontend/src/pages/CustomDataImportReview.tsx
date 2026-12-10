import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Box, Button, Chip, CircularProgress, Paper, Typography,
} from '@mui/material'
import {
  ArrowBackRounded, CheckCircleOutlineRounded, CloudUploadOutlined, DownloadRounded, TuneRounded,
} from '@mui/icons-material'
import { downloadFile } from '../lib/api'
import { useAuth } from '../context/AuthContext'
import { PageHeading } from '../components/Common'
import { ImportMapping, ImportResult } from '../components/custom-data/ImportMapping'
import {
  commitImport, getDataset, previewImport,
  type Column, type ImportCommitResult, type ImportMode, type ImportPreview,
} from '../lib/customData'

/**
 * The import review (§5.3, figure 03): upload, map, validate, confirm.
 * Nothing is written until Commit, and the preview says exactly what will
 * happen — including what will be refused.
 */
export default function CustomDataImportReview() {
  const { datasetId = '' } = useParams()
  const { can } = useAuth()
  const navigate = useNavigate()

  const [dataset, setDataset] = useState<{ name: string; row_count: number; columns: Column[] } | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<ImportPreview | null>(null)
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [dateOrder, setDateOrder] = useState('dmy')
  const [mode, setMode] = useState<ImportMode>('append')
  const [errorPolicy, setErrorPolicy] = useState<'skip' | 'block'>('skip')
  const [result, setResult] = useState<ImportCommitResult | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState<'preview' | 'commit' | ''>('')
  const fileInput = useRef<HTMLInputElement>(null)

  const load = useCallback(async () => {
    try {
      const meta = await getDataset(datasetId)
      setDataset({ name: meta.name, row_count: meta.row_count, columns: meta.columns })
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The dataset could not be loaded')
    }
  }, [datasetId])

  useEffect(() => { void load() }, [load])

  const columns = dataset?.columns ?? []
  const hasKey = columns.some(column => column.is_key)
  const hasRows = (dataset?.row_count ?? 0) > 0

  const pickFile = async (chosen: File | null) => {
    if (!chosen) return
    setFile(chosen); setPreview(null); setResult(null); setError('')
    setBusy('preview')
    try {
      const next = await previewImport(datasetId, chosen, { mapping, dateOrder })
      setPreview(next)
      // Adopt the backend's auto-mapping when the file arrived unmapped.
      if (Object.keys(mapping).length === 0) setMapping(next.mapping)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The file could not be previewed')
      setFile(null)
    } finally {
      setBusy('')
    }
  }

  const repreview = async (override?: { mapping?: Record<string, string>; dateOrder?: string }) => {
    if (!file) return
    const nextMapping = override?.mapping ?? mapping
    const nextDateOrder = override?.dateOrder ?? dateOrder
    setBusy('preview'); setError('')
    try {
      const next = await previewImport(datasetId, file, { mapping: nextMapping, dateOrder: nextDateOrder })
      setPreview(next)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The preview could not be refreshed')
    } finally {
      setBusy('')
    }
  }

  const commit = async () => {
    if (!file || !preview) return
    setBusy('commit'); setError('')
    try {
      // The commit re-sends the file and the final mapping — a deliberate
      // contract detail so the written snapshot belongs to exactly what was mapped.
      const outcome = await commitImport(datasetId, file, {
        mapping, date_order: dateOrder, mode, error_policy: errorPolicy,
      })
      if (outcome.errors.length && errorPolicy === 'block' && outcome.imported_rows === 0) {
        throw new Error('The file was refused — fix the problems below and try again.')
      }
      setResult(outcome)
      setPreview(null)
      setFile(null)
      void load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The import could not be committed')
    } finally {
      setBusy('')
    }
  }

  // The preview has no batch behind it, so the problem rows leave as a CSV
  // built here; committed batches re-download their snapshot from the API.
  const downloadPreviewErrors = () => {
    if (!preview) return
    const escape = (value: unknown) => `"${String(value ?? '').replace(/"/g, '""')}"`
    const lines = [
      'row,column,value,problem',
      ...preview.errors.map(error =>
        [error.row, error.label || error.column, error.value, error.problem].map(escape).join(',')),
    ]
    const url = URL.createObjectURL(new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' }))
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = 'import-problems.csv'
    anchor.click()
    URL.revokeObjectURL(url)
  }

  if (!dataset && error && !busy) {
    return <>
      <PageHeading eyebrow="Backdated records" title="Import" subtitle={error}
        action={<Button startIcon={<ArrowBackRounded/>} onClick={() => navigate('/backdated')}>Back</Button>}/>
    </>
  }

  return <>
    <PageHeading
      eyebrow="Backdated records"
      title={`Import into ${dataset?.name ?? '…'}`}
      subtitle="Upload a CSV or Excel file, map its headers onto the dataset's columns, choose how keys behave, then commit. The preview shows every problem first."
      action={<Box display="flex" gap={.75} flexWrap="wrap">
        <Button size="small" startIcon={<ArrowBackRounded sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${datasetId}`)}>Back to grid</Button>
        <Button size="small" variant="outlined" startIcon={<TuneRounded sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${datasetId}/design`)}>Design</Button>
        <Button size="small" variant="outlined" startIcon={<DownloadRounded sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${datasetId}/imports`)}>Import history</Button>
      </Box>}
    />

    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}

    {result && <Paper sx={{ p: 2, mb: 2 }}>
      <Box display="flex" alignItems="center" gap={1} mb={1}>
        <CheckCircleOutlineRounded color="success"/>
        <Typography fontSize={15} fontWeight={750}>Import finished</Typography>
        <Box flex={1}/>
        <Button size="small" variant="contained" onClick={() => navigate(`/backdated/datasets/${datasetId}`)}>
          Open the grid
        </Button>
        <Button size="small" onClick={() => setResult(null)}>Import another file</Button>
      </Box>
      <ImportResult result={result} columns={columns}/>
      {(result.skipped_rows > 0 || result.errors.length > 0) && <Box mt={1}>
        <Button size="small" startIcon={<DownloadRounded sx={{ fontSize: 15 }}/>}
          onClick={async () => {
            try {
              await downloadFile(`/custom-data/datasets/${datasetId}/imports/${result.import_id}/errors.csv`,
                'import-problems.csv')
            } catch (caught) {
              setError(caught instanceof Error ? caught.message : 'The problem file could not be downloaded')
            }
          }}>
          Download the refused rows (CSV)
        </Button>
      </Box>}
    </Paper>}

    {!result && <Paper sx={{ p: 2, mb: 2 }}>
      <Box display="flex" gap={1.5} alignItems="center" flexWrap="wrap">
        <input ref={fileInput} type="file" accept=".csv,.xlsx,.xls" style={{ display: 'none' }}
          onChange={event => { void pickFile(event.target.files?.[0] ?? null); event.target.value = '' }}/>
        <Button variant="outlined" startIcon={<CloudUploadOutlined sx={{ fontSize: 17 }}/>}
          disabled={!can('custom-data:import') || busy === 'preview'}
          onClick={() => fileInput.current?.click()}>
          {file ? file.name : 'Choose file (.csv, .xlsx)'}
        </Button>
        {file && <Chip size="small" label={`${(file.size / 1024).toFixed(1)} KB`}/>}
        {busy === 'preview' && <CircularProgress size={16}/>}
        {preview && <Chip color="success" size="small" label={`${preview.valid_rows} valid`}/>}
        {preview && preview.error_rows > 0 && <Chip color="warning" size="small" label={`${preview.error_rows} problems`}/>}
        <Box flex={1}/>
        {preview && <Button variant="contained" disabled={busy === 'commit' || !can('custom-data:import')}
          onClick={() => { void commit() }}>
          {busy === 'commit' ? 'Importing…' : `Commit — ${preview.valid_rows} row${preview.valid_rows === 1 ? '' : 's'}`}
        </Button>}
      </Box>
      {!file && <Typography fontSize={12.5} color="text.secondary" mt={1}>
        The first row of the file must be the header. Dates follow the order you pick below; booleans accept
        true/false, yes/no and 1/0.
      </Typography>}
      {preview && <Box mt={1.5} display="flex" gap={1} flexWrap="wrap" alignItems="center">
        <Chip variant="outlined" size="small" label={`Mode: ${mode}`}/>
        <Chip variant="outlined" size="small" label={`Problems: ${errorPolicy === 'skip' ? 'skip and report' : 'block'}`}/>
        <Chip variant="outlined" size="small" label={`Dates: ${dateOrder}`}/>
        {preview.duplicate_rows > 0 && <Chip color="warning" size="small"
          label={`${preview.duplicate_rows} duplicate key${preview.duplicate_rows === 1 ? '' : 's'} inside the file`}/>}
        {preview.errors.length > 0 && <Button size="small" onClick={downloadPreviewErrors}>
          Download problem rows (CSV)
        </Button>}
      </Box>}
    </Paper>}

    {preview && <Paper sx={{ p: 2 }}>
      <ImportMapping
        preview={preview}
        columns={columns}
        mapping={mapping}
        dateOrder={dateOrder}
        mode={mode}
        errorPolicy={errorPolicy}
        hasKey={hasKey}
        hasRows={hasRows}
        onMapping={next => { setMapping(next); void repreview({ mapping: next }) }}
        onDateOrder={next => { setDateOrder(next); void repreview({ dateOrder: next }) }}
        onMode={next => setMode(next)}
        onErrorPolicy={next => setErrorPolicy(next)}
      />
    </Paper>}
  </>
}
