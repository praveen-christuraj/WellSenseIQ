// Typed contract for durable advice and page guidance.
//
// Advice is the guide's record of a finding the application already computed:
// an entry check, a workspace figure. `detail` is always the verified wording;
// `model_text` is present only when a grounded paraphrase was produced and is
// always labelled as AI interpretation by the surface that renders it.

import { api, body } from './api'

export type AdviceSeverity = 'info' | 'success' | 'warning' | 'error'
export type AdviceKind = 'caution' | 'suggestion' | 'guidance' | 'autofill'
export type ExplanationSource = 'deterministic' | 'model'

export type AdviceEvidence = {
  kind: string
  value: string
  label: string
  route: string
}

export type AdviceRecord = {
  id: string
  subject_type: string
  subject_id: string
  subject_label: string
  advice_type: AdviceKind
  severity: AdviceSeverity
  rule_code: string
  fingerprint: string
  summary: string
  detail: string
  model_text: string
  has_model_text: boolean
  evidence: AdviceEvidence[]
  action_path: string
  audience_permission: string
  model_name: string
  prompt_version: string
  created_at: string
  dismissed_at: string | null
  dismissed: boolean
}

export type AdvicePage = {
  items: AdviceRecord[]
  total: number
  page: number
  page_size: number
}

export type AdviceRefreshResult = {
  recorded: number
  notifications: number
  skipped: number
  advice: AdviceRecord[]
}

export type AdviceExplanation = {
  advice_id: string
  text: string
  source: ExplanationSource
  model: string
  duration_ms: number | null
  grounded: boolean
  note: string
}

export type PageGuidanceAction = { label: string; route: string; permission: string }

export type PageGuidance = {
  page: string
  known: boolean
  title: string
  summary: string
  capabilities: string[]
  actions: PageGuidanceAction[]
}

export const advisoryList = (params: { page?: number; pageSize?: number; subjectType?: string; severity?: string; includeDismissed?: boolean } = {}) => {
  const query = new URLSearchParams()
  if (params.page) query.set('page', String(params.page))
  if (params.pageSize) query.set('page_size', String(params.pageSize))
  if (params.subjectType) query.set('subject_type', params.subjectType)
  if (params.severity) query.set('severity', params.severity)
  if (params.includeDismissed) query.set('include_dismissed', 'true')
  const suffix = query.toString()
  return api<AdvicePage>(`/assistant/advice${suffix ? `?${suffix}` : ''}`, { silent: true })
}

/** Recompute advice from existing deterministic findings.

 * Passing entry ids narrows the pass to specific sheets; omitting them samples
 * the most recently used sheets, bounded server-side.
 */
export const refreshAdvice = (entryIds: string[] = [], notify = true) =>
  api<AdviceRefreshResult>('/assistant/advice/refresh', {
    method: 'POST',
    body: body({ entry_ids: entryIds, notify }),
    action: 'Refresh advice',
  })

export const dismissAdvice = (adviceId: string, reason = '') => {
  const suffix = reason ? `?reason=${encodeURIComponent(reason)}` : ''
  return api<AdviceRecord>(`/assistant/advice/${adviceId}/dismiss${suffix}`, {
    method: 'POST',
    action: 'Dismiss advice',
  })
}

export const explainAdvice = (adviceId: string, useAi = true) =>
  api<AdviceExplanation>(`/assistant/advice/${adviceId}/explain?use_ai=${useAi ? 'true' : 'false'}`, {
    method: 'POST',
    action: 'Explain advice',
  })

export const pageGuidance = (page: string) =>
  api<PageGuidance>(`/assistant/page-guidance?page=${encodeURIComponent(page)}`, { silent: true })
