import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowForwardRounded, SearchRounded, SubdirectoryArrowLeftRounded } from '@mui/icons-material'
import { Box, Dialog, DialogContent, DialogTitle, InputAdornment, List, ListItemButton, ListItemText, TextField, Typography } from '@mui/material'

type Destination = { label: string; path: string; group: string }

/** Permission-filtered route search. Record search is intentionally not implied. */
export default function CommandSearch({
  open,
  destinations,
  onClose,
  onSelect,
}: {
  open: boolean
  destinations: Destination[]
  onClose: () => void
  onSelect: (path: string) => void
}) {
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)
  const inputRef = useRef<HTMLInputElement | null>(null)

  const results = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase()
    if (!needle) return destinations.slice(0, 12)
    return destinations.filter(item => `${item.label} ${item.group} ${item.path}`.toLocaleLowerCase().includes(needle)).slice(0, 20)
  }, [destinations, query])

  useEffect(() => {
    if (open) {
      setQuery('')
      setActiveIndex(0)
      window.setTimeout(() => inputRef.current?.focus(), 40)
    }
  }, [open])

  useEffect(() => setActiveIndex(0), [query])

  const move = (direction: number) => {
    if (!results.length) return
    setActiveIndex(index => (index + direction + results.length) % results.length)
  }

  const selectActive = () => {
    const item = results[activeIndex]
    if (item) onSelect(item.path)
  }

  return <Dialog
    open={open}
    onClose={onClose}
    fullWidth
    maxWidth="sm"
    aria-labelledby="command-search-title"
    slotProps={{ paper: { sx: { alignSelf: 'flex-start', mt: { xs: 2, sm: 9 }, overflow: 'hidden' } } }}
  >
    <DialogTitle id="command-search-title" sx={{ pb: 1.25 }}>
      <Box display="flex" alignItems="center" justifyContent="space-between" gap={1}>
        <Box>
          <Typography component="div" fontSize={17} fontWeight={800}>Go to</Typography>
          <Typography component="div" fontSize={11.5} color="text.secondary" fontWeight={400}>Search pages you have permission to access</Typography>
        </Box>
        <Typography component="kbd" sx={{ px: .8, py: .35, border: '1px solid', borderColor: 'divider', borderRadius: 1, fontSize: 10.5, color: 'text.secondary', bgcolor: 'background.default' }}>ESC</Typography>
      </Box>
    </DialogTitle>
    <DialogContent sx={{ px: 2.5, pb: 2.25 }}>
      <TextField
        inputRef={inputRef}
        fullWidth
        size="small"
        value={query}
        placeholder="Search dashboards, registers, reports…"
        onChange={event => setQuery(event.target.value)}
        onKeyDown={event => {
          if (event.key === 'ArrowDown') { event.preventDefault(); move(1) }
          if (event.key === 'ArrowUp') { event.preventDefault(); move(-1) }
          if (event.key === 'Enter') { event.preventDefault(); selectActive() }
        }}
        inputProps={{ 'aria-label': 'Search pages', 'aria-controls': 'command-search-results', 'aria-activedescendant': results[activeIndex] ? `command-result-${activeIndex}` : undefined }}
        InputProps={{ startAdornment: <InputAdornment position="start"><SearchRounded fontSize="small" color="action"/></InputAdornment> }}
      />
      <Box display="flex" justifyContent="space-between" alignItems="center" sx={{ mt: 1.5, px: .5 }}>
        <Typography variant="overline" color="text.secondary">{query.trim() ? 'Matching pages' : 'Quick access'}</Typography>
        <Typography fontSize={10.5} color="text.secondary">{results.length} results</Typography>
      </Box>
      <List id="command-search-results" role="listbox" disablePadding sx={{ mt: .5, maxHeight: 360, overflowY: 'auto' }}>
        {results.map((item, index) => <ListItemButton
          key={`${item.path}-${item.label}`}
          id={`command-result-${index}`}
          role="option"
          aria-selected={index === activeIndex}
          selected={index === activeIndex}
          onMouseEnter={() => setActiveIndex(index)}
          onClick={() => onSelect(item.path)}
          sx={{ borderRadius: 1.5, mb: .25, py: .9 }}
        >
          <ListItemText
            primary={item.label}
            secondary={item.group}
            primaryTypographyProps={{ fontSize: 13.5, fontWeight: 650 }}
            secondaryTypographyProps={{ fontSize: 10.5 }}
          />
          {index === activeIndex
            ? <SubdirectoryArrowLeftRounded fontSize="small" color="primary"/>
            : <ArrowForwardRounded sx={{ fontSize: 15, color: 'text.disabled' }}/>}
        </ListItemButton>)}
        {!results.length && <Box sx={{ py: 4, textAlign: 'center' }}>
          <Typography fontSize={13} fontWeight={700}>No pages found</Typography>
          <Typography fontSize={11.5} color="text.secondary" sx={{ mt: .4 }}>Try a module name, page title, or route.</Typography>
        </Box>}
      </List>
      <Box display="flex" gap={2} sx={{ pt: 1.25, borderTop: '1px solid', borderColor: 'divider', mt: 1.25 }}>
        <Typography fontSize={10.5} color="text.secondary">↑ ↓ to navigate</Typography>
        <Typography fontSize={10.5} color="text.secondary">↵ to open</Typography>
        <Typography fontSize={10.5} color="text.secondary">Search is limited to accessible pages</Typography>
      </Box>
    </DialogContent>
  </Dialog>
}
