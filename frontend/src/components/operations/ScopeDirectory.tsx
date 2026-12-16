import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Alert, Box, Button, Chip, InputAdornment, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { ChevronRightRounded, FolderOpenOutlined, SearchRounded } from '@mui/icons-material'
import {
  operationsFolders,
  operationsRecords,
  opsScopeReference,
  type OpsFolderCount,
  type OpsRegisters,
  type OpsScopeReference,
} from '../../lib/operations'

export type Folder = { well_id: string; scope: string }
export function FolderFields({
  reference,
  folder,
  change,
}: {
  reference: OpsScopeReference | null
  folder: Folder
  change: (f: Folder) => void
}) {
  const well = reference?.wells.find((w) => w.id === folder.well_id)
  return (
    <>
      <TextField
        select
        required
        label="Well · rig"
        value={folder.well_id}
        onChange={(e) => {
          const next = reference?.wells.find((w) => w.id === e.target.value)
          if (next) change({ well_id: next.id, scope: next.drilling_available ? 'drilling' : 'completion' })
        }}
        helperText="Only configured well scopes are available."
      >
        {(reference?.wells ?? []).map((w) => (
          <MenuItem key={w.id} value={w.id}>
            {w.display_name} · {reference?.rigs.find((r) => r.id === w.rig_id)?.rig_code}
          </MenuItem>
        ))}
      </TextField>
      <TextField
        select
        label="Scope"
        value={folder.scope}
        onChange={(e) => change({ ...folder, scope: e.target.value })}
      >
        <MenuItem disabled={!well?.drilling_available} value="drilling">
          Drilling
        </MenuItem>
        <MenuItem disabled={!well?.completion_available} value="completion">
          Completion
        </MenuItem>
      </TextField>
    </>
  )
}

type Register = keyof OpsRegisters
export type DirectoryLocation = { rig: string; well?: string; scope?: string }
const keyFor = (id: string | null, snapshot = '') => (id ? `id:${id}` : `snapshot:${snapshot}`)
const scopeNames: Record<string, string> = { drilling: 'Drilling', completion: 'Completion' }
export const directorySearch = ({ rig, well, scope }: DirectoryLocation, deleted = false) => {
  const params = new URLSearchParams()
  if (rig) params.set('rig', rig)
  if (rig && well) params.set('well', well)
  if (rig && well && scope) params.set('scope', scope)
  if (deleted) params.set('view', 'deleted')
  return params
}
export const recordLocation = (r: {
  rig_id: string | null
  well_id: string | null
  rig_code_snapshot: string
  well_code_snapshot: string
  scope: string
}): DirectoryLocation => ({
  rig: keyFor(r.rig_id, r.rig_code_snapshot),
  well: keyFor(r.well_id, r.well_code_snapshot),
  scope: r.scope,
})

export function useOperationsRegister<K extends Register>(resource: K) {
  const [params, setParams] = useSearchParams()
  const rig = params.get('rig') ?? '',
    well = rig ? (params.get('well') ?? '') : ''
  const requestedScope = params.get('scope') ?? ''
  const scope = well && Object.hasOwn(scopeNames, requestedScope) ? requestedScope : ''
  const deleted = params.get('view') === 'deleted'
  const location = { rig, well, scope }
  const [version, setVersion] = useState(0)
  const refresh = useCallback(async () => {
    setVersion((v) => v + 1)
  }, [])
  const [reference, setReference] = useState<OpsScopeReference | null>(null)
  const [refError, setRefError] = useState('')
  const [counts, setCounts] = useState<{ version: string; rows: OpsFolderCount[]; error?: string } | null>(null)
  const [records, setRecords] = useState<{ version: string; rows: OpsRegisters[K][]; error?: string } | null>(null)
  const countsVersion = `${resource}/${deleted}/${version}`
  const recordVersion = JSON.stringify([countsVersion, rig, well, scope])
  useEffect(() => {
    let current = true
    opsScopeReference()
      .then((r) => {
        if (current) setReference(r)
      })
      .catch((e) => {
        if (current) setRefError((e as Error).message)
      })
    return () => {
      current = false
    }
  }, [])
  useEffect(() => {
    let current = true
    operationsFolders(resource, deleted)
      .then((rows) => {
        if (current) setCounts({ version: countsVersion, rows })
      })
      .catch((e) => {
        if (current) setCounts({ version: countsVersion, rows: [], error: (e as Error).message })
      })
    return () => {
      current = false
    }
  }, [resource, deleted, countsVersion])
  useEffect(() => {
    let current = true
    if (rig && well) {
      operationsRecords(resource, rig, well, scope, deleted)
        .then((rows) => {
          if (current) setRecords({ version: recordVersion, rows })
        })
        .catch((e) => {
          if (current) setRecords({ version: recordVersion, rows: [], error: (e as Error).message })
        })
    }
    return () => {
      current = false
    }
  }, [resource, rig, well, scope, deleted, recordVersion])
  const currentCounts = counts?.version === countsVersion ? counts : null
  const currentRecords = records?.version === recordVersion ? records : null
  const folders = useMemo(() => {
    const entries = [...(currentCounts?.rows ?? [])]
    if (!deleted) {
      const known = new Set(entries.map((f) => JSON.stringify([f.rig_key, f.well_key, f.scope])))
      const rigs = new Map(reference?.rigs.map((r) => [r.id, r.rig_code]))
      for (const w of reference?.wells ?? []) {
        for (const s of ['drilling', 'completion'] as const) {
          const rigKey = keyFor(w.rig_id),
            wellKey = keyFor(w.id)
          if (!w[`${s}_available`] || known.has(JSON.stringify([rigKey, wellKey, s]))) continue
          entries.push({
            rig_key: rigKey,
            well_key: wellKey,
            scope: s,
            rig_id: w.rig_id,
            well_id: w.id,
            rig_code: rigs.get(w.rig_id) ?? '',
            well_code: w.well_code,
            well_name: w.well_name,
            record_count: 0,
          })
        }
      }
    }
    return entries
  }, [currentCounts, deleted, reference])
  const destination = (selected = location): Folder | null => {
    const w = reference?.wells.find((w) => keyFor(w.id) === selected.well)
    if (!w) return null
    const s =
      selected.scope === 'completion' && w.completion_available
        ? 'completion'
        : w.drilling_available
          ? 'drilling'
          : 'completion'
    return { well_id: w.id, scope: s }
  }
  const formLocation = (folder: Folder): DirectoryLocation => ({
    rig: keyFor(reference?.wells.find((w) => w.id === folder.well_id)?.rig_id ?? null),
    well: keyFor(folder.well_id),
    scope: folder.scope,
  })
  return {
    location,
    deleted,
    reference,
    refresh,
    folders,
    destination,
    formLocation,
    rows: currentRecords?.rows ?? [],
    loading: !currentCounts || (Boolean(well) && !currentRecords),
    error: refError || currentCounts?.error || currentRecords?.error || '',
    change: (loc: DirectoryLocation, showDeleted = deleted) => setParams(directorySearch(loc, showDeleted)),
  }
}

/** Visual Rig & Well directory bar + 1-click well-scope cards when no well is active yet. */
export function ScopeDirectory({
  folders,
  location,
  change,
  loading,
  resource,
}: {
  folders: OpsFolderCount[]
  location: DirectoryLocation
  change: (location: DirectoryLocation) => void
  loading: boolean
  resource: Register
}) {
  const [filterText, setFilterText] = useState('')
  const countLabel = resource === 'plans' ? 'programmes' : resource === 'reports' ? 'reports' : 'documents'

  const rigs = useMemo(() => {
    const rows = new Map<string, { id: string; name: string; wells: Set<string>; count: number }>()
    for (const f of folders) {
      const r = rows.get(f.rig_key) ?? {
        id: f.rig_key,
        name: f.rig_code || 'Unassigned rig',
        wells: new Set(),
        count: 0,
      }
      r.count += f.record_count
      r.wells.add(f.well_key)
      rows.set(f.rig_key, r)
    }
    return [...rows.values()].sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }))
  }, [folders])

  const wells = useMemo(() => {
    const rows = new Map<string, { id: string; rigKey: string; rigName: string; code: string; name: string; count: number; scopes: { scope: string; count: number }[] }>()
    const source = location.rig ? folders.filter((f) => f.rig_key === location.rig) : folders
    for (const f of source) {
      const key = `${f.rig_key}::${f.well_key}`
      const w = rows.get(key) ?? {
        id: f.well_key,
        rigKey: f.rig_key,
        rigName: f.rig_code || 'Unassigned rig',
        code: f.well_code || 'Unassigned well',
        name: f.well_name,
        count: 0,
        scopes: [],
      }
      w.count += f.record_count
      w.scopes.push({ scope: f.scope, count: f.record_count })
      rows.set(key, w)
    }
    return [...rows.values()].sort((a, b) => a.code.localeCompare(b.code, undefined, { numeric: true }))
  }, [folders, location.rig])

  const filteredWells = useMemo(() => {
    const q = filterText.trim().toLowerCase()
    if (!q) return wells
    return wells.filter((w) => `${w.code} ${w.name} ${w.rigName}`.toLowerCase().includes(q))
  }, [wells, filterText])

  const well = wells.find((w) => w.id === location.well)
  const rig = rigs.find((r) => r.id === location.rig)

  return (
    <Box mb={1.5}>
      <Box
        component="nav"
        aria-label="Rig and well folders"
        display="flex"
        alignItems="center"
        gap={1}
        flexWrap="wrap"
        sx={{
          px: 1.5,
          py: 1,
          mb: 1.5,
          borderRadius: '8px',
          border: '1px solid var(--ops-border)',
          bgcolor: 'var(--ops-surface-1)',
        }}
      >
        {location.rig ? (
          <Button size="small" onClick={() => change({ rig: '' })}>
            All rigs ({rigs.length})
          </Button>
        ) : (
          <Typography fontWeight={700} fontSize={13}>
            Rig &amp; well directory
          </Typography>
        )}
        {location.rig && (
          <>
            <ChevronRightRounded fontSize="small" aria-hidden />
            {location.well ? (
              <Button size="small" onClick={() => change({ rig: location.rig })}>
                {rig?.name || 'Rig'} wells
              </Button>
            ) : (
              <Typography fontWeight={700} fontSize={13}>{rig?.name || 'Rig'} wells</Typography>
            )}
          </>
        )}
        {location.well && (
          <>
            <ChevronRightRounded fontSize="small" aria-hidden />
            <Typography fontWeight={700} fontSize={13} aria-current="location">
              {well?.code || 'Well folder'}
            </Typography>
            <TextField
              size="small"
              select
              label="Scope"
              sx={{ minWidth: 155, ml: { sm: 'auto' } }}
              value={location.scope ?? ''}
              onChange={(e) => change({ ...location, scope: e.target.value })}
            >
              <MenuItem value="">All scopes</MenuItem>
              <MenuItem value="drilling">Drilling</MenuItem>
              <MenuItem value="completion">Completion</MenuItem>
            </TextField>
          </>
        )}
      </Box>

      {!location.well &&
        (loading ? (
          <Typography role="status">Loading folders…</Typography>
        ) : (
          <Stack spacing={1.5}>
            {/* Filter & Rig Strip */}
            <Box display="flex" alignItems="center" justifyContent="space-between" flexWrap="wrap" gap={1.25}>
              <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
                <Chip
                  label={`All rigs (${rigs.length})`}
                  onClick={() => change({ rig: '' })}
                  variant={!location.rig ? 'filled' : 'outlined'}
                  sx={{
                    bgcolor: !location.rig ? 'var(--ops-cyan-soft)' : 'transparent',
                    color: !location.rig ? 'var(--ops-cyan)' : 'var(--ops-text-secondary)',
                    borderColor: !location.rig ? 'var(--ops-cyan)' : 'var(--ops-border)',
                  }}
                />
                {rigs.map((r) => {
                  const active = location.rig === r.id
                  return (
                    <Chip
                      key={r.id}
                      label={`${r.name} · ${r.wells.size} wells · ${r.count}`}
                      onClick={() => change({ rig: r.id })}
                      variant={active ? 'filled' : 'outlined'}
                      sx={{
                        bgcolor: active ? 'var(--ops-cyan-soft)' : 'transparent',
                        color: active ? 'var(--ops-cyan)' : 'var(--ops-text-secondary)',
                        borderColor: active ? 'var(--ops-cyan)' : 'var(--ops-border)',
                      }}
                    />
                  )
                })}
              </Stack>
              <TextField
                size="small"
                placeholder="Filter wells or rigs…"
                value={filterText}
                onChange={(e) => setFilterText(e.target.value)}
                slotProps={{
                  input: {
                    startAdornment: (
                      <InputAdornment position="start">
                        <SearchRounded sx={{ fontSize: 17 }} />
                      </InputAdornment>
                    ),
                  },
                }}
                sx={{ width: { xs: '100%', sm: 260 } }}
              />
            </Box>

            {filteredWells.length > 0 ? (
              <Box
                display="grid"
                gap={1.5}
                gridTemplateColumns={{ xs: '1fr', sm: 'repeat(2, minmax(0, 1fr))', lg: 'repeat(3, minmax(0, 1fr))', xl: 'repeat(4, minmax(0, 1fr))' }}
              >
                {filteredWells.map((w) => (
                  <Box
                    key={`${w.rigKey}-${w.id}`}
                    sx={{
                      p: 1.75,
                      borderRadius: '8px',
                      bgcolor: 'var(--ops-surface-1)',
                      border: '1px solid var(--ops-border)',
                      display: 'flex',
                      flexDirection: 'column',
                      justifyContent: 'space-between',
                      gap: 1.25,
                      transition: 'border-color 140ms ease',
                      '&:hover': { borderColor: 'var(--ops-cyan)' },
                    }}
                  >
                    <Box>
                      <Box display="flex" justifyContent="space-between" alignItems="center" gap={1}>
                        <Typography className="ops2-eyebrow">{w.rigName}</Typography>
                        <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700, color: 'var(--ops-cyan)' }}>
                          {w.count} {countLabel}
                        </Typography>
                      </Box>
                      <Typography sx={{ fontSize: 15, fontWeight: 800, color: 'var(--ops-text)', mt: 0.4 }}>
                        {w.code}
                      </Typography>
                      {w.name && (
                        <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }} noWrap title={w.name}>
                          {w.name}
                        </Typography>
                      )}
                    </Box>

                    <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
                      <Button
                        size="small"
                        variant="contained"
                        startIcon={<FolderOpenOutlined sx={{ fontSize: 16 }} />}
                        aria-label={`Open well ${w.code}`}
                        onClick={() => change({ rig: w.rigKey, well: w.id })}
                      >
                        Open all
                      </Button>
                      {w.scopes.map((s) => (
                        <Button
                          key={s.scope}
                          size="small"
                          variant="outlined"
                          onClick={() => change({ rig: w.rigKey, well: w.id, scope: s.scope })}
                        >
                          {scopeNames[s.scope] ?? s.scope} ({s.count})
                        </Button>
                      ))}
                    </Stack>
                  </Box>
                ))}
              </Box>
            ) : folders.length === 0 ? (
              <Alert severity="info">
                No {countLabel} exist in this workspace yet (or none are accessible to your role). Create a rig and well in Master Data, then add or upload your first {resource === 'plans' ? 'programme' : resource === 'reports' ? 'daily report' : 'document'}.
              </Alert>
            ) : wells.length === 0 ? (
              <Alert
                severity="info"
                action={
                  location.rig ? (
                    <Button color="inherit" size="small" onClick={() => change({ rig: '' })}>
                      All rigs
                    </Button>
                  ) : undefined
                }
              >
                No wells with {countLabel} are listed under {rig?.name ?? 'the selected rig'} yet.
              </Alert>
            ) : (
              <Alert
                severity="info"
                action={
                  filterText.trim() ? (
                    <Button color="inherit" size="small" onClick={() => setFilterText('')}>
                      Clear filter
                    </Button>
                  ) : undefined
                }
              >
                No wells match “{filterText.trim()}”.
              </Alert>
            )}
          </Stack>
        ))}
    </Box>
  )
}
