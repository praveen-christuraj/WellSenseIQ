import { Box, Stack, Typography } from '@mui/material'

export function SequenceBudgetGauge({
  plannedHours,
  loggedHours,
  previewHours,
  leftBefore,
  leftAfter,
  overrunHours,
  slowProgressHours,
  skipped,
  closed,
}: {
  plannedHours: number | null
  loggedHours: number | null
  previewHours?: number | null
  leftBefore?: number | null
  leftAfter?: number | null
  overrunHours?: number | null
  slowProgressHours?: number | null
  skipped?: boolean
  closed?: boolean
}) {
  const plan = plannedHours && plannedHours > 0 ? plannedHours : 0
  const logged = loggedHours && loggedHours > 0 ? loggedHours : 0
  const preview = previewHours && previewHours > 0 ? previewHours : 0

  const basePct = plan > 0 ? Math.min(100, (logged / plan) * 100) : logged > 0 ? 100 : 0
  const previewPct = plan > 0 ? Math.min(Math.max(0, 100 - basePct), (preview / plan) * 100) : 0
  const over = (overrunHours !== null && overrunHours !== undefined && overrunHours > 0) || (plan > 0 && logged + preview > plan)

  return (
    <Box
      sx={{
        p: 1.5,
        borderRadius: '8px',
        bgcolor: 'var(--ops-surface-2)',
        border: '1px solid var(--ops-border)',
      }}
    >
      <Box display="flex" justifyContent="space-between" alignItems="baseline" gap={1} mb={0.75}>
        <Typography className="ops2-eyebrow">Sequence Budget</Typography>
        <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700, color: over ? 'var(--ops-amber)' : 'var(--ops-text)' }}>
          {logged.toFixed(3)} / {plan.toFixed(3)} h
        </Typography>
      </Box>

      <Box
        sx={{
          position: 'relative',
          height: 10,
          borderRadius: 99,
          overflow: 'hidden',
          bgcolor: 'var(--ops-spend-track)',
        }}
      >
        <Box
          sx={{
            position: 'absolute',
            top: 0,
            bottom: 0,
            left: 0,
            width: `${basePct}%`,
            bgcolor: skipped ? 'var(--ops-text-muted)' : over ? 'var(--ops-amber)' : closed ? 'var(--ops-emerald)' : 'var(--ops-cyan)',
          }}
        />
        {previewPct > 0 && (
          <Box
            sx={{
              position: 'absolute',
              top: 0,
              bottom: 0,
              left: `${basePct}%`,
              width: `${previewPct}%`,
              bgcolor: 'var(--ops-cyan)',
              opacity: 0.45,
            }}
          />
        )}
      </Box>

      <Stack direction="row" spacing={1.5} flexWrap="wrap" useFlexGap mt={0.85}>
        {leftBefore !== undefined && leftBefore !== null && (
          <Typography className="ops2-mono" sx={{ fontSize: 11.5, color: 'var(--ops-text-secondary)' }}>
            Left before: <strong>{leftBefore.toFixed(3)} h</strong>
          </Typography>
        )}
        {leftAfter !== undefined && leftAfter !== null && (
          <Typography className="ops2-mono" sx={{ fontSize: 11.5, color: leftAfter < 0 ? 'var(--ops-amber)' : 'var(--ops-cyan)' }}>
            Left after: <strong>{leftAfter.toFixed(3)} h</strong>
          </Typography>
        )}
        {overrunHours !== undefined && overrunHours !== null && overrunHours > 0 && (
          <Typography className="ops2-mono" sx={{ fontSize: 11.5, color: 'var(--ops-amber)', fontWeight: 700 }}>
            Overrun +{overrunHours.toFixed(3)} h
          </Typography>
        )}
        {slowProgressHours !== undefined && slowProgressHours !== null && slowProgressHours > 0 && (
          <Typography className="ops2-mono" sx={{ fontSize: 11.5, color: 'var(--ops-amber)', fontWeight: 700 }}>
            SP {slowProgressHours.toFixed(3)} h
          </Typography>
        )}
      </Stack>
    </Box>
  )
}
