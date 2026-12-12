import { useEffect, useState } from 'react'
import { Box, Button, Paper, Typography } from '@mui/material'
import { Link as RouterLink } from 'react-router-dom'
import { pageGuidance, type PageGuidance } from '../../lib/advisory'

/**
 * A compact "what this page is for" strip.
 *
 * It renders nothing when the route is unregistered (``known: false``) or when
 * the request fails: a missing explanation is not an error the reader should
 * see, and inventing one would defeat the purpose of the registry.
 */
export default function PageGuidanceBanner({ page, maxActions = 2 }: { page: string; maxActions?: number }) {
  const [guidance, setGuidance] = useState<PageGuidance | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let alive = true
    setLoading(true)
    void pageGuidance(page)
      .then(value => { if (alive) setGuidance(value) })
      .catch(() => { if (alive) setGuidance(null) })
      .finally(() => { if (alive) setLoading(false) })
    return () => { alive = false }
  }, [page])

  if (loading || !guidance || !guidance.known || !guidance.summary) return null

  const actions = guidance.actions.slice(0, maxActions)
  return (
    <Paper variant="outlined" sx={{ borderRadius: 1.5, mb: 2, borderColor: 'primary.main' }}>
      <Box sx={{ px: 2, py: 1.4 }}>
        <Box display="flex" alignItems="baseline" gap={1} flexWrap="wrap">
          <Typography fontSize={11} fontWeight={800} letterSpacing={.6} textTransform="uppercase" color="primary.main">
            On this page
          </Typography>
          <Typography fontSize={13.4} fontWeight={700}>{guidance.title}</Typography>
        </Box>
        <Typography fontSize={12.2} color="text.secondary" sx={{ mt: .4, maxWidth: 900, lineHeight: 1.5 }}>
          {guidance.summary}
        </Typography>
        {actions.length > 0 && (
          <Box display="flex" gap={1} flexWrap="wrap" mt={1}>
            {actions.map(action => (
              <Button key={`${action.route}-${action.label}`} size="small" variant="outlined" component={RouterLink} to={action.route}>
                {action.label}
              </Button>
            ))}
          </Box>
        )}
      </Box>
    </Paper>
  )
}
