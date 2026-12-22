import { useEffect, useState } from 'react'
import { Box, Button, MenuItem, Stack, TextField, Typography } from '@mui/material'
import { ErrorMessage } from '../Common'
import { useAuth } from '../../context/AuthContext'
import { ApiError, reportApiError } from '../../lib/api'
import { getPathTree, getRollout, type PathTree } from '../../lib/drillingPaths'
import { occurrenceName, occurrenceOption, pathName, pathOption, placementForOccurrence, selectableActivityPath, type OpsPlacement } from '../../lib/operationsAttribution'

/** Lookups need Rig & Well read and enhanced reporting, not wellbore management permission. */
export function useOperationsPathTree(wellId: string | undefined, enabled: boolean) {
  const { can, user } = useAuth()
  const permitted = can('rig-well:read')
  const key = enabled && wellId && user && permitted ? JSON.stringify([user.organization_slug, user.id, wellId]) : ''
  const [result, setResult] = useState<{ key: string; tree?: PathTree; disabled?: boolean; error?: string } | null>(null)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    setResult(null)
    if (!key || !wellId) return
    let current = true
    void getRollout(key).then(async setting => {
      if (!current) return
      if (!setting.enhanced_reporting) {
        setResult({ key, disabled: true })
        return
      }
      const tree = await getPathTree(wellId)
      if (!current) return
      if (tree.well_id !== wellId) throw new Error('The path lookup did not return the selected well. Retry before assigning activity.')
      setResult({ key, tree })
    }).catch(error => {
      if (!current) return
      if (error instanceof ApiError && error.code === 'WELLBORE_REPORTING_DISABLED') {
        setResult({ key, disabled: true })
        return
      }
      const message = error instanceof Error ? error.message : 'Drilling paths could not be loaded.'
      setResult({ key, error: message })
      reportApiError(message, error instanceof ApiError ? error.status : undefined)
    })
    return () => { current = false }
  }, [key, wellId, attempt])
  const state = key && result?.key === key ? result : null
  return {
    tree: state?.tree ?? null,
    loading: Boolean(key && !state),
    disabled: Boolean(state?.disabled),
    error: state?.error ?? '',
    permitted,
    retry: () => { setResult(null); setAttempt(n => n + 1) },
  }
}

export type OperationsPathLookup = ReturnType<typeof useOperationsPathTree>

export function PathLookupStatus({ lookup }: { lookup: OperationsPathLookup }) {
  if (lookup.error) return <Stack spacing={0.5} alignItems="flex-start"><ErrorMessage message={lookup.error} /><Button size="small" onClick={lookup.retry}>Retry path lookup</Button></Stack>
  const text = !lookup.permitted ? 'Path and occurrence selection requires Rig & Well read access.'
    : lookup.disabled ? 'Wellbore reporting is off for this workspace.'
    : lookup.loading ? 'Loading drilling paths…'
    : lookup.tree && !lookup.tree.paths.length ? 'No drilling paths are configured for this well.' : ''
  return text ? <Typography variant="body2" color="text.secondary" role="status">{text}</Typography> : null
}

export function ActivityAttribution({ value, saved, startedAt, lookup, editable, sectionLabels, onChange }: {
  value: OpsPlacement
  saved?: OpsPlacement
  startedAt: string
  lookup: OperationsPathLookup
  editable: boolean
  sectionLabels?: ReadonlyMap<string, string>
  onChange: (patch: Partial<OpsPlacement>) => void
}) {
  const { tree } = lookup
  const paths = tree?.paths.filter(path => path.id === value.path_id || selectableActivityPath(path, startedAt)) ?? []
  // For an existing occurrence, a new occurrence (even on another path) moves all three IDs atomically.
  const occurrences = tree?.sections.filter(section => section.id === value.section_instance_id || (
    section.execution_state !== 'cancelled' && paths.some(path => path.id === section.path_id && selectableActivityPath(path, startedAt))
    && (value.section_instance_id || !value.path_id || section.path_id === value.path_id)
  )) ?? []

  return <Stack spacing={1}>
    {editable && <PathLookupStatus lookup={lookup} />}
    {tree && editable && tree.paths.length > 0 ? <Box display="grid" gridTemplateColumns={{ xs: 'minmax(0,1fr)', sm: 'repeat(2,minmax(0,1fr))' }} gap={1}>
      <TextField select size="small" label="Drilling path" value={value.path_id ?? ''} disabled={Boolean(value.section_instance_id)}
        helperText={value.section_instance_id ? 'Choose a different occurrence to move this line.' : 'No path is assumed for unassigned work.'}
        onChange={event => {
          const path = paths.find(p => p.id === event.target.value && selectableActivityPath(p, startedAt))
          if (path && !value.section_instance_id) onChange({ path_id: path.id })
        }}>
        <MenuItem value="" disabled={Boolean(value.path_id)}>Unassigned</MenuItem>
        {value.path_id && !paths.some(p => p.id === value.path_id) && <MenuItem value={value.path_id} disabled>{value.path_id} (saved)</MenuItem>}
        {paths.map(path => <MenuItem key={path.id} value={path.id} disabled={!selectableActivityPath(path, startedAt)}>{pathOption(path)}</MenuItem>)}
      </TextField>
      <TextField select size="small" label="Section occurrence" value={value.section_instance_id ?? ''}
        helperText={value.section_instance_id ? 'Select a replacement. Clearing a saved occurrence is not supported.'
          : occurrences.length ? 'Selecting a WB also sets its path and master hole section.' : 'No eligible occurrences for this path and line time.'}
        onChange={event => {
          const section = occurrences.find(s => s.id === event.target.value)
          if (section && section.execution_state !== 'cancelled' && paths.some(p => p.id === section.path_id && selectableActivityPath(p, startedAt))) {
            onChange(placementForOccurrence(section))
          }
        }}>
        <MenuItem value="" disabled={Boolean(value.section_instance_id)}>No occurrence</MenuItem>
        {value.section_instance_id && !occurrences.some(s => s.id === value.section_instance_id) && <MenuItem value={value.section_instance_id} disabled>{value.section_instance_id} (saved)</MenuItem>}
        {occurrences.map(section => <MenuItem key={section.id} value={section.id} disabled={section.execution_state === 'cancelled' || !paths.some(p => p.id === section.path_id && selectableActivityPath(p, startedAt))}>{occurrenceOption(tree, section, sectionLabels?.get(section.hole_section_id))}</MenuItem>)}
      </TextField>
    </Box> : (value.path_id || value.section_instance_id || editable) && <Typography variant="body2" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>
      {pathName(tree, value.path_id)} · {occurrenceName(tree, value.section_instance_id)}
    </Typography>}
    {editable && saved && (value.path_id !== saved.path_id || value.section_instance_id !== saved.section_instance_id) && (
      <Button size="small" sx={{ alignSelf: 'flex-start' }} onClick={() => onChange({
        path_id: saved.path_id, section_instance_id: saved.section_instance_id, hole_section_id: saved.hole_section_id,
      })}>Undo placement change</Button>
    )}
  </Stack>
}
