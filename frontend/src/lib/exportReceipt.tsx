import { useState } from 'react'
import { Alert, Button } from '@mui/material'
import { ApiError } from './api'

type Pending = { retry?: () => Promise<unknown> }

export function useExportReceipt() {
  const [pending, setPending] = useState<Pending[]>([])
  const [busy, setBusy] = useState(false)
  const send = async (submit: () => Promise<unknown> | void, previous?: Pending) => {
    setBusy(true)
    try {
      await submit()
      if (previous) setPending(items => items.filter(item => item !== previous))
    } catch (error) {
      // A generic callback may read mutable filters or generate another file.
      // Only the API layer can replay the exact original request and key.
      if (!previous) setPending(items => [...items, { retry: error instanceof ApiError ? error.retryReceipt : undefined }])
    } finally {
      setBusy(false)
    }
  }
  const first = pending[0]
  const notice = first && <Alert severity="warning" sx={{ mx: 1.75, mt: 1.25 }} action={<>
    {first.retry && <Button disabled={busy} onClick={() => first.retry && void send(first.retry, first)}>Retry receipt</Button>}
    <Button disabled={busy} onClick={() => setPending(items => items.slice(1))}>Dismiss</Button>
  </>}>
    File generated. Audit confirmation pending{pending.length > 1 ? ` (${pending.length} receipts)` : ''}.
    {first.retry ? ' Retry sends only the original receipt.' : ' Please check the audit register.'}
  </Alert>
  return { send, notice, pending: !!first }
}
