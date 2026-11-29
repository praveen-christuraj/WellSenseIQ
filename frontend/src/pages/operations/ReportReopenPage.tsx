/**
 * Reopen a submitted or approved daily report — a page, because the act is
 * deliberate and permanent: the reason is written to the Audit Log, and the
 * report returns to editable draft. Reports older than 30 days also need the
 * ops-report:amend capability (the server enforces it; the register explains it).
 */
import { useEffect, useState } from 'react'
import { Link as RouterLink, useNavigate, useParams } from 'react-router-dom'
import { Alert, Box, Button, CircularProgress, Stack, TextField, Typography } from '@mui/material'
import { ErrorMessage } from '../../components/Common'
import { OpsShellV2, OpsStatusBadge } from '../../components/operations/v2'
import { getReport, reopenReport, type OpsReport } from '../../lib/operations'
import { formatTourWindow, formatWatAudit, formatWatDisplayDate, WAT_LABEL } from '../../lib/time'

export default function ReportReopenPage() {
  const { id } = useParams<{ id: string }>()
  const go = useNavigate()
  const [report, setReport] = useState<OpsReport | null>(null)
  const [loading, setLoading] = useState(true)
  const [remarks, setRemarks] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    if (!id) return () => { active = false }
    setLoading(true)
    getReport(id)
      .then((loaded) => {
        if (active) setReport(loaded)
      })
      .catch((e) => {
        if (active) setError((e as Error).message)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [id])

  const confirm = async () => {
    if (!report) return
    setBusy(true)
    setError('')
    try {
      const updated = await reopenReport(report.id, remarks.trim())
      go(`/operations/reports/${updated.id}`)
    } catch (e) {
      setError((e as Error).message)
      setBusy(false)
    }
  }

  const title = report ? `Reopen ${report.report_type} ${report.report_no_text || ''}`.trim() : 'Reopen report'

  return (
    <OpsShellV2
      eyebrow="Well Operations · Daily Reports · Audit Reopen"
      title={title}
      facts={
        report ? (
          <>
            <OpsStatusBadge status={report.status} />
            <span className="ops2-mono">{formatWatDisplayDate(report.report_date) || report.report_date}</span>
            <span>·</span>
            <span className="ops2-mono">{formatTourWindow(report.period_start_at, report.period_end_at, report.report_date)}</span>
          </>
        ) : (
          'Loading report details…'
        )
      }
      actions={
        <Button component={RouterLink} to="/operations/reports" variant="outlined" size="small">
          Back to register
        </Button>
      }
    >
      {loading && (
        <Box display="flex" alignItems="center" gap={1.5} py={4} justifyContent="center" role="status">
          <CircularProgress size={22} />
          <Typography color="var(--ops-text-secondary)" fontSize={13}>
            Reading report…
          </Typography>
        </Box>
      )}
      <ErrorMessage message={error} />
      {!loading && report && (
        <Box
          display="grid"
          gap={2}
          gridTemplateColumns={{ xs: 'minmax(0,1fr)', lg: 'minmax(0, 1.3fr) minmax(0, 0.9fr)' }}
          alignItems="start"
        >
          {/* Left: Audit Reason & Action */}
          <Box className="ops2-panel">
            <Box className="ops2-panel-head">
              <Box>
                <Typography className="ops2-eyebrow">Audit Confirmation</Typography>
                <Typography className="ops2-section-title">Reopen {report.report_type} {report.report_no_text} to editable draft</Typography>
              </Box>
            </Box>
            <Box sx={{ p: 2 }}>
              <Stack spacing={2}>
                <Alert severity="info" sx={{ fontSize: 12.5 }}>
                  Returns this submitted or approved daily report to editable draft ({WAT_LABEL}) so you can revise measurements,
                  time blocks, surveys, or narratives and re-submit. Reports older than 30 days require the{' '}
                  <strong>ops-report:amend</strong> capability. Permanently written to the Audit Log.
                </Alert>
                <TextField
                  required
                  fullWidth
                  label="Reason for reopening (audit log)"
                  multiline
                  minRows={4}
                  value={remarks}
                  onChange={(e) => setRemarks(e.target.value)}
                  slotProps={{ htmlInput: { maxLength: 500 } }}
                  helperText="Minimum 3 characters. State what correction or addition is needed."
                  autoFocus
                />
                <Box display="flex" gap={1} alignItems="center" justifyContent="flex-end" pt={1.5} sx={{ borderTop: '1px solid var(--ops-border)' }}>
                  <Typography sx={{ fontSize: 12, color: 'var(--ops-text-muted)', mr: 'auto' }}>
                    Nothing changes until confirmed.
                  </Typography>
                  <Button component={RouterLink} to="/operations/reports" variant="text" color="inherit">
                    Cancel
                  </Button>
                  <Button
                    variant="contained"
                    color="warning"
                    onClick={() => void confirm()}
                    disabled={busy || remarks.trim().length < 3}
                    startIcon={busy ? <CircularProgress size={15} color="inherit" /> : undefined}
                  >
                    {busy ? 'Reopening…' : 'Reopen as draft'}
                  </Button>
                </Box>
              </Stack>
            </Box>
          </Box>

          {/* Right: Target Snapshot */}
          <Box className="ops2-panel">
            <Box className="ops2-panel-head">
              <Box>
                <Typography className="ops2-eyebrow">Report Snapshot</Typography>
                <Typography className="ops2-section-title">Current record state</Typography>
              </Box>
              <OpsStatusBadge status={report.status} />
            </Box>
            <Box sx={{ p: 2 }}>
              <Stack spacing={1.25}>
                {[
                  ['Well / Rig', `${report.well_code_snapshot} · ${report.rig_code_snapshot || '—'}`],
                  ['Scope', report.scope],
                  ['Tour window', formatTourWindow(report.period_start_at, report.period_end_at, report.report_date)],
                  ['Closing MD / TVD', `${report.depth_end_m ?? '—'} m MD · ${report.tvd_m ?? '—'} m TVD`],
                  ['Activity lines', `${report.blocks.length} blocks · ${(report.total_block_minutes / 60).toFixed(2)} h`],
                  ['Submitted', report.submitted_at ? `${report.submitted_by || 'user'} · ${formatWatAudit(report.submitted_at).primary}` : '—'],
                  ['Approved', report.approved_at ? `${report.approved_by || 'approver'} · ${formatWatAudit(report.approved_at).primary}` : '—'],
                ].map(([label, val]) => (
                  <Box key={label} display="flex" justifyContent="space-between" gap={1.5} pb={0.85} sx={{ borderBottom: '1px solid var(--ops-border)' }}>
                    <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }}>{label}</Typography>
                    <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700, textAlign: 'right' }}>{val}</Typography>
                  </Box>
                ))}
              </Stack>
            </Box>
          </Box>
        </Box>
      )}
    </OpsShellV2>
  )
}
