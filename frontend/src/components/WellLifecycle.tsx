import { type ReactNode, useEffect, useState } from 'react'
import { ArrowForwardRounded } from '@mui/icons-material'
import { Alert, Box, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, TablePagination, TextField, Typography } from '@mui/material'
import { ErrorMessage, FormDialog, Tag } from './Common'
import { formatWatDateTime } from '../lib/time'
import { api, body, downloadFile } from '../lib/api'
import {
  planLabel,
  planStatusTone,
  scopeLabel,
  trackingLabel,
  wellStatusTone,
  type PlanStatus,
  type Well,
  type WellConfigurationScope,
  type WellStatus,
  type WellTransitionOption,
} from '../lib/rigWell'

type CompletionPreview = {
  currencies: Array<{
    currency: string; evidence: string; budget: string; actual: string
    allocations: Array<{
      afe_id: string; afe_code: string; planned: string; booked: string; remaining: string
      budget: string; actual: string
    }>
  }>
  acknowledgement_required: boolean; lifecycle_revision: number; blockers: string[]; approver: string
}

/** The well status chip. One component, so every page prints the same word and tone. */
export function WellStatusTag({ status }: { status: WellStatus | string | null | undefined }) {
  return <Tag tone={wellStatusTone(status)}>{trackingLabel(status)}</Tag>
}

/** The plan status chip. */
export function PlanStatusTag({ status }: { status: PlanStatus | string | null | undefined }) {
  return <Tag tone={planStatusTone(status)}>{planLabel(status)}</Tag>
}

function ChangeRow({ label, before, after }: { label: string; before: ReactNode; after: ReactNode }) {
  return (
    <>
      <Typography fontSize={12} fontWeight={700} color="text.secondary">{label}</Typography>
      <Box display="flex" alignItems="center" gap={1}>
        {before}
        <ArrowForwardRounded sx={{ fontSize: 15, color: 'text.secondary' }} aria-label="changes to" />
        {after}
      </Box>
    </>
  )
}

/**
 * Confirms one status move of one scope and records the reason.
 *
 * The move, its wording and where it lands all come from the server's
 * `WellTransitionOption`, so this dialog can never describe a move the API
 * would then refuse. Forward moves and rollbacks share it; a rollback is only
 * labelled differently and audited as one.
 */
export function WellTransitionDialog({
  well,
  scope,
  option,
  revision,
  status,
  plan,
  onClose,
  onDone,
}: {
  well: Pick<Well, 'id' | 'well_code' | 'well_name' | 'rig_code' | 'lifecycle_revision'> | null
  scope: WellConfigurationScope
  revision?: number
  option: WellTransitionOption | null
  status: WellStatus | string
  plan: PlanStatus | string
  onClose: () => void
  onDone: (option: WellTransitionOption) => void
}) {
  const [remarks, setRemarks] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const open = Boolean(well && option)

  const [preview, setPreview] = useState<CompletionPreview | null>(null)
  const [acknowledged, setAcknowledged] = useState(false)
  const expectedRevision = revision ?? well?.lifecycle_revision
  const completing = option?.action === 'complete'
  const wellId = well?.id

  useEffect(() => {
    setRemarks('')
    setError('')
    setPreview(null)
    setAcknowledged(false)
    if (!wellId || !completing) return
    let active = true
    api<CompletionPreview>(`/rig-well/wells/${wellId}/completion-preview?scope=${scope}`, { cache: 'no-store' })
      .then(result => {
        if (!active) return
        if (result.lifecycle_revision !== expectedRevision) setError('Status changed. Refresh the well before continuing.')
        else setPreview(result)
      })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : 'Review unavailable') })
    return () => { active = false }
  }, [wellId, completing, scope, expectedRevision, option?.action])

  const blocked = !expectedRevision || remarks.trim().length < 3 || (completing &&
    (!preview || preview.blockers.length > 0 || (preview.acknowledgement_required && !acknowledged)))

  const confirm = async () => {
    if (!well || !option || busy || blocked) return
    setBusy(true)
    setError('')
    try {
      await api(`/rig-well/wells/${well.id}/transition`, {
        method: 'POST',
        body: body({
          action: option.action, scope, remarks: remarks.trim(), expected_revision: expectedRevision,
          ...(completing && preview ? {
            acknowledge_tangible_difference: preview.acknowledgement_required && acknowledged,
            reviewed_evidence: Object.fromEntries(preview.currencies.map(row => [row.currency, row.evidence])),
          } : {}),
        }),
      })
      onDone(option)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The status could not be changed')
    } finally {
      setBusy(false)
    }
  }

  const rollback = option?.direction === 'rollback'
  return (
    <FormDialog
      open={open}
      title={option ? `${option.label}?` : 'Change status'}
      subtitle={option?.description ?? ''}
      onClose={() => { if (!busy) onClose() }}
      onSubmit={() => void confirm()}
      busy={busy}
      submitDisabled={blocked}
      submitLabel={rollback ? 'Roll back' : 'Confirm'}
    >
      <Box display="grid" gap={1.7} pt={.5}>
        {well && <Typography fontSize={13}>
          {well.well_code} — {well.well_name} ({well.rig_code}) · {scopeLabel(scope)} scope
        </Typography>}
        {option && <Box
          display="grid"
          gridTemplateColumns="max-content 1fr"
          columnGap={2}
          rowGap={1}
          alignItems="center"
          sx={{ border: '1px solid', borderColor: 'divider', borderRadius: 1, px: 1.5, py: 1.2 }}
        >
          <ChangeRow
            label="Well status"
            before={<WellStatusTag status={status} />}
            after={<WellStatusTag status={option.to_status} />}
          />
          <ChangeRow
            label="Plan status"
            before={<PlanStatusTag status={plan} />}
            after={<PlanStatusTag status={option.to_plan} />}
          />
        </Box>}
        {completing && !preview && !error && <Typography role="status">Checking cost sheets and reconciliations…</Typography>}
        {completing && preview && <>
          {preview.blockers.map(message => <Alert severity="warning" key={message}>{message}</Alert>)}
          <Typography variant="subtitle2">Submitted costs · Approver {preview.approver}</Typography>
          {preview.currencies.map(group => <Box key={group.currency}>
            {group.allocations.length === 0
              ? <Typography variant="body2">No submitted cost sheets.</Typography>
              : <Typography fontWeight={700} variant="body2">
                {group.currency} · Effective AFE {group.budget} · Reconciled actual {group.actual}
              </Typography>}
            {group.allocations.map(row => <Box key={row.afe_id} py={1} borderBottom={1} borderColor="divider">
              <Typography variant="body2">{row.afe_code} · Budget {row.budget} · Actual {row.actual}</Typography>
              <Typography variant="body2" color={Number(row.remaining) === 0 ? 'text.secondary' : 'warning.main'}>
                Tangibles · Planned {row.planned} · Booked {row.booked} · Planned less booked {row.remaining}
              </Typography>
            </Box>)}
          </Box>)}
          {preview.acknowledgement_required && <FormControlLabel
            control={<Checkbox checked={acknowledged} disabled={busy} onChange={event => setAcknowledged(event.target.checked)} />}
            label="I reviewed the difference between planned and booked tangibles. This approval leaves booked costs unchanged."
          />}
        </>}
        <TextField
          label={rollback ? 'Reason for the rollback' : 'Reason / audit note'}
          required
          fullWidth
          multiline
          minRows={3}
          value={remarks}
          onChange={event => setRemarks(event.target.value)}
          inputProps={{ maxLength: 500 }}
          helperText="At least 3 characters. This note is stored in the audit trail."
        />
        <ErrorMessage message={error} />
      </Box>
    </FormDialog>
  )
}

type HistoryPage = {
  total: number
  items: Array<{
    id: string; created_at: string; actor_name: string; reason: string; action: string
    status_before: string; status_after: string; plan_before: string; plan_after: string
    closeout_revision: number | null
  }>
}

export function LifecycleHistory({ well, scope, canExport, onClose }: {
  well: Well; scope: WellConfigurationScope; canExport: boolean; onClose: () => void
}) {
  const [page, setPage] = useState(0)
  const [size, setSize] = useState(20)
  const [history, setHistory] = useState<HistoryPage | null>(null)
  const [error, setError] = useState('')
  const path = `/rig-well/wells/${well.id}/lifecycle-history`

  useEffect(() => {
    let active = true
    setHistory(null)
    setError('')
    api<HistoryPage>(`${path}?scope=${scope}&page=${page + 1}&page_size=${size}`, { cache: 'no-store' })
      .then(result => { if (active) setHistory(result) })
      .catch(reason => { if (active) setError(reason.message) })
    return () => { active = false }
  }, [path, scope, page, size])

  return <Dialog open fullWidth maxWidth="sm" onClose={onClose}>
    <DialogTitle>{well.well_code} · {scopeLabel(scope)} status history</DialogTitle>
    <DialogContent dividers>
      <ErrorMessage message={error} />
      {!history && !error && <Typography role="status">Loading history…</Typography>}
      {history?.total === 0 && <Typography>No status changes recorded.</Typography>}
      {history?.items.map(item => <Box key={item.id} py={1} borderBottom={1} borderColor="divider">
        <Typography variant="caption">{formatWatDateTime(item.created_at)} · {item.actor_name || '—'} · {item.action.replaceAll('_', ' ')}</Typography>
        <Typography variant="subtitle2">
          {trackingLabel(item.status_before)} → {trackingLabel(item.status_after)}
          {' · Plan '}{planLabel(item.plan_before)} → {planLabel(item.plan_after)}
          {item.closeout_revision != null && ` · Closeout #${item.closeout_revision}`}
        </Typography>
        <Typography variant="body2" sx={{ overflowWrap: 'anywhere' }}>{item.reason}</Typography>
      </Box>)}
      {history && history.total > 20 && <TablePagination component="div" count={history.total}
        rowsPerPageOptions={[20, 50, 100]} page={page} rowsPerPage={size}
        onPageChange={(_, next) => setPage(next)}
        onRowsPerPageChange={event => { setPage(0); setSize(Number(event.target.value)) }} />}
    </DialogContent>
    <DialogActions>
      {canExport && <Button disabled={!history?.total} onClick={() => void downloadFile(
        `${path}/export?scope=${scope}`, 'status-history.csv',
      ).catch(reason => setError(reason.message))}>Export CSV</Button>}
      <Button onClick={onClose}>Close</Button>
    </DialogActions>
  </Dialog>
}
