import { useCallback, useEffect, useState } from 'react'
import { Add, DeleteOutline, SaveOutlined } from '@mui/icons-material'
import {
  Alert, Button, Checkbox, FormControlLabel, Grid, IconButton, MenuItem, Stack,
  Switch, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Typography,
} from '@mui/material'
import { ErrorMessage, Tag } from '../Common'
import { SectionCard } from '../ui/SectionCard'
import { api, body } from '../../lib/api'
import { formatDate } from '../../lib/invoiceCalculations'
import type { InvoiceHoliday, SlaRule, WorkspaceSettings } from '../../lib/invoiceManagement'

export function WorkspaceSettingsTab() {
  const [settings, setSettings] = useState<WorkspaceSettings | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    void api<WorkspaceSettings>('/invoice-processing/workspace-settings').then(setSettings).catch(c => setError((c as Error).message))
  }, [])

  const save = async () => {
    if (!settings) return
    setBusy(true); setError(''); setNotice('')
    try {
      const { updated_by: _u, updated_at: _a, ...payload } = settings
      void _u; void _a
      setSettings(await api<WorkspaceSettings>('/invoice-processing/workspace-settings', { method: 'PUT', body: body(payload) }))
      setNotice('Workspace invoice & duplicate settings saved.')
    } catch (c) {
      setError((c as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (!settings) return error ? <ErrorMessage message={error} /> : <Typography sx={{ fontSize: 12.5, color: 'text.secondary' }}>Loading workspace settings...</Typography>

  return (
    <SectionCard
      title="Workspace Invoice, Handover & Duplicate Detection Policy"
      subtitle="Controls how settlement obligations, IDVS creation gates, due-soon thresholds and duplicate checks operate across this workspace."
      action={<Button size="small" variant="contained" startIcon={<SaveOutlined />} onClick={() => void save()} disabled={busy}>Save Settings</Button>}
      bodyPadding={2}
    >
      <Stack spacing={2}>
        {error && <ErrorMessage message={error} />}
        {notice && <Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert>}
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, md: 4 }}>
            <TextField select fullWidth size="small" label="Default Settlement Obligation Basis" value={settings.default_obligation_basis} onChange={e => setSettings({ ...settings, default_obligation_basis: e.target.value as 'net_payable' | 'adjusted_verified' })}>
              <MenuItem value="net_payable">Net Payable (register total incl. register-only taxes)</MenuItem>
              <MenuItem value="adjusted_verified">Adjusted Verified (IDVS report total)</MenuItem>
            </TextField>
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField fullWidth size="small" type="number" label="Due Soon (days)" value={settings.due_soon_days} onChange={e => setSettings({ ...settings, due_soon_days: Math.max(0, Number(e.target.value)) })} />
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField fullWidth size="small" type="number" label="Stale Update (days)" value={settings.stale_update_days} onChange={e => setSettings({ ...settings, stale_update_days: Math.max(1, Number(e.target.value)) })} />
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField fullWidth size="small" type="number" label="Dup Date Window (d)" value={settings.dup_date_window_days} onChange={e => setSettings({ ...settings, dup_date_window_days: Math.max(0, Number(e.target.value)) })} />
          </Grid>
          <Grid size={{ xs: 6, md: 2 }}>
            <TextField fullWidth size="small" label="Weekend Days (0=Mon..6=Sun)" value={settings.weekend_days} onChange={e => setSettings({ ...settings, weekend_days: e.target.value })} />
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <Typography sx={{ fontSize: 12.5, fontWeight: 600, mb: 0.5 }}>IDVS Creation Gates</Typography>
            <Stack>
              <FormControlLabel control={<Checkbox size="small" checked={settings.require_screening_before_idvs} onChange={e => setSettings({ ...settings, require_screening_before_idvs: e.target.checked })} />} label={<Typography sx={{ fontSize: 12.5 }}>Require screening / Ready for IDVS status before creating IDVS</Typography>} />
              <FormControlLabel control={<Checkbox size="small" checked={settings.require_required_docs_before_idvs} onChange={e => setSettings({ ...settings, require_required_docs_before_idvs: e.target.checked })} />} label={<Typography sx={{ fontSize: 12.5 }}>Require all mandatory checklist documents before creating IDVS</Typography>} />
            </Stack>
          </Grid>
          <Grid size={{ xs: 12, md: 6 }}>
            <Typography sx={{ fontSize: 12.5, fontWeight: 600, mb: 0.5 }}>Duplicate Detection Rules</Typography>
            <Stack>
              <FormControlLabel control={<Checkbox size="small" checked={settings.dup_check_invoice_number} onChange={e => setSettings({ ...settings, dup_check_invoice_number: e.target.checked })} />} label={<Typography sx={{ fontSize: 12.5 }}>Exact check: Vendor + Normalized Invoice Number</Typography>} />
              <FormControlLabel control={<Checkbox size="small" checked={settings.dup_check_amount_date} onChange={e => setSettings({ ...settings, dup_check_amount_date: e.target.checked })} />} label={<Typography sx={{ fontSize: 12.5 }}>Potential check: Vendor + Amount + Invoice Date window</Typography>} />
              <FormControlLabel control={<Checkbox size="small" checked={settings.dup_check_po_amount} onChange={e => setSettings({ ...settings, dup_check_po_amount: e.target.checked })} />} label={<Typography sx={{ fontSize: 12.5 }}>Potential check: PO/SO + Amount</Typography>} />
              <FormControlLabel control={<Checkbox size="small" checked={settings.dup_check_file_hash} onChange={e => setSettings({ ...settings, dup_check_file_hash: e.target.checked })} />} label={<Typography sx={{ fontSize: 12.5 }}>Potential check: Identical uploaded file SHA-256</Typography>} />
            </Stack>
          </Grid>
          <Grid size={{ xs: 12 }}>
            <TextField fullWidth size="small" label="FX / Multi-Currency Reporting Policy Note" value={settings.fx_policy_note} onChange={e => setSettings({ ...settings, fx_policy_note: e.target.value })} placeholder="Displayed on Control Centre & analytics summaries." />
          </Grid>
        </Grid>
      </Stack>
    </SectionCard>
  )
}

export function SlaRulesTab() {
  const [rules, setRules] = useState<SlaRule[]>([])
  const [savingKey, setSavingKey] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const load = useCallback(async () => {
    try { setRules(await api<SlaRule[]>('/invoice-processing/sla-rules')) }
    catch (c) { setError((c as Error).message) }
  }, [])

  useEffect(() => { void load() }, [load])

  const patch = (key: string, partial: Partial<SlaRule>) => setRules(prev => prev.map(r => r.stage_key === key ? { ...r, ...partial } : r))

  const saveRule = async (r: SlaRule) => {
    setSavingKey(r.stage_key); setError(''); setNotice('')
    try {
      const updated = await api<SlaRule>('/invoice-processing/sla-rules', {
        method: 'PUT',
        body: body({
          stage_key: r.stage_key, label: r.label,
          target_days: r.target_days, warning_days: r.warning_days, escalation_days: r.escalation_days,
          day_basis: r.day_basis, pause_on_hold: r.pause_on_hold,
          reminder_cooldown_hours: r.reminder_cooldown_hours || 24,
          escalate_to_permission: r.escalate_to_permission || '',
          is_active: r.is_active, description: r.description || '',
        }),
      })
      patch(r.stage_key, updated)
      setNotice(`Saved SLA rule for ${r.label}.`)
    } catch (c) {
      setError((c as Error).message)
    } finally {
      setSavingKey('')
    }
  }

  return (
    <SectionCard
      title="Configurable Stage SLA Rules"
      subtitle="No SLA durations are hardcoded or assumed. Enter your organization's target, warning and escalation days, then enable each stage rule."
      bodyPadding={0}
    >
      {error && <ErrorMessage message={error} />}
      {notice && <Alert severity="success" onClose={() => setNotice('')} sx={{ m: 1.5 }}>{notice}</Alert>}
      <TableContainer>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Stage</TableCell>
              <TableCell>Active</TableCell>
              <TableCell>Day Basis</TableCell>
              <TableCell>Warning (d)</TableCell>
              <TableCell>Target (d)</TableCell>
              <TableCell>Escalation (d)</TableCell>
              <TableCell>Pause on Hold</TableCell>
              <TableCell>Cooldown (h)</TableCell>
              <TableCell align="right">Save</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {rules.map(r => (
              <TableRow key={r.stage_key}>
                <TableCell sx={{ fontWeight: 600 }}>{r.label}</TableCell>
                <TableCell><Switch size="small" checked={r.is_active} onChange={e => patch(r.stage_key, { is_active: e.target.checked })} /></TableCell>
                <TableCell>
                  <TextField select size="small" value={r.day_basis} onChange={e => patch(r.stage_key, { day_basis: e.target.value as 'calendar' | 'working' })} sx={{ width: 110 }}>
                    <MenuItem value="working">Working</MenuItem>
                    <MenuItem value="calendar">Calendar</MenuItem>
                  </TextField>
                </TableCell>
                <TableCell><TextField size="small" type="number" value={r.warning_days ?? ''} onChange={e => patch(r.stage_key, { warning_days: e.target.value === '' ? null : Number(e.target.value) })} sx={{ width: 78 }} /></TableCell>
                <TableCell><TextField size="small" type="number" value={r.target_days ?? ''} onChange={e => patch(r.stage_key, { target_days: e.target.value === '' ? null : Number(e.target.value) })} sx={{ width: 78 }} /></TableCell>
                <TableCell><TextField size="small" type="number" value={r.escalation_days ?? ''} onChange={e => patch(r.stage_key, { escalation_days: e.target.value === '' ? null : Number(e.target.value) })} sx={{ width: 78 }} /></TableCell>
                <TableCell><Checkbox size="small" checked={r.pause_on_hold} onChange={e => patch(r.stage_key, { pause_on_hold: e.target.checked })} /></TableCell>
                <TableCell><TextField size="small" type="number" value={r.reminder_cooldown_hours} onChange={e => patch(r.stage_key, { reminder_cooldown_hours: Math.max(1, Number(e.target.value)) })} sx={{ width: 78 }} /></TableCell>
                <TableCell align="right">
                  <Button size="small" variant="outlined" disabled={savingKey === r.stage_key} onClick={() => void saveRule(r)}>Save</Button>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </TableContainer>
    </SectionCard>
  )
}

export function HolidaysTab() {
  const [rows, setRows] = useState<InvoiceHoliday[]>([])
  const [dt, setDt] = useState('')
  const [name, setName] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    try { setRows(await api<InvoiceHoliday[]>('/invoice-processing/holidays')) }
    catch (c) { setError((c as Error).message) }
  }, [])

  useEffect(() => { void load() }, [load])

  const add = async () => {
    if (!dt || !name.trim()) return
    setError('')
    try {
      await api('/invoice-processing/holidays', { method: 'POST', body: body({ holiday_date: dt, name: name.trim(), is_active: true }) })
      setDt(''); setName(''); void load()
    } catch (c) { setError((c as Error).message) }
  }

  return (
    <SectionCard title="Working-Day SLA Holiday Calendar" subtitle="Public holidays excluded from working-day SLA calculations." bodyPadding={2}>
      <Stack spacing={1.5}>
        {error && <ErrorMessage message={error} />}
        <Stack direction="row" spacing={1.5} alignItems="center" flexWrap="wrap">
          <TextField size="small" type="date" label="Holiday Date" slotProps={{ inputLabel: { shrink: true } }} value={dt} onChange={e => setDt(e.target.value)} />
          <TextField size="small" label="Holiday Name" value={name} onChange={e => setName(e.target.value)} sx={{ minWidth: 240 }} />
          <Button size="small" variant="contained" startIcon={<Add />} onClick={() => void add()}>Add Holiday</Button>
        </Stack>
        <Table size="small">
          <TableHead><TableRow><TableCell>Date</TableCell><TableCell>Name</TableCell><TableCell>Status</TableCell><TableCell align="right">Remove</TableCell></TableRow></TableHead>
          <TableBody>
            {rows.length === 0 ? <TableRow><TableCell colSpan={4}><Typography sx={{ fontSize: 12, color: 'text.secondary', py: 1 }}>No holidays configured yet.</Typography></TableCell></TableRow> : rows.map(h => (
              <TableRow key={h.id}>
                <TableCell>{formatDate(h.holiday_date)}</TableCell>
                <TableCell>{h.name}</TableCell>
                <TableCell><Tag tone={h.is_active ? 'success' : 'neutral'}>{h.is_active ? 'Active' : 'Inactive'}</Tag></TableCell>
                <TableCell align="right"><IconButton size="small" color="error" onClick={async () => { await api(`/invoice-processing/holidays/${h.id}`, { method: 'DELETE' }); void load() }}><DeleteOutline fontSize="small" /></IconButton></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Stack>
    </SectionCard>
  )
}
