import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Alert, Box, Button, Card, CardContent, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
  Divider, Radio, RadioGroup, TextField, Typography,
} from '@mui/material'
import {
  AddRounded, DeleteOutlineRounded, FileUploadOutlined, HistoryOutlined, NavigateNextOutlined, SettingsOutlined,
} from '@mui/icons-material'
import { api, body } from '../lib/api'
import { useAuth } from '../context/AuthContext'
import { PageHeading, Tag } from '../components/Common'
import { listDeleted, type DeletedDataset, listDatasets, getOverview, listTemplates, type DatasetSummary, type Overview, type StarterTemplate } from '../lib/customData'

const STATUS_TONE = { draft: 'warning', active: 'success', archived: 'neutral' } as const

/**
 * The Backdated Records landing (figure 01): the KPI strip, one card per
 * dataset and the starter-template picker that gets a historical workbook into
 * the product in one decision.
 */
export default function CustomDataOverview() {
  const { can } = useAuth()
  const navigate = useNavigate()
  const [datasets, setDatasets] = useState<DatasetSummary[]>([])
  const [overview, setOverview] = useState<Overview | null>(null)
  const [templates, setTemplates] = useState<StarterTemplate[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [deleted, setDeleted] = useState<DeletedDataset[]>([])
  const [showDeleted, setShowDeleted] = useState(false)
  const [restoring, setRestoring] = useState(false)
  const [creating, setCreating] = useState(false)

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [list, stats] = await Promise.all([listDatasets(), getOverview()])
      setDatasets(list); setOverview(stats)
      setDeleted(await listDeleted())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Backdated records could not be loaded')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void load() }, [load])
  useEffect(() => {
    if (!creating || templates.length) return
    void listTemplates().then(setTemplates).catch(() => setTemplates([]))
  }, [creating, templates.length])

  const rowsByDataset = useMemo(() => datasets
    .filter(dataset => dataset.row_count > 0)
    .sort((a, b) => b.row_count - a.row_count)
    .slice(0, 6), [datasets])

  return <>
    <PageHeading
      eyebrow="Historical data"
      title="Backdated records"
      subtitle="Bring the legacy well, NPT and rig workbooks into this workspace as named datasets — mapped, validated and matched to the wells you already have. Every dataset is readable in its own grid and correlatable with live data in the Report Builder."
      action={can('custom-data:create') && <Button variant="contained" startIcon={<AddRounded/>} onClick={() => setCreating(true)}>
        New dataset
      </Button>}
    />

    {notice && <Alert severity="success" sx={{ mb: 2 }} onClose={() => setNotice('')}>{notice}</Alert>}
    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}

    <Box display="flex" gap={1.5} mb={2.5} flexWrap="wrap">
      <Kpi label="Datasets" value={overview?.dataset_count ?? '—'} sub={`${overview?.draft_count ?? 0} draft`}/>
      <Kpi label="Backdated rows" value={overview?.row_count ?? '—'} sub="across every dataset"/>
      <Kpi label="Matched rows" value={overview?.linked_row_count ?? '—'} sub="linked to a well, rig or block"/>
      <Kpi label="Last import" value={overview?.last_import_file || '—'}
        sub={overview?.last_import_at ? new Date(overview.last_import_at).toLocaleString() : 'nothing imported yet'}/>
    </Box>

    {rowsByDataset.length > 0 && <Card sx={{ mb: 2.5 }}>
      <CardContent>
        <Typography fontSize={12.5} fontWeight={700} mb={1}>ROWS BY DATASET</Typography>
        <Box display="grid" gap={.75}>
          {rowsByDataset.map(dataset => {
            const max = rowsByDataset[0]?.row_count || 1
            return <Box key={dataset.id} display="flex" alignItems="center" gap={1.5}>
              <Typography fontSize={12.5} width={220} noWrap title={dataset.name}>{dataset.name}</Typography>
              <Box flex={1} height={14} bgcolor="divider" borderRadius={1} overflow="hidden">
                <Box height="100%" width={`${Math.max(2, (dataset.row_count / max) * 100)}%`}
                  bgcolor="primary.main" borderRadius={1}/>
              </Box>
              <Typography fontSize={12} fontWeight={700} className="tnum" width={70} textAlign="right">
                {dataset.row_count.toLocaleString()}
              </Typography>
            </Box>
          })}
        </Box>
      </CardContent>
    </Card>}

    {loading
      ? <Box py={8} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={26}/></Box>
      : datasets.length === 0
        ? <Box py={6} display="grid" sx={{ placeItems: 'center' }} gap={1}>
            <HistoryOutlined sx={{ fontSize: 40, color: 'text.disabled' }}/>
            <Typography fontSize={14} fontWeight={700}>No datasets yet</Typography>
            <Typography fontSize={12.5} color="text.secondary" textAlign="center" maxWidth={460}>
              Start from a starter template — well summary, NPT &amp; UPA history or rig availability — or define your own
              columns. The upload step maps your file's headers onto them and shows every problem before writing.
            </Typography>
            {can('custom-data:create') && <Button variant="contained" startIcon={<AddRounded/>} sx={{ mt: 1 }}
              onClick={() => setCreating(true)}>New dataset</Button>}
          </Box>
        : <Box display="grid" gap={1.5} gridTemplateColumns={{ xs: '1fr', sm: '1fr 1fr', lg: '1fr 1fr 1fr' }}>
            {datasets.map(dataset => <Card key={dataset.id} sx={{ display: 'flex', flexDirection: 'column' }}>
              <CardContent sx={{ pb: 1 }}>
                <Box display="flex" justifyContent="space-between" gap={1} alignItems="flex-start">
                  <Typography fontSize={14.5} fontWeight={750} lineHeight={1.25}>{dataset.name}</Typography>
                  <Tag tone={STATUS_TONE[dataset.status]}>{dataset.status}</Tag>
                </Box>
                <Typography fontSize={12} color="text.secondary" mt={.5} minHeight={32}>
                  {dataset.description || 'No description'}
                </Typography>
                <Divider sx={{ my: 1 }}/>
                <Box display="flex" gap={2}>
                  <span><Typography fontSize={16} fontWeight={750} className="tnum">{dataset.row_count.toLocaleString()}</Typography>
                    <Typography fontSize={10.5} color="text.secondary">ROWS</Typography></span>
                  <span><Typography fontSize={16} fontWeight={750} className="tnum">{dataset.column_count}</Typography>
                    <Typography fontSize={10.5} color="text.secondary">COLUMNS</Typography></span>
                  <span><Typography fontSize={11.5} fontWeight={650} mt={.5}>{dataset.link_targets.length || '—'}</Typography>
                    <Typography fontSize={10.5} color="text.secondary">LINKS</Typography></span>
                </Box>
                <Typography fontSize={11.5} color="text.secondary" mt={.75}>
                  {dataset.last_import
                    ? `Last import: ${dataset.last_import.file_name} · ${new Date(dataset.last_import.created_at).toLocaleDateString()}`
                    : 'Never imported'}
                </Typography>
              </CardContent>
              <CardContent sx={{ pt: 0, mt: 'auto', display: 'flex', gap: .5, flexWrap: 'wrap' }}>
                <Button size="small" variant="contained" endIcon={<NavigateNextOutlined sx={{ fontSize: 16 }}/>}
                  onClick={() => navigate(`/backdated/datasets/${dataset.id}`)}>
                  Open grid
                </Button>
                {can('custom-data:update') && <Button size="small" startIcon={<SettingsOutlined sx={{ fontSize: 15 }}/>}
                  onClick={() => navigate(`/backdated/datasets/${dataset.id}/design`)}>
                  Design
                </Button>}
                {dataset.status !== 'archived' && can('custom-data:import') && <Button size="small" startIcon={<FileUploadOutlined sx={{ fontSize: 15 }}/>}
                  onClick={() => navigate(`/backdated/datasets/${dataset.id}/import`)}>
                  Import
                </Button>}
                {can('custom-data:delete') && <Button size="small" color="error" startIcon={<DeleteOutlineRounded sx={{ fontSize: 15 }}/>}
                  onClick={async () => {
                    if (!window.confirm(`Move “${dataset.name}” to Deleted entries? Its rows stay restorable.`)) return
                    try {
                      await api(`/custom-data/datasets/${dataset.id}`, { method: 'DELETE' })
                      setNotice(`${dataset.name} moved to Deleted entries.`)
                      void load()
                    } catch (caught) {
                      setError(caught instanceof Error ? caught.message : 'The dataset could not be deleted')
                    }
                  }}>
                  Delete
                </Button>}
              </CardContent>
            </Card>)}
          </Box>}

    {deleted.length > 0 && can('custom-data:restore') && <Box mt={2}>
      <Button onClick={() => setShowDeleted(!showDeleted)}>
        {showDeleted ? 'Hide' : 'Show'} deleted datasets ({deleted.length})
      </Button>
      {showDeleted && deleted.map(item => <Box key={item.id} display="flex" alignItems="center" gap={2}>
        <Typography>{item.name} · {item.row_count} rows · deleted by {item.deleted_by}</Typography>
        <Button size="small" disabled={restoring} onClick={async () => {
          if (!window.confirm(`Restore ${item.name} with ${item.row_count} rows?`)) return
          setRestoring(true); setError('')
          try {
            await api(`/custom-data/datasets/${item.id}/restore`, { method: 'POST' })
            setNotice(`${item.name} restored. Review reporting publication before extracting.`)
            await load()
          } catch (caught) {
            setError(caught instanceof Error ? caught.message : 'Restore failed')
          } finally {
            setRestoring(false)
          }
        }}>Restore dataset</Button>
      </Box>)}
    </Box>}

    <CreateDatasetDialog
      open={creating}
      templates={templates}
      onClose={() => setCreating(false)}
      onCreated={name => {
        setCreating(false)
        setNotice(`${name} is ready — open it to design columns or import a file.`)
        void load()
      }}
      navigate={navigate}
    />
  </>
}

function Kpi({ label, value, sub }: { label: string; value: string | number; sub: string }) {
  return <Box flex={1} minWidth={180} sx={{ border: 1, borderColor: 'divider', borderRadius: 1, p: 1.5 }}>
    <Typography fontSize={10.5} fontWeight={700} color="text.secondary" letterSpacing={.6}>{label.toUpperCase()}</Typography>
    <Typography fontSize={22} fontWeight={780} className="tnum" lineHeight={1.2} noWrap title={String(value)}>{value}</Typography>
    <Typography fontSize={11} color="text.secondary" noWrap title={sub}>{sub}</Typography>
  </Box>
}

function CreateDatasetDialog({ open, templates, onClose, onCreated, navigate }: {
  open: boolean
  templates: StarterTemplate[]
  onClose: () => void
  onCreated: (name: string) => void
  navigate: (path: string) => void
}) {
  const [template, setTemplate] = useState('well_summary')
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open) return
    setName(''); setError('')
    const chosen = templates.find(item => item.key === template)
    if (chosen && !name) setName(chosen.name)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, templates.length])

  const chosen = templates.find(item => item.key === template)

  const create = async () => {
    setBusy(true); setError('')
    try {
      const dataset = await api<{ id: string; name: string }>('/custom-data/datasets', {
        method: 'POST',
        body: body({ name: name.trim() || chosen?.name || 'New dataset', template, description: '', columns: [] }),
      })
      onCreated(dataset.name)
      navigate(`/backdated/datasets/${dataset.id}/design`)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The dataset could not be created')
    } finally {
      setBusy(false)
    }
  }

  return <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
    <DialogTitle>New backdated dataset</DialogTitle>
    <DialogContent dividers sx={{ display: 'grid', gap: 1.5 }}>
      {error && <Alert severity="error" onClose={() => setError('')}>{error}</Alert>}
      <TextField label="Name" fullWidth size="small" value={name} onChange={event => setName(event.target.value)}
        placeholder={chosen?.name || 'Well summary (planned vs actual)'} inputProps={{ maxLength: 160 }}/>
      <RadioGroup value={template} onChange={event => setTemplate(event.target.value)}>
        {templates.map(item => <Box key={item.key} sx={{ border: 1, borderColor: template === item.key ? 'primary.main' : 'divider',
          borderRadius: 1, px: 1, py: .25 }}>
          <Box display="flex" alignItems="flex-start" gap={.5}>
            <Radio size="small" value={item.key} sx={{ mt: .5, p: .5 }}/>
            <Box py={.75}>
              <Typography fontSize={13} fontWeight={700}>{item.name}</Typography>
              <Typography fontSize={11.5} color="text.secondary">{item.description}</Typography>
              <Typography fontSize={11} color="text.secondary" mt={.25}>
                {item.columns.length} columns{item.columns.some(column => column.is_key) ? ' · key column included' : ''}
              </Typography>
            </Box>
          </Box>
        </Box>)}
      </RadioGroup>
      <Typography fontSize={11.5} color="text.secondary">
        You can rename, reorder and add columns after creating — the starter only decides the starting shape.
      </Typography>
    </DialogContent>
    <DialogActions>
      <Button onClick={onClose} disabled={busy}>Cancel</Button>
      <Button variant="contained" disabled={busy || !templates.length} onClick={() => { void create() }}>
        {busy ? 'Creating…' : 'Create and design'}
      </Button>
    </DialogActions>
  </Dialog>
}
