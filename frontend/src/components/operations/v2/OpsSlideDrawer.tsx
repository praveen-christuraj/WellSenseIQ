import type { ReactNode } from 'react'
import { Box, Drawer, IconButton, Stack, Typography } from '@mui/material'
import { Close } from '@mui/icons-material'

/**
 * Non-blocking contextual right slide-over drawer used across Well Operations
 * for source document previews, sequence assignment, and audit inspection.
 */
export function OpsSlideDrawer({
  open,
  onClose,
  eyebrow,
  title,
  width = 540,
  footer,
  children,
}: {
  open: boolean
  onClose: () => void
  eyebrow?: ReactNode
  title: ReactNode
  width?: number | string
  footer?: ReactNode
  children: ReactNode
}) {
  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      slotProps={{
        paper: {
          className: 'ops-v2',
          sx: {
            width: { xs: '100vw', sm: width },
            maxWidth: '100vw',
            minHeight: '100%',
            height: '100%',
            bgcolor: 'var(--ops-surface-1)',
            color: 'var(--ops-text)',
            borderLeft: '1px solid var(--ops-border-strong)',
            display: 'flex',
            flexDirection: 'column',
          },
        },
      }}
    >
      <Box
        sx={{
          display: 'flex',
          alignItems: 'flex-start',
          justifyContent: 'space-between',
          gap: 1.5,
          px: 2.25,
          py: 1.75,
          bgcolor: 'var(--ops-surface-2)',
          borderBottom: '1px solid var(--ops-border)',
        }}
      >
        <Box minWidth={0}>
          {eyebrow && <Box className="ops2-eyebrow" sx={{ mb: 0.35 }}>{eyebrow}</Box>}
          <Typography component="h2" sx={{ fontSize: 15, fontWeight: 700, color: 'var(--ops-text)' }}>
            {title}
          </Typography>
        </Box>
        <IconButton size="small" onClick={onClose} aria-label="Close drawer" sx={{ color: 'var(--ops-text-secondary)' }}>
          <Close fontSize="small" />
        </IconButton>
      </Box>

      <Box sx={{ flex: 1, overflow: 'auto', px: 2.25, py: 2, minHeight: 0 }}>
        <Stack spacing={2}>{children}</Stack>
      </Box>

      {footer && (
        <Box
          sx={{
            px: 2.25,
            py: 1.5,
            bgcolor: 'var(--ops-surface-2)',
            borderTop: '1px solid var(--ops-border)',
            display: 'flex',
            justifyContent: 'flex-end',
            gap: 1,
            flexWrap: 'wrap',
          }}
        >
          {footer}
        </Box>
      )}
    </Drawer>
  )
}
