// Backdated records check: designer rules, frozen keys, import mapping
// validation, filter operators and the link-matching flow — the promises the
// module makes to someone bringing a legacy workbook in.
//
// Run:
//   cd frontend && NODE_PATH="$PWD/node_modules" ./node_modules/.bin/esbuild \
//     ../.agent/tools/custom-data-check.jsx --bundle --platform=node --format=esm --jsx=automatic \
//     --outfile=node_modules/.cache/custom-data-check.mjs --loader:.jsx=jsx --log-level=error --external:jsdom && \
//     node node_modules/.cache/custom-data-check.mjs
import assert from 'node:assert/strict'
import { JSDOM } from 'jsdom'

const dom = new JSDOM('<html><body><div id="root"></div></body></html>', { pretendToBeVisual: true, url: 'http://localhost/' })
const w = dom.window
w.matchMedia = query => ({ matches: false, media: query, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} })
for (const key of [
  'window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'Event', 'KeyboardEvent', 'MouseEvent',
  'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame', 'CSS', 'SVGSVGElement', 'DocumentFragment',
  'ShadowRoot', 'CustomEvent', 'DOMRect', 'HTMLIFrameElement', 'HTMLInputElement', 'HTMLSelectElement', 'File', 'Blob',
]) {
  Object.defineProperty(globalThis, key, { value: w[key], configurable: true, writable: true })
}
for (const key of ['MutationObserver', 'IntersectionObserver', 'localStorage', 'sessionStorage', 'NodeList', 'HTMLCollection', 'DOMParser', 'SVGElement', 'FocusEvent', 'InputEvent', 'PointerEvent', 'WheelEvent', 'crypto']) {
  if (w[key] !== undefined) Object.defineProperty(globalThis, key, { value: w[key], configurable: true, writable: true })
}
globalThis.ResizeObserver = globalThis.ResizeObserver || class { observe() {} unobserve() {} disconnect() {} }
globalThis.IS_REACT_ACT_ENVIRONMENT = true

const checks = []
const check = (name, passed, detail = '') => { checks.push({ name, passed }); assert.ok(passed, detail ? `${name} — ${detail}` : name) }

const { act } = await import('react')
const createCache = (await import('@emotion/cache')).default
const { CacheProvider } = await import('@emotion/react')
const { ThemeProvider, CssBaseline } = await import('@mui/material')
const { buildTheme } = await import('../../frontend/src/theme')
const {
  operatorsFor, formatValue, toDrafts, toSchema, exportPath, queryRows, previewImport,
} = await import('../../frontend/src/lib/customData')
const { ColumnBuilder, blankColumn } = await import('../../frontend/src/components/custom-data/ColumnBuilder')

// ---------------------------------------------------------------------------
// 1. The typed client's rules: operators by type, display formatting, drafts.
// ---------------------------------------------------------------------------
check('date columns offer range operators, never text search',
  operatorsFor('date').some(item => item.value === 'after' || item.value === 'gt')
  && operatorsFor('date').some(item => item.value === 'between')
  && !operatorsFor('date').some(item => item.value === 'contains'))
check('number columns offer between and one-of',
  operatorsFor('number').some(item => item.value === 'between')
  && operatorsFor('number').some(item => item.value === 'in'))
check('boolean columns never offer free text',
  operatorsFor('boolean').every(item => ['eq', 'is_blank', 'is_not_blank'].includes(item.value)))
check('text columns offer starts-with and ends-with',
  operatorsFor('text').some(item => item.value === 'starts_with')
  && operatorsFor('text').some(item => item.value === 'ends_with'))

const dateColumn = { data_type: 'date', prefix: '', suffix: '', decimals: 0 }
const numberColumn = { data_type: 'number', prefix: '$', suffix: '/day', decimals: 2 }
check('a stored date reads as 14 Mar 2016', formatValue(dateColumn, '2016-03-14') === '14 Mar 2016')
check('numbers keep decimals and their affixes', formatValue(numberColumn, 1234.5) === '$1,234.5/day')
check('booleans read as Yes and No',
  formatValue({ ...dateColumn, data_type: 'boolean' }, true) === 'Yes'
  && formatValue({ ...dateColumn, data_type: 'boolean' }, false) === 'No')
check('an empty value reads as a dash', formatValue(dateColumn, null) === '—')

const source = {
  id: 'col-1', position: 4, key: 'spud', label: 'Spud date', data_type: 'date',
  required: true, is_key: true, options: '', decimals: 2, prefix: '', suffix: '', width: 160,
  default_visible: true, filterable: true, sortable: true, agg_hint: '', link_target: '', help_text: '',
}
const drafts = toDrafts([source])
check('a draft carries no id or position — position is the list order',
  !('id' in drafts[0]) && !('position' in drafts[0]) && drafts[0].key === 'spud')
check('the schema payload keeps every editable rule',
  Object.keys(toSchema(drafts).columns[0]).sort().join(',')
  === ['agg_hint', 'data_type', 'decimals', 'default_visible', 'filterable', 'help_text', 'is_key',
    'key', 'label', 'link_target', 'options', 'prefix', 'required', 'sortable', 'suffix', 'width'].join(','))
const fresh = blankColumn()
check('a new column starts import-ready (lowercase key, no rules set)',
  /^[a-z][a-z0-9_]*$/.test(fresh.key) && fresh.is_key === false && fresh.required === false
  && fresh.data_type === 'text')

// ---------------------------------------------------------------------------
// 2. The query and preview contracts: what actually leaves the browser.
// ---------------------------------------------------------------------------
const calls = []
const jsonResponse = payload => ({ ok: true, status: 200, json: async () => payload })
globalThis.fetch = async (url, options = {}) => {
  calls.push({ url: String(url), method: options.method || 'GET', body: options.body })
  if (String(url).includes('/rows/query')) return jsonResponse({ items: [], total: 0, page: 1, page_size: 25, pages: 0 })
  if (String(url).includes('/imports/preview')) return jsonResponse({ items: [] })
  return jsonResponse({})
}
const query = {
  page: 2, page_size: 50, search: 'alpha', filters: [{ column: 'spud', operator: 'between', value: '2016-01-01', value2: '2016-12-31' }],
  filter_logic: 'AND', sorts: [{ column: 'spud', direction: 'desc' }], include_deleted: false,
}
await queryRows('ds-1', query)
const queryCall = calls.find(item => item.url.includes('/datasets/ds-1/rows/query'))
check('row queries are server-side POSTs to the dataset query endpoint',
  Boolean(queryCall) && queryCall.method === 'POST')
check('the whole view — page, filters, sorts — travels with the query',
  Boolean(queryCall) && JSON.stringify(query) === JSON.stringify(JSON.parse(queryCall.body)))
const path = exportPath('ds-1', 'csv', query)
check('the export link re-reads the same view through ?q=',
  path.startsWith('/custom-data/datasets/ds-1/export/csv?q=')
  && JSON.stringify(query) === JSON.stringify(JSON.parse(decodeURIComponent(path.split('?q=')[1]))))

calls.length = 0
const file = new w.File(['well,npt\nW-1,12'], 'history.csv', { type: 'text/csv' })
await previewImport('ds-1', file, { mapping: { well: 'well_code', npt: 'npt_hours' }, dateOrder: 'iso' })
const previewCall = calls.find(item => item.url.includes('/imports/preview'))
check('the preview uploads the file under the field the API names', Boolean(previewCall)
  && previewCall.body instanceof FormData && previewCall.body.get('file') instanceof w.File)
check('the reviewed mapping travels with the preview',
  Boolean(previewCall) && previewCall.body.get('mapping') === '{"well":"well_code","npt":"npt_hours"}')
check('the date order travels with the preview',
  Boolean(previewCall) && previewCall.body.get('date_order') === 'iso')

// ---------------------------------------------------------------------------
// 3. The designer: keys freeze with the rows, links never promise a well.
// ---------------------------------------------------------------------------
const { FilterBuilder } = await import('../../frontend/src/components/custom-data/FilterBuilder')
const { ImportMapping } = await import('../../frontend/src/components/custom-data/ImportMapping')
const { EntityIndex } = await import('../../frontend/src/components/custom-data/EntityIndex')
const { AuthProvider } = await import('../../frontend/src/context/AuthContext')

const doc = w.document
const cache = createCache({ key: 'custom-data-check', container: doc.head })
const roots = []
const mount = async (node, { theme = 'light', auth = false } = {}) => {
  // One screen at a time: the next assertion reads the whole body, so the
  // previous tree has to be gone before the next one lands.
  for (const previous of roots) {
    try { await act(async () => previous.root.unmount()) } catch { /* already gone */ }
    previous.host.remove()
  }
  roots.length = 0
  const host = doc.createElement('div')
  doc.body.appendChild(host)
  const root = createRootLike(host)
  roots.push({ root, host })
  const tree = <CacheProvider value={cache}><ThemeProvider theme={buildTheme(theme)}><CssBaseline/>
    {auth ? <AuthProvider>{node}</AuthProvider> : node}</ThemeProvider></CacheProvider>
  await act(async () => { root.render(tree) })
  await act(async () => { await new Promise(resolve => setTimeout(resolve, 40)) })
  return host
}
// createRoot is imported lazily so the jsdom globals above exist first.
const { createRoot } = await import('react-dom/client')
const createRootLike = host => createRoot(host)

const editableColumn = { ...source, id: 'col-1', position: 0 }
const nptColumn = {
  id: 'col-2', position: 1, key: 'npt_hours', label: 'NPT hours', data_type: 'number',
  required: false, is_key: false, options: '', decimals: 1, prefix: '', suffix: '', width: 120,
  default_visible: true, filterable: true, sortable: true, agg_hint: 'sum', link_target: '', help_text: '',
}
const labelInput = (host, labelText) => {
  const label = Array.from(host.querySelectorAll('label')).find(item => item.textContent === labelText)
  return label ? doc.getElementById(label.htmlFor) : null
}
// A Select is a div, not an input: MUI marks it with aria-disabled and the
// Mui-disabled class instead of a disabled property.
const isDisabled = element => Boolean(element)
  && (element.disabled === true || element.getAttribute('aria-disabled') === 'true'
    || element.classList.contains('Mui-disabled'))

// 3a. Editable schema: key and type are ordinary controls.
let held = [editableColumn, nptColumn]
const hostLight = await mount(<ColumnBuilder columns={held} frozen={false} onChange={next => { held = next }}/>, { theme: 'light' })
check('an editable dataset lets the key be typed', isDisabled(labelInput(hostLight, 'Key')) === false)
check('an editable dataset lets the type be chosen', isDisabled(labelInput(hostLight, 'Type')) === false)
check('the add-column control is present', Array.from(hostLight.querySelectorAll('button')).some(button => (button.textContent || '').includes('Add column')))

// 3b. Frozen schema: keys and types lock once rows exist.
held = [editableColumn, nptColumn]
const hostFrozen = await mount(<ColumnBuilder columns={held} frozen onChange={next => { held = next }}/>, { theme: 'light' })
const frozenKey = labelInput(hostFrozen, 'Key')
check('a dataset with rows locks the key field', isDisabled(frozenKey) === true)
check('the lock explains itself instead of just going dead',
  (frozenKey?.closest('.MuiFormControl-root')?.textContent || '').includes('Locked while rows exist'))
check('a dataset with rows locks the data type', isDisabled(labelInput(hostFrozen, 'Type')) === true)
held = [editableColumn]
const hostSolo = await mount(<ColumnBuilder columns={held} frozen onChange={() => {}}/>, { theme: 'light' })
const soloRemove = Array.from(hostSolo.querySelectorAll('button')).find(button => button.getAttribute('aria-label') === 'Remove column')
check('the only column of a frozen dataset cannot be removed', soloRemove?.disabled === true)

// 3c. Designer rules: duplicate keys and bad keys refuse to look valid.
held = [{ ...editableColumn, id: 'a' }, { ...nptColumn, id: 'b', key: 'spud', is_key: false }]
await mount(<ColumnBuilder columns={held} frozen={false} onChange={() => {}}/>, { theme: 'light' })
check('a duplicate key is called out on the page',
  (doc.body.textContent || '').includes('Duplicate column key'))
held = [{ ...editableColumn, id: 'a', key: 'Spud Date' }]
await mount(<ColumnBuilder columns={held} frozen={false} onChange={() => {}}/>, { theme: 'light' })
check('a key that is not lowercase_snake_case is called out',
  (doc.body.textContent || '').includes('Keys must start with a lowercase letter'))

// 3d. Link columns say what matching will and will not do.
held = [{ ...editableColumn, id: 'a', link_target: 'wells' }]
await mount(<ColumnBuilder columns={held} frozen={false} onChange={() => {}}/>, { theme: 'light' })
check('a link column states that matching never creates a well',
  (doc.body.textContent || '').includes('never creates one'))

// ---------------------------------------------------------------------------
// 4. The import mapping: headers point at columns, problems arrive first.
// ---------------------------------------------------------------------------
const columns = [editableColumn, nptColumn]
const preview = {
  file_name: 'history.csv', file_size: 12, file_sha256: 'abc', headers: ['Well', 'NPT hours'],
  mapping: { Well: 'spud', 'NPT hours': 'npt_hours' },
  total_rows: 10, valid_rows: 8, error_rows: 2, duplicate_rows: 0,
  errors: [{ row: 3, column: 'npt_hours', label: 'NPT hours', value: 'twelve', problem: 'must be a number' }],
  sample: [{ row: 1, values: { spud: '2016-03-14', npt_hours: 12 } }],
  date_order: 'dmy', same_file_warning: '',
}
const mappingProps = {
  preview, columns, mapping: preview.mapping, dateOrder: 'dmy', mode: 'append', errorPolicy: 'skip',
  hasKey: true, hasRows: false, onMapping: () => {}, onDateOrder: () => {}, onMode: () => {}, onErrorPolicy: () => {},
}
const hostMap = await mount(<ImportMapping {...mappingProps}/>, { theme: 'light' })
let text = doc.body.textContent || ''
check('the preview counts the valid rows and the problem rows',
  text.includes('8 valid rows') && text.includes('2 rows with problems'))
check('the problem itself is shown with its row, value and reason',
  text.includes('must be a number') && text.includes('twelve'))
check('the sample shows what will be written', text.includes('14 Mar 2016'))
check('the file date order is chosen from an explicit list', text.includes('Day / Month / Year'))
check('the policy says skipped rows are reported, not silently dropped',
  text.includes('Import valid rows, report the skipped ones'))

const keyless = await mount(<ImportMapping {...mappingProps} hasKey={false}/>, { theme: 'light' })
const modeButton = (host, label) => Array.from(host.querySelectorAll('button')).find(button => (button.textContent || '').trim() === label)
check('without a key column, Update by key cannot be chosen', modeButton(keyless, 'Update by key')?.disabled === true)
check('without a key column, Upsert cannot be chosen', modeButton(keyless, 'Upsert')?.disabled === true)
check('without a key column, Append is still available', modeButton(keyless, 'Append')?.disabled === false)
check('the page says how to get the missing key',
  (doc.body.textContent || '').includes('mark one in the designer first'))
const keyed = await mount(<ImportMapping {...mappingProps} hasKey={true}/>, { theme: 'light' })
check('with a key column, Update by key opens up', modeButton(keyed, 'Update by key')?.disabled === false)

// The same mapping screen must render under the dark theme unchanged.
const hostDark = await mount(<ImportMapping {...mappingProps}/>, { theme: 'dark' })
check('the mapping screen renders in the dark theme too',
  (hostDark.textContent || '').includes('HEADER MAPPING') && (hostDark.textContent || '').includes('must be a number'))

// ---------------------------------------------------------------------------
// 5. The filter builder: only filterable columns, typed operators.
// ---------------------------------------------------------------------------
const spud = { ...editableColumn, id: 'f1', filterable: true }
const internal = { ...nptColumn, id: 'f2', filterable: false }
const filterProps = {
  columns: [spud, internal],
  filters: [{ column: 'spud', operator: 'between', value: '2016-01-01', value2: '2016-12-31' }],
  logic: 'AND', onChange: () => {},
}
const hostFilter = await mount(<FilterBuilder {...filterProps}/>, { theme: 'light' })
text = doc.body.textContent || ''
check('an applied filter shows as a readable chip',
  text.includes('Spud date between 2016-01-01 → 2016-12-31'))
check('the AND / OR choice is on the page',
  text.includes('Match all') && text.includes('Match any'))
const columnSelect = Array.from(hostFilter.querySelectorAll('.MuiSelect-select'))[0]
await act(async () => {
  columnSelect.dispatchEvent(new w.MouseEvent('mousedown', { bubbles: true }))
  columnSelect.dispatchEvent(new w.MouseEvent('mouseup', { bubbles: true }))
  columnSelect.click()
  await new Promise(resolve => setTimeout(resolve, 30))
})
text = doc.body.textContent || ''
check('the column list offers the filterable column', text.includes('Spud date'))
check('a column marked unfilterable stays out of the list', !text.includes('NPT hours'))

// ---------------------------------------------------------------------------
// 6. Link matching: an unmatched value is offered to a person, never created.
// ---------------------------------------------------------------------------
const me = {
  id: 'u1', full_name: 'Check User', email: 'check@example.com', organization_name: 'Check Org',
  is_owner: false, permission_keys: [
    'custom-data:read', 'custom-data:create', 'custom-data:update', 'custom-data:import',
    'custom-data:export', 'custom-data:delete', 'custom-data:restore', 'custom-data:permanent-delete',
  ],
}
const entitiesFixture = (linked = false) => ({
  column: 'well', link_target: 'wells',
  entities: [
    { value: 'W-101', row_count: 2, target_type: 'wells', target_id: linked ? 'well-5' : null,
      target_label: linked ? 'W-101 Main' : '', match_status: linked ? 'manual' : 'unmatched' },
    { value: 'W-102', row_count: 1, target_type: 'wells', target_id: 'well-9',
      target_label: 'Alpha', match_status: 'auto' },
  ],
  matched: linked ? 2 : 1, ambiguous: 0, unmatched: linked ? 0 : 1,
})
const putCalls = []
globalThis.fetch = async (url, options = {}) => {
  const target = String(url)
  calls.push({ url: target, method: options.method || 'GET', body: options.body })
  if (target.includes('/auth/refresh')) return jsonResponse({ access_token: 'check' })
  if (target.includes('/auth/me')) return jsonResponse(me)
  if (target.includes('/rows/') && target.endsWith('/target')) {
    putCalls.push({ url: target, payload: JSON.parse(options.body) })
    return jsonResponse(entitiesFixture(true))
  }
  if (target.includes('/entities')) return jsonResponse(entitiesFixture(putCalls.length > 0))
  if (target.includes('/rows/query')) {
    return jsonResponse({
      items: [{ id: 'row-7', row_no: 7, values: { well: 'W-101' }, links: {}, import_batch_id: null,
        is_deleted: false, created_by: 'u1', updated_by: 'u1', created_at: '2016-04-01T00:00:00Z',
        updated_at: '2016-04-01T00:00:00Z' }],
      total: 1, page: 1, page_size: 1, pages: 1,
    })
  }
  if (target.includes('/rig-well/wells')) {
    return jsonResponse([{ id: 'well-5', well_name: 'W-101 Main', well_code: 'WH-101' }])
  }
  return jsonResponse({})
}
const linkColumn = { ...editableColumn, id: 'lc', key: 'well', label: 'Well', link_target: 'wells', is_key: false }
const hostEntity = await mount(
  <EntityIndex open datasetId="ds-1" column={linkColumn} onClose={() => {}} onLinked={() => {}}/>,
  { theme: 'light', auth: true },
)
text = doc.body.textContent || ''
check('the index never claims it will create a well',
  text.includes('Nothing here ever creates a well, rig or block'))
check('the index reports how many values are unmatched', text.includes('1 unmatched'))
check('matching can be re-run from the index', text.includes('Re-run matching'))
check('an unmatched value offers a Link action',
  Array.from(doc.querySelectorAll('button')).some(button => (button.textContent || '').trim() === 'Link'))

// The manual link flow: search the workspace's wells, pick one, record the target.
const linkButton = Array.from(doc.querySelectorAll('button')).find(button => (button.textContent || '').trim() === 'Link')
await act(async () => {
  linkButton.dispatchEvent(new w.MouseEvent('click', { bubbles: true }))
  await new Promise(resolve => setTimeout(resolve, 30))
})
const searchField = Array.from(doc.querySelectorAll('input'))
  .find(input => (input.closest('.MuiFormControl-root')?.textContent || '').includes('Search wells'))
check('linking opens a search against the wells this account can read', Boolean(searchField))
await act(async () => {
  const setter = Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype, 'value').set
  setter.call(searchField, 'W-101')
  searchField.dispatchEvent(new w.Event('input', { bubbles: true }))
  await new Promise(resolve => setTimeout(resolve, 320))
})
const candidate = Array.from(doc.querySelectorAll('li, [role="button"], button'))
  .find(element => (element.textContent || '').includes('W-101 Main'))
check('the search shows the well with its code beside the name',
  Boolean(candidate) && (candidate.textContent || '').includes('WH-101'))
await act(async () => {
  candidate.dispatchEvent(new w.MouseEvent('click', { bubbles: true }))
  await new Promise(resolve => setTimeout(resolve, 60))
})
check('choosing a well records the link against the dataset row',
  putCalls.length === 1 && putCalls[0].url.includes('/datasets/ds-1/rows/row-7/target')
  && putCalls[0].payload.target_id === 'well-5' && putCalls[0].payload.column === 'well')
check('the value itself is what gets linked', putCalls[0].payload.value === 'W-101')

const failures = checks.filter(item => !item.passed)
console.log(`Custom-data checks passed: ${checks.length - failures.length}/${checks.length}`)
console.log('  designer rules, frozen keys, mapping validation, filter operators, link matching and both themes hold.')
process.exit(failures.length ? 1 : 0)
