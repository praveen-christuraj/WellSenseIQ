import type { ReactNode } from 'react'
import { Box, Button, CircularProgress, Typography } from '@mui/material'
import { CloudOffOutlined, FolderOpenOutlined, LockOutlined, ReportProblemOutlined } from '@mui/icons-material'
import { chartPalette, surface } from '../../designSystem'
import { useColorMode } from '../../context/ThemeContext'

type Kind = 'loading' | 'empty' | 'error' | 'denied'

const ICON = {
  empty: FolderOpenOutlined,
  error: ReportProblemOutlined,
  denied: LockOutlined,
  loading: CloudOffOutlined,
}

/**
 * The one way a dataset says why it is not showing rows.
 *
 * `empty` means the filters or the workspace produced no records, `denied`
 * means the account may not read them and `error` means the request failed;
 * each carries the next action a reader can actually take. Loading renders a
 * quiet spinner with a sentence instead of a blank surface.
 */
export function DatasetState({ kind = 'empty', title, message, action, compact = false }: {
  kind?: Kind
  title: string
  message?: ReactNode
  /** The next step. Required for empty and denied: a dead end is not a state. */
  action?: ReactNode
  compact?: boolean
}) {
  const { mode } = useColorMode()
  const s = surface(mode)
  const palette = chartPalette(mode)
  if (kind === 'loading') {
    return <Box role="status" aria-live="polite" sx={{ display: 'grid', placeItems: 'center', gap: 1.5, py: compact ? 4 : 8, px: 2, textAlign: 'center' }}>
      <CircularProgress size={24}/>
      <Typography fontSize={12.5} color="text.secondary">{title}</Typography>
    </Box>
  }
  const Icon = ICON[kind]
  // A state is a surface, not a dashed hole: `inset` on the page, one hairline, the
  // mark in the tone's ink and the sentence in readable text. The dashed border is
  // reserved for "loading", where the shape is a placeholder for content.
  return <Box
    role={kind === 'error' ? 'alert' : 'status'}
    sx={{
      py: compact ? 3 : 5, px: 2.5, textAlign: 'center',
      border: '1px solid', borderColor: kind === 'error' ? 'error.light' : 'divider',
      borderRadius: '8px', bgcolor: kind === 'error' ? 'error.light' : s.inset,
    }}
  >
    <Box sx={{
      width: 34, height: 34, mx: 'auto', mb: 1.2, borderRadius: '8px', display: 'grid', placeItems: 'center',
      bgcolor: kind === 'error' ? 'background.paper' : s.paper,
      color: kind === 'error' ? 'error.main' : kind === 'denied' ? 'warning.main' : palette.planned,
      border: '1px solid', borderColor: kind === 'error' ? 'error.light' : 'divider',
    }}>
      <Icon sx={{ fontSize: 18 }}/>
    </Box>
    <Typography sx={{ fontSize: 14.5, fontWeight: 700, color: 'text.primary' }}>{title}</Typography>
    {message ? <Typography sx={{ fontSize: 12.5, color: 'text.secondary', maxWidth: 560, mx: 'auto', mt: .75, lineHeight: 1.5 }}>{message}</Typography> : null}
    {action ? <Box sx={{ mt: 1.75, display: 'flex', justifyContent: 'center', gap: 1, flexWrap: 'wrap' }}>{action}</Box> : null}
  </Box>
}

/** Ready-made next step for an empty register whose table has filters applied. */
export function ResetFiltersAction({ onReset }: { onReset: () => void }) {
  return <Button size="small" variant="outlined" onClick={onReset}>Reset filters</Button>
}
