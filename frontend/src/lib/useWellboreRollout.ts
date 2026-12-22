import { useCallback, useEffect, useState } from 'react'
import { useAuth } from '../context/AuthContext'
import { reportApiError } from './api'
import { getRollout, rolloutSessionKey, WELLBORE_MODE_CHANGED, type RolloutSetting } from './drillingPaths'

type State = { sessionKey: string; setting: RolloutSetting | null; error: string }

/** Read the server mode only for a visible, permitted surface. Never persist it as authority. */
export function useWellboreRollout(enabled: boolean) {
  const { user, can } = useAuth()
  const sessionKey = rolloutSessionKey(user)
  const active = enabled && Boolean(sessionKey) && can('rig-well:read')
  const [state, setState] = useState<State | null>(null)
  const [version, setVersion] = useState(0)
  const refresh = useCallback(() => { setState(null); setVersion(value => value + 1) }, [])

  useEffect(() => {
    if (!active) { setState(null); return }
    let current = true
    setState(null)
    void getRollout(sessionKey).then(setting => {
      if (current) setState({ sessionKey, setting, error: '' })
    }).catch(error => {
      if (!current) return
      const message = error instanceof Error ? error.message : 'Wellbore settings could not be loaded.'
      setState({ sessionKey, setting: null, error: message })
      reportApiError(message, error?.status)
    })
    return () => { current = false }
  }, [active, sessionKey, version])

  useEffect(() => {
    if (!active) return
    const modeChanged = (event: Event) => { if ((event as CustomEvent).detail === sessionKey) refresh() }
    window.addEventListener(WELLBORE_MODE_CHANGED, modeChanged)
    return () => window.removeEventListener(WELLBORE_MODE_CHANGED, modeChanged)
  }, [active, sessionKey, refresh])

  const result = active && state?.sessionKey === sessionKey ? state : null
  return { sessionKey, setting: result?.setting ?? null, error: result?.error ?? '', loading: active && !result, refresh }
}
