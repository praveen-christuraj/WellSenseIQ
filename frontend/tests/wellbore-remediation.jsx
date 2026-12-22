// No server: bundle from frontend with esbuild --bundle --platform=node --format=esm
// --jsx=automatic --external:jsdom --outfile=node_modules/.cache/wellbore-remediation.mjs
// and run the resulting file with Node.
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

const { window: w } = new JSDOM('<!doctype html><div id="root"></div>', { url: 'http://localhost', pretendToBeVisual: true })
for (const name of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'Event', 'KeyboardEvent',
  'MouseEvent', 'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame', 'SVGSVGElement', 'DocumentFragment',
  'CustomEvent', 'DOMRect', 'ShadowRoot', 'HTMLIFrameElement', 'HTMLInputElement', 'HTMLTextAreaElement', 'HTMLSelectElement',
  'MutationObserver', 'localStorage', 'sessionStorage']) {
  Object.defineProperty(globalThis, name, { value: w[name], writable: true, configurable: true })
}
w.matchMedia = query => ({ matches: false, media: query, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} })
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
globalThis.IS_REACT_ACT_ENVIRONMENT = true
w.localStorage.setItem('wcp-session-epoch', 'test-session')

const requests = []
let intervals = []
let reporting = true
let writes = false
let dropReportingOnTree = false
let conflictWithEnabledMode = false
let treeFailure = false
let loseAdvanceResponse = false
let role = ['rig-well:read', 'rig-well:verify']
let adjustments = []
let wellStatus = 'active'
const path = { id: 'ph', path_type: 'PH', path_code: 'PH-01', status: 'active', revision: 1, parent_path_id: null, section_instance_count: 1 }
const well = { id: 'well', code: 'W-1', name: 'Test well', scopeEligible: true, engineeringReady: true }
const editorWell = { ...well, well_code: 'W-1', well_name: 'Test well', depth_unit: 'm', status: 'active', config_status: 'configured', completion_is_deleted: true }
const json = (data, status = 200, code) => new Response(JSON.stringify(data), { status, headers: code ? { 'X-Error-Code': code } : {} })
const section = { id: 'row', instance_id: 'wb', path_id: 'ph', path_code: 'PH-01', hole_section_id: 'hole', from_depth: '0', to_depth: '500', phases: [{ phase_id: 'phase', days: '10' }] }
const reference = { hole_sections: [{ id: 'hole', code: '26', name: 'Surface' }], phases: [{ id: 'phase', code: 'D', name: 'Drill' }] }

globalThis.fetch = async (url, init = {}) => {
  const route = String(url).replace(/^.*\/api\/v1/, '')
  const method = init.method ?? 'GET'
  const body = init.body ? JSON.parse(init.body) : null
  requests.push({ route, method, body })
  if (route === '/auth/refresh') return json({ access_token: 'fixture' })
  if (route === '/auth/me') return json({ id: 'verifier', is_owner: false, permission_keys: role, organization_slug: 'test', organization_name: 'Test' })
  if (route === '/rig-well/rollout') return json({ enhanced_reporting: reporting, enhanced_writes: writes, can_manage_rollout: false })
  if (route.endsWith('/paths')) {
    if (dropReportingOnTree) {
      if (!conflictWithEnabledMode) reporting = false
      return json({ detail: 'Reporting disabled' }, 409, 'WELLBORE_REPORTING_DISABLED')
    }
    if (treeFailure) return json({ detail: 'Tree temporarily unavailable' }, 503)
    return json({ well_id: 'well', enhanced_writes: writes, paths: [path], sections: [] })
  }
  if (route.endsWith('/rig-assignments')) return json({ assignments: [] })
  if (route.endsWith('/policy-history')) return json({ policy_history: [] })
  if (route.endsWith('/intervals') && method === 'GET') return json(intervals)
  if (route.endsWith('/intervals') && method === 'POST') {
    const row = { id: loseAdvanceResponse ? 'lost-response-advance' : 'advance', path_id: body.path_id, from_md_input: body.from_md, to_md_input: body.to_md,
      from_md_m: body.from_md, to_md_m: body.to_md, verification_state: 'pending', input_unit: 'm', work_kind: 'new_hole',
      datum: 'DR', source: 'manual', evidence: body.evidence, effective_from: '2026-01-01T00:00:00Z', effective: false }
    intervals.push(row)
    if (loseAdvanceResponse) throw new TypeError('Connection reset before a response')
    return json({ id: row.id, verification_state: 'pending' }, 201)
  }
  if (route.endsWith('/advance/verify') || route.endsWith('/correction/verify')) {
    const row = intervals.find(item => route.includes(`/${item.id}/`))
    row.verification_state = body.state
    row.effective = body.state === 'verified'
    return json({ id: row.id, verification_state: row.verification_state })
  }
  if (route.endsWith('/advance/correct')) {
    intervals.push({ ...intervals[0], id: 'correction', supersedes_id: 'advance', to_md_input: body.to_md,
      to_md_m: body.to_md, verification_state: 'pending', effective: false })
    return json({ id: 'correction', verification_state: 'pending', supersedes_id: 'advance' })
  }
  if (route.endsWith('/correction/withdraw')) {
    const row = intervals.find(item => item.id === 'correction')
    row.verification_state = 'withdrawn'
    row.withdrawn_at = '2026-01-02T00:00:00Z'
    return json({ id: row.id, verification_state: 'withdrawn' })
  }
  if (route.endsWith('/configuration-options')) return json(reference)
  if (route.includes('/configuration?')) return json({ status: wellStatus, config_status: wellStatus === 'upcoming' ? 'draft' : 'configured', depth_unit: 'm', sections: [wellStatus === 'upcoming' ? { ...section, path_id: 'mh', path_code: 'MH-01' } : section] })
  if (route.endsWith('/configuration') && method === 'PUT') return json({})
  if (route.endsWith('/plan-adjustments')) return json(adjustments)
  if (route.endsWith('/plan-adjustments/rev') && method === 'PATCH') return json(adjustments[0])
  if (route.startsWith('/rig-well/wellbore-annual?year=')) return json({ year: Number(route.split('=').at(-1)),
    wells_spudded: 1, wells_worked: 1, wells_drilling_completed: 0, occurrences_started: 1, occurrences_finished: 0,
    wb_outcomes: { completed: 0, abandoned: 0, cancelled: 0, other: 0 }, path_starts_by_type: { PH: 1, MH: 0, ST: 0 }, st_decisions: 0, distinct_wells_in_scope: null })
  if (route.includes('/meterage')) return json({ well_id: 'well', well_code: 'W-1', original_planned_new_m: '500.000', revised_planned_new_m: '500.000', actual_new_m: '100.000', pending_evidence_count: 0, paths: [] })
  throw new Error(`Unexpected request: ${method} ${route}`)
}

const { act, createElement } = await import('react')
const { createRoot } = await import('react-dom/client')
const { AuthProvider } = await import('../src/context/AuthContext')
const { default: WellPathsDialog } = await import('../src/components/WellPathsDialog')
const { PlanAdjustmentDialog } = await import('../src/components/PlanAdjustmentDialog')
const { WellConfigurationDialog } = await import('../src/components/WellConfigurationDialog')
const { default: WellboreAnnualDialog } = await import('../src/components/WellboreAnnualDialog')
const { convertPlanDepthUnit, depthCorrection, WellboreReads } = await import('../src/lib/drillingPaths')
const flush = () => act(async () => { await new Promise(resolve => setTimeout(resolve, 15)) })
const button = (label, container = document) => [...container.querySelectorAll('button')].find(b => b.textContent.trim() === label)
const dialog = title => [...document.querySelectorAll('[role="dialog"]')].find(d => d.querySelector('h2')?.textContent === title)
const click = async element => { assert.ok(element, 'Expected a visible control'); await act(async () => element.click()); await flush() }
const change = async (label, value, container = document) => {
  const field = [...container.querySelectorAll('label')].find(l => l.textContent.startsWith(label))?.control
  assert.ok(field, `Expected field ${label}`)
  const proto = field instanceof w.HTMLTextAreaElement ? w.HTMLTextAreaElement.prototype : w.HTMLInputElement.prototype
  await act(async () => {
    Object.getOwnPropertyDescriptor(proto, 'value').set.call(field, value)
    field.dispatchEvent(new w.Event('input', { bubbles: true }))
  })
}
const calls = () => requests.filter(row => !row.route.startsWith('/auth/'))
const routes = () => calls().map(row => row.route.split('/').at(-1))
let root
async function mount(element) {
  if (root) await act(async () => root.unmount())
  requests.length = 0
  root = createRoot(document.getElementById('root'))
  await act(async () => root.render(createElement(AuthProvider, null, element)))
  for (let i = 0; i < 4; i++) await flush()
}
const mountPaths = initialTab => mount(createElement(WellPathsDialog, { open: true, well, initialTab, onClose() {} }))

// The restored history tab fetches a prerequisite tree, then only its panel, then stops spinning.
await mountPaths(2)
assert.deepEqual(routes(), ['rollout', 'paths', 'policy-history'])
assert.match(document.body.textContent, /No path policy history/)
assert.equal(document.querySelector('[role=progressbar]'), null)
await click(button('Rig history'))
assert.deepEqual(routes(), ['rollout', 'paths', 'policy-history', 'rig-assignments'])
assert.match(document.body.textContent, /No rig assignments/)
await click(button('Policy history'))
assert.equal(routes().filter(route => route === 'policy-history').length, 1)

// A transport/tree failure is not a legitimate empty tree, and does not remove readable history.
treeFailure = true
await mountPaths(1)
assert.match(document.body.textContent, /Tree temporarily unavailable/)
assert.match(document.body.textContent, /No rig assignments/)
assert.equal(document.querySelector('[role=progressbar]'), null)
treeFailure = false

// Disabled and mid-read 409 paths must not fan out or reveal stale controls.
reporting = false
await mountPaths(2)
assert.deepEqual(routes(), ['rollout'])
assert.match(document.body.textContent, /reporting is off/)
reporting = true
dropReportingOnTree = true
await mountPaths(2)
assert.deepEqual(routes(), ['rollout', 'paths', 'rollout'])
assert.match(document.body.textContent, /reporting is off/)
assert.equal(document.querySelector('[role=progressbar], [role=tab]'), null)
reporting = true
conflictWithEnabledMode = true
await mountPaths(2)
assert.deepEqual(routes(), ['rollout', 'paths', 'rollout'])
assert.match(document.body.textContent, /saved mode disagree/)
assert.equal(document.querySelector('[role=progressbar], [role=tab]'), null)
dropReportingOnTree = false

// A verifier without path administration can record, verify and propose a partial correction.
writes = true
await mountPaths(0)
assert.equal(button('Initiate sidetrack'), undefined)
await click(button('Record advance'))
let action = dialog('Record advance — PH-01')
assert.ok(action)
assert.equal(button('Record advance', action).disabled, false)
await change('From MD', '0', action)
await change('To MD', '100', action)
await change('Evidence', 'Daily log', action)
await click(button('Record advance', action))
assert.equal(calls().filter(row => row.method === 'POST').length, 1)
assert.equal(calls().find(row => row.method === 'POST').body.path_id, 'ph')
await click(button('Verify advance'))
action = dialog('Verify advance')
await change('Audit reason', 'Checked source log', action)
await click(button('Verify advance', action))
assert.equal(intervals[0].verification_state, 'verified')
await click(button('Propose correction'))
action = dialog('Propose correction')
await change('To MD', '110', action)
await change('Audit reason', 'Corrected source log', action)
await click(button('Propose correction', action))
assert.deepEqual(calls().find(row => row.route.endsWith('/correct')).body, { reason: 'Corrected source log', evidence: 'Daily log', to_md: '110', to_unit: 'm' })
assert.equal(intervals[0].effective, true)
await click(button('Withdraw pending evidence'))
action = dialog('Withdraw pending evidence')
await change('Audit reason', 'Awaiting corrected record', action)
await click(button('Withdraw pending evidence', action))
assert.equal(intervals[1].verification_state, 'withdrawn')
assert.equal(intervals[0].effective, true)
assert.equal(button('Verify advance'), undefined)
assert.match(document.body.textContent, /Withdrawn/)
loseAdvanceResponse = true
const beforeUncertain = calls().filter(row => row.method === 'POST' && row.route.endsWith('/intervals')).length
await click(button('Record advance'))
action = dialog('Record advance — PH-01')
await change('From MD', '120', action)
await change('To MD', '150', action)
await click(button('Record advance', action))
assert.equal(calls().filter(row => row.method === 'POST' && row.route.endsWith('/intervals')).length, beforeUncertain + 1)
assert.equal(button('Record advance', action).disabled, true)
assert.match(action.textContent, /120–150 m · pending/)
loseAdvanceResponse = false

// Existing late revision is opened on explicit intent; no write occurs on mount.
role = ['rig-well:read', 'rig-well:plan-adjust', 'rig-well:plan-approve']
adjustments = [{ id: 'rev', status: 'draft', revision_number: 4, configuration_scope: 'drilling', adds_path_type: 'MH', reason: 'Prior proposal', sow_summary: '', planned_days_before: 10,
  planned_days_after: 15, delta_days: 5, section_count_before: 1, section_count_after: 2, depth_unit: 'm',
  sections_before: [], sections_after: [{ pair_key: 'new-mh-s1', hole_section_id: 'hole', from_depth: '0', to_depth: '600', work_kind: 'new_hole', phases: [{ pair_key: 'new-mh-p1-0', phase_id: 'phase', days: '5' }] }] }]
await mount(createElement(PlanAdjustmentDialog, { open: true, well: editorWell, intent: 'add-main-hole', onClose() {}, onChanged() {} }))
assert.equal(document.querySelector('input[type="checkbox"]').checked, true)
assert.match(document.body.textContent, /Edit draft revision/)
assert.equal([...document.querySelectorAll('input')].find(input => input.value === 'Prior proposal')?.value, 'Prior proposal')
assert.equal(calls().filter(row => row.method !== 'GET').length, 0)
await click(button('Save draft'))
const proposal = calls().find(row => row.method === 'PATCH')?.body
assert.ok(proposal, `Expected one PATCH for the pending revision. ${document.querySelector('[role="alert"]')?.textContent ?? ''}`)
assert.equal(proposal.adds_path_type, 'MH')
assert.deepEqual(proposal.sections.map(row => [row.path_id, row.section_instance_id, row.pair_key, row.work_kind]), [[null, null, null, 'new_hole']])

// A conventional edit sends occurrence identity but no enhanced path command in read-only mode.
role = ['rig-well:read', 'rig-well:update']
wellStatus = 'upcoming'
writes = false
await mount(createElement(WellConfigurationDialog, { open: true, well: editorWell, initialScope: 'drilling', onClose() {}, onSaved() {} }))
await click(button('Save draft plan'))
const config = calls().find(row => row.method === 'PUT')?.body
assert.equal(config.sections[0].instance_id, 'wb')
assert.equal('path_id' in config.sections[0], false)
assert.equal('path_selection' in config, false)
assert.equal(depthCorrection('1312.3419', 'm', '1312.3419'), undefined)
assert.equal(convertPlanDepthUnit('1.250', 'ft', 'm'), '0.381')
assert.equal(convertPlanDepthUnit('0.381', 'm', 'ft'), '1.250')
assert.equal(convertPlanDepthUnit('1', 'ft', 'm'), null)

// Reports load only after reporting preflight, and meterage is requested only when opened.
await mountPaths(3)
assert.deepEqual(routes(), ['rollout', 'paths', 'meterage'])
assert.match(document.body.textContent, /0 pending advances not counted/)
await mount(createElement(WellboreAnnualDialog, { onClose() {} }))
assert.equal(calls()[0].route, '/rig-well/rollout')
assert.match(calls()[1].route, /wellbore-annual\?year=\d{4}$/)
reporting = false
await mount(createElement(WellboreAnnualDialog, { onClose() {} }))
assert.deepEqual(routes(), ['rollout'])
const reads = new WellboreReads()
const old = reads.read('panel', async () => 'old')
assert.equal(reads.read('panel', async () => 'unused'), old)
const generation = reads.current
reads.reset()
assert.equal(await reads.read('panel', async () => 'new'), 'new')
assert.equal(reads.isCurrent(generation), false)

await act(async () => root.unmount())
w.close()
console.log('Wellbore remediation: history, rollout conflict, verifier lifecycle, pending MH, conventional save, and request generation checks passed.')
process.exit(0)
