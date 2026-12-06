import { useCallback, useEffect, useMemo, useState } from 'react'
import { Box, Button, Checkbox, FormControlLabel, TextField, Typography } from '@mui/material'
import { AddRounded, EditOutlined, DeleteOutlineRounded, TuneRounded } from '@mui/icons-material'
import type { ColDef } from 'ag-grid-community'
import { api, body } from '../lib/api'
import type { Role, Permission } from '../lib/types'
import { useAuth } from '../context/AuthContext'
import { ErrorMessage, FormDialog, PageHeading, useFormDirty, Tag } from '../components/Common'
import { DataTable } from '../components/DataTable'
import { formatWatDate } from '../lib/time'

/** One seeded starting point, as `GET /role-templates` reports it. */
type RoleTemplate = {
  key: string
  name: string
  summary: string
  groups: { family: string; capabilities: string[] }[]
  capabilities: string[]
  /** The subset that exists in this workspace and would therefore be granted. */
  available: string[]
  /** Provisioned capabilities this build expects but the workspace lacks. */
  missing: string[]
}

export default function Roles() {
  const { can } = useAuth()
  const [rows, setRows] = useState<Role[]>([])
  const [permissions, setPermissions] = useState<Permission[]>([])
  const [dialog, setDialog] = useState<'create' | 'edit' | 'assign' | 'delete' | null>(null)
  const [selected, setSelected] = useState<Role | null>(null)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [ids, setIds] = useState<string[]>([])
  const [templates, setTemplates] = useState<RoleTemplate[]>([])
  const [applying, setApplying] = useState('')
  // Unsaved-changes guard for the role create/edit pop-up (not the delete confirmation).
  const formDirty = useFormDirty({ name, description, ids }, dialog === 'create' || dialog === 'edit' || dialog === 'assign')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      setRows(await api<Role[]>('/roles'))
      if (can('permissions:read')) setPermissions(await api<Permission[]>('/permissions'))
    } catch (e) {
      setError((e as Error).message)
    }
  }, [can])

  useEffect(() => { load() }, [load])

  const open = (type: 'create' | 'edit' | 'assign' | 'delete', row?: Role) => {
    setDialog(type)
    setSelected(row || null)
    setName(row?.name || '')
    setDescription(row?.description || '')
    setIds(row?.permissions.map(p => p.id) || [])
    setError('')
    // Templates describe this workspace's provisioning, so they are read once,
    // on first use, rather than hard-coded in the browser.
    if (type === 'assign' && templates.length === 0 && can('roles:read')) {
      api<RoleTemplate[]>('/role-templates').then(setTemplates).catch(() => undefined)
    }
  }

  const save = async () => {
    setBusy(true)
    setError('')
    try {
      if (dialog === 'create') await api('/roles', { method: 'POST', body: body({ name, description }) })
      if (dialog === 'edit' && selected) await api(`/roles/${selected.id}`, { method: 'PATCH', body: body({ name, description }) })
      if (dialog === 'assign' && selected) await api(`/roles/${selected.id}/permissions`, { method: 'PUT', body: body({ ids }) })
      if (dialog === 'delete' && selected) await api(`/roles/${selected.id}`, { method: 'DELETE' })
      setDialog(null)
      await load()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  /**
   * Apply a seeded template to the role being edited.
   *
   * The API writes the grant and audits it; this handler then re-reads the roles so
   * the checkboxes below show exactly what the server now holds. `mode: 'replace'`
   * is the API's default, and the button says Replace because that is what it does:
   * a template is a starting point, not a union with whatever happened to be ticked.
   */
  const applyTemplate = async (template: RoleTemplate, mode: 'replace' | 'add') => {
    if (!selected) return
    setApplying(`${template.key}:${mode}`)
    setError('')
    try {
      await api(`/roles/${selected.id}/apply-template`, { method: 'POST', body: body({ template: template.key, mode }) })
      const fresh = await api<Role[]>('/roles')
      setRows(fresh)
      const updated = fresh.find(role => role.id === selected.id)
      if (updated) {
        setSelected(updated)
        setIds(updated.permissions.map(p => p.id))
      }
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setApplying('')
    }
  }

  const groups = useMemo(
    () => Object.entries(permissions.reduce<Record<string, Permission[]>>((acc, p) => {
      const group = p.key.split(':')[0]
      ;(acc[group] ||= []).push(p)
      return acc
    }, {})),
    [permissions],
  )

  const columns = useMemo<ColDef<Role>[]>(() => [
    {
      headerName: 'ROLE NAME', field: 'name', minWidth: 180,
      cellRenderer: ({ data }: { data: Role }) => <Box display="flex" alignItems="center" height="100%" gap={1}>
        <Box className="table-icon"><TuneRounded sx={{ fontSize: 17 }}/></Box>
        <Typography fontSize={12} fontWeight={700}>{data.name}</Typography>
        {data.is_owner && <Tag tone="warning">Owner</Tag>}
      </Box>,
    },
    { headerName: 'DESCRIPTION', field: 'description', minWidth: 220, valueFormatter: p => p.value || 'No description' },
    {
      headerName: 'PERMISSIONS', minWidth: 140, valueGetter: p => p.data?.permissions.length || 0,
      cellRenderer: ({ value }: { value: number }) => <Box display="flex" alignItems="center" height="100%"><Tag tone="success">{value} capabilities</Tag></Box>,
    },
    { headerName: 'CREATED', field: 'created_at', valueFormatter: p => p.value ? formatWatDate(p.value) : '', minWidth: 120 },
    {
      headerName: 'ACTIONS', width: 230, flex: 0, sortable: false,
      cellRenderer: ({ data }: { data: Role }) => <Box display="flex" alignItems="center" height="100%">
        {!data.is_owner && <>
          {can('roles:update') && <Button size="small" sx={{ fontSize: 11 }} onClick={() => open('edit', data)} startIcon={<EditOutlined sx={{ fontSize: 15 }}/>}>Edit</Button>}
          {can('assignments:write') && <Button size="small" sx={{ fontSize: 11 }} onClick={() => open('assign', data)} startIcon={<TuneRounded sx={{ fontSize: 15 }}/>}>Access</Button>}
          {can('roles:delete') && <Button color="error" size="small" sx={{ minWidth: 28, px: .5 }} onClick={() => open('delete', data)} aria-label={`Delete ${data.name}`}><DeleteOutlineRounded sx={{ fontSize: 17 }}/></Button>}
        </>}
      </Box>,
    },
  ], [can])

  const templatePanel = <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, p: 2, bgcolor: 'background.default' }}>
    <Typography fontWeight={800} fontSize={12} mb={.5}>Start from a template</Typography>
    <Typography fontSize={11.5} color="text.secondary" mb={1.25}>
      A template sets the whole capability set for a job. Replace overwrites what the role holds; Add keeps it and appends. Individual capabilities can still be edited below.
    </Typography>
    {templates.length === 0
      ? <Typography fontSize={12} color="text.secondary">Templates are loading, or this workspace provisions none.</Typography>
      : <Box display="grid" gap={1}>
        {templates.map(template => <Box key={template.key} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, p: 1.25, bgcolor: 'background.paper' }}>
          <Box display="flex" alignItems="flex-start" justifyContent="space-between" gap={1}>
            <Box minWidth={0}>
              <Typography fontSize={12.5} fontWeight={700}>{template.name}</Typography>
              <Typography fontSize={11.5} color="text.secondary">{template.summary}</Typography>
              <Typography fontSize={11} color="text.secondary" mt={.5}>
                {template.groups.map(group => `${group.family} ${group.capabilities.length}`).join(' | ') || 'No grouped capabilities'}
                {template.missing.length ? ` | ${template.missing.length} unavailable in this workspace` : ''}
              </Typography>
            </Box>
            <Box display="flex" gap={.5} flex="0 0 auto">
              {can('assignments:write') && <>
                <Button size="small" sx={{ fontSize: 11.5, minWidth: 0 }} disabled={!!applying || !template.available.length} onClick={() => void applyTemplate(template, 'add')}>
                  {applying === `${template.key}:add` ? 'Adding...' : 'Add'}
                </Button>
                <Button size="small" variant="outlined" sx={{ fontSize: 11.5, minWidth: 0 }} disabled={!!applying || !template.available.length} onClick={() => void applyTemplate(template, 'replace')}>
                  {applying === `${template.key}:replace` ? 'Applying...' : 'Replace'}
                </Button>
              </>}
            </Box>
          </Box>
          {template.missing.length ? <Typography fontSize={10.5} color="warning.main" mt={.5}>Not provisioned here: {template.missing.join(', ')}</Typography> : null}
        </Box>)}
      </Box>}
  </Box>

  const capabilityGroups = groups.length
    ? groups.map(([group, items]) => <Box key={group} sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1.5, p: 2 }}>
      <Typography textTransform="capitalize" fontWeight={800} fontSize={12} mb={1}>{group}</Typography>
      <Box display="grid" gridTemplateColumns="repeat(2,minmax(0,1fr))">
        {items.map(p => <FormControlLabel
          key={p.id}
          control={<Checkbox size="small" checked={ids.includes(p.id)} onChange={e => setIds(e.target.checked ? [...ids, p.id] : ids.filter(id => id !== p.id))}/>}
          label={<Typography fontSize={12}>{p.description || p.key}</Typography>}
        />)}
      </Box>
    </Box>)
    : <Typography fontSize={13} color="text.secondary">No capabilities available. Provision permissions first.</Typography>

  return <>
    <PageHeading
      eyebrow="USER MANAGEMENT / ROLES"
      title="Roles"
      subtitle="Create meaningful access groups and define what each can do."
      action={can('roles:create') && <Button variant="contained" startIcon={<AddRounded/>} onClick={() => open('create')}>Create role</Button>}
    />
    <ErrorMessage message={!dialog ? error : ''}/>
    <DataTable fillHeight rows={rows} columns={columns} searchPlaceholder="Search roles..."/>
    <FormDialog
      open={!!dialog}
      title={dialog === 'create' ? 'Create a role' : dialog === 'edit' ? 'Edit role' : dialog === 'delete' ? 'Delete role?' : `Manage ${selected?.name} access`}
      subtitle={dialog === 'assign' ? 'Select the capabilities members of this role should have.' : undefined}
      onClose={() => setDialog(null)}
      onSubmit={save}
      busy={busy}
      dirty={formDirty}
      submitLabel={dialog === 'delete' ? 'Delete role' : 'Save changes'}
      danger={dialog === 'delete'}
    >
      <Box display="grid" gap={2} pt={.5}>
        {dialog === 'delete'
          ? <Typography fontSize={13}>Deleting <b>{selected?.name}</b> will remove this role from all assigned users. This cannot be undone.</Typography>
          : dialog === 'assign'
            ? <>{templatePanel}{capabilityGroups}</>
            : <>
              <TextField label="Role name" required fullWidth value={name} onChange={e => setName(e.target.value)}/>
              <TextField label="Description" fullWidth multiline rows={3} value={description} onChange={e => setDescription(e.target.value)}/>
            </>}
        <ErrorMessage message={error}/>
      </Box>
    </FormDialog>
  </>
}
