import { useEffect, useState } from 'react'
import { Link as RouterLink, useNavigate } from 'react-router-dom'
import { AddRounded, EditOutlined, FileOpenOutlined, LockOpenOutlined, RestoreRounded, VisibilityOutlined } from '@mui/icons-material'
import { Alert, Box, Button, Chip, IconButton, MenuItem, Stack, Tab, Tabs, TextField, Typography } from '@mui/material'
import { DataTable } from '../../components/DataTable'
import { ErrorMessage, FormDialog } from '../../components/Common'
import {
  directorySearch,
  FolderFields,
  recordLocation,
  ScopeDirectory,
  useOperationsRegister,
  type DirectoryLocation,
  type Folder,
} from '../../components/operations/ScopeDirectory'
import { SourceDialog } from '../../components/operations/SourceDialog'
import { editableReport, useRegisterActions } from '../../components/operations/RegisterActions'
import { useAuth } from '../../context/AuthContext'
import {
  auditExport,
  createReport,
  reportSequenceSummary,
  type OpsReport,
  type OpsReportSequenceSummary,
} from '../../lib/operations'
import { ReportSequenceSummary } from '../../components/operations/report/ReportSequenceSummary'
import { formatTourWindow, formatWatAudit, formatWatDisplayDate, WAT_LABEL, watTodayIso } from '../../lib/time'

import OperationsReportDetail from './ReportDetail'
import { OpsShellV2, OpsStatusBadge } from '../../components/operations/v2'

const reportNumber = (value: string | number | null | undefined) => {
  if (value === null || value === undefined || value === '') return null
  const number = Number(value)
  return Number.isFinite(number) ? number : null
}
const reportNumberText = (value: string | number | null | undefined) => {
  const number = reportNumber(value)
  return number === null ? '—' : number.toFixed(3)
}
const reportSignedText = (value: string | number | null | undefined) => {
  const number = reportNumber(value)
  if (number === null) return '—'
  return `${number > 0 ? '+' : ''}${number.toFixed(3)}`
}

export default function OperationsReports() {
  const { can } = useAuth()
  const go = useNavigate()
  const register = useOperationsRegister('reports')
  const { reference: ref, rows, deleted, refresh, location } = register
  const [busy, setBusy] = useState(false)
  const [peekId, setPeekId] = useState<string | null>(null)
  const [dialog, setDialog] = useState<'' | 'manual' | 'extract'>(''),
    [formError, setFormError] = useState('')
  const [dest, setDest] = useState<Folder>({ well_id: '', scope: 'drilling' }),
    [day, setDay] = useState(''),
    [no, setNo] = useState(''),
    [reportType, setReportType] = useState('DDR')
  // The register's second view. The flat table stays the default export surface; this
  // one answers "how is the programme going" without opening each report (G12/P5).
  const [view, setView] = useState<'days' | 'programme'>('days')
  const [summary, setSummary] = useState<OpsReportSequenceSummary | null>(null)
  const [summaryError, setSummaryError] = useState('')
  // The programme ledger is defined per well *and* scope. The directory's
  // "All scopes" filter is useful for the flat day register but is ambiguous for
  // this view, so don't issue an implicit request that can target the wrong plan.
  const programmeScope = location.scope === 'drilling' || location.scope === 'completion' ? location.scope : ''
  const controls = useRegisterActions<OpsReport>('reports', deleted, refresh)
  useEffect(() => {
    controls.clear()
  }, [location.rig, location.well, location.scope, deleted])
  useEffect(() => {
    if (view !== 'programme' || !location.well || !programmeScope) return
    let current = true
    setSummaryError('')
    setSummary(null)
    reportSequenceSummary(location.well, programmeScope)
      .then((next) => {
        if (current) setSummary(next)
      })
      .catch((e: unknown) => {
        if (current) {
          setSummary(null)
          setSummaryError((e as Error).message)
        }
      })
    return () => {
      current = false
    }
  }, [view, location.well, programmeScope, rows.length])

  const openReport = (report: OpsReport, folder: DirectoryLocation = location) => {
    go(`/operations/reports/${report.id}?${directorySearch(folder, report.is_deleted)}`, {
      state: folder === location ? { returnToFolder: true } : null,
    })
  }
  const open = () => {
    const folder = register.destination()
    setDest(folder ?? { well_id: '', scope: 'drilling' })
    setDay(watTodayIso())
    setNo('')
    setReportType(folder?.scope === 'completion' ? 'DCR' : 'DDR')
    setFormError('')
    setDialog('manual')
  }
  const create = async () => {
    setBusy(true)
    setFormError('')
    try {
      const r = await createReport({ ...dest, report_date: day, report_no_text: no, report_type: reportType })
      setDialog('')
      await refresh()
      openReport(r, recordLocation(r))
    } catch (e) {
      setFormError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <OpsShellV2
      eyebrow={`Well Operations · ${WAT_LABEL}`}
      title={deleted ? 'Deleted daily reports' : 'Daily reports register'}
      facts={`Review extracted MDs, TVDs and WAT activity tours · submit · reopen with audit remarks`}
      actions={
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          <Button
            component={RouterLink}
            variant="outlined"
            size="small"
            to={
              rows[0]?.well_id
                ? `/operations/summary?well=${encodeURIComponent(rows[0].well_id)}${location.scope ? `&scope=${encodeURIComponent(location.scope)}` : ''}`
                : '/operations/summary'
            }
          >
            Sequence ledger
          </Button>
          <Button component={RouterLink} size="small" to="/operations/guide">
            Ask &amp; guide
          </Button>
          {!deleted && can('ops-report:create') && (
            <Button variant="contained" size="small" startIcon={<AddRounded />} disabled={!ref || register.loading} onClick={open}>
              New report
            </Button>
          )}
          {!deleted && can('ops-report:create') && can('ops-doc:read') && can('ops-doc:extract') && (
            <Button
              variant="outlined"
              size="small"
              disabled={!ref || register.loading}
              startIcon={<FileOpenOutlined />}
              onClick={() => setDialog('extract')}
            >
              Extract PDF / Excel
            </Button>
          )}
          {!deleted && can('ops-report:import') && !location.well && (
            <Button size="small" variant="outlined" component={RouterLink} to="/operations/reports/import">
              Import headers
            </Button>
          )}
          <Button
            variant="outlined"
            size="small"
            startIcon={<RestoreRounded />}
            onClick={() => {
              controls.clear()
              register.change({ rig: '' }, !deleted)
            }}
          >
            {deleted ? 'Active reports' : 'Deleted entries'}
          </Button>
        </Stack>
      }
    >
      {register.error && <ErrorMessage message={register.error} />}
      <ScopeDirectory {...register} resource="reports" />
      {location.well &&
        (register.loading ? (
          <Typography role="status">Loading daily reports…</Typography>
        ) : (
          <>
            {controls.bar}
            <Tabs
              value={view}
              onChange={(_, next: 'days' | 'programme') => setView(next)}
              aria-label="Report register views"
              sx={{ borderBottom: '1px solid var(--ops-border)' }}
            >
              <Tab value="days" label="By day (WAT tour)" />
              <Tab value="programme" label="By programme activity" />
            </Tabs>
            {view === 'programme' ? (
              <Box className="ops2-panel">
                {!programmeScope ? (
                  <Alert severity="info" sx={{ m: 1.5 }}>
                    Choose Drilling or Completion in the scope filter to load the programme view. The programme ledger is scope-specific.
                  </Alert>
                ) : summaryError ? (
                  <Alert severity="warning" sx={{ m: 1.5 }}>
                    The programme view could not be read: {summaryError}
                  </Alert>
                ) : (
                  <ReportSequenceSummary summary={summary} />
                )}
                <Box px={2} py={1.25} sx={{ borderTop: '1px solid var(--ops-border)', bgcolor: 'var(--ops-surface-2)' }}>
                  <Typography sx={{ fontSize: 12, color: 'var(--ops-text-secondary)' }}>
                    Read-only view excluding drafts. Switch to “By day (WAT tour)” for search, filtering, and exports.
                  </Typography>
                </Box>
              </Box>
            ) : (
            <DataTable
              key={JSON.stringify([location, deleted])}
              rows={rows}
              rowHeight={56}
              selectable
              exportSelected
              selectionResetKey={controls.resetKey}
              onSelectionChange={controls.setSelected}
              fillHeight
              searchPlaceholder="Search daily reports…"
              exportName="daily-operations-reports"
              canExport={can('ops-report:export')}
              onExport={auditExport('reports')}
              columnsControl
              onImport={!deleted && can('ops-report:import') ? () => go('/operations/reports/import') : undefined}
              columns={[
                {
                  field: 'report_date',
                  headerName: 'Report Date (WAT)',
                  minWidth: 165,
                  cellRenderer: ({ data: r }: { data: OpsReport }) => (
                    <Box display="flex" flexDirection="column" justifyContent="center">
                      <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }}>
                        {formatWatDisplayDate(r.report_date) || r.report_date}
                      </Typography>
                      <Typography className="ops2-mono" sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)' }}>
                        {r.report_type} {r.report_no_text}
                      </Typography>
                    </Box>
                  ),
                },
                {
                  field: 'period_start_at',
                  headerName: 'Tour Window (WAT)',
                  minWidth: 210,
                  valueGetter: ({ data: r }) => formatTourWindow(r?.period_start_at, r?.period_end_at, r?.report_date),
                  cellRenderer: ({ data: r }: { data: OpsReport }) => (
                    <Typography className="ops2-mono" sx={{ fontSize: 12.5, color: 'var(--ops-text-secondary)' }} noWrap>
                      {formatTourWindow(r.period_start_at, r.period_end_at, r.report_date)}
                    </Typography>
                  ),
                },
                { field: 'rig_code_snapshot', headerName: 'Rig', minWidth: 96 },
                { field: 'well_code_snapshot', headerName: 'Well', minWidth: 130 },
                { field: 'scope', headerName: 'Scope', minWidth: 100 },
                { field: 'depth_start_m', headerName: 'Start MD (m)', minWidth: 110 },
                { field: 'depth_end_m', headerName: 'End MD (m)', minWidth: 110 },
                { field: 'tvd_m', headerName: 'TVD (m)', minWidth: 100 },
                { field: 'bit_depth_m', headerName: 'Bit (m)', minWidth: 95 },
                { field: 'progress_m', headerName: 'Progress (m)', minWidth: 110 },
                {
                  field: 'actual_days',
                  headerName: 'Actual Days',
                  minWidth: 125,
                  valueFormatter: (p) => p.value == null ? '—' : `${reportNumberText(p.value)} d`,
                  cellRenderer: ({ data: r }: { data: OpsReport }) => (
                    <Box display="flex" flexDirection="column" justifyContent="center" title={
                      r.origin_at
                        ? `${r.origin_label || 'Milestone'} · ${r.origin_at.replace('T', ' ').slice(0, 16)} WAT`
                        : r.milestone_finding || 'Milestone origin not recorded'
                    }>
                      <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }}>
                        {r.actual_days == null ? '—' : `${reportNumberText(r.actual_days)} d`}
                      </Typography>
                      {r.actual_hours != null && (
                        <Typography className="ops2-mono" sx={{ fontSize: 10.5, color: 'var(--ops-text-muted)' }}>
                          {reportNumberText(r.actual_hours)} h elapsed
                        </Typography>
                      )}
                    </Box>
                  ),
                },
                {
                  field: 'lead_days',
                  headerName: 'Per-report Lead / Lag',
                  minWidth: 205,
                  valueGetter: ({ data: r }) => {
                    if (!r || r.lead_hours == null || r.lead_days == null) return '—'
                    const hours = reportNumber(r.lead_hours)
                    const direction = hours === null || hours === 0 ? 'On plan' : hours > 0 ? 'Lead' : 'Lag'
                    return `${direction} ${reportSignedText(r.lead_days)} d (${reportSignedText(r.lead_hours)} h)${r.lead_provisional ? ' · provisional' : ''}`
                  },
                  cellRenderer: ({ data: r }: { data: OpsReport }) => {
                    const leadHours = reportNumber(r.lead_hours)
                    const leadDays = reportNumber(r.lead_days)
                    const direction = leadHours === null || leadHours === 0 ? 'On plan' : leadHours > 0 ? 'Lead' : 'Lag'
                    const slowProgress = reportNumber(r.slow_progress_total_hours)
                    const title = [
                      r.lead_basis,
                      r.lead_provisional ? 'Provisional reading; draft values are not confirmed.' : 'As of this report end.',
                      slowProgress !== null && slowProgress > 0 ? `${slowProgress.toFixed(3)} h slow progress (of PT, label only).` : '',
                    ].filter(Boolean).join(' ')
                    return (
                      <Box display="flex" flexDirection="column" justifyContent="center" title={title || r.milestone_finding || 'No lead/lag reading'}>
                        <Typography sx={{
                          fontSize: 12.5,
                          fontWeight: 700,
                          color: leadHours === null ? 'var(--ops-text-muted)' : leadHours > 0 ? 'success.main' : leadHours < 0 ? 'warning.main' : 'text.primary',
                        }}>
                          {leadHours === null || leadDays === null ? '—' : `${direction} ${reportSignedText(r.lead_days)} d`}
                        </Typography>
                        <Typography className="ops2-mono" sx={{ fontSize: 10.5, color: 'var(--ops-text-muted)' }} noWrap>
                          {leadHours === null ? (r.lead_basis || r.milestone_finding || 'No comparable reading') : `${reportSignedText(r.lead_hours)} h${slowProgress !== null && slowProgress > 0 ? ` · ${slowProgress.toFixed(3)} h SP (of PT)` : ''}${r.lead_provisional ? ' · provisional' : ''}`}
                        </Typography>
                      </Box>
                    )
                  },
                },
                { field: 'mud_weight_ppg', headerName: 'MW (ppg)', minWidth: 96 },
                {
                  field: 'total_block_minutes',
                  headerName: 'Logged (h)',
                  minWidth: 105,
                  valueFormatter: (p) => (Number(p.value) / 60).toFixed(3),
                },
                {
                  field: 'status',
                  headerName: 'Status',
                  minWidth: 165,
                  cellRenderer: ({ data: r }: { data: OpsReport }) => (
                    <Stack direction="row" gap={0.5} alignItems="center" height="100%">
                      <OpsStatusBadge status={r.status} />
                      {r.status === 'draft' && r.reopened_at && <Chip size="small" color="info" label="reopened" />}
                    </Stack>
                  ),
                },
                {
                  field: 'updated_at',
                  headerName: 'Updated (WAT)',
                  minWidth: 165,
                  valueFormatter: (p) => formatWatAudit(p.value).primary,
                },
                { field: 'operation_summary', headerName: 'Summary', minWidth: 200, tooltipField: 'operation_summary' },
                {
                  headerName: 'Actions',
                  width: 290,
                  minWidth: 270,
                  sortable: false,
                  cellRenderer: ({ data: r }: { data: OpsReport }) => (
                    <Box display="flex" alignItems="center" gap={0.5} height="100%">
                      <Button
                        size="small"
                        startIcon={can('ops-report:update') && editableReport(r) ? <EditOutlined /> : undefined}
                        onClick={() => openReport(r)}
                      >
                        {can('ops-report:update') && editableReport(r) ? 'Edit' : 'Open'}
                      </Button>
                      <IconButton
                        size="small"
                        aria-label={`Peek at the daily report for ${r.report_date} without leaving the register`}
                        title="Peek (read-only)"
                        onClick={() => setPeekId(r.id)}
                      >
                        <VisibilityOutlined fontSize="small" />
                      </IconButton>
                      {!deleted &&
                        (r.status === 'submitted' || r.status === 'approved') &&
                        can('ops-report:reopen') && (
                          <Button
                            size="small"
                            color="warning"
                            startIcon={<LockOpenOutlined />}
                            onClick={() => go(`/operations/reports/${r.id}/reopen`)}
                          >
                            Reopen
                          </Button>
                        )}
                      {controls.actions([r])}
                    </Box>
                  ),
                },
              ]}
            />
            )}
            {controls.dialog}
          </>
        ))}
      {dialog === 'extract' && ref && (
        <SourceDialog
          extract
          reference={ref}
          initial={register.destination()}
          onClose={() => setDialog('')}
          onSaved={(r) => {
            setDialog('')
            if (r) {
              void refresh()
              openReport(r, recordLocation(r))
            }
          }}
        />
      )}
      <FormDialog
        open={dialog === 'manual'}
        title="New daily report"
        onClose={() => setDialog('')}
        onSubmit={create}
        busy={busy}
        submitLabel="Create draft"
        submitDisabled={!dest.well_id || !day}
        maxWidth="sm"
      >
        <Box display="grid" gap={2} pt={1}>
          <FolderFields
            folder={dest}
            reference={ref}
            change={(f) => {
              setDest(f)
              setReportType(f.scope === 'completion' ? 'DCR' : 'DDR')
            }}
          />
          <TextField select label="Report type" value={reportType} onChange={(e) => setReportType(e.target.value)}>
            {['DDR', 'DCR', 'DMR', 'RMR'].map((t) => (
              <MenuItem key={t} value={t}>
                {t}
              </MenuItem>
            ))}
          </TextField>
          <TextField
            label="Report date (WAT)"
            type="date"
            value={day}
            onChange={(e) => setDay(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField label="Report no." value={no} onChange={(e) => setNo(e.target.value)} />
          {formError && <Alert severity="error">{formError}</Alert>}
        </Box>
      </FormDialog>
      {peekId && (
        <OperationsReportDetail
          key={peekId}
          id={peekId}
          includeDeleted={deleted}
          peek
          onChanged={refresh}
          onClose={() => setPeekId(null)}
        />
      )}
    </OpsShellV2>
  )
}
