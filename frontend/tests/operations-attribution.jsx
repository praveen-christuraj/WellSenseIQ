// Offline: esbuild tests/operations-attribution.jsx --bundle --platform=node --format=esm
// --jsx=automatic --external:jsdom --outfile=node_modules/.cache/operations-attribution.mjs
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'
import { strFromU8, unzipSync } from 'fflate'

const { window: w } = new JSDOM('<!doctype html><div id="root"></div>', { url: 'http://localhost', pretendToBeVisual: true })
for (const name of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'Event', 'MouseEvent', 'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame', 'SVGSVGElement', 'DocumentFragment', 'CustomEvent', 'DOMRect', 'ShadowRoot', 'MutationObserver', 'localStorage', 'sessionStorage']) {
  Object.defineProperty(globalThis, name, { value: w[name], writable: true, configurable: true })
}
w.matchMedia = media => ({ matches: false, media, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} })
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
globalThis.IS_REACT_ACT_ENVIRONMENT = true
w.localStorage.setItem('wcp-session-epoch', 'ops-fixture')

const paths = [
  { id: 'mh', path_code: 'MH-01', status: 'completed', decision_at: null },
  { id: 'st', path_code: 'ST-01', status: 'active', decision_at: '2026-03-15T09:00:00Z' },
  { id: 'cancelled', path_code: 'ST-02', status: 'cancelled', decision_at: null },
]
const sections = [
  { id: 'mh-wb', path_id: 'mh', wb_code: 'WB-001', hole_section_id: 'same-size', execution_state: 'completed' },
  { id: 'mh-repeat', path_id: 'mh', wb_code: 'WB-002', hole_section_id: 'same-size', execution_state: 'completed' },
  { id: 'st-wb', path_id: 'st', wb_code: 'WB-003', hole_section_id: 'same-size', execution_state: 'started' },
]
const rows = [
  { id: 'b1', path_id: 'mh', section_instance_id: 'mh-wb', duration_hours: 6, allocation: 'NPT' },
  { id: 'b2', path_id: 'mh', section_instance_id: 'mh-repeat', duration_hours: 4, allocation: 'UPA' },
  { id: 'b3', path_id: 'st', section_instance_id: 'st-wb', duration_hours: 6, allocation: 'UPA' },
  { id: 'b4', path_id: 'st', section_instance_id: 'st-wb', duration_hours: 8, allocation: 'PT' },
].map((r, i) => ({ ...r, sequence_no: i + 1, line_no: i + 1, hole_section_id: 'same-size', hole_section_label: '17½ in', started_at: '2026-03-15T10:00:00Z', ended_at: '2026-03-15T14:00:00Z', report_id: 'draft', report_date: '2026-03-15', scope: 'drilling', duration_minutes: r.duration_hours * 60, narrative: `Line marker ${i+1}`, review_state: 'suggested', source_page: 1 }))
const sandboxSummary = (path = null, occurrence = null) => {
  const activities = rows.filter(r => (!path || r.path_id === path) && (!occurrence || r.section_instance_id === occurrence))
  const hours = activities.reduce((n, r) => n + r.duration_hours, 0)
  const kpis = { total_reports: 1, total_logged_hours: hours, total_logged_days: hours / 24, pt_hours: activities.reduce((n, r) => n + (r.allocation === 'PT' ? r.duration_hours : 0), 0), upa_hours: activities.reduce((n, r) => n + (r.allocation === 'UPA' ? r.duration_hours : 0), 0), npt_hours: activities.reduce((n, r) => n + (r.allocation === 'NPT' ? r.duration_hours : 0), 0), sp_hours: 0 }
  const path_breakdown = paths.map(p => ({ scope: 'drilling', path_id: p.id, logged_hours: activities.filter(r => r.path_id === p.id).reduce((n, r) => n + r.duration_hours, 0) })).filter(p => p.logged_hours).map(p => ({ ...p, logged_days: p.logged_hours / 24, logged_minutes: p.logged_hours * 60 }))
  return { well_id: 'well', well_code: 'W-1', well_name: 'Synthetic', scope_label: 'Drilling', timezone_label: 'WAT', include_drafts: true, generated_at: '2026-03-15T10:00:00Z', path_id: path, section_instance_id: occurrence, path_breakdown, kpis, activities, milestone_origins: [], daily_rollup: [], phase_breakdown: [], pt_npt_breakdown: [], surveys: [] }
}
let role = []
let reporting = true
let ignoreSlice = false
let currentReport
const requests = []
const downloads = []
globalThis.URL.createObjectURL = blob => { downloads.push(blob); return 'blob:fixture' }
globalThis.URL.revokeObjectURL = () => {}
w.HTMLAnchorElement.prototype.click = function () {}
const json = data => new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } })
globalThis.fetch = async (url, init = {}) => {
  const { pathname, searchParams } = new URL(String(url), 'http://localhost')
  const route = pathname.replace(/^.*\/api\/v1/, '')
  const input = init.body ? JSON.parse(init.body) : null
  requests.push({ route, params: Object.fromEntries(searchParams), input })
  if (route === '/auth/refresh') return json({ access_token: 'test-token' })
  if (route === '/auth/me') return json({ id: 'fixture-user', organization_slug: 'fixture', is_owner: false, permission_keys: role })
  if (route === '/rig-well/rollout') return json({ enhanced_reporting: reporting, enhanced_writes: false })
  if (route === '/rig-well/wells/well/paths') return json({ well_id: 'well', paths, sections })
  if (route === '/operations/scope-reference') return json({ rigs: [], wells: [{ id: 'well', well_code: 'W-1', display_name: 'W-1' }] })
  if (route === '/operations/summary/export-audit') return new Response(null, { status: 204 })
  if (route === '/operations/summary') return json(ignoreSlice ? sandboxSummary() : sandboxSummary(searchParams.get('path_id'), searchParams.get('section_instance_id')))
  if (route === '/operations/code-links') return json([])
  if (route === '/operations/reference') return json({ hole_sections: [{ id: 'same-size', label: '17½ in' }], phases: [], sub_phases: [], activities: [], causes: [], operations: [], responsible_agencies: [], vendors: [] })
  if (route === '/operations/reports/draft/timeline-codes') return json(null)
  if (route === '/operations/reports/draft/submit-readiness') return json({ blockers: [], blocker_count: 0 })
  if (route === '/operations/reports/draft/brief') return json({ summary: '' })
  if (route === '/operations/reports/draft') {
    if (init.method === 'PUT') currentReport = { ...currentReport, blocks: input.blocks.map(b => ({ ...b, id: b.block_id })) }
    return json(currentReport)
  }
  throw new Error(`Unexpected fixture request: ${route}`)
}

const { act, useState } = await import('react')
const { createRoot } = await import('react-dom/client')
const { createMemoryRouter, RouterProvider } = await import('react-router-dom')
const { AuthProvider, useAuth } = await import('../src/context/AuthContext')
const { ActivityAttribution, useOperationsPathTree } = await import('../src/components/operations/ActivityAttribution')
const { activitySaveIdentity } = await import('../src/lib/operationsAttribution')
const { buildOperationSummaryDocument, exportWellSummaryCsv, exportWellSummaryXlsx } = await import('../src/lib/operationsPdf')
const { default: Summary } = await import('../src/pages/operations/Summary')
const { default: ExtractionReviewPage } = await import('../src/pages/operations/ExtractionReviewPage')
const { default: ReportDetail } = await import('../src/pages/operations/ReportDetail')
const { buildReportPdf } = await import('../src/lib/reportPdf')
const flush = () => act(async () => new Promise(resolve => setTimeout(resolve, 25)))
let root
function Ready({ children }) { return useAuth().loading ? null : children }
async function mount(element, location = '/operations/summary') {
  if (root) await act(async () => root.unmount())
  requests.length = 0
  const router = createMemoryRouter([{ path: '/operations/summary', element }, { path: '/operations/reports/:id/review', element }, { path: '/operations/reports/:id', element }], { initialEntries: [location] })
  root = createRoot(document.getElementById('root'))
  await act(async () => root.render(<AuthProvider><Ready><RouterProvider router={router}/></Ready></AuthProvider>))
  for (let i = 0; i < 5; i++) await flush()
}
const button = (text, container = document) => [...container.querySelectorAll('button')].find(node => node.textContent.trim() === text)
const combobox = label => [...document.querySelectorAll('[role="combobox"]')].find(node => node.getAttribute('aria-labelledby')?.split(' ').some(id => document.getElementById(id)?.textContent === label))
const open = async label => {
  const field = combobox(label)
  assert.ok(field, `Missing combobox ${label}`)
  await act(async () => field.dispatchEvent(new w.MouseEvent('mousedown', { bubbles: true, button: 0 })))
}
const click = async element => { assert.ok(element); await act(async () => element.click()); await flush() }
const choose = async (label, value) => {
  await open(label)
  const option = [...document.querySelectorAll('[role="option"]')].find(node => node.dataset.value === value)
  assert.ok(option, `Missing ${label} option ${value}`)
  assert.notEqual(option.getAttribute('aria-disabled'), 'true')
  await click(option)
}
const lastSummary = () => requests.filter(r => r.route === '/operations/summary').at(-1)?.params

// Both editors share the projection. Existing boundary parts retain the server block ID;
// new IDs never masquerade as saved UUIDs and an old API's omitted keys stay omitted.
assert.deepEqual(rows.map(r => activitySaveIdentity({ ...r, split_group_id: 'split' })), rows.map(r => ({ block_id: r.id, path_id: r.path_id, section_instance_id: r.section_instance_id })))
assert.deepEqual(JSON.parse(JSON.stringify(activitySaveIdentity({ id: 'b1' }))), { block_id: 'b1' })
assert.deepEqual(activitySaveIdentity({ id: 'new-1', path_id: null, section_instance_id: null }), { block_id: null, path_id: null, section_instance_id: null })

function Picker({ startedAt = '2026-03-15T10:00:00Z' }) {
  const saved = { path_id: 'mh', section_instance_id: 'mh-wb', hole_section_id: 'same-size' }
  const [value, setValue] = useState(saved)
  const lookup = useOperationsPathTree('well', true)
  return <><ActivityAttribution value={value} saved={saved} startedAt={startedAt} lookup={lookup} editable onChange={patch => setValue(prev => ({ ...prev, ...patch }))}/><output>{Object.values(value).join('|')}</output></>
}
await mount(<Picker />)
assert.match(document.body.textContent, /requires Rig & Well read/)
assert.equal(requests.some(r => r.route.startsWith('/rig-well/')), false)
role = ['rig-well:read']
reporting = false
await mount(<Picker />)
assert.deepEqual(requests.filter(r => r.route.startsWith('/rig-well/')).map(r => r.route), ['/rig-well/rollout'])
assert.match(document.body.textContent, /reporting is off/)
reporting = true
await mount(<Picker startedAt="2026-03-15T06:00:00Z" />)
await open('Section occurrence')
assert.equal(document.querySelector('[data-value="st-wb"]'), null, 'cannot assign a sidetrack before its decision')
await mount(<Picker />)
await choose('Section occurrence', 'st-wb')
assert.equal(document.querySelector('output').textContent, 'st|st-wb|same-size')
await click(button('Undo placement change'))
assert.equal(document.querySelector('output').textContent, 'mh|mh-wb|same-size')

role = ['rig-well:read', 'ops-report:read', 'ops-report:update']
currentReport = { id: 'draft', well_id: 'well', well_code_snapshot: 'W-1', scope: 'drilling', status: 'draft', report_type: 'DDR', report_date: '2026-03-15', updated_at: 'version-1', extraction_notes: '', blocks: rows.map((r, i) => ({ ...r, classification: r.allocation === 'PT' ? 'Planned' : r.allocation, split_group_id: i ? null : 'split-1', split_part: i ? null : 1, split_count: i ? null : 2 })), surveys: [], sources: [], period_minutes: 1440, period_start_at: '2026-03-14T23:00:00Z', period_end_at: '2026-03-15T23:00:00Z' }
await mount(<ReportDetail id="draft" includeDeleted={false} onClose={() => {}} onChanged={async () => {}} />, '/operations/reports/draft')
await click(button('Save draft'))
const reportSave = requests.find(r => r.route === '/operations/reports/draft' && r.input).input
assert.deepEqual(reportSave.blocks.map(b => [b.block_id, b.path_id, b.section_instance_id]), rows.map(r => [r.id, r.path_id, r.section_instance_id]))
assert.equal('split_group_id' in reportSave.blocks[0], false, 'split lineage is server-owned')
await mount(<ExtractionReviewPage/>, '/operations/reports/draft/review')
await click(button('Assign path / occurrence'))
await choose('Section occurrence', 'mh-repeat')
await click(button('Cancel', document.querySelector('[role="dialog"]')))
assert.equal(requests.some(r => r.route === '/operations/reports/draft' && r.input), false)
await click(button('Continue editing'))
await click(button('Save changes'))
const save = requests.find(r => r.route === '/operations/reports/draft' && r.input).input
assert.equal(save.expected_updated_at, 'version-1')
assert.equal(save.confirm_review, false)
assert.deepEqual(save.blocks.map(b => [b.block_id, b.path_id, b.section_instance_id, b.hole_section_id]), [
  ['b1', 'mh', 'mh-repeat', 'same-size'], ['b2', 'mh', 'mh-repeat', 'same-size'], ['b3', 'st', 'st-wb', 'same-size'], ['b4', 'st', 'st-wb', 'same-size'],
])

role = ['rig-well:read', 'ops-report:read', 'ops-report:export']
await mount(<Summary/>, '/operations/summary?well=well&from=2026-03-15&to=2026-03-15&drafts=true')
assert.equal(lastSummary().path_id, undefined)
assert.match(document.body.textContent, /Logged · PT \/ UPA \/ NPT \/ SP \(of PT\)24 h/)
await choose('Drilling path', 'mh')
assert.deepEqual(lastSummary(), { well_id: 'well', scope: 'drilling', path_id: 'mh', from: '2026-03-15', to: '2026-03-15', include_drafts: 'true' })
assert.match(document.body.textContent, /10\.000 h/)
assert.equal(button('By sequence').disabled, true)
assert.equal(button('Bundle PDF').disabled, true)
await choose('Section occurrence', 'mh-repeat')
assert.equal(lastSummary().section_instance_id, 'mh-repeat')
assert.match(document.body.textContent, /4\.000 h/)
await choose('Drilling path', 'st')
assert.equal(lastSummary().section_instance_id, undefined)
assert.match(document.body.textContent, /14\.000 h/)
await click(button('Export CSV'))
const csv = await downloads.at(-1).text()
assert.match(csv, /Path filter ID,Occurrence filter ID,Attribution basis,Path ID,Occurrence ID/)
assert.match(csv, /Line marker 3/)
assert.match(csv, /Line marker 4/)
assert.doesNotMatch(csv, /Line marker [12]/)
assert.deepEqual(requests.find(r => r.route === '/operations/summary/export-audit').input, { format: 'csv', record_count: 2 })
await choose('Scope', 'completion')
assert.equal(lastSummary().path_id, undefined)
assert.equal(lastSummary().section_instance_id, undefined)

ignoreSlice = true
await mount(<Summary/>, '/operations/summary?well=well&section_instance_id=st-wb')
assert.equal(lastSummary().section_instance_id, 'st-wb')
assert.match(document.body.textContent, /API did not apply the selected path or occurrence/)
assert.equal(button('Export CSV').disabled, true)
assert.equal(document.body.textContent.includes('Line marker 1'), false)
ignoreSlice = false

const summary = sandboxSummary(null, 'st-wb')
const pdf = buildOperationSummaryDocument(summary)
assert.match(pdf.fileName, /st-wb/)
assert.match(pdf.notices.join(' '), /whole report/)
const log = pdf.sections.find(s => s.title.includes('Chronological Activity')).tables[0]
assert.equal(log.body.length, 2)
assert.ok(log.body.every(r => r.length === log.head.length && r.includes('st / st-wb')))
const pdfBytes = (await buildReportPdf(pdf)).output()
assert.match(pdfBytes, /^%PDF-/)
assert.match(pdfBytes, /Line marker 3/)
assert.doesNotMatch(pdfBytes, /Line marker [12]/)
await exportWellSummaryCsv(summary)
assert.match(await downloads.at(-1).text(), /st-wb/)
await exportWellSummaryXlsx(summary)
const workbook = unzipSync(new Uint8Array(await downloads.at(-1).arrayBuffer()))
const xml = name => strFromU8(workbook[name])
assert.match(xml('xl/workbook.xml'), /Logged time by path/)
const workbookText = Object.keys(workbook).filter(name => name.endsWith('.xml')).map(xml).join('\n')
assert.match(workbookText, /Occurrence filter: st-wb/)
assert.match(workbookText, /Line marker 3/)
assert.doesNotMatch(workbookText, /Line marker [12]/)
await act(async () => root.unmount())
w.close()
console.log('PASS Operations attribution: stable save identity, permission/rollout/date gates, reassignment, ReportDetail and extraction PUTs, Summary filters (24/10/4/14 h), CSV/audit, XLSX, PDF contents, and fail-closed API mismatch.')
process.exit(0)
