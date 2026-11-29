/**
 * The console page frame (figure 11 header).
 *
 * One title, one fact line, the page's own actions right-aligned. Below the
 * header the caller renders its workbench; the frame itself pins (it is not
 * part of the one scroll region, which lives inside the work area).
 */
import type { ReactNode } from 'react'
import { Box, Typography } from '@mui/material'

export function OpsPageHeader({
  eyebrow,
  title,
  facts,
  actions,
}: {
  /** Breadcrumb-ish line above the title, e.g. `Well Operations · ACHARA-EAST-4PH`. */
  eyebrow?: ReactNode
  title: ReactNode
  /** The fact line: well · scope · programme · day. */
  facts?: ReactNode
  actions?: ReactNode
}) {
  return (
    <Box
      component="header"
      sx={{
        display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between',
        gap: 2, px: 2.5, pt: 1.75, pb: 1.5, borderBottom: '1px solid', borderColor: 'divider',
        bgcolor: 'background.paper', minHeight: 'var(--wcp-ops-page-header)', boxSizing: 'border-box',
      }}
    >
      <Box minWidth={0}>
        {eyebrow && (
          <Typography variant="caption" sx={{ color: 'text.secondary', fontWeight: 600, fontSize: 10.5 }}>
            {eyebrow}
          </Typography>
        )}
        <Typography component="h1" className="ops-title" sx={{ mt: 0.25 }}>
          {title}
        </Typography>
        {facts && (
          <Box className="ops-fact" sx={{ mt: 0.25 }}>
            {facts}
          </Box>
        )}
      </Box>
      {actions && (
        <Box display="flex" alignItems="center" gap={1} sx={{ flexShrink: 0, pt: 0.5 }}>
          {actions}
        </Box>
      )}
    </Box>
  )
}

/**
 * The page frame every console page mounts: a column flex box at full height
 * with the `.ops-console` class, the page header, and one scroll region.
 */
export function OpsConsoleFrame({ children }: { children: ReactNode }) {
  return (
    <Box className="ops-console" sx={{ display: 'flex', flexDirection: 'column', minHeight: 0, height: '100%', overflow: 'hidden' }}>
      {children}
    </Box>
  )
}

/** The single scroll region: grows, scrolls, and owns the width. */
export function OpsWorkArea({ children, sx }: { children: ReactNode; sx?: object }) {
  return (
    <Box className="ops-work-area" sx={{ flex: 1, overflow: 'auto', px: 2.5, py: 1.75, minHeight: 0, ...sx }}>
      {children}
    </Box>
  )
}
