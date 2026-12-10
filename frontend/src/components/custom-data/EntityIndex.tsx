import { useCallback, useEffect, useState } from 'react'
import {
  Alert, Box, Button, Chip, CircularProgress, Dialog, DialogActions, DialogContent, DialogTitle,
  IconButton, List, ListItemButton, ListItemText, TextField, Typography,
} from '@mui/material'
import { LinkRounded, RefreshRounded, SearchRounded, CloseRounded, OpenInNewOutlined } from '@mui/icons-material'
import { useAuth } from '../../context/AuthContext'
import {
  getEntities, queryRows, runMatch, searchEntities, setTarget,
  type Column, type Entities, type LinkTarget,
} from '../../lib/customData'

const STATUS_TONE = { auto: 'success', manual: 'info', ambiguous: 'warning', unmatched: 'default' } as const

/**
 * The entity index (§6): every distinct value of a link column with its row
 * count and match status. Matching never creates a well — a value is matched
 * to an existing well/rig/block by code or by an unambiguous name, or it is
 * flagged for a person to decide here.
 */
export function EntityIndex({ open, datasetId, column, onClose, onLinked }: {
  open: boolean
  datasetId: string
  column: Column | null
  onClose: () => void
  onLinked: () => void
}) {
  const { can } = useAuth()
  const [entities, setEntities] = useState<Entities | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  // Manual link flow: which value is being linked, and the picker state.
  const [linking, setLinking] = useState('')
  const [term, setTerm] = useState('')
  const [results, setResults] = useState<{ id: string; label: string; sub: string }[]>([])
  const [searching, setSearching] = useState(false)

  const load = useCallback(async () => {
    if (!open || !column) return
    setError('')
    try {
      setEntities(await getEntities(datasetId, column.key))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The entity index could not be loaded')
    }
  }, [open, column, datasetId])

  useEffect(() => { void load() }, [load])

  useEffect(() => {
    if (!linking || !column?.link_target) { setResults([]); return }
    const controller = new AbortController()
    const timer = setTimeout(() => {
      setSearching(true)
      searchEntities(column.link_target as Exclude<LinkTarget, ''>, term)
        .then(items => setResults(items))
        .catch(() => setResults([]))
        .finally(() => setSearching(false))
    }, 250)
    return () => { controller.abort(); clearTimeout(timer) }
  }, [linking, term, column])

  const assign = async (targetId: string | null) => {
    if (!column || !entities) return
    setBusy(linking)
    setError('')
    try {
      // set_target needs one row of this dataset for provenance; the first row
      // carrying the value is the honest one to record.
      const rows = await queryRows(datasetId, {
        page: 1, page_size: 1, search: linking, filters: [], filter_logic: 'AND', sorts: [], include_deleted: false,
      })
      const rowId = rows.items[0]?.id
      if (!rowId) throw new Error('No row carries that value any more.')
      const next = await setTarget(datasetId, rowId, { column: column.key, value: linking, target_id: targetId })
      setEntities(next)
      setLinking('')
      setTerm('')
      onLinked()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The link could not be saved')
    } finally {
      setBusy('')
    }
  }

  const refresh = async () => {
    if (!column) return
    setBusy('match')
    setError('')
    try {
      await runMatch(datasetId, column.key)
      await load()
      onLinked()
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Matching could not be run')
    } finally {
      setBusy('')
    }
  }

  if (!column) return null
  const target = column.link_target

  return <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
    <DialogTitle sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 1 }}>
      <Box>
        <Typography fontSize={13} color="text.secondary">Entity index · {column.label}</Typography>
        <Typography fontSize={17} fontWeight={750}>Values and how they matched</Typography>
      </Box>
      <IconButton onClick={onClose} aria-label="Close"><CloseRounded/></IconButton>
    </DialogTitle>
    <DialogContent dividers>
      {error && <Alert severity="error" sx={{ mb: 1.5 }} onClose={() => setError('')}>{error}</Alert>}
      <Alert severity="info" sx={{ mb: 1.5 }}>
        Values match existing {target || 'entities'} by code first, then by an unambiguous name.
        Nothing here ever creates a well, rig or block — an unmatched value stays unmatched until someone links it.
      </Alert>

      {entities && <Box display="flex" gap={1} mb={1.5} flexWrap="wrap">
        <Chip size="small" color="success" label={`${entities.matched} matched`}/>
        <Chip size="small" color="warning" label={`${entities.ambiguous} ambiguous`}/>
        <Chip size="small" label={`${entities.unmatched} unmatched`}/>
        {can('custom-data:update') && <Button size="small" startIcon={busy === 'match' ? <CircularProgress size={14}/> : <RefreshRounded sx={{ fontSize: 16 }}/>}
          disabled={Boolean(busy)} onClick={() => { void refresh() }}>Re-run matching</Button>}
      </Box>}

      {linking && <Box sx={{ border: 1, borderColor: 'divider', borderRadius: 1, p: 1.25, mb: 1.5 }}>
        <Typography fontSize={12.5} fontWeight={700} mb={1}>Link “{linking}” to an existing {target?.slice(0, -1)}</Typography>
        <Box display="flex" gap={1} alignItems="flex-start" flexWrap="wrap">
          <TextField size="small" label={`Search ${target ?? ''}`} value={term} sx={{ minWidth: 240 }}
            onChange={event => setTerm(event.target.value)}
            InputProps={{ startAdornment: <SearchRounded sx={{ fontSize: 16, mr: .75, color: 'text.secondary' }}/> }}/>
          <Button size="small" onClick={() => setLinking('')}>Cancel</Button>
        </Box>
        {searching && <CircularProgress size={16} sx={{ mt: 1 }}/>}
        {!searching && term.trim() && <List dense sx={{ maxHeight: 200, overflow: 'auto', mt: .5 }}>
          {results.length === 0 && <ListItemText primary="Nothing found in this workspace." primaryTypographyProps={{ fontSize: 12.5, color: 'text.secondary' }}/>}
          {results.map(item => <ListItemButton key={item.id} onClick={() => { void assign(item.id) }}>
            <ListItemText primary={`${item.label}  ·  ${item.sub}`} primaryTypographyProps={{ fontSize: 13 }}/>
          </ListItemButton>)}
        </List>}
        <Button size="small" color="warning" sx={{ mt: .75 }} disabled={Boolean(busy)}
          onClick={() => { void assign(null) }}>
          Leave unmatched
        </Button>
      </Box>}

      {!entities
        ? <Box py={4} display="grid" sx={{ placeItems: 'center' }}><CircularProgress size={24}/></Box>
        : <Box display="grid" gap={.5}>
            <Box display="flex" px={1} gap={2} fontWeight={700} fontSize={11} color="text.secondary">
              <Box flex={2}>VALUE</Box>
              <Box width={90}>ROWS</Box>
              <Box width={120}>STATUS</Box>
              <Box flex={1.4}>MATCHED TO</Box>
              <Box width={110}/>
            </Box>
            {entities.entities.map(item => <Box key={item.value} display="flex" px={1} py={.6} gap={2}
              alignItems="center" sx={{ borderBottom: 1, borderColor: 'divider' }}>
              <Box flex={2} display="flex" alignItems="center" gap={.75}>
                <Typography fontSize={13} fontWeight={650}>{item.value}</Typography>
              </Box>
              <Box width={90}><Typography fontSize={12.5} className="tnum">{item.row_count}</Typography></Box>
              <Box width={120}><Chip size="small" label={item.match_status} color={STATUS_TONE[item.match_status]}/></Box>
              <Box flex={1.4}>
                <Typography fontSize={12.5} color={item.target_label ? 'text.primary' : 'text.secondary'}>
                  {item.target_label || '—'}
                  {item.match_status === 'ambiguous' && ' (several matches)'}
                </Typography>
              </Box>
              <Box width={110} display="flex" gap={.5} justifyContent="flex-end">
                {item.target_id && <IconButton size="small" aria-label="Open"
                  onClick={() => window.open(`/rig-well/${target === 'wells' ? 'wells' : target === 'rigs' ? 'rigs' : 'blocks'}`, '_blank')}>
                  <OpenInNewOutlined sx={{ fontSize: 15 }}/>
                </IconButton>}
                {can('custom-data:update') && <Button size="small"
                  onClick={() => { setLinking(item.value); setTerm('') }}>
                  {item.target_id ? 'Relink' : 'Link'}
                </Button>}
              </Box>
            </Box>)}
            {entities.entities.length === 0 && <Typography fontSize={12.5} color="text.secondary" py={2}>
              No values yet — import or add rows first.
            </Typography>}
          </Box>}
    </DialogContent>
    <DialogActions>
      <Button startIcon={<LinkRounded/>} onClick={onClose}>Done</Button>
    </DialogActions>
  </Dialog>
}
