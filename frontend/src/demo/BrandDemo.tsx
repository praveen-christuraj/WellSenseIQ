import { Box, Typography } from '@mui/material'
import { APP_NAME } from '../lib/appInfo'
import { brand } from '../designSystem'

/** The rail lock-up: a square mark on the deepest slate, wordmark in lavender. */
export function Brand({ compact = false }: { compact?: boolean }) {
  return <Box display="flex" alignItems="center" gap={1.25}>
    <Box sx={{ width: 34, height: 34, borderRadius: '8px', display: 'grid', placeItems: 'center', background: 'var(--wcp-rail-raised)', border: '1px solid rgba(165,180,252,0.34)', color: brand[300], fontSize: 15, fontWeight: 800, letterSpacing: '-.04em' }}>W</Box>
    {!compact && <Box>
      <Typography sx={{ fontSize: 14.5, fontWeight: 700, color: 'var(--wcp-rail-text)', letterSpacing: '-.02em', lineHeight: 1.15 }}>
        {APP_NAME.slice(0, -2)}<Box component="span" sx={{ color: brand[300] }}>{APP_NAME.slice(-2)}</Box>
      </Typography>
      <Typography sx={{ fontSize: 10.5, color: 'var(--wcp-rail-muted)', letterSpacing: '.08em', textTransform: 'uppercase', fontWeight: 700 }}>Cost intelligence</Typography>
    </Box>}
  </Box>
}
