import { useEffect, useState } from 'react'
import { Alert, Box, Button, CircularProgress, MenuItem, TextField, Typography } from '@mui/material'
import type { ColDef } from 'ag-grid-community'
import { ErrorMessage, PanelDialog } from './Common'
import { DataTable } from './DataTable'
import { reportApiError } from '../lib/api'
import { getAnnualWbCounts, isReportingDisabled, WELLBORE_REPORTING_OFF, type AnnualWbCounts } from '../lib/drillingPaths'
import { useWellboreRollout } from '../lib/useWellboreRollout'
import { watTodayIso } from '../lib/time'

const columns: ColDef<{ id: string; group: string; count: number | null }>[] = [
  { field: 'group', headerName: 'Cohort', maxWidth: 200 },
  { field: 'id', headerName: 'Measure', flex: 1, minWidth: 230 },
  { field: 'count', headerName: 'Count', valueFormatter: ({ value }) => value == null ? 'Unavailable' : String(value), maxWidth: 150 },
]

export default function WellboreAnnualDialog({ onClose }: { onClose: () => void }) {
  const currentYear = Number(watTodayIso().slice(0, 4))
  const [year, setYear] = useState(currentYear)
  const [counts, setCounts] = useState<AnnualWbCounts | null>(null)
  const [conflict, setConflict] = useState(false)
  const [error, setError] = useState('')
  const [request, setRequest] = useState(0)
  const [loading, setLoading] = useState(false)
  const { setting, loading: modeLoading, error: modeError, refresh } = useWellboreRollout(true)
  const reporting = Boolean(setting?.enhanced_reporting) && !conflict

  useEffect(() => {
    setCounts(null); setError(''); setLoading(false)
    if (!reporting) return
    let current = true
    setLoading(true)
    void getAnnualWbCounts(year).then(result => { if (current) setCounts(result) }).catch(caught => {
      if (!current) return
      if (isReportingDisabled(caught)) { setConflict(true); refresh(); return }
      const message = caught instanceof Error ? caught.message : 'Annual wellbore counts could not be loaded.'
      setError(message)
      reportApiError(message, caught?.status)
    }).finally(() => { if (current) setLoading(false) })
    return () => { current = false }
  }, [reporting, setting, year, request, refresh])

  const rows = counts?.year === year ? [
    { id: 'Spudded', group: 'Physical wells', count: counts.wells_spudded },
    { id: 'Worked', group: 'Physical wells', count: counts.wells_worked },
    { id: 'Drilling completed', group: 'Physical wells', count: counts.wells_drilling_completed },
    { id: 'Distinct wells in scope', group: 'Physical wells', count: counts.distinct_wells_in_scope },
    { id: 'First verified starts', group: 'Section occurrences', count: counts.occurrences_started },
    { id: 'Verified finishes', group: 'Section occurrences', count: counts.occurrences_finished },
    { id: 'Completed', group: 'Section outcomes', count: counts.wb_outcomes.completed },
    { id: 'Abandoned', group: 'Section outcomes', count: counts.wb_outcomes.abandoned },
    { id: 'Cancelled', group: 'Section outcomes', count: counts.wb_outcomes.cancelled },
    { id: 'Other', group: 'Section outcomes', count: counts.wb_outcomes.other },
    { id: 'Pilot Hole starts', group: 'Drilling paths', count: counts.path_starts_by_type.PH },
    { id: 'Main Hole starts', group: 'Drilling paths', count: counts.path_starts_by_type.MH },
    { id: 'Sidetrack starts', group: 'Drilling paths', count: counts.path_starts_by_type.ST },
    { id: 'Sidetrack field decisions', group: 'Drilling paths', count: counts.st_decisions },
    { id: 'Wells with sidetrack decisions', group: 'Physical wells', count: counts.wells_with_st_decisions ?? null },
    { id: 'Unresolved drilling milestones', group: 'Physical wells', count: counts.unresolved_milestone_wells ?? null },
    { id: 'Completion spuds', group: 'Completion scope', count: counts.completion_spuds ?? null },
    { id: 'Completion finishes', group: 'Completion scope', count: counts.completion_finishes ?? null },
  ] : null

  return <PanelDialog open onClose={onClose} title="Annual wellbore counts"
    subtitle="Workspace-wide counts from the wellbore register. Paths and section occurrences are different from physical wells; do not add the cohorts together."
    footer={<Button onClick={onClose} color="inherit">Close</Button>}>
    {setting && !setting.enhanced_reporting && <Alert severity="warning">{WELLBORE_REPORTING_OFF}</Alert>}
    <ErrorMessage message={modeError || (conflict && setting?.enhanced_reporting ? 'The wellbore service and saved mode disagree. Retry to check again.' : error)}/>
    {(modeError || (conflict && setting?.enhanced_reporting)) && <Button onClick={() => { setConflict(false); refresh() }}>Retry settings</Button>}
    {(modeLoading || loading) && <CircularProgress size={26} aria-label="Loading annual wellbore counts"/>}
    {reporting && <Box display="grid" gap={1.5}>
      <Box display="flex" gap={1} alignItems="center" flexWrap="wrap">
        <TextField select label="Reporting year" value={year} onChange={event => setYear(Number(event.target.value))}>
          {Array.from({ length: 101 }, (_, index) => 2100 - index).map(option => <MenuItem key={option} value={option}>{option}</MenuItem>)}
        </TextField>
        <Button onClick={() => setRequest(value => value + 1)} disabled={loading}>{error ? 'Retry counts' : 'Refresh counts'}</Button>
      </Box>
      {rows && <>
        <Typography color="text.secondary">The annual endpoint returns cohort totals only. Open a well’s Paths register for its path, section and advance evidence.</Typography>
        <DataTable rows={rows} columns={columns} searchPlaceholder="Search measures…" canExport={false}/>
      </>}
    </Box>}
  </PanelDialog>
}
