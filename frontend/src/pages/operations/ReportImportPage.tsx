/**
 * Import daily report headers — the register's import act as a page, not a dialog.
 *
 * The flow is byte-for-byte the one the register used to open in a modal:
 * choose the file, preview the rows near their errors, download the template,
 * then create *draft headers only* — extracting activity blocks stays in
 * “Extract PDF / Excel”. Leaving is always safe: nothing is written until
 * “Import rows” is pressed.
 */
import { useState } from 'react'
import { Link as RouterLink, useNavigate } from 'react-router-dom'
import { Alert, Box, Button, CircularProgress, Stack, Typography } from '@mui/material'
import { DescriptionOutlined, GetAppRounded, UploadFileRounded } from '@mui/icons-material'
import { OpsShellV2 } from '../../components/operations/v2'
import { api, body } from '../../lib/api'
import { downloadTemplate, parseImportFile, type ImportRow } from '../../lib/export'

const HEADERS = ['well_code', 'report_date', 'scope']
const OPTIONAL_HEADERS = [
  'rig_code',
  'report_type',
  'report_no_text',
  'depth_start_m',
  'depth_end_m',
  'operation_summary',
]
const HEADER_ALIASES: Record<string, string> = {
  Well: 'well_code',
  Rig: 'rig_code',
  Scope: 'scope',
  'Report date': 'report_date',
  'Report no.': 'report_no_text',
  Type: 'report_type',
  'Depth (m)': 'depth_end_m',
  'Start MD (m)': 'depth_start_m',
  Summary: 'operation_summary',
}
const TEMPLATE = 'daily-operations-reports.csv'

export default function ReportImportPage() {
  const go = useNavigate()
  const [fileName, setFileName] = useState('')
  const [rows, setRows] = useState<ImportRow[]>([])
  const [errors, setErrors] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [parsing, setParsing] = useState(false)
  const displayHeaders = [...HEADERS, ...OPTIONAL_HEADERS]

  const pick = async (file: File | undefined) => {
    if (!file) return
    setParsing(true)
    setErrors([])
    setFileName(file.name)
    try {
      const parsed = await parseImportFile(file)
      const key = (h: string) => HEADER_ALIASES[h] ?? h
      const available = parsed.headers.map(key)
      const data = parsed.rows.map((row) =>
        Object.fromEntries(
          Object.entries(row)
            .map(([h, v]) => [key(h), v] as const)
            .filter(([h]) => displayHeaders.includes(h)),
        ),
      )
      const missing = HEADERS.filter((h) => !available.includes(h))
      if (missing.length) {
        setRows([])
        setErrors([`Missing required columns: ${missing.join(', ')}. Download the template for the expected format.`])
      } else {
        setRows(data)
        if (!parsed.rows.length) setErrors(['The file contains no data rows.'])
      }
    } catch {
      setRows([])
      setErrors(['Could not read this file. Use .xlsx or .csv.'])
    } finally {
      setParsing(false)
    }
  }

  const run = async () => {
    setBusy(true)
    setErrors([])
    try {
      const result = await api<{ created_count: number; errors: string[] }>('/operations/reports/import', {
        method: 'POST',
        body: body({
          rows: rows.map((r) => ({
            ...r,
            report_type: r.report_type || (r.scope === 'completion' ? 'DCR' : 'DDR'),
            depth_start_m: r.depth_start_m || null,
            depth_end_m: r.depth_end_m || null,
          })),
        }),
        action: 'Import daily report headers',
      })
      if (result.errors?.length) {
        setErrors(result.errors)
      } else {
        // Nothing to keep on the page: the headers exist, back to the register.
        go('/operations/reports')
        return
      }
    } catch (e) {
      setErrors([(e as Error).message])
    } finally {
      setBusy(false)
    }
  }

  return (
    <OpsShellV2
      eyebrow="Well Operations · Daily Reports"
      title="Import daily report headers"
      facts="Creates draft headers only · use Extract PDF / Excel inside a report to ingest time blocks"
      actions={
        <Button component={RouterLink} to="/operations/reports" variant="outlined" size="small">
          Back to register
        </Button>
      }
    >
      <Box
        display="grid"
        gap={2}
        gridTemplateColumns={{ xs: 'minmax(0,1fr)', lg: '380px minmax(0,1fr)' }}
        alignItems="start"
      >
        {/* Left: Upload & Schema Spec */}
        <Box className="ops2-panel">
          <Box className="ops2-panel-head">
            <Box>
              <Typography className="ops2-eyebrow">Step 1 · Upload Spreadsheet</Typography>
              <Typography className="ops2-section-title">Select .xlsx or .csv source</Typography>
            </Box>
          </Box>
          <Box sx={{ p: 2 }}>
            <Stack spacing={1.75}>
              <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                <Button
                  component="label"
                  variant="contained"
                  startIcon={parsing ? <CircularProgress size={15} color="inherit" /> : <UploadFileRounded sx={{ fontSize: 18 }} />}
                  disabled={busy || parsing}
                >
                  Choose file (.xlsx or .csv)
                  <input hidden type="file" accept=".xlsx,.csv" onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = '' }} />
                </Button>
                <Button
                  variant="outlined"
                  startIcon={<GetAppRounded sx={{ fontSize: 18 }} />}
                  onClick={() => downloadTemplate(TEMPLATE, displayHeaders)}
                  disabled={busy}
                >
                  Download template
                </Button>
              </Stack>

              {fileName && (
                <Box
                  display="flex"
                  alignItems="center"
                  gap={1}
                  sx={{ p: 1.25, borderRadius: '6px', bgcolor: 'var(--ops-surface-2)', border: '1px solid var(--ops-border)' }}
                >
                  <DescriptionOutlined sx={{ fontSize: 18, color: 'var(--ops-cyan)' }} />
                  <Box minWidth={0}>
                    <Typography fontSize={13} fontWeight={700} noWrap>{fileName}</Typography>
                    <Typography className="ops2-mono" fontSize={12} color="var(--ops-text-secondary)">
                      {rows.length} row{rows.length === 1 ? '' : 's'} detected
                    </Typography>
                  </Box>
                </Box>
              )}

              <Box sx={{ pt: 1, borderTop: '1px solid var(--ops-border)' }}>
                <Typography className="ops2-eyebrow" sx={{ mb: 0.75 }}>Required columns</Typography>
                <Typography className="ops2-mono" sx={{ fontSize: 12.5, color: 'var(--ops-text)' }}>
                  {HEADERS.join(' · ')}
                </Typography>
                <Typography className="ops2-eyebrow" sx={{ mt: 1.25, mb: 0.75 }}>Optional columns</Typography>
                <Typography className="ops2-mono" sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }}>
                  {OPTIONAL_HEADERS.join(' · ')}
                </Typography>
              </Box>

              {errors.map((message, i) => (
                <Alert key={i} severity="error" sx={{ fontSize: 12.5 }}>
                  {message}
                </Alert>
              ))}

              <Stack direction="row" spacing={1} justifyContent="flex-end" pt={1} sx={{ borderTop: '1px solid var(--ops-border)' }}>
                <Button component={RouterLink} to="/operations/reports" variant="text" color="inherit">
                  Cancel
                </Button>
                <Button
                  variant="contained"
                  onClick={() => void run()}
                  disabled={busy || !rows.length}
                  startIcon={busy ? <CircularProgress size={15} color="inherit" /> : undefined}
                >
                  {busy ? 'Importing…' : `Import ${rows.length || ''} ${rows.length === 1 ? 'row' : 'rows'}`.trim()}
                </Button>
              </Stack>
            </Stack>
          </Box>
        </Box>

        {/* Right: Staged Preview Table */}
        <Box className="ops2-panel">
          <Box className="ops2-panel-head">
            <Box>
              <Typography className="ops2-eyebrow">Step 2 · Staging Preview</Typography>
              <Typography className="ops2-section-title">Validated header rows before commit</Typography>
            </Box>
            {rows.length > 0 && (
              <Typography className="ops2-mono" sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }}>
                Showing {Math.min(50, rows.length)} of {rows.length}
              </Typography>
            )}
          </Box>
          <Box sx={{ overflow: 'auto', maxHeight: 540 }}>
            {rows.length > 0 ? (
              <table className="ops2-table">
                <thead>
                  <tr>
                    {displayHeaders.map((h) => (
                      <th key={h}>
                        {h}{OPTIONAL_HEADERS.includes(h) ? ' (opt)' : ''}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.slice(0, 50).map((row, i) => (
                    <tr key={i}>
                      {displayHeaders.map((h) => (
                        <td key={h} style={{ maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {row[h] || '—'}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <Box py={6} px={3} textAlign="center">
                <Typography sx={{ fontSize: 13.5, fontWeight: 600, color: 'var(--ops-text-secondary)' }}>
                  No file staged yet.
                </Typography>
                <Typography sx={{ fontSize: 12.5, color: 'var(--ops-text-muted)', mt: 0.5 }}>
                  Upload a spreadsheet on the left to inspect parsed columns and confirm before creating draft headers.
                </Typography>
              </Box>
            )}
          </Box>
        </Box>
      </Box>
    </OpsShellV2>
  )
}
