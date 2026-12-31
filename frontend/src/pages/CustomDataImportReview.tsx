import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Box, Button, Checkbox, Chip, CircularProgress, FormControlLabel, MenuItem, Paper, TextField, Typography,
} from '@mui/material'
import {
  ArrowBackRounded, CheckCircleOutlineRounded, CloudUploadOutlined, DownloadRounded, TuneRounded,
} from '@mui/icons-material'
import { downloadFile } from '../lib/api'
import { downloadCsv } from '../lib/export'
import { useAuth } from '../context/AuthContext'
import { PageHeading } from '../components/Common'
import { ImportMapping, ImportResult } from '../components/custom-data/ImportMapping'
import {
  commitImport, getDataset, listImports, previewImport,
  type Column, type ImportCommitResult, type ImportMode, type ImportPreview, type ImportSummary,
} from '../lib/customData'

/** One token per payload: retries replay, edits start a fresh token. */
const newToken = () => (typeof crypto !== 'undefined' && 'randomUUID' in crypto)
  ? crypto.randomUUID()
  : `imp-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`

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
  const [errorPolicy, setErrorPolicy] = useState<'skip' | 'block'>('block')
  const [result, setResult] = useState<ImportCommitResult | null>(null)
  const [idempotencyKey, setIdempotencyKey] = useState('')
  const [confirmReplace, setConfirmReplace] = useState(false)
  const [pastBatches, setPastBatches] = useState<ImportSummary[]>([])
  const [reuseId, setReuseId] = useState('')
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

  // Retained per-version mappings from earlier commits, offered for reuse.
  useEffect(() => {
    if (!datasetId) return
    void listImports(datasetId)
      .then(list => setPastBatches(list.items.filter(batch => batch.mapping && Object.keys(batch.mapping).length > 0)))
      .catch(() => setPastBatches([]))
  }, [datasetId])

  const columns = dataset?.columns ?? []
  const hasKey = columns.some(column => column.is_key)
  const hasRows = (dataset?.row_count ?? 0) > 0

  const pickFile = async (chosen: File | null) => {
    if (!chosen) return
    setFile(chosen); setPreview(null); setResult(null); setError('')
    setIdempotencyKey(newToken()); setConfirmReplace(false); setReuseId('')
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
    setBusy('preview'); setError(''); setConfirmReplace(false)
    setIdempotencyKey(newToken())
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
        idempotency_key: mode === 'replace' ? preview.replacement_token : idempotencyKey,
        expected_schema_version: preview.schema_version,
        confirm_replace: mode === 'replace' ? confirmReplace : false,
        expected_deletions: mode === 'replace' ? preview.live_rows : null,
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
    downloadCsv('import-problems.csv', [
      ['row', 'column', 'value', 'problem'],
      ...preview.errors.map(error => [
        error.row, error.label || error.column || '', error.value ?? '', error.problem ?? '',
      ]),
    ])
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
        {preview && <Button disabled={Boolean(busy)} onClick={() => void repreview()}>Refresh preview</Button>}
        {preview && <Button variant="contained"
          disabled={Boolean(busy) || !can('custom-data:import') || !preview.valid_rows
            || (errorPolicy === 'block' && preview.error_rows > 0)
            || (mode === 'replace' && (!preview.replacement_token || !confirmReplace || !can('custom-data:replace')))}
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

    {preview && mode === 'replace' && <Paper sx={{ p: 2, mb: 2 }}>
      {!can('custom-data:replace')
        ? <Alert severity="error">
            Replacing every row needs the <b>custom-data:replace</b> permission, which your account does not hold.
          </Alert>
        : <Alert severity="warning"
            action={<FormControlLabel
              control={<Checkbox size="small" checked={confirmReplace}
                onChange={event => setConfirmReplace(event.target.checked)}/>}
              label={<Typography fontSize={12.5}>I confirm replacement of the current rows</Typography>}
            />}>
            Replace archives all <b>{preview.live_rows.toLocaleString()} live row{preview.live_rows === 1 ? '' : 's'}</b> in{' '}
            {dataset?.name ?? 'this dataset'} and loads the file in one transaction. Any invalid row blocks replacement. Preview expires after 15 minutes. Use Import history to undo before further edits.
          </Alert>}
    </Paper>}

    {preview && pastBatches.length > 0 && <Paper sx={{ p: 2, mb: 2 }}>
      <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
        <TextField select size="small" label="Reuse a retained mapping" value={reuseId} sx={{ minWidth: 320 }}
          onChange={event => {
            const batch = pastBatches.find(item => item.id === event.target.value)
            setReuseId(event.target.value)
            if (batch?.mapping) {
              setMapping(batch.mapping)
              void repreview({ mapping: batch.mapping })
            }
          }}>
          <MenuItem value=""><em>Choose a previous import…</em></MenuItem>
          {pastBatches.map(batch => <MenuItem key={batch.id} value={batch.id}>
            {batch.file_name} · {batch.mode} · {new Date(batch.created_at).toLocaleDateString()}
          </MenuItem>)}
        </TextField>
        <Typography fontSize={12} color="text.secondary">
          Mappings are retained per schema version; picking one re-previews this file through it.
        </Typography>
      </Box>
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
        onMode={next => { setMode(next); if (next === 'replace') setErrorPolicy('block'); setIdempotencyKey(newToken()); setConfirmReplace(false) }}
        onErrorPolicy={next => setErrorPolicy(next)}
      />
    </Paper>}
  </>
}
