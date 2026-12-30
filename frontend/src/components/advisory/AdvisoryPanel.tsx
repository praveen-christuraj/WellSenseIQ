import { useCallback, useState } from 'react'
import { Alert, Box, Button, CircularProgress, Divider, Link, Paper, Typography } from '@mui/material'
import { ExpandMoreRounded, SmsOutlined } from '@mui/icons-material'
import { Link as RouterLink } from 'react-router-dom'
import { Tag } from '../Common'
import type { AdviceRecord, AdviceExplanation } from '../../lib/advisory'
import { explainAdvice } from '../../lib/advisory'

const SEVERITY_TONE: Record<AdviceRecord['severity'], 'neutral' | 'success' | 'warning' | 'error'> = {
  info: 'neutral',
  success: 'success',
  warning: 'warning',
  error: 'error',
}

function severityLabel(severity: AdviceRecord['severity']): string {
  if (severity === 'error') return 'Needs attention'
  if (severity === 'warning') return 'Caution'
  if (severity === 'success') return 'Confirmed'
  return 'Note'
}

/**
 * One advisory card.
 *
 * The verified wording and the model paraphrase are rendered as separate
 * blocks: the first is the record, the second is labelled "AI interpretation"
 * and never replaces the first. Dismissal is explicit and reversible from the
 * page's "show dismissed" affordance elsewhere in the guide.
 */
function AdviceCard({ advice, onDismiss }: { advice: AdviceRecord; onDismiss: (id: string) => void }) {
  const [explaining, setExplaining] = useState(false)
  const [explanation, setExplanation] = useState<AdviceExplanation | null>(null)
  const [error, setError] = useState('')

  const explain = useCallback(async () => {
    setExplaining(true)
    setError('')
    try {
      setExplanation(await explainAdvice(advice.id))
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setExplaining(false)
    }
  }, [advice.id])

  return (
    <Paper variant="outlined" sx={{ borderRadius: 1.5, p: 1.6, borderColor: advice.severity === 'warning' || advice.severity === 'error' ? 'warning.main' : 'divider' }}>
      <Box display="flex" alignItems="flex-start" gap={1} flexWrap="wrap">
        <Tag tone={SEVERITY_TONE[advice.severity]}>{severityLabel(advice.severity)}</Tag>
        <Typography fontSize={11.5} color="text.secondary" fontFamily="monospace">{advice.rule_code || advice.advice_type}</Typography>
        {advice.audience_permission && <Typography fontSize={11} color="text.secondary" fontFamily="monospace">{advice.audience_permission}</Typography>}
        <Box ml="auto" display="flex" gap={.6} alignItems="center">
          <Button size="small" variant="text" startIcon={explaining ? <CircularProgress size={13}/> : <ExpandMoreRounded/>} onClick={() => void explain()} disabled={explaining}>
            {explanation ? 'Re-explain' : 'Explain'}
          </Button>
          <Button size="small" color="inherit" aria-label="Dismiss this advice" onClick={() => onDismiss(advice.id)}>
            Dismiss
          </Button>
        </Box>
      </Box>
      <Typography fontSize={13.4} fontWeight={700} sx={{ mt: .9 }}>{advice.summary}</Typography>
      <Typography fontSize={12.4} color="text.secondary" sx={{ mt: .4, whiteSpace: 'pre-line' }}>{advice.detail}</Typography>

      {explanation && explanation.source === 'model' && (
        <Box sx={{ mt: 1.2, pl: 1.2, borderLeft: '2px solid', borderColor: 'primary.main' }}>
          <Typography fontSize={10.5} fontWeight={800} letterSpacing={.5} textTransform="uppercase" color="primary.main">
            AI interpretation · verify against the evidence above
          </Typography>
          <Typography fontSize={12.4} sx={{ mt: .4, whiteSpace: 'pre-line' }}>{explanation.text}</Typography>
        </Box>
      )}
      {explanation && explanation.source === 'deterministic' && explanation.note && (
        <Alert severity="info" sx={{ mt: 1, '& .MuiAlert-message': { fontSize: 11.5 } }}>
          {explanation.note}
        </Alert>
      )}
      {error && <Alert severity="error" sx={{ mt: 1 }}>{error}</Alert>}

      {advice.evidence.length > 0 && (
        <Box sx={{ mt: 1.2 }}>
          <Typography fontSize={10.5} fontWeight={800} letterSpacing={.5} textTransform="uppercase" color="text.secondary">Evidence</Typography>
          <Box component="ul" sx={{ mt: .35, pl: 1.6, m: 0 }}>
            {advice.evidence.map((item, index) => (
              <Typography component="li" key={`${item.value}-${index}`} fontSize={11.2} color="text.secondary" sx={{ lineHeight: 1.45 }}>
                {item.label || item.value}
                {item.route && <Typography component="span" sx={{ ml: .4, color: 'primary.main' }}>{item.route}</Typography>}
              </Typography>
            ))}
          </Box>
        </Box>
      )}

      {advice.action_path && (
        <Box sx={{ mt: 1.1 }}>
          <Link component={RouterLink} to={advice.action_path} underline="hover" fontSize={11.5} fontWeight={700}>
            Open the page this concerns
          </Link>
        </Box>
      )}
      <Divider sx={{ my: 1.1 }} />
      <Typography fontSize={10.8} color="text.secondary">
        Shown from recorded figures; dismissing hides it for you and stops it being regenerated
        while the underlying value is unchanged.
      </Typography>
    </Paper>
  )
}

export default function AdvisoryPanel({
  advice, onDismiss, onRefresh, refreshing = false, error = '', notice = '',
}: {
  advice: AdviceRecord[]
  onDismiss: (id: string) => void
  onRefresh?: () => void
  refreshing?: boolean
  error?: string
  notice?: string
}) {
  const warnings = advice.filter(item => item.severity === 'warning' || item.severity === 'error').length
  return (
    <Box display="grid" gap={2} aria-live="polite">
      <Box display="flex" alignItems="center" gap={1} flexWrap="wrap">
        <Typography fontSize={13} fontWeight={800}>Advice</Typography>
        <Typography fontSize={11.5} color="text.secondary">
          {advice.length === 0
            ? 'Nothing to explain yet.'
            : `${advice.length} item${advice.length === 1 ? '' : 's'}${warnings ? ` · ${warnings} caution${warnings === 1 ? '' : 's'}` : ''}`}
        </Typography>
        {onRefresh && <Box ml="auto" display="flex" gap={1} alignItems="center">
          <Button size="small" variant="outlined" startIcon={refreshing ? <CircularProgress size={13}/> : <SmsOutlined/>} onClick={onRefresh} disabled={refreshing}>
            {refreshing ? 'Refreshing…' : 'Refresh from entry checks'}
          </Button>
        </Box>}
      </Box>
      {notice && <Alert severity="success" sx={{ '& .MuiAlert-message': { fontSize: 11.5 } }}>{notice}</Alert>}
      {error && <Alert severity="error">{error}</Alert>}
      {advice.length === 0 && !refreshing && (
        <Paper variant="outlined" sx={{ borderRadius: 1.5, p: 2 }}>
          <Typography fontSize={12.4} color="text.secondary" sx={{ whiteSpace: 'pre-line' }}>
            Advice appears here when a recorded figure is worth a second look — an entry check on a
            daily sheet, for example. It is computed from your own records, never generated from a
            model's guess, and it never changes a figure.
          </Typography>
        </Paper>
      )}
      {advice.map(item => <AdviceCard key={item.id} advice={item} onDismiss={onDismiss} />)}
    </Box>
  )
}
