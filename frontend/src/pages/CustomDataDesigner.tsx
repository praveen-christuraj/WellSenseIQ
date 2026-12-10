import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Divider, TextField, Typography,
} from '@mui/material'
import {
  ArrowBackRounded, CloudUploadOutlined, DeleteOutlineRounded, SaveOutlined,
} from '@mui/icons-material'
import { api } from '../lib/api'
import { useAuth } from '../context/AuthContext'
import { PageHeading, Tag } from '../components/Common'
import { ColumnBuilder, type DraftColumn } from '../components/custom-data/ColumnBuilder'
import { getDataset, putDataset, putSchema, toDrafts, toSchema, type Dataset } from '../lib/customData'

const STATUS_TONE = { draft: 'warning', active: 'success', archived: 'neutral' } as const

/**
 * The designer (§5.2, figure 02): the dataset's fields, rules and link targets.
 * Keys and types freeze once rows exist — the banner says so before the save
 * attempt does.
 */
export default function CustomDataDesigner() {
  const { datasetId = '' } = useParams()
  const { can } = useAuth()
  const navigate = useNavigate()

  const [dataset, setDataset] = useState<Dataset | null>(null)
  const [drafts, setDrafts] = useState<DraftColumn[]>([])
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const meta = await getDataset(datasetId)
      setDataset(meta)
      setDrafts(toDrafts(meta.columns))
      setName(meta.name)
      setDescription(meta.description)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The dataset could not be loaded')
    } finally {
      setLoading(false)
    }
  }, [datasetId])

  useEffect(() => { void load() }, [load])

  const frozen = (dataset?.row_count ?? 0) > 0
  const problems = drafts.filter(draft => !draft.key.trim() || draft.label.trim().length === 0)
  const duplicateKeys = (() => {
    const seen = new Set<string>()
    const dupes = new Set<string>()
    for (const draft of drafts) {
      const key = draft.key.trim()
      if (!key) continue
      if (seen.has(key)) dupes.add(key)
      seen.add(key)
    }
    return dupes
  })()
  const canSave = can('custom-data:update') && !busy && problems.length === 0 && duplicateKeys.size === 0
    && drafts.length > 0

  const save = async () => {
    if (!dataset) return
    setBusy(true); setError(''); setNotice('')
    try {
      // Rename/metadata first — the API freezes key and type changes while rows exist.
      await putDataset(dataset.id, { name: name.trim(), description: description.trim() })
      await putSchema(dataset.id, toSchema(drafts))
      setNotice('Design saved.')
      await load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The design could not be saved')
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <Box py={8} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={26}/></Box>
  if (!dataset) return <>
    <PageHeading eyebrow="Backdated records" title="Designer" subtitle={error}
      action={<Button startIcon={<ArrowBackRounded/>} onClick={() => navigate('/backdated')}>Back</Button>}/>
  </>

  return <>
    <PageHeading
      eyebrow="Backdated records"
      title={dataset.name}
      subtitle={dataset.description || 'Design the fields, rules and links of this dataset.'}
      action={<Box display="flex" gap={.75} flexWrap="wrap">
        <Button size="small" startIcon={<ArrowBackRounded sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${dataset.id}`)}>Back to grid</Button>
        {can('custom-data:import') && <Button size="small" variant="outlined" startIcon={<CloudUploadOutlined sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${dataset.id}/import`)}>Import</Button>}
        <Button size="small" variant="contained" disabled={!canSave} startIcon={<SaveOutlined sx={{ fontSize: 16 }}/>}
          onClick={() => { void save() }}>{busy ? 'Saving…' : 'Save design'}</Button>
      </Box>}
    />

    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert severity="success" sx={{ mb: 2 }} onClose={() => setNotice('')}>{notice}</Alert>}
    {frozen && <Alert severity="info" sx={{ mb: 2 }}>
      This dataset holds <b>{dataset.row_count.toLocaleString()} rows</b> — keys and data types are frozen from here.
      New columns can still be added, and existing ones relabelled, reordered or hidden.
    </Alert>}

    <Box display="grid" gap={2} gridTemplateColumns={{ xs: '1fr', lg: '1fr 320px' }}>
      <Box display="grid" gap={1.25} alignContent="start">
        <ColumnBuilder columns={drafts} frozen={frozen} onChange={setDrafts}/>
      </Box>

      <Box display="grid" gap={1.5} alignContent="start">
        <Card>
          <CardContent>
            <Typography fontSize={12.5} fontWeight={700} mb={1}>DATASET</Typography>
            <TextField fullWidth size="small" label="Name" value={name} inputProps={{ maxLength: 160 }}
              onChange={event => setName(event.target.value)} sx={{ mb: 1.25 }}/>
            <TextField fullWidth size="small" label="Description" multiline minRows={2} value={description}
              onChange={event => setDescription(event.target.value)}/>
          </CardContent>
        </Card>

        <Card>
          <CardContent>
            <Typography fontSize={12.5} fontWeight={700} mb={.75}>LINK TARGETS</Typography>
            {dataset.link_targets.length === 0
              ? <Typography fontSize={12} color="text.secondary">
                  No column is marked as a link yet. Give a text column a target in the builder to index its values
                  against wells, rigs or blocks — matching never creates a well.
                </Typography>
              : dataset.link_targets.map(target => <Box key={target} display="flex" justifyContent="space-between"
                  alignItems="center" py={.4} gap={1}>
                  <Typography fontSize={12.5}>{target === 'wells' ? 'Wells' : target === 'rigs' ? 'Rigs' : 'Blocks'}</Typography>
                  <Chip size="small" label={`${dataset.columns.filter(column => column.link_target === target).length} column(s)`}/>
                </Box>)}
          </CardContent>
        </Card>

        <Card>
          <CardContent>
            <Typography fontSize={12.5} fontWeight={700} mb={.75}>STATUS</Typography>
            <Box display="flex" gap={1} alignItems="center">
              <Tag tone={STATUS_TONE[dataset.status]}>{dataset.status}</Tag>
              <Typography fontSize={12} color="text.secondary">
                {dataset.row_count.toLocaleString()} rows · {dataset.column_count} columns
              </Typography>
            </Box>
            <Divider sx={{ my: 1 }}/>
            <Typography fontSize={11.5} color="text.secondary">
              Created {new Date(dataset.created_at).toLocaleString()}
            </Typography>
            {can('custom-data:delete') && <Button size="small" color="error" sx={{ mt: 1 }}
              startIcon={<DeleteOutlineRounded sx={{ fontSize: 15 }}/>}
              onClick={async () => {
                if (!window.confirm(`Move “${dataset.name}” to Deleted entries?`)) return
                try {
                  await api(`/custom-data/datasets/${dataset.id}`, { method: 'DELETE' })
                  navigate('/backdated')
                } catch (caught) {
                  setError(caught instanceof Error ? caught.message : 'The dataset could not be deleted')
                }
              }}>
              Move to Deleted entries
            </Button>}
          </CardContent>
        </Card>
      </Box>
    </Box>
  </>
}
