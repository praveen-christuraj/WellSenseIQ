import { useEffect, useState } from 'react'
import { AddOutlined } from '@mui/icons-material'
import {
  Alert,
  Box,
  Button,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import { Link as RouterLink, useNavigate, useSearchParams } from 'react-router-dom'
import { ErrorMessage, FormDialog, Tag } from '../../components/Common'
import { RestoreCautions } from '../../components/ui/Caution'
import { DataTable } from '../../components/DataTable'
import {
  FolderFields,
  ScopeDirectory,
  useOperationsRegister,
  type Folder,
} from '../../components/operations/ScopeDirectory'
import { OpsShellV2, OpsStatusBadge } from '../../components/operations/v2'
import { useAuth } from '../../context/AuthContext'
import { api } from '../../lib/api'
import {
  activatePlan,
  auditExport,
  createPlan,
  reopenPlan,
  updatePlan,
  type OpsPlan,
} from '../../lib/operations'
import {
  formatWatShort,
  fromWatDateTimeInput,
  toWatDateTimeInput,
  WAT_LABEL,
} from '../../lib/time'

const CAUTION_PAGE = 'operations-plans'

export default function OperationsPlans() {
  const { can } = useAuth()
  const register = useOperationsRegister('plans')
  const { reference, deleted, rows, refresh, location } = register
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const [create, setCreate] = useState(false)
  const [folder, setFolder] = useState<Folder>({ well_id: '', scope: 'drilling' })
  const [label, setLabel] = useState('')
  const [start, setStart] = useState('')
  const [notes, setNotes] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [formError, setFormError] = useState('')
  const [metaEdit, setMetaEdit] = useState<OpsPlan | null>(null)
  const [reopenTarget, setReopenTarget] = useState<OpsPlan | null>(null)
  const [reopenRemarks, setReopenRemarks] = useState('')
  const [action, setAction] = useState<{
    plan: OpsPlan
    kind: 'activate' | 'delete' | 'restore' | 'permanent-delete'
  } | null>(null)

  const save = async () => {
    setBusy(true)
    setFormError('')
    setNotice('')
    try {
      const plan = await createPlan({
        ...folder,
        label: label.trim(),
        planned_start_at: fromWatDateTimeInput(start),
        notes: notes.trim(),
      })
      setCreate(false)
      register.change(register.formLocation(folder))
      await refresh()
      if (can('ops-plan:update')) navigate(`/operations/plans/${plan.id}?edit=1`)
    } catch (e) {
      setFormError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const saveMetadata = async () => {
    if (!metaEdit) return
    setBusy(true)
    setFormError('')
    setNotice('')
    try {
      await updatePlan(metaEdit.id, {
        label: label.trim(),
        planned_start_at: fromWatDateTimeInput(start),
        notes: notes.trim(),
      })
      setMetaEdit(null)
      await refresh()
      setNotice('Draft plan details updated.')
    } catch (e) {
      setFormError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const confirmReopen = async () => {
    if (!reopenTarget) return
    setBusy(true)
    setFormError('')
    setNotice('')
    try {
      const updated = await reopenPlan(reopenTarget.id, reopenRemarks.trim())
      setReopenTarget(null)
      setReopenRemarks('')
      await refresh()
      setNotice(`Timeline "${updated.label}" (v${updated.version_no}) reopened to draft. Update items or details, then re-activate when ready.`)
      if (can('ops-plan:update')) navigate(`/operations/plans/${updated.id}?edit=1`)
    } catch (e) {
      setFormError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  // The programme page's "Reopen as draft" arrives here as a query flag: open
  // the reopen dialog for that version, then drop the flag.
  useEffect(() => {
    const reopenId = searchParams.get('reopen')
    if (!reopenId) return
    const target = rows.find((r) => r.id === reopenId)
    if (target) {
      setReopenRemarks('')
      setFormError('')
      setReopenTarget(target)
    }
    const next = new URLSearchParams(searchParams)
    next.delete('reopen')
    setSearchParams(next, { replace: true })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams, rows])

  // The programme opens as a full page (figure 14); edit/survey arrive as query flags.
  const open = (id: string, edit: boolean, survey = false) => {
    const suffix = edit ? '?edit=1' : survey ? '?survey=1' : ''
    navigate(`/operations/plans/${id}${suffix}`)
  }

  const openMetaDialog = (p: OpsPlan) => {
    setLabel(p.label)
    setStart(toWatDateTimeInput(p.planned_start_at))
    setNotes(p.notes || '')
    setFormError('')
    setMetaEdit(p)
  }

  const openReopenDialog = (p: OpsPlan) => {
    setReopenRemarks('')
    setFormError('')
    setReopenTarget(p)
  }

  return (
    <OpsShellV2
      eyebrow={`Well Operations · ${WAT_LABEL}`}
      title={deleted ? 'Deleted plan versions' : 'Plans & timeline'}
      facts="Browse by rig and well, then open a version to view, edit or reopen its programme · start timestamps use WAT · independent of costing"
      actions={
        <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
          <Button component={RouterLink} size="small" to="/operations/guide">
            Ask &amp; guide
          </Button>
          <Button variant="outlined" size="small" disabled={busy} onClick={() => register.change({ rig: '' }, !deleted)}>
            {deleted ? 'Active versions' : 'Deleted versions'}
          </Button>
          {!deleted && can('ops-plan:create') && (
            <Button
              variant="contained"
              size="small"
              startIcon={<AddOutlined />}
              disabled={!reference || busy || register.loading}
              onClick={() => {
                setFolder(register.destination() ?? { well_id: '', scope: 'drilling' })
                setLabel('')
                setStart('')
                setNotes('')
                setFormError('')
                setCreate(true)
              }}
            >
              New plan version
            </Button>
          )}
        </Stack>
      }
    >
      <RestoreCautions page={CAUTION_PAGE} />
      {register.error && <ErrorMessage message={register.error} />}
      {notice && (
        <Alert severity="success" onClose={() => setNotice('')}>
          {notice}
        </Alert>
      )}
      <ScopeDirectory {...register} resource="plans" />
      {location.well &&
        (register.loading ? (
          <Typography role="status">Loading plan versions…</Typography>
        ) : (
          <DataTable
            key={JSON.stringify(location)}
            rows={rows}
            rowHeight={56}
            fillHeight
            exportName="operations-plan-versions"
            canExport={can('ops-plan:export')}
            onExport={auditExport('plans')}
            searchPlaceholder="Search plan versions…"
            columns={[
              { field: 'label', headerName: 'Programme', minWidth: 220, flex: 2 },
              { field: 'scope', headerName: 'Scope', minWidth: 105 },
              { field: 'version_no', headerName: 'Version', minWidth: 88 },
              {
                field: 'status',
                headerName: 'Status',
                minWidth: 165,
                cellRenderer: ({ data: p }: { data: OpsPlan }) => (
                  <Stack direction="row" gap={0.5} alignItems="center" height="100%">
                    <OpsStatusBadge status={p.status} />
                    {p.status === 'draft' && p.reopened_at && <Tag tone="info">Reopened</Tag>}
                  </Stack>
                ),
              },
              { field: 'planned_days', headerName: 'Planned days', minWidth: 118 },
              {
                field: 'planned_start_at',
                headerName: 'Start (WAT)',
                minWidth: 165,
                valueFormatter: (p) => (p.value ? formatWatShort(String(p.value)) : '—'),
              },
              {
                headerName: 'Actions',
                width: 470,
                minWidth: 420,
                sortable: false,
                cellRenderer: ({ data: p }: { data: OpsPlan }) => (
                  <Box display="flex" alignItems="center" gap={0.5} height="100%">
                    <Button size="small" variant="outlined" disabled={busy} onClick={() => void open(p.id, false)}>
                      Timeline
                    </Button>
                    <Button size="small" disabled={busy} onClick={() => void open(p.id, false, true)}>
                      Planned survey
                    </Button>
                    {!deleted && p.status === 'draft' && can('ops-plan:update') && (
                      <>
                        <Button size="small" disabled={busy} onClick={() => void open(p.id, true)}>
                          Edit
                        </Button>
                        <Button size="small" disabled={busy} onClick={() => openMetaDialog(p)}>
                          Details
                        </Button>
                      </>
                    )}
                    {!deleted && (p.status === 'active' || p.status === 'superseded') && can('ops-plan:reopen') && (
                      <Button
                        size="small"
                        color="warning"
                        disabled={busy}
                        onClick={() => openReopenDialog(p)}
                      >
                        Reopen
                      </Button>
                    )}
                    {((deleted && can('ops-plan:restore')) ||
                      (!deleted && p.status === 'draft' && can('ops-plan:delete'))) && (
                      <Button
                        size="small"
                        color={deleted ? 'inherit' : 'error'}
                        disabled={busy}
                        onClick={() => {
                          setFormError('')
                          setAction({ plan: p, kind: deleted ? 'restore' : 'delete' })
                        }}
                      >
                        {deleted ? 'Restore' : 'Delete'}
                      </Button>
                    )}
                    {deleted && can('ops-plan:permanent-delete') && (
                      <Button
                        size="small"
                        color="error"
                        disabled={busy}
                        onClick={() => {
                          setFormError('')
                          setAction({ plan: p, kind: 'permanent-delete' })
                        }}
                      >
                        Delete permanently
                      </Button>
                    )}
                    {!deleted && p.status === 'draft' && can('ops-plan:activate') && (
                      <Button
                        size="small"
                        variant="contained"
                        disabled={busy || !Number(p.planned_days)}
                        onClick={() => {
                          setFormError('')
                          setAction({ plan: p, kind: 'activate' })
                        }}
                      >
                        Activate
                      </Button>
                    )}
                  </Box>
                ),
              },
            ]}
          />
        ))}

      <FormDialog
        open={create}
        title="New operations plan"
        submitLabel="Create draft"
        onClose={() => setCreate(false)}
        onSubmit={save}
        busy={busy}
        submitDisabled={!folder.well_id || !label.trim()}
        maxWidth="sm"
      >
        <Box display="grid" gap={2} pt={1}>
          <FolderFields folder={folder} change={setFolder} reference={reference} />
          <TextField required label="Programme label" value={label} onChange={(e) => setLabel(e.target.value)} />
          <TextField
            type="datetime-local"
            label={`Programme start (${WAT_LABEL})`}
            slotProps={{ inputLabel: { shrink: true } }}
            value={start}
            onChange={(e) => setStart(e.target.value)}
            helperText="Entered in West Africa Time (UTC+1:00). Schedule position may use this when no scope origin is recorded. Actual Days and per-report lead/lag require the scope milestone; printed DFS is validation-only."
          />
          <TextField
            label="Programme notes"
            multiline
            minRows={2}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          {formError && <Alert severity="error">{formError}</Alert>}
        </Box>
      </FormDialog>

      <FormDialog
        open={!!metaEdit}
        title={`Edit plan details · ${metaEdit?.label ?? ''}`}
        subtitle={`Update label, planned start (${WAT_LABEL}) or notes for this draft version.`}
        submitLabel="Save details"
        onClose={() => setMetaEdit(null)}
        onSubmit={saveMetadata}
        busy={busy}
        submitDisabled={!label.trim()}
        maxWidth="sm"
      >
        <Box display="grid" gap={2} pt={1}>
          <TextField required label="Programme label" value={label} onChange={(e) => setLabel(e.target.value)} />
          <TextField
            type="datetime-local"
            label={`Programme start (${WAT_LABEL})`}
            slotProps={{ inputLabel: { shrink: true } }}
            value={start}
            onChange={(e) => setStart(e.target.value)}
            helperText="West Africa Time (Africa/Lagos, UTC+1:00)."
          />
          <TextField
            label="Programme notes"
            multiline
            minRows={3}
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
          />
          {formError && <Alert severity="error">{formError}</Alert>}
        </Box>
      </FormDialog>

      <FormDialog
        open={!!reopenTarget}
        title={`Reopen ${reopenTarget?.label ?? 'timeline'} (v${reopenTarget?.version_no ?? ''})?`}
        subtitle="Returns this timeline version to editable draft so you can revise activities, target depths, planned hours or start time, then re-activate it. Previously reviewed daily reports retain their historical baseline reference, and this reopen action is permanently recorded in the Audit Log."
        submitLabel="Reopen as draft"
        busyLabel="Reopening…"
        onClose={() => setReopenTarget(null)}
        onSubmit={confirmReopen}
        busy={busy}
        submitDisabled={reopenRemarks.trim().length < 3}
        maxWidth="sm"
      >
        <Box display="grid" gap={2} pt={1}>
          <TextField
            required
            label="Reason for reopening (audit log)"
            multiline
            minRows={3}
            value={reopenRemarks}
            onChange={(e) => setReopenRemarks(e.target.value)}
            slotProps={{ htmlInput: { maxLength: 500 } }}
            helperText="Minimum 3 characters. State what needs to be revised in the programme or timeline."
          />
          {formError && <Alert severity="error">{formError}</Alert>}
        </Box>
      </FormDialog>

      {action && (
        <FormDialog
          open
          title={`${
            action.kind === 'permanent-delete'
              ? 'Delete permanently'
              : action.kind[0].toUpperCase() + action.kind.slice(1)
          } ${action.plan.label}?`}
          danger={action.kind === 'delete' || action.kind === 'permanent-delete'}
          busy={busy}
          onClose={() => setAction(null)}
          submitLabel={
            action.kind === 'permanent-delete'
              ? 'Delete permanently'
              : action.kind[0].toUpperCase() + action.kind.slice(1)
          }
          onSubmit={async () => {
            setBusy(true)
            setFormError('')
            try {
              if (action.kind === 'activate') await activatePlan(action.plan.id)
              else if (action.kind === 'permanent-delete') {
                // Permanent is its own route so a mis-clicked Delete never destroys
                // programme rows: the version must already be in Deleted versions.
                await api('/operations/plans/bulk-permanent-delete', {
                  method: 'POST',
                  body: JSON.stringify({ ids: [action.plan.id] }),
                })
              } else
                await api(`/operations/plans/${action.plan.id}${action.kind === 'restore' ? '/restore' : ''}`, {
                  method: action.kind === 'restore' ? 'POST' : 'DELETE',
                })
              setAction(null)
              await refresh()
            } catch (e) {
              setFormError((e as Error).message)
            } finally {
              setBusy(false)
            }
          }}
        >
          {action.kind === 'activate'
            ? 'This becomes the active baseline for this well and scope. Any prior active version is retained as superseded.'
            : action.kind === 'restore'
              ? 'Restore this version as an editable draft.'
              : action.kind === 'permanent-delete'
                ? 'This permanently removes the timeline and its programme rows. It cannot be undone, and it is refused while a daily report still uses this version as its baseline.'
                : 'This draft and its items can be restored from Deleted versions.'}
          {formError && <Alert severity="error">{formError}</Alert>}
        </FormDialog>
      )}
    </OpsShellV2>
  )
}

/** What a programme row's own state is called on screen. */
