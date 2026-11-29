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
import { Alert, Box, Button, CircularProgress, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material'
import { DescriptionOutlined, GetAppRounded, UploadFileRounded } from '@mui/icons-material'
import {
  OpsConsoleFrame,
  OpsPageHeader,
  OpsWorkArea,
} from '../../components/operations/console'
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
    <OpsConsoleFrame>
      <OpsPageHeader
        eyebrow="Well Operations · Daily reports"
        title="Import daily report headers"
        facts="Creates draft headers only · to extract activity blocks, use Extract PDF / Excel"
        actions={
          <Button component={RouterLink} to="/operations/reports" variant="outlined" size="small">
            Back to the register
          </Button>
        }
      />
      <OpsWorkArea>
        <Box className="ops-panel" sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, bgcolor: 'background.paper', p: 2, maxWidth: 1080 }}>
          <Box display="flex" gap={1} flexWrap="wrap">
            <Button
              component="label"
              variant="outlined"
              startIcon={parsing ? <CircularProgress size={15} /> : <UploadFileRounded sx={{ fontSize: 18 }} />}
              disabled={busy || parsing}
            >
              Choose file (.xlsx or .csv)
              <input hidden type="file" accept=".xlsx,.csv" onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = '' }} />
            </Button>
            <Button color="inherit" startIcon={<GetAppRounded sx={{ fontSize: 18 }} />} onClick={() => downloadTemplate(TEMPLATE, displayHeaders)} disabled={busy}>
              Download template
            </Button>
          </Box>

          {fileName && (
            <Box display="flex" alignItems="center" gap={1} mt={1.5}>
              <DescriptionOutlined sx={{ fontSize: 17, color: 'text.secondary' }} />
              <Typography fontSize={12.5} fontWeight={700}>{fileName}</Typography>
              <Typography fontSize={12} color="text.secondary">· {rows.length} rows detected</Typography>
            </Box>
          )}

          {rows.length > 0 && (
            <Box sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 2, maxHeight: 340, overflow: 'auto', mt: 1.5 }}>
              <Table size="small" stickyHeader>
                <TableHead>
                  <TableRow>
                    {displayHeaders.map((h) => (
                      <TableCell key={h} sx={{ fontWeight: 800, fontSize: 11, bgcolor: 'background.paper' }}>
                        {h}
                        {OPTIONAL_HEADERS.includes(h) ? ' (optional)' : ''}
                      </TableCell>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {rows.slice(0, 50).map((row, i) => (
                    <TableRow key={i}>
                      {displayHeaders.map((h) => (
                        <TableCell key={h} sx={{ fontSize: 12, maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {row[h] || '—'}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {rows.length > 50 && (
                <Typography fontSize={11} color="text.secondary" sx={{ p: 1.2 }}>
                  Preview shows the first 50 of {rows.length} rows.
                </Typography>
              )}
            </Box>
          )}

          {errors.map((message, i) => (
            <Alert key={i} severity="error" sx={{ fontSize: 12.5, mt: 1.5 }}>
              {message}
            </Alert>
          ))}

          <Box display="flex" gap={1} alignItems="center" justifyContent="flex-end" mt={2} pt={1.5} sx={{ borderTop: '1px solid', borderColor: 'divider' }}>
            <Typography variant="caption" color="text.secondary" sx={{ mr: 'auto' }}>
              Rows are validated server-side; a bad row is reported, never silently dropped.
            </Typography>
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
          </Box>
        </Box>
      </OpsWorkArea>
    </OpsConsoleFrame>
  )
}
