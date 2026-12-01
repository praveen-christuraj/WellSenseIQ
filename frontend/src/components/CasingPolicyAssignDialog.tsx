import { useEffect, useMemo, useState } from 'react'
import { Alert, Box, FormControlLabel, MenuItem, Radio, RadioGroup, TextField, Typography } from '@mui/material'
import { ErrorMessage, FormDialog } from './Common'
import { api, body } from '../lib/api'
import type { CasingPolicyOption, WellConfigurationScope } from '../lib/rigWell'

export type PolicyAssignTarget = { well_id: string; well_code: string; scope: WellConfigurationScope }

type AssignResult = { updated_count: number; skipped_count: number; skipped_reason: string }

const SCOPE_LABEL: Record<WellConfigurationScope, 'Drilling' | 'Completion'> = {
  drilling: 'Drilling',
  completion: 'Completion',
}

// Assigns one policy of one scope to the selected wells (D4: legacy Active wells).
// Only the rows of the chosen scope are assigned; the other scope's rows are ignored.
export function CasingPolicyAssignDialog({ open, targets, policies, onClose, onDone }: {
  open: boolean
  targets: PolicyAssignTarget[]
  policies: CasingPolicyOption[]
  onClose: () => void
  onDone: (result: AssignResult, scope: WellConfigurationScope) => void
}) {
  const [scope, setScope] = useState<WellConfigurationScope>('drilling')
  const [policyId, setPolicyId] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!open) return
    setError('')
    setPolicyId('')
    setScope(targets.some(target => target.scope === 'drilling') || !targets.length ? 'drilling' : 'completion')
  }, [open, targets])

  const scopeTargets = useMemo(() => targets.filter(target => target.scope === scope), [targets, scope])
  const scopePolicies = useMemo(
    () => policies.filter(policy => !policy.is_deleted && policy.policy_scope === SCOPE_LABEL[scope]),
    [policies, scope],
  )

  const submit = async () => {
    const ids = [...new Set(scopeTargets.map(target => target.well_id))]
    if (!ids.length) {
      setError(`Select at least one well with a ${SCOPE_LABEL[scope]} scope row before assigning a ${SCOPE_LABEL[scope].toLowerCase()} policy.`)
      return
    }
    if (!policyId) {
      setError(`Choose a ${SCOPE_LABEL[scope]} policy.`)
      return
    }
    setBusy(true)
    setError('')
    try {
      const result = await api<AssignResult>('/rig-well/wells/casing-policy-assignments', {
        method: 'POST',
        body: body({ scope, policy_id: policyId, well_ids: ids }),
      })
      onDone(result, scope)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'The policy could not be assigned')
    } finally {
      setBusy(false)
    }
  }

  return (
    <FormDialog
      open={open}
      title="Assign casing or completion policy"
      subtitle="Applies one policy to the selected wells for one scope. Wells already on that policy are skipped."
      onClose={() => { if (!busy) onClose() }}
      onSubmit={() => void submit()}
      busy={busy}
      submitDisabled={!policyId || !scopeTargets.length}
      submitLabel="Assign policy"
    >
      <Box display="grid" gap={2} pt={.5}>
        <RadioGroup row value={scope} onChange={event => { setScope(event.target.value as WellConfigurationScope); setPolicyId('') }}>
          <FormControlLabel value="drilling" control={<Radio size="small" />} label="Drilling (casing policy)" />
          <FormControlLabel value="completion" control={<Radio size="small" />} label="Completion (completion policy)" />
        </RadioGroup>
        <TextField
          select
          label={`${SCOPE_LABEL[scope]} policy`}
          required
          fullWidth
          value={policyId}
          onChange={event => setPolicyId(event.target.value)}
          helperText={scopePolicies.length ? undefined : `No ${SCOPE_LABEL[scope].toLowerCase()} policies yet. Add one in Master Data, Casing & Completion Policies.`}
        >
          {scopePolicies.map(policy => <MenuItem key={policy.id} value={policy.id}>{policy.code} — {policy.name}</MenuItem>)}
        </TextField>
        <Alert severity="info">
          {scopeTargets.length
            ? `${scopeTargets.length} ${SCOPE_LABEL[scope].toLowerCase()} scope${scopeTargets.length === 1 ? '' : 's'} selected: ${scopeTargets.slice(0, 8).map(target => target.well_code).join(', ')}${scopeTargets.length > 8 ? ` and ${scopeTargets.length - 8} more` : ''}.`
            : `No selected well has a ${SCOPE_LABEL[scope].toLowerCase()} scope row. Select the rows first, or choose the other scope.`}
        </Alert>
        <Typography fontSize={12} color="text.secondary">
          Policies can be changed once a scope is Active, but cannot be cleared. Every change is recorded in the audit log.
        </Typography>
        <ErrorMessage message={error} />
      </Box>
    </FormDialog>
  )
}
