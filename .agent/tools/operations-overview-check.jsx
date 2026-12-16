// Run with `make operations-overview-check`. Mounts the Command Centre (which
// replaced Overview), checks `ScopeDirectory` empty vs filtered states (WO-UX-01),
// and checks `reconcileMinutes` / `operationsLogTotals` dual-axis reconciliation.
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

const { window } = new JSDOM('<div id="root"></div>', { url: 'http://localhost/operations', pretendToBeVisual: true })
for (const key of ['window', 'document', 'HTMLElement', 'DocumentFragment', 'Element', 'Node', 'getComputedStyle', 'SVGElement', 'ResizeObserver']) {
  if (window[key]) globalThis[key] = window[key]
}
if (!globalThis.ResizeObserver) {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
}
globalThis.IS_REACT_ACT_ENVIRONMENT = true

const { act } = await import('react')
const { MemoryRouter } = await import('react-router-dom')
const { createRoot } = await import('react-dom/client')
const { AuthProvider } = await import('../../frontend/src/context/AuthContext')
const { default: CommandCentre } = await import('../../frontend/src/pages/operations/CommandCentre')
const { ScopeDirectory } = await import('../../frontend/src/components/operations/ScopeDirectory')
const { OperationsLogKpis } = await import('../../frontend/src/components/operations/summary/OperationsLogKpis')
const { operationsLogTotals, reconcileMinutes } = await import('../../frontend/src/lib/operations')

// 1. Hamilton reconciliation tie-break: largest remainder -> largest minutes -> canonical order.
const r1 = reconcileMinutes([['PT', 1], ['UPA', 1], ['NPT', 1]], 1440, 3)
assert.equal(Number((r1.PT + r1.UPA + r1.NPT).toFixed(3)), 0.002)
const r2 = reconcileMinutes([['PT', 480], ['UPA', 480], ['NPT', 480]], 1440, 3)
assert.equal(Number((r2.PT + r2.UPA + r2.NPT).toFixed(3)), 1.0)
assert.equal(r2.PT, 0.334)

// 2. Dual-axis totals: legacy SP folds into PT; allocation != classification on cross-axis legacy rows.
const logTotals = operationsLogTotals([
  { duration_minutes: 600, classification: 'Planned', allocation: 'PT', hole_section_label: '12.25"', phase_label: 'Drilling' },
  { duration_minutes: 120, classification: 'Planned', allocation: 'SP', hole_section_label: '12.25"', phase_label: 'Drilling' },
  { duration_minutes: 180, classification: 'Planned', allocation: 'UPA', hole_section_label: '12.25"', phase_label: 'Drilling' },
  { duration_minutes: 540, classification: 'NPT', allocation: 'NPT', hole_section_label: '12.25"', phase_label: 'Drilling' },
])
assert.equal(logTotals.totalMinutes, 1440)
assert.equal(logTotals.ptMinutes, 720)
assert.equal(logTotals.legacySpMinutes, 120)
assert.equal(logTotals.upaMinutes, 180)
assert.equal(logTotals.nptMinutes, 540)
assert.equal(logTotals.plannedMinutes, 900)
assert.equal(logTotals.totalHours, 24)
assert.equal(logTotals.totalDays, 1)

// 3. Command Centre mounts with current and older recent_reports payloads + dual-axis KPI labels.
const header = { well_code_snapshot: 'W-01', rig_name_snapshot: 'Rig A', report_date: '2026-11-17', scope: 'drilling', report_type: 'DDR', status: 'draft', depth_end_m: '1200' }
const recent_reports = [
  { ...header, id: 'logged', blocks: [{ id: 'b1' }, { id: 'b2' }] },
  { ...header, id: 'empty', blocks: [] },
  { ...header, id: 'legacy', _blocks: [{ id: 'b3' }] },
]
const kpis = {
  total_reports: 3, draft_reports: 2, in_review_reports: 0, rejected_reports: 1,
  approved_reports: 0, submitted_reports: 1, reports_awaiting_review: 1,
  total_logged_hours: 24, total_logged_days: 1,
  planned_hours: 18, npt_hours: 4, upa_hours: 2, unaccounted_hours: 0,
  productive_hours: 16, nonproductive_hours: 8,
  allocation_hours: { PT: 16, UPA: 4, NPT: 4 },
  sp_hours_of_pt: 2,
  wells_covered: 1, wells_total: 1, avg_rop: null,
  lag_days: -0.5, schedule_position_basis: 'milestone', schedule_position_source: 'cp',
  sequence_variance_days: 0.25,
  time_unit_label: 'well-days', hour_unit_label: 'well-hours',
  npt_pct: 16.67, productive_pct: 66.67, data_quality_score: 95,
}
globalThis.fetch = async (path) => {
  const url = String(path)
  if (url.startsWith('/api/v1/operations/dashboard')) return Response.json({ kpis, recent_reports, daily_trend: [], npt_by_code: [], npt_by_agency: [], missing_reports: [] })
  if (url.startsWith('/api/v1/operations/scope-reference')) return Response.json({ rigs: [], wells: [] })
  if (url.startsWith('/api/v1/operations/reports')) return Response.json([])
  if (url.startsWith('/api/v1/auth/refresh')) return Response.json({ access_token: 'test' })
  if (url.startsWith('/api/v1/auth/me')) return Response.json({ is_owner: false, permission_keys: ['ops-dashboard:read', 'ops-report:read'] })
  return Response.json({})
}

const host = document.getElementById('root')
const root = createRoot(host)
await act(async () => root.render(<AuthProvider><MemoryRouter><CommandCentre /></MemoryRouter></AuthProvider>))
for (let i = 0; i < 6; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 20)) })
const ccText = host.textContent ?? ''
assert.ok(ccText.includes('PT 16'), `Command Centre should show allocation PT (16), not planned_hours (18); got snippet: ${ccText.slice(0, 600)}`)
assert.ok(ccText.includes('well-hours'), 'Command Centre should display hour_unit_label')
assert.ok(ccText.includes('1 rejected'), 'Command Centre should display rejected report count separately')

// 4. ScopeDirectory empty workspace vs filtered state (WO-UX-01).
await act(async () => root.render(
  <MemoryRouter>
    <ScopeDirectory folders={[]} location={{ rig: '' }} change={() => {}} loading={false} resource="reports" />
  </MemoryRouter>,
))
const emptyText = host.textContent ?? ''
assert.ok(emptyText.includes('No reports exist in this workspace yet'), `Expected first-use empty message, got: ${emptyText}`)
assert.ok(!emptyText.includes('No wells match the current filter'), 'Must not blame a filter when workspace is empty')

// 5. OperationsLogKpis displays both hours and reconciled days.
await act(async () => root.render(
  <OperationsLogKpis rows={[
    { duration_minutes: 720, classification: 'Planned', allocation: 'PT', hole_section_label: '12.25"', phase_label: 'Drilling' },
    { duration_minutes: 720, classification: 'NPT', allocation: 'NPT', hole_section_label: '12.25"', phase_label: 'Drilling' },
  ]} />,
))
const kpiText = host.textContent ?? ''
assert.ok(kpiText.includes('24.000 h') && kpiText.includes('1.000 d'), `Expected dual hours+days, got: ${kpiText}`)

await act(async () => root.unmount())
window.close()
console.log('Well Operations Overview / Command Centre / ScopeDirectory / LogKpis checks passed.')
process.exit(0)
