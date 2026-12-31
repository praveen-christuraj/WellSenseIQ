import { useCallback, useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Box, Button, Card, CardContent, Chip, CircularProgress, Divider, IconButton, MenuItem, TextField, Typography,
} from '@mui/material'
import {
  AddRounded, ArrowBackRounded, CloseRounded, CloudUploadOutlined, DeleteOutlineRounded, DownloadRounded, SaveOutlined,
} from '@mui/icons-material'
import { api } from '../lib/api'
import { useAuth } from '../context/AuthContext'
import { PageHeading, Tag } from '../components/Common'
import { ColumnBuilder, type DraftColumn } from '../components/custom-data/ColumnBuilder'
import {
  getDataset, getGrants, getReportingDictionary, putDataset, putGrants, putSchema, toDrafts, toSchema,
  type AccessMode, type Dataset, type Grant, type ReportingDictionary,
} from '../lib/customData'

type GrantDraft = { kind: 'user' | 'role'; id: string; level: 'read' | 'write' }
type PickerUser = { id: string; full_name: string; email: string }
type PickerRole = { id: string; name: string }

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
  const [accessMode, setAccessMode] = useState<AccessMode>('workspace')
  const [grantDrafts, setGrantDrafts] = useState<GrantDraft[]>([])
  const [users, setUsers] = useState<PickerUser[]>([])
  const [roles, setRoles] = useState<PickerRole[]>([])
  const [grantsBusy, setGrantsBusy] = useState(false)
  const [dictionary, setDictionary] = useState<ReportingDictionary | null>(null)

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const meta = await getDataset(datasetId)
      setDataset(meta)
      setDrafts(toDrafts(meta.columns))
      setName(meta.name)
      setDescription(meta.description)
      setAccessMode(meta.access_mode ?? 'workspace')
      // Sharing + reporting panels are best-effort: a caller without the
      // extra reads simply does not see them.
      void getGrants(datasetId)
        .then(result => setGrantDrafts(result.grants.map((grant: Grant) => grant.user_id
          ? { kind: 'user' as const, id: grant.user_id, level: grant.level }
          : { kind: 'role' as const, id: grant.role_id ?? '', level: grant.level })))
        .catch(() => setGrantDrafts([]))
      void getReportingDictionary(datasetId).then(setDictionary).catch(() => setDictionary(null))
      void api<PickerUser[]>('/users').then(setUsers).catch(() => setUsers([]))
      void api<PickerRole[]>('/roles').then(setRoles).catch(() => setRoles([]))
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
  const canSave = dataset?.status !== 'archived' && can('custom-data:schema') && can('custom-data:update') && !busy && problems.length === 0 && duplicateKeys.size === 0
    && drafts.length > 0

  const save = async () => {
    if (!dataset) return
    setBusy(true); setError(''); setNotice('')
    try {
      await putSchema(dataset.id, { ...toSchema(drafts), expected_schema_version: dataset.schema_version,
        metadata: { name: name.trim(), description: description.trim(), access_mode: accessMode } })
      setNotice('Design saved.')
      await load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The design could not be saved')
    } finally {
      setBusy(false)
    }
  }

  const changeState = async (action: 'active' | 'archived' | 'publish' | 'withdraw') => {
    const label = { active: 'Reactivate', archived: 'Archive', publish: 'Publish for reporting', withdraw: 'Withdraw reporting access for' }[action]
    if (!dataset || !window.confirm(`${label} ${dataset.name}? This reloads the saved design and discards unsaved edits.`)) return
    setBusy(true); setError(''); setNotice('')
    try {
      if (action === 'active' || action === 'archived') await putDataset(dataset.id, { status: action })
      else await api(`/custom-data/datasets/${dataset.id}/reporting/publication`, {
        method: 'PUT', body: JSON.stringify({ publish: action === 'publish', expected_schema_version: dataset.schema_version }),
      })
      await load()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Status could not be changed')
    } finally {
      setBusy(false)
    }
  }

  const saveGrants = async () => {
    if (!dataset) return
    setGrantsBusy(true); setError(''); setNotice('')
    try {
      await putGrants(dataset.id, grantDrafts.map(draft => ({
        user_id: draft.kind === 'user' ? draft.id : null,
        role_id: draft.kind === 'role' ? draft.id : null,
        level: draft.level,
      })))
      setNotice('Sharing saved.')
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The sharing list could not be saved')
    } finally {
      setGrantsBusy(false)
    }
  }

  const grantLabel = (draft: GrantDraft) => draft.kind === 'user'
    ? (users.find(user => user.id === draft.id)?.email ?? draft.id)
    : (roles.find(role => role.id === draft.id)?.name ?? draft.id)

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
        {can('custom-data:update') && <Button size="small" disabled={busy}
          onClick={() => void changeState(dataset.status === 'archived' ? 'active' : 'archived')}>
          {dataset.status === 'archived' ? 'Reactivate' : 'Archive'}
        </Button>}
        {dataset.status !== 'archived' && can('custom-data:import') && <Button size="small" variant="outlined" startIcon={<CloudUploadOutlined sx={{ fontSize: 16 }}/>}
          onClick={() => navigate(`/backdated/datasets/${dataset.id}/import`)}>Import</Button>}
        <Button size="small" variant="contained" disabled={!canSave} startIcon={<SaveOutlined sx={{ fontSize: 16 }}/>}
          onClick={() => { void save() }}>{busy ? 'Saving…' : 'Save design'}</Button>
      </Box>}
    />

    {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError('')}>{error}</Alert>}
    {notice && <Alert severity="success" sx={{ mb: 2 }} onClose={() => setNotice('')}>{notice}</Alert>}
    {dataset.status === 'archived' && <Alert severity="info" sx={{ mb: 2 }}>This archive is read-only. Reactivate it to make changes.</Alert>}
    {dataset.reporting_status === 'published' && <Alert severity="warning" sx={{ mb: 2 }}>Saving the design or archiving this dataset withdraws reporting access until you publish again.</Alert>}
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
              onChange={event => setDescription(event.target.value)} sx={{ mb: 1.25 }}/>
            <TextField select fullWidth size="small" label="Access" value={accessMode}
              helperText={accessMode === 'restricted'
                ? 'Only you, administrators and people below can open this dataset.'
                : 'Everyone with Backdated Records permission in this workspace.'}
              onChange={event => setAccessMode(event.target.value as AccessMode)}>
              <MenuItem value="workspace">Workspace</MenuItem>
              <MenuItem value="restricted">Restricted — shared by grant</MenuItem>
            </TextField>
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

        {accessMode === 'restricted' && <Card>
          <CardContent>
            <Typography fontSize={12.5} fontWeight={700} mb={.75}>SHARING</Typography>
            <Typography fontSize={12} color="text.secondary" mb={1}>
              Restricted datasets are invisible until shared — including in lists, exports and reports.
            </Typography>
            <Box display="grid" gap={.75} mb={1}>
              {grantDrafts.map((draft, index) => <Box key={index} display="flex" gap={.75} alignItems="center">
                <TextField select size="small" sx={{ flex: 1 }} value={`${draft.kind}:${draft.id}`}
                  onChange={event => {
                    const [kind, ...rest] = event.target.value.split(':')
                    setGrantDrafts(previous => previous.map((item, i) => i === index
                      ? { ...item, kind: kind as GrantDraft['kind'], id: rest.join(':') } : item))
                  }}>
                  {users.map(user => <MenuItem key={user.id} value={`user:${user.id}`}>
                    {user.full_name} ({user.email})
                  </MenuItem>)}
                  {roles.map(role => <MenuItem key={role.id} value={`role:${role.id}`}>
                    Role: {role.name}
                  </MenuItem>)}
                  {grantLabel(draft) && !users.some(user => user.id === draft.id) && !roles.some(role => role.id === draft.id)
                    && <MenuItem value={`${draft.kind}:${draft.id}`}>{grantLabel(draft)}</MenuItem>}
                </TextField>
                <TextField select size="small" value={draft.level} sx={{ width: 105 }}
                  onChange={event => setGrantDrafts(previous => previous.map((item, i) => i === index
                    ? { ...item, level: event.target.value as GrantDraft['level'] } : item))}>
                  <MenuItem value="read">Read</MenuItem>
                  <MenuItem value="write">Write</MenuItem>
                </TextField>
                <IconButton size="small" aria-label="Remove grant"
                  onClick={() => setGrantDrafts(previous => previous.filter((_, i) => i !== index))}>
                  <CloseRounded sx={{ fontSize: 16 }}/>
                </IconButton>
              </Box>)}
            </Box>
            <Box display="flex" gap={.75} flexWrap="wrap">
              <Button size="small" variant="outlined" startIcon={<AddRounded sx={{ fontSize: 15 }}/>}
                onClick={() => setGrantDrafts(previous => [...previous, { kind: 'user', id: users[0]?.id ?? '', level: 'read' }])}>
                Add user or role
              </Button>
              <Button size="small" variant="contained" disabled={grantsBusy || dataset.status === 'archived' || !can('custom-data:schema')} onClick={() => { void saveGrants() }}>
                {grantsBusy ? 'Saving…' : 'Save sharing'}
              </Button>
            </Box>
          </CardContent>
        </Card>}

        {dictionary && <Card>
          <CardContent>
            <Typography fontSize={12.5} fontWeight={700} mb={.75}>REPORTING (BI)</Typography>
            <Typography fontSize={12} color="text.secondary" mb={1}>
              Status <b>{dictionary.reporting_status}</b> · schema v{dictionary.schema_version}
              {dictionary.published_schema_version ? ` · published v${dictionary.published_schema_version}` : ''} ·{' '}
              {dictionary.fields.length} fields. The flat extract serves stable machine keys by
              (updated_at, row id) pages — see docs/backdated-records-powerbi.md.
            </Typography>
            {dataset.status === 'active' && can('custom-data:publish-reporting') &&
              <Button size="small" disabled={busy} onClick={() => void changeState(dictionary.reporting_status === 'published' ? 'withdraw' : 'publish')}>
                {dictionary.reporting_status === 'published' ? 'Withdraw publication' : 'Publish for reporting'}
              </Button>}
            <Button size="small" variant="outlined" startIcon={<DownloadRounded sx={{ fontSize: 15 }}/>}
              onClick={() => {
                const blob = new Blob([JSON.stringify(dictionary, null, 2)], { type: 'application/json' })
                const url = URL.createObjectURL(blob)
                const anchor = document.createElement('a')
                anchor.href = url
                anchor.download = `${dictionary.dataset_slug}-dictionary.json`
                anchor.click()
                URL.revokeObjectURL(url)
              }}>
              Download data dictionary
            </Button>
          </CardContent>
        </Card>}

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
