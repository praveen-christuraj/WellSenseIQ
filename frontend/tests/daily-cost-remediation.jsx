// From frontend, bundle with esbuild --bundle --platform=node --format=esm --jsx=automatic
// --external:jsdom --outfile=node_modules/.cache/daily-cost-remediation.mjs, then run with Node.
// The fetch fixtures assert browser payloads; they do not test server pricing or persistence.
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

const { window: w } = new JSDOM('<!doctype html><div id="root"></div>', { url: 'http://localhost/', pretendToBeVisual: true })
for (const key of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'Event', 'KeyboardEvent',
  'MouseEvent', 'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame', 'SVGSVGElement', 'DocumentFragment',
  'CustomEvent', 'DOMRect', 'ShadowRoot', 'HTMLIFrameElement', 'HTMLInputElement', 'HTMLTextAreaElement', 'HTMLSelectElement',
  'MutationObserver', 'localStorage', 'sessionStorage']) {
  Object.defineProperty(globalThis, key, { value: w[key], writable: true, configurable: true })
}
w.matchMedia = query => ({ matches: false, media: query, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} })
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
globalThis.IS_REACT_ACT_ENVIRONMENT = true
// The test runs in one jsdom tab.

const section = { hole_section_id: 'size', instance_id: 'occurrence', path_id: 'ph', section_code: '26', section_name: 'Surface', from_depth: '0', to_depth: '1000', total_days: '5', phases: [] }
const baseline = { standard_currency: 'USD', exchange_rates: {}, catalogue_rates: [], service_rates: [], budget_lines: [], sections: [section], total_amount: '6000' }
const activities = ['Planned', 'UPA', 'NPT'].map(name => ({ id: name, activity_code: name, activity_name: name, display_name: name }))
const chemical = { id: 'late-chemical', item_kind: 'mud_chemical', category: 'Mud Chemicals', item_code: 'CHEM', item_name: 'Late chemical', display_name: 'CHEM · Late chemical', uom: 'sack', captured_rate: '999', effective_date: '2027-01-01', currency: 'EUR', rate_available: false }
const tangible = { ...chemical, id: 'late-tangible', item_kind: 'tangible', category: 'Tangibles', item_code: 'TANG', item_name: 'Late tangible', display_name: 'TANG · Late tangible', uom: 'unit' }
const reference = {
  wells: [{ id: 'well', sections: [section] }], rigs: [], afes: [{ id: 'afe', configuration_scope: 'drilling' }], activities,
  sub_activities: activities.map(item => ({ id: `${item.id}-sub`, activity_id: item.id, well_id: 'well', responsible_party: 'Operator', display_name: `${item.id} sub` })),
  currencies: ['USD'], vendors: [], catalogue_items: [],
  services: [{ id: 'logging', service_code: 'LOG', service_name: 'Logging', service_group: '', display_name: 'LOG · Logging' }],
  consumable_categories: ['Mud Chemicals'], other_expense_types: [], charge_categories: [], charge_bases: [], quantity_units: [],
}
const path = { id: 'ph', well_id: 'well', path_code: 'PH-01', path_name: 'PH-01', path_type: 'PH', status: 'active' }
const worksheets = []
const mh = { ...path, id: 'mh', path_code: 'MH-01', path_name: 'MH-01', path_type: 'MH' }
const unopened = { ...path, id: 'not-open', path_code: 'ST-01', path_name: 'ST-01', path_type: 'ST' }
const amount = standard_amount => ({ standard_amount, amount_usd: standard_amount, native_by_currency: { USD: standard_amount } })
const allocationRow = (id, path_code, allocation_percent = '0.000') => ({
  id: `ws-${id}`, path_id: id === 'common' ? null : id, path_code, bucket_key: id, is_common: id === 'common',
  standard_amount: id === 'common' ? '0.011' : '0.000', line_count: 0, allocation_percent,
  distributed_amount: amount(id === 'common' ? '0.010' : '0.001'),
})
let allocationMode = false
let allocationRows = []
let allocationPreviewError = false
let allocationSaveConflict = false
let delayAllocationPreview
let savedRemarks = ''
let updatedAt = '2026-10-10T12:00:00Z'
let upgradedContract = true
let signed = false
let lossOnOpen = false
let futureOnly = false
let capabilities = ['daily-cost:read', 'daily-cost:update', 'costing-sets:read']
const requests = []
const entryPath = '/daily-cost/entries/day'
const day = () => ({
  entry: { id: 'day', daily_cost_code: 'DC-1', well_id: 'well', well_code: 'W-1', well_name: 'Test well', afe_id: 'afe', afe_code: 'AFE-1', afe_name: 'Estimate',
     status: signed ? 'submitted' : 'draft', afe_status: 'approved', cost_date: '2026-10-10', standard_currency: 'USD', remarks: savedRemarks,
     rig_id: 'rig', rig_code: 'R-1', updated_at: updatedAt, total_cost: '0', services_total: '0', consumables_total: '0', tangibles_total: '0', other_expenses_total: '0', upa_total: '0', npt_total: '0' },
   comparison: { groups: [], budget_lines: [], planned_total: '6000', actual_to_date: '0', upa_to_date: '0', npt_to_date: '0', other_expenses_to_date: '0' },
   services: [], consumables: [], tangibles: [], other_expenses: [], warnings: [], progress: null, worksheets: allocationMode ? allocationRows : worksheets,
   ...(upgradedContract ? { worksheet_paths: signed ? [] : allocationMode ? [path, mh, unopened] : [path], can_open_common_worksheet: !signed } : {}),
})
const json = (data, status = 200) => new Response(JSON.stringify(data), { status })
globalThis.fetch = async (url, init = {}) => {
  const route = String(url).replace(/^.*\/api\/v1/, '')
  const method = init.method ?? 'GET'
  const body = init.body ? JSON.parse(init.body) : null
  requests.push({ route, method, body })
  if (route === '/auth/refresh') return json({ access_token: 'fixture' })
  if (route === '/auth/me') return json({ id: 'user', organization_slug: 'local', permission_keys: capabilities })
  if (route === '/daily-cost/reference') return json(reference)
   if (route === entryPath) {
     if (method !== 'PUT') return json(day())
     if (!allocationMode || allocationSaveConflict || body.expected_updated_at !== updatedAt) return json({ detail: 'This daily cost sheet changed.' }, 409)
     savedRemarks = body.remarks
     if (body.common_allocations !== undefined) {
       allocationRows = allocationRows.map(row => ({ ...row,
         allocation_percent: body.common_allocations.find(rule => rule.worksheet_id === row.id)?.percent ?? '0.000',
         distributed_amount: amount(row.is_common ? '0.011' : '0.001'),
       }))
     }
     updatedAt = '2026-10-10T14:00:00Z'
     return json(day())
   }
   if (allocationMode && [`${entryPath}/submit`, `${entryPath}/reopen`].includes(route)) {
     signed = route.endsWith('/submit')
     return json(day())
   }
  if ([`${entryPath}/baseline`, `${entryPath}/refresh-service-rates`].includes(route)) return json(baseline)
  if (route === '/costing-sets') return json(reference.catalogue_items.map(item => ({
    id: item.id, name: item.item_name, item_group: item.item_kind === 'tangible' ? 'tangibles' : 'consumables',
    items: [{ id: item.id, item_id: item.id, item_kind: item.item_kind, display_name: item.display_name, is_available: true }],
  })))
   if (route === `${entryPath}/worksheets`) {
     if (allocationMode) return json(allocationRows)
     if (method === 'POST') {
      const bucket = body.common ? 'common' : body.path_id
      if (!worksheets.some(row => row.bucket_key === bucket)) worksheets.push({ id: `ws-${bucket}`, bucket_key: bucket,
        path_id: body.path_id ?? null, path_code: body.path_id ? 'PH-01' : '', is_common: Boolean(body.common), line_count: 0, amount_usd: '0', standard_amount: '0' })
      if (lossOnOpen) throw new TypeError('Lost response after creating worksheet')
    }
    return json(worksheets)
  }
  if (route === `${entryPath}/preview`) {
    if (futureOnly && body.consumables.length) return json({ detail: 'CHEM has no catalogue price effective on or before 2026-10-10.' }, 422)
    const price = (rows, rate) => rows.map(row => ({ ...row, budget_key: 'unplanned:item', effective_rate: rate, currency: 'USD', amount: String(Number(row.quantity) * Number(rate)), standard_amount: '0', rate_source: 'supplemental_rate_snapshot' }))
     if (allocationMode && allocationPreviewError) return json({ detail: 'Allocation preview rejected for this cost date.' }, 422)
     const result = { services: price(body.services, '80'), consumables: price(body.consumables, '12.50'), tangibles: price(body.tangibles, '55'), other_expenses: [], warnings: [], entry_checks: [] }
     if (allocationMode) {
       // Sentinel amounts: deliberately independent of the requested percentages.
       // The UI must render these fields, not multiply or subtract charges itself.
       result.worksheets = allocationRows.map(row => ({ ...row, distributed_amount: amount(row.is_common ? '0.009' : '0.002') }))
       if (delayAllocationPreview) {
         const gate = delayAllocationPreview
         delayAllocationPreview = undefined
         await gate
         const commonRow = result.worksheets.find(row => row.is_common)
         commonRow.distributed_amount = amount('0.888')
       }
     }
     return json(result)
  }
  if (route.endsWith('/checks')) return json({ entry_id: 'day', checks: [] })
  return json([])
}

const { act } = await import('react')
const { createRoot } = await import('react-dom/client')
const { createMemoryRouter, RouterProvider } = await import('react-router-dom')
const { AuthProvider } = await import('../src/context/AuthContext')
const { default: DailyCostSheet } = await import('../src/pages/DailyCostSheet')
const { validateCommonAllocations } = await import('../src/lib/dailyCost')
const { ThemeProvider } = await import('@mui/material/styles')
const { buildTheme } = await import('../src/theme')
const root = createRoot(document.getElementById('root'))
const wait = (ms = 25) => act(async () => new Promise(resolve => setTimeout(resolve, ms)))
const button = (label, node = document) => [...node.querySelectorAll('button')].find(b => b.textContent.trim() === label)
const click = async element => { assert.ok(element, 'Expected control'); await act(async () => element.click()); await wait() }
const select = async (label, option, container = document) => {
  const select = [...container.querySelectorAll('[role="combobox"]')].find(e => e.closest('.MuiFormControl-root')?.querySelector('label')?.textContent.startsWith(label))
  assert.ok(select, label)
  await act(async () => select.dispatchEvent(new w.MouseEvent('mousedown', { button: 0, bubbles: true })))
  const row = [...document.querySelectorAll('[role="option"]')].find(e => e.textContent.trim() === option)
  assert.ok(row, `Expected option: ${option}`)
  await click(row)
}
const dialog = () => [...document.querySelectorAll('[role="dialog"]')].at(-1)
const type = async (element, value) => {
  assert.ok(element, 'Expected input')
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(element), 'value').set.call(element, value)
    element.dispatchEvent(new w.Event('input', { bubbles: true }))
  })
}
const field = (label, node = document) => [...node.querySelectorAll('label')].find(l => l.textContent.startsWith(label))?.control
const preview = async () => { await wait(440); return requests.filter(r => r.route.endsWith('/preview')).at(-1)?.body }
async function mount(key, theme) {
   const router = createMemoryRouter([
     { path: '/daily-cost/sheet/:entryId', element: <DailyCostSheet/> },
     { path: '/daily-cost', element: <h1>Register fixture</h1> },
   ], { initialEntries: ['/daily-cost/sheet/day'] })
   const content = <RouterProvider router={router}/>
   await act(async () => root.render(<AuthProvider key={key}>{theme ? <ThemeProvider theme={buildTheme(theme)}>{content}</ThemeProvider> : content}</AuthProvider>))
   await wait(120)
   return router
}

await mount('draft')
assert.equal(requests.filter(r => r.route.endsWith('/worksheets')).length, 0, 'No worksheet write or extra GET on mount')
await type(field('Daily sheet / shift remarks'), 'Keep this shift note')
reference.catalogue_items = [chemical, tangible]
const refreshStart = requests.length
await click(button('Refresh references'))
assert.equal(field('Daily sheet / shift remarks').value, 'Keep this shift note')
assert.ok(button('Reload saved sheet').disabled)
assert.ok(button('Import lines').disabled)
assert.equal(requests.slice(refreshStart).filter(r => r.route === entryPath).length, 0)
assert.ok(requests.slice(refreshStart).some(r => r.route === '/daily-cost/reference' && r.method === 'GET'))

await select('Worksheet to open', 'Common')
await click(button('Open worksheet'))
assert.deepEqual(requests.find(r => r.route.endsWith('/worksheets') && r.method === 'POST').body, { common: true })
assert.ok(button('Common · 0 saved · $0.000').getAttribute('aria-pressed') === 'true')
for (const activity of activities) {
  await click(button('Add service'))
  if (activity.id !== 'Planned') await select('Master Data Activity', activity.id, dialog())
  await click(button('Add service', dialog()))
  assert.match(dialog().textContent, /Enter a daily override rate and reason/)
  await type(field('Daily rate override', dialog()), '80')
  await type(field('Charged quantity', dialog()), '12')
  await click(button('Add service', dialog()))
  assert.match(dialog().textContent, /Explain the rate override/)
  await type(field('Override reason', dialog()), 'Approved field logging')
  await click(button('Add service', dialog()))
  const payload = await preview()
  const service = payload.services.at(-1)
  assert.deepEqual([service.activity_id, service.sub_activity_id, service.charging_basis, service.quantity, service.override_rate, service.override_reason, service.worksheet_id],
    [activity.id, `${activity.id}-sub`, 'Day Rate', '12', '80', 'Approved field logging', 'ws-common'])
}
await click(button('All paths'))
const [serviceSet, consumableSet, tangibleSet] = [...document.querySelectorAll('button')].filter(b => b.textContent.trim() === 'Add from set')
assert.ok(serviceSet)
await click(tangibleSet)
await click(button('Add 1 item', dialog()))
let payload = await preview()
assert.deepEqual([payload.tangibles[0].tangible_id, payload.tangibles[0].currency, payload.tangibles[0].override_rate], ['late-tangible', '', null])
await click(consumableSet)
await click(button('Add 1 item', dialog()))
assert.match(dialog().textContent, /Priced in preview/)
await type(field('Usage quantity for Late chemical', dialog()), '8')
await click(button('Add entered items (1)', dialog()))
futureOnly = true
await click(button('Place 1 line on the sheet', dialog()))
payload = await preview()
assert.deepEqual([payload.consumables[0].item_id, payload.consumables[0].quantity, payload.consumables[0].currency, payload.consumables[0].section_instance_id],
  ['late-chemical', '8', '', 'occurrence'])
assert.match(document.body.textContent, /no catalogue price effective on or before 2026-10-10/)
assert.ok(button('Save sheet').disabled)
futureOnly = false
await click(button('Retry preview'))
assert.equal((await preview()).consumables[0].quantity, '8', 'Retry retains the rejected quantities')
assert.equal(button('Save sheet').disabled, false)

await click(button('Add tangible'))
await click(button('Advanced selector', dialog()))
assert.match(dialog().textContent, /Priced in preview/)
await click(dialog().querySelector('input[aria-label="Select TANG · Late tangible"]'))
await type(field('Usage quantity for Late tangible', dialog()), '2')
await click(button('Add selected items (1)', dialog()))
payload = await preview()
assert.deepEqual([payload.tangibles.at(-1).tangible_id, payload.tangibles.at(-1).quantity, payload.tangibles.at(-1).currency], ['late-tangible', '2', ''])

lossOnOpen = true
await select('Worksheet to open', 'PH-01')
await click(button('Open worksheet'))
assert.deepEqual(requests.filter(r => r.route.endsWith('/worksheets')).slice(-2).map(r => [r.method, r.body]), [['POST', { path_id: 'ph' }], ['GET', null]])
const recoveredPath = button('PH-01 · 0 saved · $0.000')
assert.ok(recoveredPath, 'Recovered persisted worksheet without a second POST')
await click(recoveredPath)
assert.equal(recoveredPath.getAttribute('aria-pressed'), 'true')
assert.equal(button('Add from set'), undefined, 'Set application stays whole-sheet')
await click(button('Add usage'))
await select('Master Data Activity', 'UPA', dialog())
await type(field('Quantity', dialog()), '3')
await click(button('Add line', dialog()))
payload = await preview()
assert.deepEqual([payload.consumables.at(-1).worksheet_id, payload.consumables.at(-1).section_instance_id], ['ws-ph', 'occurrence'])
assert.equal(payload.services.length, 3, 'Filtering to a path does not omit Common charges from preview')
assert.equal(payload.expected_updated_at, day().entry.updated_at)
await click(button('Save sheet'))
const save = requests.find(r => r.route === entryPath && r.method === 'PUT')
assert.equal(save.body.expected_updated_at, day().entry.updated_at)
assert.match(document.body.textContent, /This daily cost sheet changed/)
assert.equal(field('Daily sheet / shift remarks').value, 'Keep this shift note')

upgradedContract = false
await mount('old-server')
assert.equal(button('Open worksheet'), undefined)
assert.equal(button('Refresh worksheets'), undefined)
upgradedContract = true
capabilities = ['daily-cost:read']
await mount('read-only')
assert.equal(button('Open worksheet'), undefined)
assert.ok(button('Refresh worksheets'))
capabilities = ['daily-cost:read', 'daily-cost:update']
signed = true
await mount('signed')
assert.equal(button('Open worksheet'), undefined)

const shares = (...values) => values.map(([worksheet_id, percent]) => ({ worksheet_id, percent }))
const eligible = new Set(['ph', 'mh', 'st'])
assert.equal(validateCommonAllocations(shares(['ph', '33.333'], ['mh', '33.333'], ['st', '33.334']), eligible, []).total, 100000)
assert.match(validateCommonAllocations(shares(['ph', '20'], ['ph', '20']), eligible, []).errors[1], /only one share/)
assert.equal(validateCommonAllocations(shares(['common', '20']), eligible, []).valid, false)
for (const percent of ['', '0', '-1', '1e1', '0.0001', '100.001']) {
  assert.equal(validateCommonAllocations(shares(['ph', percent]), eligible, []).valid, false, `Reject ${percent}`)
}

allocationMode = true
signed = false
allocationRows = [allocationRow('common', ''), allocationRow('ph', 'PH-01'), allocationRow('mh', 'MH-01'), allocationRow('expired', 'Expired path', '10.000')]
capabilities = ['daily-cost:read', 'daily-cost:update', 'daily-cost:submit', 'daily-cost:reopen']
const router = await mount('allocations', 'light')
const panel = () => document.querySelector('section[aria-label="Common allocation"]')
const previewCount = () => requests.filter(r => r.route.endsWith('/preview')).length
const previewRequest = () => requests.filter(r => r.route.endsWith('/preview')).at(-1).body
assert.match(panel().textContent, /Saved.*Common residual: USD 0\.010/)
assert.match(panel().textContent, /10\.000% · No longer eligible/)
assert.equal(field('Share for Expired path', panel()), undefined)
await type(field('Daily sheet / shift remarks'), 'Keep the allocation and this note')
assert.equal(Object.hasOwn(await preview(), 'common_allocations'), false, 'Unrelated edits must omit the rules')
const addShare = async (option, expectedTargets) => {
  const picker = panel().querySelector('[role="combobox"]')
  await act(async () => picker.dispatchEvent(new w.MouseEvent('mousedown', { button: 0, bubbles: true })))
  const options = [...document.querySelectorAll('[role="option"]')]
  assert.deepEqual(options.map(row => row.textContent.trim()), ['Choose a path', ...expectedTargets])
  await click(options.find(row => row.textContent.trim() === option))
  await click(button('Add path share', panel()))
}
await addShare('PH-01', ['PH-01', 'MH-01']) // no Common, expired or unopened target
const first = field('Share for PH-01', panel())
const invalidStart = previewCount()
await type(first, '33.3333')
await wait(440)
assert.equal(previewCount(), invalidStart, 'Invalid precision must not be sent to preview')
assert.match(panel().textContent, /at most three decimal places/)
assert.ok(button('Save sheet').disabled && button('Submit').disabled)
assert.doesNotMatch(panel().textContent, /0\.010|0\.009/, 'Do not show stale money with invalid inputs')
await type(first, '33.333')
assert.deepEqual((await preview()).common_allocations, shares(['ws-expired', '10.000'], ['ws-ph', '33.333']))
assert.match(panel().textContent, /Draft preview.*Common residual: USD 0\.009/)
assert.match(panel().textContent, /From Common: USD 0\.002/)
await addShare('MH-01', ['MH-01']) // no duplicate target
await type(field('Share for MH-01', panel()), '56.668')
const overStart = previewCount()
await wait(440)
assert.equal(previewCount(), overStart)
assert.match(panel().querySelector('[role="alert"]').textContent, /cannot exceed 100\.000%/)
assert.ok(button('Save sheet').disabled)
await type(field('Share for MH-01', panel()), '56.667')
assert.equal((await preview()).common_allocations.at(-1).percent, '56.667')
assert.match(panel().textContent, /100\.000% allocated/)
assert.equal(button('Save sheet').disabled, false)
await click(button('Refresh worksheets'))
await click(button('Common · 0 saved · $0.011'))
assert.equal(field('Share for MH-01', panel()).value, '56.667')
assert.equal(field('Daily sheet / shift remarks').value, 'Keep the allocation and this note')

let releasePreview
await type(first, '33.332')
delayAllocationPreview = new Promise(resolve => { releasePreview = resolve })
await wait(440)
await type(first, '33.331')
assert.doesNotMatch(panel().textContent, /USD 0\.009/)
assert.ok(button('Save sheet').disabled)
assert.equal((await preview()).common_allocations.find(row => row.worksheet_id === 'ws-ph').percent, '33.331')
await act(async () => releasePreview())
assert.doesNotMatch(panel().textContent, /0\.888/)
assert.match(panel().textContent, /Common residual: USD 0\.009/)

allocationPreviewError = true
await type(first, '33.330')
await preview()
assert.match(panel().querySelector('[role="alert"]').textContent, /preview rejected/)
assert.ok(button('Save sheet').disabled)
assert.equal(first.value, '33.330')
allocationPreviewError = false
await click(button('Retry preview', panel()))
assert.equal((await preview()).expected_updated_at, updatedAt)
assert.deepEqual(previewRequest().common_allocations, shares(['ws-expired', '10.000'], ['ws-ph', '33.330'], ['ws-mh', '56.667']))

await act(async () => router.navigate('/daily-cost'))
assert.match(dialog().textContent, /Leave without saving/)
await click(button('Continue editing', dialog()))
assert.equal(first.value, '33.330')
assert.ok(button('Reload saved sheet').disabled)
assert.ok(button('Submit').disabled)
const allocationTimestamp = updatedAt
allocationSaveConflict = true
await click(button('Save sheet'))
assert.match(document.body.textContent, /This daily cost sheet changed/)
assert.equal(first.value, '33.330')
assert.equal(field('Daily sheet / shift remarks').value, 'Keep the allocation and this note')
allocationSaveConflict = false
await click(button('Save sheet'))
const allocationSave = requests.filter(r => r.route === entryPath && r.method === 'PUT').at(-1).body
assert.deepEqual(allocationSave.common_allocations, previewRequest().common_allocations)
assert.equal(allocationSave.expected_updated_at, allocationTimestamp)
assert.equal(allocationSave.remarks, 'Keep the allocation and this note')
assert.match(panel().textContent, /Saved.*Common residual:/)
assert.equal(button('Submit').disabled, false)
await click(button('Submit'))
await click(button('Submit daily sheet', dialog()))
assert.equal(field('Share for PH-01', panel()), undefined)
assert.match(panel().textContent, /33\.330%/)
assert.equal(button('Remove share', panel()), undefined)
await click(button('Reopen'))
await type(field('Reopen reason', dialog()), 'Allocation correction')
await click(button('Reopen as Draft', dialog()))
assert.equal(field('Share for PH-01', panel()).value, '33.330')
for (const control of panel().querySelectorAll('button[aria-label^="Remove Common share"]')) await click(control)
assert.ok(button('Submit').disabled, 'Allocation-only draft edits block submission')
const unload = new w.Event('beforeunload', { cancelable: true })
w.dispatchEvent(unload)
assert.ok(unload.defaultPrevented, 'Allocation-only draft edits protect reload and tab close')
assert.deepEqual((await preview()).common_allocations, [], 'Removing all saved shares explicitly clears the rules')
await click(button('Save sheet'))
assert.deepEqual(requests.filter(r => r.route === entryPath && r.method === 'PUT').at(-1).body.common_allocations, [])
assert.match(panel().textContent, /No path shares set/)

capabilities = ['daily-cost:read']
await mount('read-only-allocations', 'dark')
assert.match(panel().textContent, /Saved.*Common residual: USD 0\.011/)
assert.equal(button('Add path share', panel()), undefined)
await act(async () => root.unmount())
w.close()
console.log('Daily Cost frontend remediation passed: classification, dated pricing, worksheet recovery, Common allocation validation/preview, draft protection, and submit/reopen.')
// AG Grid / auth leave scheduled work in the Node host even after unmount.
process.exit(0)
