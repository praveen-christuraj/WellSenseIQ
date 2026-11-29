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
      <Box sx={{ px: 1.5, pt: 1.25, pb: 1, borderBottom: '1px solid', borderColor: 'divider' }}>
        <Button
          size="small"
          variant="text"
          startIcon={<ArrowBackRounded sx={{ fontSize: 16 }} />}
          onClick={onBack}
          sx={{ px: 0.5, minHeight: 24, fontSize: 10, color: 'text.secondary' }}
        >
          {backLabel}
        </Button>
        <Eyebrow sx={{ mt: 0.5 }}>{eyebrow}</Eyebrow>
        <Typography component="h2" sx={{ fontSize: 13.5, fontWeight: 750, lineHeight: 1.35, mt: 0.25 }}>
          {title}
        </Typography>
        {subtitle && (
          <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.25, fontSize: 9.8 }}>
            {subtitle}
          </Typography>
        )}
      </Box>
      <Box sx={{ flex: 1, overflow: 'auto', minHeight: 0, px: 1.5, py: 1.25 }}>
        {children}
      </Box>
      {footer && (
        <Box sx={{ px: 1.5, py: 1.25, borderTop: '1px solid', borderColor: 'divider', bgcolor: 'background.paper' }}>
          {footer}
        </Box>
      )}
    </Box>
  )
}
