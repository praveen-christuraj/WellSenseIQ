// From frontend: esbuild tests/afe-funding.jsx --bundle --platform=node --format=esm
// --jsx=automatic --external:jsdom --outfile=node_modules/.cache/afe-funding.mjs
// then node node_modules/.cache/afe-funding.mjs (no server or live requests).
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

const { window: w } = new JSDOM('<!doctype html><div id="root"></div>', { url: 'http://localhost', pretendToBeVisual: true })
for (const name of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'Event', 'KeyboardEvent', 'MouseEvent',
  'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame', 'SVGSVGElement', 'DocumentFragment', 'CustomEvent',
  'DOMRect', 'ShadowRoot', 'HTMLIFrameElement', 'HTMLInputElement', 'HTMLTextAreaElement', 'HTMLSelectElement',
  'MutationObserver', 'localStorage', 'sessionStorage']) {
  Object.defineProperty(globalThis, name, { value: w[name], writable: true, configurable: true })
}
w.matchMedia = query => ({ matches: false, media: query, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} })
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
globalThis.BroadcastChannel = undefined
globalThis.IS_REACT_ACT_ENVIRONMENT = true
const { act } = await import('react')
const { createRoot } = await import('react-dom/client')
const { createMemoryRouter, RouterProvider } = await import('react-router-dom')
const { ThemeModeProvider } = await import('../src/context/ThemeContext')
const { AuthProvider } = await import('../src/context/AuthContext')
const { AfeFundingDialog } = await import('../src/components/afe/AfeFundingDialog')
const { canEditFunding, isFundingDate, fundingAmountText } = await import('../src/lib/afeFunding')

const draft = { id: 'draft', afe_code: 'NEW-01', afe_name: 'New funding', well_id: 'well', well_code: 'W-01', well_name: 'Test well',
  configuration_scope: 'drilling', status: 'draft', is_deleted: false }
const prior = { ...draft, id: 'prior', afe_code: 'ORIG-01', status: 'approval' }
const priorCoverage = ['PH', 'MH'].map(path => ({
  path_id: path, path_code: `${path}-01`, section_instance_ids: path === 'MH' ? ['section-mh'] : [], funding_kind: 'original', approval: 'approved',
  coverage_from: null, coverage_to: null, approved_at: '2026-04-01T12:00:00Z', approved_by: 'Approver',
  assignments: [{ id: `ref-${path}`, section_instance_id: path === 'MH' ? 'section-mh' : null, predecessor_assignment_id: null }],
}))
const tree = { paths: ['PH', 'MH', 'ST'].map(path => ({ id: path, path_code: `${path}-01`, status: path === 'ST' ? 'cancelled' : 'planned' })),
  sections: [{ id: 'section-mh', wb_code: 'WB-02', path_id: 'MH', hole_section_id: 'master-mh', execution_state: 'planned' }] }
const requests = []
let reporting = true
let rejectSave = false
let staged = []
let releaseDate
const json = (data, status = 200) => new Response(JSON.stringify(data), { status })
globalThis.fetch = async (url, init = {}) => {
  const { pathname, searchParams } = new URL(url, 'http://localhost')
  const path = pathname.replace('/api/v1', '')
  const method = init.method ?? 'GET'
  const body = init.body ? JSON.parse(init.body) : null
  requests.push({ path, method, body, date: searchParams.get('cost_date'), scope: searchParams.get('configuration_scope') })
  if (path === '/auth/refresh') return json({ access_token: 'fixture' })
  if (path === '/auth/me') return json({ id: 'fixture', organization_slug: 'test', permission_keys: ['afe:read'] })
  if (path === '/rig-well/rollout') return json({ enhanced_reporting: reporting, enhanced_writes: false })
  if (path === '/rig-well/wells/well/paths') return json(tree)
  if (path === '/afe/afes/prior/path-assignments') return json(priorCoverage)
  if (path === '/afe/afes/stale/path-assignments') return json(priorCoverage.map(row => ({ ...row, approval: 'stale' })))
  if (path === '/afe/afes/draft/path-assignments' && method === 'GET') return json(staged)
  if (path === '/afe/afes/draft/path-assignments' && method === 'POST') {
    if (rejectSave) return json({ detail: 'Coverage conflicts with another award.' }, 409)
    staged = [{ ...priorCoverage[1], ...body, section_instance_ids: body.section_instance_ids ?? [], approval: 'pending' }]
    return json(staged)
  }
  if (path === '/afe/afes/draft/path-assignments/MH' && method === 'DELETE') return json(staged = [])
  if (path === '/afe/funding') {
    const date = searchParams.get('cost_date')
    if (date === '2026-04-04') await new Promise(resolve => { releaseDate = resolve })
    const effective = date === '2026-04-05'
    return json({ cost_date: date, totals_by_currency: [{ currency: 'USD', amount: effective ? '9500000.000' : '8000000.000' }, { currency: 'EUR', amount: '10000.000' }],
      unresolved_afe_ids: effective ? ['stale'] : [], awards: [
        { afe_id: 'prior', afe_code: 'ORIG-01', funding_kind: 'original', coverage_mode: 'shared', amount: '8000000.000', currency: 'USD', assignments: priorCoverage, sow_revision: null },
        ...(effective ? [{ afe_id: 'successor', afe_code: 'SUP-01', funding_kind: 'supplementary', coverage_mode: 'separate', currency: 'USD', amount: '1500000.000', assignments: [], sow_revision: 2 }] : []),
        { afe_id: 'legacy', afe_code: 'LEGACY', funding_kind: 'original', coverage_mode: 'legacy_unassigned', amount: '10000.000', currency: 'EUR', assignments: [], sow_revision: null },
      ] })
  }
  throw new Error(`Unexpected request ${method} ${path}`)
}

const root = createRoot(document.querySelector('#root'))
let router
let renderKey = 0
const render = async (afe, canEstimate, canReadPaths, mode = 'light') => {
  w.localStorage.setItem('wcp-color-mode', mode)
  router = createMemoryRouter([
    { path: '/', element: <ThemeModeProvider key={mode}><AfeFundingDialog afe={afe} afes={[draft, prior, { ...prior, id: 'stale', afe_code: 'STALE-01' },
      { ...prior, id: 'wrong-well', well_id: 'other' }, { ...prior, id: 'wrong-scope', configuration_scope: 'completion' }]}
      canEstimate={canEstimate} canReadPaths={canReadPaths} canExport={false} onClose={() => router.navigate('/closed')}/></ThemeModeProvider> },
    { path: '/closed', element: <p>Closed</p> },
  ])
  await act(async () => root.render(<AuthProvider><RouterProvider key={++renderKey} router={router}/></AuthProvider>))
}
const button = text => [...document.querySelectorAll('button')].find(el => el.textContent.trim() === text || el.getAttribute('aria-label') === text)
const click = async el => { assert.ok(el, 'control exists'); await act(async () => el.click()) }
const choose = async (label, option) => {
  const select = [...document.querySelectorAll('[role=combobox]')].find(el => el.getAttribute('aria-labelledby')?.split(' ').some(id => document.getElementById(id)?.textContent.replace(/\s*\*$/, '') === label))
  assert.ok(select, `select ${label} exists`)
  await act(async () => select.dispatchEvent(new w.MouseEvent('mousedown', { bubbles: true, button: 0 })))
  await click([...document.querySelectorAll('[role=option]')].find(el => el.textContent === option))
}
const dateInput = async (label, value) => {
  const input = [...document.querySelectorAll('input[type=date]')].find(el => [...el.labels].some(node => node.textContent.startsWith(label)))
  assert.ok(input, `date field ${label} exists`)
  await act(async () => {
    Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype, 'value').set.call(input, value)
    input.dispatchEvent(new w.Event('input', { bubbles: true }))
  })
}
const page = () => document.body.textContent

assert.equal(isFundingDate('2024-02-29'), true)
assert.equal(isFundingDate('2026-02-29'), false)
assert.match(fundingAmountText('9007199254740993.125', 'USD'), /9,007,199,254,740,993\.125/)
for (const status of ['submitted', 'review', 'approval']) assert.equal(canEditFunding({ ...draft, status }, true), false)
assert.equal(canEditFunding({ ...draft, is_deleted: true }, true), false)
assert.equal(canEditFunding({ ...draft, configuration_scope: 'completion' }, true), false)

// Read-only AFE access doesn't query the engineering API and can still see funding.
await render(draft, false, false)
assert.equal(button('Add path coverage'), undefined)
assert.ok(!requests.some(row => row.path.startsWith('/rig-well/')))
await click(button('Dated totals'))
assert.match(page(), /USD 8,000,000\.000/)
assert.match(page(), /EUR 10,000\.000/)
await dateInput('Cost date', '2026-04-04')
assert.doesNotMatch(page(), /USD 8,000,000\.000/)
await dateInput('Cost date', '2026-04-05')
assert.match(page(), /USD 9,500,000\.000/)
assert.match(page(), /STALE-01/)
await act(async () => releaseDate())
assert.match(page(), /USD 9,500,000\.000/)
assert.ok(!button('Export'))
await click(button('Close'))

reporting = false
await render(draft, true, true)
assert.match(page(), /Path selection needs enhanced Wellbore reporting/)
assert.ok(!requests.some(row => row.path.endsWith('/paths')))
await click(button('Close'))
reporting = true

// A replacement inherits exact predecessor occurrences, even with engineering writes off.
await render(draft, true, true, 'dark')
await click(button('Add path coverage'))
await choose('Funding kind', 'Replacement')
await choose('Predecessor award', 'ORIG-01 · New funding')
assert.ok(!requests.some(row => /wrong-(well|scope)/.test(row.path)))
await choose('Drilling path', 'MH-01')
assert.match(page(), /Replacement coverage: WB-02/)
await dateInput('Coverage start', '2026-04-05')
await click(button('Cancel'))
assert.match(page(), /Save the data you entered/)
await click(button('Continue editing'))
assert.equal(button('Save draft coverage').disabled, false)
await act(async () => { void router.navigate('/closed') })
assert.match(page(), /Leave with unsaved changes/)
await click([...document.querySelectorAll('button')].find(el => el.textContent === 'Continue editing' && el.closest('[role=dialog]')?.textContent.includes('Leave with unsaved changes')))
rejectSave = true
await click(button('Save draft coverage'))
assert.match(page(), /Coverage conflicts with another award/)
assert.equal(button('Save draft coverage').disabled, false)
assert.match(page(), /Replacement coverage: WB-02/)
rejectSave = false
await click(button('Save draft coverage'))
assert.deepEqual(requests.filter(row => row.method === 'POST').at(-1).body, {
  path_id: 'MH', section_instance_ids: ['section-mh'], funding_kind: 'replacement', coverage_from: '2026-04-05',
  coverage_to: null, predecessor_assignment_id: 'ref-PH',
})
assert.match(page(), /Draft coverage saved/)
await click(button('Remove coverage for MH-01'))
await click(button('Remove coverage'))
assert.ok(requests.some(row => row.method === 'DELETE' && row.path.endsWith('/MH')))
assert.match(page(), /No path coverage is recorded/)
await click(button('Add path coverage'))
await choose('Funding kind', 'Supplementary')
await choose('Predecessor award', 'ORIG-01 · New funding')
await choose('Drilling path', 'MH-01')
await dateInput('Coverage start', '2026-03-31')
assert.equal(button('Save draft coverage').disabled, true, 'successor cannot start before the predecessor was approved')
await dateInput('Coverage start', '2026-04-05')
await click(button('Save draft coverage'))
assert.deepEqual(requests.filter(row => row.method === 'POST').at(-1).body, {
  path_id: 'MH', section_instance_ids: null, funding_kind: 'supplementary', coverage_from: '2026-04-05',
  coverage_to: null, predecessor_assignment_id: 'ref-PH',
})
await click(button('Close'))

await render(prior, true, false)
assert.match(page(), /Shared · multiple paths/)
assert.match(page(), /Coverage is read-only outside Draft/)
assert.equal(button('Remove coverage for MH-01'), undefined)
await click(button('Close'))

await render({ ...draft, configuration_scope: 'completion' }, true, true)
assert.ok(!button('Add path coverage'))
assert.equal(requests.filter(row => row.path === '/afe/funding').at(-1).scope, 'completion')
await act(async () => root.unmount())
w.close()
console.log('AFE funding checks passed')
process.exit(0)
