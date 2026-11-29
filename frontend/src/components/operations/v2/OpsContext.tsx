import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { opsScopeReference, type OpsScopeReference, type Scope } from '../../../lib/operations'
import { formatWatDateTime, WAT_SHORT } from '../../../lib/time'

const STORAGE_KEY = 'wcp-ops-v2-scope'

export type OpsStoredScope = {
  rigId: string
  wellId: string
  scope: '' | Scope
}

function readStored(): OpsStoredScope {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return { rigId: '', wellId: '', scope: '' }
    const parsed = JSON.parse(raw) as Partial<OpsStoredScope>
    return {
      rigId: typeof parsed.rigId === 'string' ? parsed.rigId : '',
      wellId: typeof parsed.wellId === 'string' ? parsed.wellId : '',
      scope: parsed.scope === 'drilling' || parsed.scope === 'completion' ? parsed.scope : '',
    }
  } catch {
    return { rigId: '', wellId: '', scope: '' }
  }
}

export function writeStoredOpsScope(next: Partial<OpsStoredScope>) {
  try {
    const current = readStored()
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...current, ...next }))
  } catch {
    // ignore storage failures
  }
}

/**
 * Shared persistent Rig / Well / Scope context hook across Well Operations pages.
 * Syncs smoothly with URL search params (`rig_id`, `well_id`, `scope`) when requested,
 * while remembering the active selection across sub-pages via localStorage.
 */
export function useOpsScopeContext(options?: {
  syncUrl?: boolean
  defaultFirstWell?: boolean
  externalRef?: OpsScopeReference | null
}) {
  const syncUrl = options?.syncUrl ?? false
  const [searchParams, setSearchParams] = useSearchParams()
  const [reference, setReference] = useState<OpsScopeReference | null>(options?.externalRef ?? null)
  const [loadingRef, setLoadingRef] = useState(!options?.externalRef)

  const stored = useMemo(() => readStored(), [])
  const [rigId, setRigIdState] = useState<string>(() => (syncUrl ? searchParams.get('rig_id') ?? stored.rigId : stored.rigId))
  const [wellId, setWellIdState] = useState<string>(() => (syncUrl ? searchParams.get('well_id') ?? stored.wellId : stored.wellId))
  const [scope, setScopeState] = useState<'' | Scope>(() => {
    const raw = syncUrl ? searchParams.get('scope') ?? stored.scope : stored.scope
    return raw === 'drilling' || raw === 'completion' ? raw : ''
  })

  useEffect(() => {
    if (options?.externalRef) {
      setReference(options.externalRef)
      setLoadingRef(false)
      return
    }
    let alive = true
    setLoadingRef(true)
    opsScopeReference()
      .then((res) => {
        if (!alive) return
        setReference(res)
      })
      .catch(() => undefined)
      .finally(() => {
        if (alive) setLoadingRef(false)
      })
    return () => {
      alive = false
    }
  }, [options?.externalRef])

  useEffect(() => {
    if (!reference || !options?.defaultFirstWell) return
    if (!wellId && reference.wells.length > 0) {
      const first = reference.wells[0]
      setWellIdState(first.id)
      setRigIdState(first.rig_id || '')
      writeStoredOpsScope({ wellId: first.id, rigId: first.rig_id || '' })
    }
  }, [reference, options?.defaultFirstWell, wellId])

  const updateUrl = useCallback(
    (next: Partial<OpsStoredScope>) => {
      if (!syncUrl) return
      setSearchParams(
        (prev) => {
          const p = new URLSearchParams(prev)
          if (next.rigId !== undefined) {
            if (next.rigId) p.set('rig_id', next.rigId)
            else p.delete('rig_id')
          }
          if (next.wellId !== undefined) {
            if (next.wellId) p.set('well_id', next.wellId)
            else p.delete('well_id')
          }
          if (next.scope !== undefined) {
            if (next.scope) p.set('scope', next.scope)
            else p.delete('scope')
          }
          return p
        },
        { replace: true },
      )
    },
    [setSearchParams, syncUrl],
  )

  const setRigId = useCallback(
    (nextRigId: string) => {
      setRigIdState(nextRigId)
      let nextWellId = wellId
      if (nextRigId && reference) {
        const currentWell = reference.wells.find((w) => w.id === wellId)
        if (currentWell && currentWell.rig_id !== nextRigId) {
          nextWellId = ''
          setWellIdState('')
        }
      }
      writeStoredOpsScope({ rigId: nextRigId, wellId: nextWellId })
      updateUrl({ rigId: nextRigId, wellId: nextWellId })
    },
    [reference, updateUrl, wellId],
  )

  const setWellId = useCallback(
    (nextWellId: string) => {
      setWellIdState(nextWellId)
      const matched = reference?.wells.find((w) => w.id === nextWellId)
      const nextRigId = matched?.rig_id || rigId
      if (matched?.rig_id && matched.rig_id !== rigId) {
        setRigIdState(matched.rig_id)
      }
      writeStoredOpsScope({ wellId: nextWellId, rigId: nextRigId })
      updateUrl({ wellId: nextWellId, rigId: nextRigId })
    },
    [reference, rigId, updateUrl],
  )

  const setScope = useCallback(
    (nextScope: '' | Scope) => {
      setScopeState(nextScope)
      writeStoredOpsScope({ scope: nextScope })
      updateUrl({ scope: nextScope })
    },
    [updateUrl],
  )

  const clearContext = useCallback(() => {
    setRigIdState('')
    setWellIdState('')
    setScopeState('')
    writeStoredOpsScope({ rigId: '', wellId: '', scope: '' })
    updateUrl({ rigId: '', wellId: '', scope: '' })
  }, [updateUrl])

  const selectedRig = useMemo(
    () => reference?.rigs.find((r) => r.id === rigId) ?? null,
    [reference, rigId],
  )

  const availableWells = useMemo(() => {
    if (!reference) return []
    return rigId ? reference.wells.filter((w) => w.rig_id === rigId) : reference.wells
  }, [reference, rigId])

  const selectedWell = useMemo(
    () => reference?.wells.find((w) => w.id === wellId) ?? null,
    [reference, wellId],
  )

  return {
    reference,
    loadingRef,
    rigId,
    wellId,
    scope,
    selectedRig,
    selectedWell,
    availableWells,
    setRigId,
    setWellId,
    setScope,
    clearContext,
  }
}

/** Live WAT (UTC+01:00) operational clock updated every 20 seconds. */
export function useLiveWatClock() {
  const [label, setLabel] = useState(() => formatWatDateTime(new Date()) || `— ${WAT_SHORT}`)
  useEffect(() => {
    const tick = () => setLabel(formatWatDateTime(new Date()) || `— ${WAT_SHORT}`)
    tick()
    const id = window.setInterval(tick, 20_000)
    return () => window.clearInterval(id)
  }, [])
  return label
}
