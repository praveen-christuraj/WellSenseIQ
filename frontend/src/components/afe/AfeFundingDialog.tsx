import { useEffect, useId, useMemo, useState } from 'react'
import { Alert, Box, Button, Stack, Tab, Tabs, TextField, Typography } from '@mui/material'
import type { ColDef } from 'ag-grid-community'
import { ErrorMessage, FormDialog, PanelDialog, Tag } from '../Common'
import { DataTable } from '../DataTable'
import { Caution, RestoreCautions } from '../ui/Caution'
import { AfeFundingForm } from './AfeFundingForm'
import { ErrorDetails } from './AfeShared'
import type { Afe } from '../../lib/afe'
import { ApiError, api, body, reportApiError } from '../../lib/api'
import type { PathTree } from '../../lib/drillingPaths'
import { formatWatDateTime, watTodayIso } from '../../lib/time'
import {
  FUNDING_KIND_LABEL, FUNDING_MODE_LABEL, canEditFunding, fundingAmountText, isFundingDate,
  listFundingAssignments, readDatedFunding, readFundingPathTree, removeFundingAssignment,
  type FundingAssignment, type FundingSnapshot,
} from '../../lib/afeFunding'

const CAUTION_PAGE = 'afe-estimate'
const APPROVAL = { pending: 'Pending approval', approved: 'Approved', revoked: 'Revoked', stale: 'Stale' } as const
const TONE = { pending: 'warning', approved: 'success', revoked: 'neutral', stale: 'warning' } as const

function auditFundingExport(format: string, recordCount: number) {
  return api<void>('/afe/export-audit', { method: 'POST', body: body({ module: 'estimates', format, record_count: recordCount, include_deleted: false }) })
}

type CoverageRow = ReturnType<typeof coverageRow>
function coverageRow(row: FundingAssignment, tree: PathTree | null) {
  return {
    id: row.assignments[0]?.id ?? row.path_id,
    path: row.path_code,
    occurrences: row.section_instance_ids.map(id => tree?.sections.find(section => section.id === id)?.wb_code ?? id).join(', ') || 'Whole path',
    kind: FUNDING_KIND_LABEL[row.funding_kind], approval: APPROVAL[row.approval],
    coverage_from: row.coverage_from ?? '', coverage_to: row.coverage_to ?? '',
    approved_at: formatWatDateTime(row.approved_at), approvedBy: row.approved_by,
    assignment: row,
  }
}

type AwardRow = ReturnType<typeof awardRows>[number]
function awardRows(result: FundingSnapshot) {
  return result.awards.map(award => ({
    id: award.afe_id, afe: award.afe_code, kind: FUNDING_KIND_LABEL[award.funding_kind],
    mode: FUNDING_MODE_LABEL[award.coverage_mode], paths: award.assignments.map(item => item.path_code).join(', '),
    currency: award.currency, amount: award.amount, cost_date: result.cost_date,
    coverage_from: award.assignments[0]?.coverage_from ?? '', coverage_to: award.assignments[0]?.coverage_to ?? '',
    pricing: award.sow_revision === null ? 'Saved estimate' : `SOW revision ${award.sow_revision}`,
    approved_at: formatWatDateTime(award.approval_revision),
  }))
}
const AWARD_COLUMNS: ColDef<AwardRow>[] = [
  { headerName: 'Award AFE', field: 'afe', minWidth: 130 },
  { headerName: 'Funding kind', field: 'kind', minWidth: 145 },
  { headerName: 'Coverage', field: 'mode', minWidth: 180 },
  { headerName: 'Paths', field: 'paths', minWidth: 150, tooltipField: 'paths' },
  { headerName: 'Currency', field: 'currency', minWidth: 115 },
  { headerName: 'Approved amount', field: 'amount', minWidth: 170, type: 'rightAligned',
    valueFormatter: ({ value, data }) => data ? fundingAmountText(value, data.currency) : '' },
  { headerName: 'Cost date (WAT)', field: 'cost_date', minWidth: 150 },
  { headerName: 'Coverage start', field: 'coverage_from', minWidth: 150, filter: 'agDateColumnFilter' },
  { headerName: 'Coverage end', field: 'coverage_to', minWidth: 150, filter: 'agDateColumnFilter' },
  { headerName: 'Pricing source', field: 'pricing', minWidth: 145 },
  { headerName: 'Approved at', field: 'approved_at', minWidth: 170 },
]

function DatedFunding({ afe, afes, canExport, date, onDateChange }: {
  afe: Afe; afes: Afe[]; canExport: boolean; date: string; onDateChange: (date: string) => void
}) {
  const [result, setResult] = useState<FundingSnapshot | null>(null)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const valid = isFundingDate(date)
  useEffect(() => {
    if (!valid) return
    const controller = new AbortController()
    setResult(null)
    setError('')
    readDatedFunding(afe, date, controller.signal).then(value => {
      if (!controller.signal.aborted) setResult(value)
    }, caught => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Dated funding could not be loaded.')
    })
    return () => controller.abort()
  }, [afe, date, retry, valid])
  const shown = valid && result?.cost_date === date ? result : null
  const rows = useMemo(() => shown ? awardRows(shown) : [], [shown])
  const unresolved = shown?.unresolved_afe_ids ?? []
  const labels = unresolved.map(id => afes.find(row => row.id === id)?.afe_code ?? id)

  return <Stack spacing={2}>
    <Box>
      <TextField type="date" required label="Cost date (WAT)" value={date} onChange={event => onDateChange(event.target.value)}
        slotProps={{ inputLabel: { shrink: true } }} error={!valid} helperText={valid ? ' ' : 'Choose a valid cost date.'}/>
      <Typography variant="body2" color="text.secondary">
        Approved funding for this well and scope on the selected cost date, using currently recorded approvals. Shared awards count once. Supplementary awards add funding; effective replacements take the place of their predecessor.
      </Typography>
    </Box>
    {valid && error && <Box><ErrorMessage message={error}/><Button onClick={() => setRetry(retry + 1)}>Retry dated totals</Button></Box>}
    {valid && !error && !shown && <Typography role="status">Loading dated funding…</Typography>}
    {shown && <>
      <Box aria-live="polite">
        <Typography component="h3" variant="subtitle1">Approved totals by currency · {shown.cost_date} WAT</Typography>
        {shown.totals_by_currency.length ? <Stack direction="row" flexWrap="wrap" gap={2} mt={0.5}>
          {shown.totals_by_currency.map(item => <Typography key={item.currency} fontWeight={700} className="tnum">
            {fundingAmountText(item.amount, item.currency)}
          </Typography>)}
        </Stack> : <Typography variant="body2" color="text.secondary">
          {unresolved.length ? 'No resolved funding to total for this date.' : 'No approved funding is effective on this date.'}
        </Typography>}
      </Box>
      <RestoreCautions page={CAUTION_PAGE}/>
      {unresolved.length > 0 && <Caution page={CAUTION_PAGE} cautionKey={`afe-funding-withheld-${afe.well_id}-${afe.configuration_scope}`}
        signature={[shown.cost_date, ...unresolved, ...labels]} text="Approved AFEs withheld from dated totals"
        consequence="The totals exclude unresolved funding. Check the named AFEs for stale or conflicting coverage or missing pricing.">
        <Box sx={{ overflowWrap: 'anywhere' }}>{labels.length} approved AFE{labels.length === 1 ? '' : 's'} withheld: {labels.join(', ')}</Box>
      </Caution>}
      {rows.length > 0 && <DataTable rows={rows} columns={AWARD_COLUMNS} canExport={canExport} onExport={auditFundingExport}
        exportName={`afe-funding-${afe.well_code}-${afe.configuration_scope}-${shown.cost_date}`} searchPlaceholder="Search approved awards…"/>}
    </>}
  </Stack>
}

export function AfeFundingDialog({ afe, afes, canEstimate, canReadPaths, canExport, onClose }: {
  afe: Afe; afes: Afe[]; canEstimate: boolean; canReadPaths: boolean; canExport: boolean; onClose: () => void
}) {
  const [view, setView] = useState<'coverage' | 'dated'>(afe.configuration_scope === 'drilling' ? 'coverage' : 'dated')
  const [date, setDate] = useState(watTodayIso)
  const id = useId()
  const [coverage, setCoverage] = useState<FundingAssignment[] | null>(null)
  const [tree, setTree] = useState<PathTree | null | undefined>(undefined)
  const [coverageError, setCoverageError] = useState('')
  const [treeError, setTreeError] = useState('')
  const [retry, setRetry] = useState(0)
  const [treeRetry, setTreeRetry] = useState(0)
  const [edit, setEdit] = useState<{ row: FundingAssignment | null } | null>(null)
  const [remove, setRemove] = useState<FundingAssignment | null>(null)
  const [removing, setRemoving] = useState(false)
  const [removeError, setRemoveError] = useState<unknown>(null)
  const [notice, setNotice] = useState('')
  const canEdit = canEditFunding(afe, canEstimate)
  const canLookup = canReadPaths && afe.configuration_scope === 'drilling'

  useEffect(() => {
    if (afe.configuration_scope !== 'drilling') return
    const controller = new AbortController()
    setCoverageError('')
    listFundingAssignments(afe.id, controller.signal).then(value => {
      if (!controller.signal.aborted) setCoverage(value)
    }, caught => {
      if (!controller.signal.aborted) setCoverageError(caught instanceof Error ? caught.message : 'Funding coverage could not be loaded.')
    })
    return () => controller.abort()
  }, [afe.id, afe.configuration_scope, retry])

  useEffect(() => {
    if (!canLookup || view !== 'coverage') return
    const controller = new AbortController()
    setTreeError('')
    readFundingPathTree(afe.well_id, controller.signal).then(value => {
      if (!controller.signal.aborted) setTree(value)
    }, caught => {
      if (controller.signal.aborted) return
      setTreeError(caught instanceof Error ? caught.message : 'Path choices could not be loaded.')
      if (caught instanceof ApiError) reportApiError(caught.message, caught.status)
    })
    return () => controller.abort()
  }, [afe.well_id, canLookup, treeRetry, view])

  const showPaths = canLookup && !treeError && tree
  const pathsReady = Boolean(showPaths)
  const records = useMemo(() => coverage?.map(row => coverageRow(row, showPaths || null)) ?? [], [coverage, showPaths])
  const columns = useMemo<ColDef<CoverageRow>[]>(() => [
    { headerName: 'Path', field: 'path', minWidth: 115 },
    { headerName: 'Occurrences', field: 'occurrences', minWidth: 175, tooltipField: 'occurrences' },
    { headerName: 'Funding kind', field: 'kind', minWidth: 145 },
    { headerName: 'Approval', field: 'approval', minWidth: 160, cellRenderer: ({ data }: { data: CoverageRow }) =>
      data && <Tag tone={TONE[data.assignment.approval]}>{data.approval}</Tag> },
    { headerName: 'Coverage start', field: 'coverage_from', minWidth: 150, filter: 'agDateColumnFilter' },
    { headerName: 'Coverage end', field: 'coverage_to', minWidth: 150, filter: 'agDateColumnFilter' },
    { headerName: 'Approved at', field: 'approved_at', minWidth: 170 },
    { headerName: 'Approved by', field: 'approvedBy', minWidth: 145 },
    ...(canEdit ? [{ headerName: 'ACTIONS', width: 150, flex: 0, sortable: false,
      cellRenderer: ({ data }: { data: CoverageRow }) => data && <Box display="flex" alignItems="center" height="100%">
        {pathsReady && <Button size="small" onClick={() => setEdit({ row: data.assignment })} aria-label={`Edit coverage for ${data.path}`}>Edit</Button>}
        <Button size="small" onClick={() => { setRemoveError(null); setRemove(data.assignment) }} aria-label={`Remove coverage for ${data.path}`}>Remove</Button>
      </Box>,
    }] : []),
  ], [canEdit, pathsReady])

  const stageAvailable = showPaths && showPaths.paths.some(path => path.status !== 'cancelled' && !coverage?.some(row => row.path_id === path.id))
  const removePath = async () => {
    if (!remove || !canEdit || removing) return
    setRemoving(true)
    setRemoveError(null)
    try {
      setCoverage(await removeFundingAssignment(afe.id, remove.path_id))
      setNotice(`Removed draft coverage on ${remove.path_code}. The change was recorded in the audit trail.`)
      setRemove(null)
    } catch (caught) {
      setRemoveError(caught)
    } finally {
      setRemoving(false)
    }
  }

  return <>
    <PanelDialog open title={`Funding · ${afe.afe_code}`} subtitle={`${afe.well_code} · ${afe.well_name} · ${afe.configuration_scope === 'drilling' ? 'Drilling' : 'Completion'} scope`}
      onClose={onClose} footer={<Button color="inherit" onClick={onClose}>Close</Button>}>
      {afe.configuration_scope === 'drilling' && <Tabs value={view} onChange={(_, next: typeof view) => setView(next)} aria-label="AFE funding views" sx={{ mb: 2 }}>
        <Tab value="coverage" label="Path coverage" id={`${id}-coverage`} aria-controls={`${id}-panel`}/>
        <Tab value="dated" label="Dated totals" id={`${id}-dated`} aria-controls={`${id}-panel`}/>
      </Tabs>}
      <Box id={`${id}-panel`} role={afe.configuration_scope === 'drilling' ? 'tabpanel' : undefined}
        aria-labelledby={afe.configuration_scope === 'drilling' ? `${id}-${view}` : undefined}>
        {view === 'dated' ? <DatedFunding afe={afe} afes={afes} canExport={canExport} date={date} onDateChange={setDate}/>
          : <Stack spacing={2}>
            {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}
            <Box display="flex" justifyContent="space-between" alignItems="flex-start" gap={1} flexWrap="wrap">
              <Box>
                {coverage && coverage.length > 0 && <Typography component="h3" variant="subtitle1">
                  {FUNDING_MODE_LABEL[new Set(coverage.map(row => row.path_id)).size > 1 ? 'shared' : 'separate']}
                </Typography>}
                <Typography variant="body2" color="text.secondary">
                  {afe.status !== 'draft' ? 'Coverage is read-only outside Draft. Use the AFE status workflow to review, approve or reopen it.'
                    : !canEdit ? 'Changing draft coverage requires the AFE estimate permission.'
                    : 'Stage whole paths or exact wellbore occurrences. Saving coverage does not approve funding.'}
                </Typography>
              </Box>
              {canEdit && coverage && stageAvailable && <Button variant="outlined" onClick={() => setEdit({ row: null })}>Add path coverage</Button>}
            </Box>
            {canEdit && coverage?.some(row => row.approval !== 'pending') && <Typography variant="body2">
              Review and re-save any revoked or stale coverage that should be included in the next approval.
            </Typography>}
            {canEdit && !canReadPaths && <Typography variant="body2">Adding or editing coverage requires Rig &amp; Well read access to choose a path.</Typography>}
            {canEdit && canLookup && tree === null && <Typography variant="body2">Path selection needs enhanced Wellbore reporting. A workspace owner can enable it in Wellbore Settings.</Typography>}
            {canEdit && canLookup && tree === undefined && !treeError && <Typography variant="body2" role="status">Checking path availability…</Typography>}
            {canEdit && showPaths && coverage && !stageAvailable && <Typography variant="body2">No additional eligible paths are available.</Typography>}
            {treeError && <Box><ErrorMessage message={treeError}/><Button onClick={() => setTreeRetry(treeRetry + 1)}>Retry path lookup</Button></Box>}
            {coverageError && <Box><ErrorMessage message={coverageError}/><Button onClick={() => setRetry(retry + 1)}>Retry coverage</Button></Box>}
            {!coverage && !coverageError && <Typography role="status">Loading recorded coverage…</Typography>}
            {coverage?.length === 0 && <Typography variant="body2">No path coverage is recorded for this AFE. See Dated totals for effective funding on this well and scope.</Typography>}
            {records.length > 0 && <DataTable rows={records} columns={columns} canExport={canExport} onExport={auditFundingExport}
              exportName={`afe-coverage-${afe.afe_code}`} searchPlaceholder="Search path coverage…"/>}
          </Stack>}
      </Box>
    </PanelDialog>
    {edit && coverage && tree && <AfeFundingForm afe={afe} afes={afes} tree={tree} coverage={coverage} existing={edit.row}
      canEdit={canEdit && canLookup} onClose={() => setEdit(null)} onSaved={rows => {
        setCoverage(rows)
        setNotice('Draft coverage saved. Funding remains pending until the AFE is approved.')
        setEdit(null)
      }}/>}
    {remove && <FormDialog open title={`Remove draft coverage · ${remove.path_code}?`}
      subtitle="This removes the path and its selected occurrences from the draft award without deleting the AFE. The change is recorded in the audit trail."
      maxWidth="sm" busy={removing} busyLabel="Removing coverage…" submitDisabled={!canEdit} submitLabel="Remove coverage"
      onClose={() => setRemove(null)} onSubmit={() => void removePath()}>
      <ErrorDetails error={removeError}/>
    </FormDialog>}
  </>
}
