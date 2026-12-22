import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import {
  Alert, Box, Button, Card, CardContent, FormControl, FormControlLabel, Radio, RadioGroup, Typography,
} from '@mui/material'
import { ArrowBackRounded, SaveRounded } from '@mui/icons-material'
import { ErrorMessage, FormDialog, PageHeading, Tag, useUnsavedChangesGuard } from '../components/Common'
import { useAuth } from '../context/AuthContext'
import { reportApiError } from '../lib/api'
import { getRollout, rolloutSessionKey, setRollout, wellboreMode, type RolloutSetting, type WellboreMode } from '../lib/drillingPaths'

type Choice = Exclude<WellboreMode, 'review-settings'>
type ReturnState = { returnTo?: string; wellId?: string; scope?: string; tab?: number; blockFilter?: string; policyFilter?: string; sessionKey?: string }
const choices: { value: Choice; label: string; explanation: string; reporting: boolean; writes: boolean }[] = [
  { value: 'disabled', label: 'Disabled', explanation: 'No enhanced wellbore paths or histories are requested. Conventional well workflows continue unchanged.', reporting: false, writes: false },
  { value: 'read-only', label: 'Read-only', explanation: 'Authorized users may view the register and histories. Wellbore management actions remain unavailable.', reporting: true, writes: false },
  { value: 'management-enabled', label: 'Management enabled', explanation: 'Authorized users may use permitted management actions, subject to existing permissions, well state, revision and approval rules.', reporting: true, writes: true },
]

function modeLabel(mode: WellboreMode) {
  return mode === 'disabled' ? 'Disabled'
    : mode === 'read-only' ? 'Read-only'
      : mode === 'management-enabled' ? 'Management enabled' : 'Review settings'
}

function modeChoice(setting: RolloutSetting): Choice | '' {
  const current = wellboreMode(setting)
  return current === 'review-settings' ? '' : current
}

export default function WellboreSettings() {
  const { user } = useAuth()
  const sessionKey = rolloutSessionKey(user)
  return sessionKey ? <WellboreSettingsEditor key={sessionKey} sessionKey={sessionKey}/> : null
}

function WellboreSettingsEditor({ sessionKey }: { sessionKey: string }) {
  const { user } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const returnState = (location.state ?? {}) as ReturnState
  const [setting, setSetting] = useState<RolloutSetting | null>(null)
  const [selected, setSelected] = useState<Choice | ''>('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [staleReview, setStaleReview] = useState(false)
  const loadGeneration = useRef(0)
  const writing = useRef(false)

  const load = useCallback(async () => {
    const generation = ++loadGeneration.current
    setLoading(true)
    setError('')
    setSetting(null)
    setSelected('')
    try {
      const latest = await getRollout(sessionKey)
      if (loadGeneration.current !== generation) return
      setSetting(latest)
      setSelected(modeChoice(latest))
      setStaleReview(false)
    } catch (caught) {
      if (loadGeneration.current === generation) {
        const message = caught instanceof Error ? caught.message : 'Wellbore settings could not be loaded. Try again.'
        setError(message)
        reportApiError(message, (caught as { status?: number })?.status)
      }
    } finally {
      if (loadGeneration.current === generation) setLoading(false)
    }
  }, [sessionKey])

  useEffect(() => {
    void load()
    return () => { loadGeneration.current += 1 }
  }, [load])

  const savedMode = setting ? wellboreMode(setting) : null
  const choice = choices.find(item => item.value === selected)
  const dirty = Boolean(setting && selected && (
    choice?.reporting !== setting.enhanced_reporting || choice?.writes !== setting.enhanced_writes
  ))
  const canManage = Boolean(setting?.can_manage_rollout)
  const guard = useUnsavedChangesGuard({
    when: Boolean(dirty && !saving),
    message: 'Your proposed workspace mode is not saved. Use Save changes and confirm it, discard it, or continue editing.',
  })

  async function saveChanges(): Promise<boolean> {
    if (!setting || !choice || !dirty || !canManage || writing.current || staleReview) return false
    const generation = loadGeneration.current
    writing.current = true
    setSaving(true)
    setError('')
    setNotice('')
    try {
      const saved = await setRollout({
        enhanced_reporting: choice.reporting,
        enhanced_writes: choice.writes,
        expected_updated_at: setting.updated_at,
      }, sessionKey)
      if (generation !== loadGeneration.current) return false
      setSetting(saved)
      setSelected(modeChoice(saved))
      setStaleReview(false)
      setNotice(`${modeLabel(wellboreMode(saved))} saved for ${user?.organization_name ?? 'this workspace'}.`)
      return true
    } catch (caught) {
      if (generation !== loadGeneration.current) return false
      const apiError = caught as Error & { code?: string; status?: number }
      const message = apiError.message || 'Wellbore settings could not be saved.'
      setError(message)
      reportApiError(message, apiError.status)
      if (apiError.code === 'ROLLOUT_STALE' || apiError.code === 'write-outcome-unknown') {
        const latest = await getRollout(sessionKey, true).catch(() => null)
        if (generation !== loadGeneration.current) return false
        setSetting(latest)
        if (apiError.code === 'write-outcome-unknown' && latest && wellboreMode(latest) === choice.value) {
          setSelected(modeChoice(latest))
          setError('')
          setNotice('A fresh settings read confirms the requested mode is saved. No second save was sent.')
          return true
        }
        setSelected('')
        setStaleReview(true)
        if (!latest) setError(`${message} The latest workspace mode could not be confirmed. Retry settings before making another change.`)
      }
      return false
    } finally {
      writing.current = false
      if (generation === loadGeneration.current) setSaving(false)
    }
  }

  const confirmSave = async () => {
    setConfirmOpen(false)
    await saveChanges()
  }

  const goBack = () => {
    if (returnState.sessionKey === sessionKey && /^\/rig-well\/wells(?:\?|$)/.test(returnState.returnTo ?? '')) {
      navigate(returnState.returnTo!, {
        replace: true,
        state: returnState.wellId ? {
          reopenWellId: returnState.wellId,
          reopenScope: returnState.scope,
          reopenPathsTab: returnState.tab ?? 0,
          blockFilter: returnState.blockFilter ?? '',
          policyFilter: returnState.policyFilter ?? '',
          sessionKey,
        } : null,
      })
    } else {
      navigate('/rig-well/wells')
    }
  }

  const beforeAfter = useMemo(() => {
    if (!setting || !choice) return ''
    const saved = modeLabel(wellboreMode(setting))
    const next = modeLabel(selected as Choice)
    return `${saved} → ${next}`
  }, [setting, choice, selected])

  return <>
    <PageHeading
      eyebrow="Rig & Well Management"
      title="Wellbore Settings"
      subtitle="Choose whether this workspace uses the enhanced wellbore register for reporting, and whether authorized users may manage it. These settings do not create paths, approve revisions, or change existing well, Operations, or Cost history."
      action={<Button variant="outlined" onClick={goBack} startIcon={<ArrowBackRounded/>}>Return to Wells</Button>}
      meta={<Tag tone={savedMode === 'management-enabled' ? 'success' : savedMode === 'review-settings' ? 'warning' : 'neutral'}>{savedMode ? `Saved mode · ${modeLabel(savedMode)}` : 'Loading saved mode'}</Tag>}
    />

    <Box display="grid" gap={2} maxWidth={1000}>
      <Alert severity="info">
        Scope: these settings apply to every well in <strong>{user?.organization_name ?? 'the current workspace'}</strong>. No setting is enabled automatically.
      </Alert>
      {setting?.enhanced_reporting === false && setting.enhanced_writes &&
        <Alert severity="warning"><strong>Explicit owner review required.</strong> Existing saved values have management enabled while reporting is off. This page has not changed them. An owner must explicitly choose Disabled, Read-only, or Management enabled.</Alert>}
      {notice && <Alert severity="success">{notice}</Alert>}
      <ErrorMessage message={error}/>
      {!setting && !loading && <Button size="small" onClick={() => void load()}>Retry settings</Button>}

      <Card variant="outlined"><CardContent>
        <Typography variant="h2" fontSize={16} fontWeight={800} mb={.75}>Saved workspace mode</Typography>
        <Typography color="text.secondary" fontSize={13} mb={2}>
          {savedMode ? modeLabel(savedMode) : loading ? 'Loading…' : 'Settings unavailable'}
          {setting?.updated_at ? ` · last saved ${new Date(setting.updated_at).toLocaleString()}` : setting ? ' · default settings (no saved row)' : ''}
          {setting?.updated_by && ` · by ${setting.updated_by}`}
        </Typography>

        {setting && canManage ? <>
          {staleReview && <Alert severity="warning" sx={{ mb: 2 }} action={<Button color="inherit" size="small" onClick={() => void load()} disabled={loading}>Refresh latest mode</Button>}>The saved mode changed or a previous save has an uncertain outcome. Review it, then deliberately select a mode again before saving.</Alert>}
          <FormControl disabled={loading || saving} fullWidth>
            <RadioGroup value={selected} onChange={event => { setSelected(event.target.value as Choice); setStaleReview(false); setNotice('') }}>
              {choices.map(item => <Card key={item.value} variant="outlined" sx={{ mb: 1, borderColor: selected === item.value ? 'primary.main' : 'divider' }}>
                <CardContent sx={{ py: 1.25, '&:last-child': { pb: 1.25 } }}>
                  <FormControlLabel value={item.value} control={<Radio/>} label={<Box>
                    <Typography fontWeight={800} fontSize={13.5}>{item.label}</Typography>
                    <Typography color="text.secondary" fontSize={12}>{item.explanation}</Typography>
                  </Box>} />
                </CardContent>
              </Card>)}
            </RadioGroup>
          </FormControl>
          {choice && <Alert severity="info" sx={{ mt: 1.5 }}>
            Change summary: <strong>{beforeAfter}</strong>. Reporting is {choice.reporting ? 'available to authorized readers' : 'off'}; management is {choice.writes ? 'available subject to existing permissions and approvals' : 'off'}.
          </Alert>}
          <Box display="flex" gap={1} justifyContent="flex-end" mt={2}>
            <Button color="inherit" onClick={() => { setSelected(modeChoice(setting)); setStaleReview(false); setError(''); setNotice('') }} disabled={!dirty || saving}>Cancel edits</Button>
            <Button variant="contained" startIcon={<SaveRounded/>} onClick={() => setConfirmOpen(true)} disabled={!dirty || !choice || loading || saving || staleReview}>
              {saving ? 'Saving…' : 'Save changes'}
            </Button>
          </Box>
        </> : <Alert severity="info">You can view the saved workspace mode. Only a workspace owner can change these settings.</Alert>}
      </CardContent></Card>
      <Typography color="text.secondary" fontSize={11.5}>
        {setting?.updated_by && setting.updated_at ? `Last audited change: ${setting.updated_by} · ${new Date(setting.updated_at).toLocaleString()}.` : 'No saved owner change is recorded yet; the safe default is Disabled.'}
      </Typography>
    </Box>

    <FormDialog open={confirmOpen} title="Confirm Wellbore Settings change" maxWidth="sm"
      onClose={() => setConfirmOpen(false)} onSubmit={() => void confirmSave()} busy={saving} submitLabel="Confirm and save">
      <Typography mb={1}>Save <strong>{beforeAfter}</strong> for all wells in {user?.organization_name ?? 'this workspace'}?</Typography>
      <Typography color="text.secondary">
        This changes access to the wellbore reporting and management surfaces only. Existing permissions remain in force; paths, approvals, well identities, Operations history and Cost history are not rewritten.
      </Typography>
    </FormDialog>
    {guard}
  </>
}
