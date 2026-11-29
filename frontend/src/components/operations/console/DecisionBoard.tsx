/**
 * DecisionBoard — the in-rail surface that replaces a modal for skip / close
 * (figures 14 and 17). It never floats: it takes over the inspector column,
 * keeps one scroll region, and always offers a back link.
 */
import type { ReactNode } from 'react'
import { Box, Button, Typography } from '@mui/material'
import { ArrowBackRounded } from '@mui/icons-material'
import { Eyebrow } from './figures'

export function DecisionBoard({
  eyebrow,
  title,
  subtitle,
  onBack,
  backLabel = 'Back to the line',
  children,
  footer,
}: {
  eyebrow: ReactNode
  title: ReactNode
  subtitle?: ReactNode
  onBack: () => void
  /** Where the back link goes in words, e.g. “Back to the register”. */
  backLabel?: string
  children: ReactNode
  footer?: ReactNode
}) {
  return (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>
      <Box sx={{ px: 1.75, pt: 1.25, pb: 1.1, borderBottom: '1px solid var(--ops-border, rgba(128,128,128,0.22))' }}>
        <Button
          size="small"
          variant="text"
          startIcon={<ArrowBackRounded sx={{ fontSize: 16 }} />}
          onClick={onBack}
          sx={{ px: 0.5, minHeight: 26, fontSize: 12, color: 'text.secondary' }}
        >
          {backLabel}
        </Button>
        <Eyebrow sx={{ mt: 0.5, fontSize: '11.5px' }}>{eyebrow}</Eyebrow>
        <Typography component="h2" sx={{ fontSize: 14.5, fontWeight: 800, lineHeight: 1.35, mt: 0.25 }}>
          {title}
        </Typography>
        {subtitle && (
          <Typography color="text.secondary" sx={{ display: 'block', mt: 0.25, fontSize: 12 }}>
            {subtitle}
          </Typography>
        )}
      </Box>
      <Box sx={{ flex: 1, overflow: 'auto', minHeight: 0, px: 1.75, py: 1.5 }}>
        {children}
      </Box>
      {footer && (
        <Box sx={{ px: 1.75, py: 1.25, borderTop: '1px solid var(--ops-border, rgba(128,128,128,0.22))', bgcolor: 'var(--ops-surface-1, background.paper)' }}>
          {footer}
        </Box>
      )}
    </Box>
  )
}
