/**
 * Reopen a submitted or approved daily report — a page, because the act is
 * deliberate and permanent: the reason is written to the Audit Log, and the
 * report returns to editable draft. Reports older than 30 days also need the
 * ops-report:amend capability (the server enforces it; the register explains it).
 */
import { useEffect, useState } from 'react'
import { Link as RouterLink, useNavigate, useParams } from 'react-router-dom'
import { Alert, Box, Button, CircularProgress, TextField, Typography } from '@mui/material'
import { ErrorMessage } from '../../components/Common'
import {
  OpsConsoleFrame,
  OpsPageHeader,
  OpsWorkArea,
} from '../../components/operations/console'
import { getReport, reopenReport, type OpsReport } from '../../lib/operations'
import { WAT_LABEL } from '../../lib/time'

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
    <OpsConsoleFrame>
      <OpsPageHeader
        eyebrow="Well Operations · Daily reports"
        title={title}
        facts={report ? `${report.report_date} · returns the report to editable draft (${WAT_LABEL}) · permanently recorded in the Audit Log` : 'Reading the report…'}
        actions={
          <Button component={RouterLink} to="/operations/reports" variant="outlined" size="small">
            Back to the register
          </Button>
        }
      />
      <OpsWorkArea>
        {loading && (
          <Box display="flex" alignItems="center" gap={1.5} py={4} justifyContent="center" role="status">
            <CircularProgress size={22} />
            <Typography color="text.secondary" fontSize={13}>
              Reading the report…
            </Typography>
          </Box>
        )}
        <ErrorMessage message={error} />
        {!loading && report && (
          <Box className="ops-panel" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', p: 2, maxWidth: 720 }}>
            <Alert severity="info" sx={{ fontSize: 12.5, mb: 2 }}>
              Returns this submitted or approved daily report to editable draft so you can revise measurements, time blocks,
              surveys or narratives and re-submit. Reports older than 30 days also require the <strong>ops-report:amend</strong> capability.
              This reopen action is permanently recorded in the Audit Log.
            </Alert>
            <TextField
              required
              fullWidth
              label="Reason for reopening (audit log)"
              multiline
              minRows={3}
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              slotProps={{ htmlInput: { maxLength: 500 } }}
              helperText="Minimum 3 characters. State what correction or addition is needed."
              autoFocus
            />
            <Box display="flex" gap={1} alignItems="center" justifyContent="flex-end" mt={2} pt={1.5} sx={{ borderTop: '1px solid', borderColor: 'divider' }}>
              <Typography variant="caption" color="text.secondary" sx={{ mr: 'auto' }}>
                Nothing is reopened until you confirm — and the remarks travel with the audit entry.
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
          </Box>
        )}
      </OpsWorkArea>
    </OpsConsoleFrame>
  )
}
