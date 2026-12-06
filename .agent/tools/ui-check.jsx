// Design-layer check: renders the real theme and shared dialog/chip components in a DOM and
// asserts the rules the design system promises (focus rings, dialog semantics and naming,
// destructive-action colour, CSS-variable status chips) in light and dark.
//
// It is a contributor tool, not part of the application build: nothing here is imported by the
// app, and jsdom is installed with --no-save, so the app's own dependencies stay unchanged.
//
// Run from frontend/ (writes its bundle inside node_modules, so Node resolves jsdom):
//   npm install --no-save jsdom && NODE_PATH="$PWD/node_modules" ./node_modules/.bin/esbuild \
//     ../.agent/tools/ui-check.jsx --bundle --platform=node --format=esm --jsx=automatic \
//     --outfile=node_modules/.cache/ui-check.mjs --loader:.jsx=jsx --log-level=error \
//     --external:jsdom && node node_modules/.cache/ui-check.mjs
//
// Exits non-zero when a rule fails, so it can gate a UI change.
import { JSDOM } from 'jsdom'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const dom = new JSDOM('<!doctype html><html><head></head><body><div id="root"></div></body></html>', { pretendToBeVisual: true, url: 'http://localhost/' })
const w = dom.window
w.matchMedia = w.matchMedia || (q => ({ matches: false, media: q, onchange: null, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {}, dispatchEvent: () => false }))
for (const key of ['window', 'document', 'navigator', 'HTMLElement', 'Element', 'Node', 'Event', 'getComputedStyle', 'requestAnimationFrame', 'cancelAnimationFrame', 'CSS', 'SVGSVGElement', 'DocumentFragment', 'ShadowRoot', 'MouseEvent', 'KeyboardEvent', 'CustomEvent', 'DOMRect', 'HTMLIFrameElement', 'HTMLInputElement']) {
  Object.defineProperty(globalThis, key, { value: w[key], configurable: true, writable: true })
}
globalThis.IS_REACT_ACT_ENVIRONMENT = true

const { act } = await import('react')
const createCache = (await import('@emotion/cache')).default
const { CacheProvider } = await import('@emotion/react')
const { createRoot } = await import('react-dom/client')
const { ThemeProvider, CssBaseline } = await import('@mui/material')
const { buildTheme } = await import('../../frontend/src/theme')
const { chartPalette, surface, typeScale, radius, control, motion, layout } = await import('../../frontend/src/designSystem')
const { newNdtLine } = await import('../../frontend/src/lib/ndtInspection')
const { parseImportFile } = await import('../../frontend/src/lib/export')
const { subtotalDifference, resolveExchangeRate } = await import('../../frontend/src/lib/invoiceCalculations')
const { formatBusinessDecimal } = await import('../../frontend/src/lib/precision')
const { default: writeXlsxFile } = await import('write-excel-file/node')
const { FormDialog, PanelDialog, Tag, ErrorMessage } = await import('../../frontend/src/components/Common')
const { InteractiveChart } = await import('../../frontend/src/components/ui/InteractiveChart')

const results = []
const check = (label, pass, detail = '') => results.push({ label, pass, detail })

const groupedIntegral = new Intl.NumberFormat().format(9999999999999999n)
const decimalSeparator = new Intl.NumberFormat().formatToParts(0.1).find(part => part.type === 'decimal').value
check('Decimal formatting preserves large ledger values and uses half-up at three places',
  formatBusinessDecimal('9999999999999999.007') === `${groupedIntegral}${decimalSeparator}007`
    && formatBusinessDecimal('-0.0005') === `−0${decimalSeparator}001`)
const inverseRate = rate => resolveExchangeRate('USD', 'NGN', [
  { base_currency: 'USD', quote_currency: 'NGN', is_active: true, rate },
])
check('Invoice payment splits do not suggest a zero inverse rate', inverseRate('2000') === 0.001 && inverseRate('2000.001') === null)

// crypto.randomUUID is unavailable in non-secure HTTP/LAN browser contexts.
// Exercise the exact environment that previously crashed the NDT register.
const cryptoDescriptor = Object.getOwnPropertyDescriptor(globalThis, 'crypto')
Object.defineProperty(globalThis, 'crypto', { value: {}, configurable: true })
const fallbackNdtKeys = [newNdtLine().key, newNdtLine().key]
if (cryptoDescriptor) Object.defineProperty(globalThis, 'crypto', cryptoDescriptor)
else delete globalThis.crypto
check('NDT line keys work without crypto.randomUUID', fallbackNdtKeys.every(Boolean) && new Set(fallbackNdtKeys).size === fallbackNdtKeys.length, fallbackNdtKeys.join(','))

// Exercise a real XLSX zip through the browser parser. read-excel-file 9 wraps
// first-sheet rows in { sheet, data }; older releases returned rows directly.
const workbook = await writeXlsxFile([
  [{ value: 'Vendor Code', type: String }, { value: 'Line Description', type: String }],
  [{ value: 'VEND-001', type: String }, { value: 'First line', type: String }],
  [{ value: 'VEND-001', type: String }, { value: 'Second line', type: String }],
], { buffer: true })
const workbookBuffer = await workbook.toBuffer()
const parsedWorkbook = await parseImportFile({
  name: 'idvs-regression.xlsx', size: workbookBuffer.length,
  arrayBuffer: async () => workbookBuffer.buffer.slice(workbookBuffer.byteOffset, workbookBuffer.byteOffset + workbookBuffer.byteLength),
})
check('XLSX imports normalize sheet objects into header-keyed rows',
  parsedWorkbook.headers.join('|') === 'Vendor Code|Line Description' && parsedWorkbook.rows.length === 2 && parsedWorkbook.rows[1]['Line Description'] === 'Second line',
  JSON.stringify(parsedWorkbook))

// The IDVS screen and the PDF/XLSX exports render one shared sheet model (src/lib/idvsSheet.ts).
const idvsSheetSource = readFileSync('src/lib/idvsSheet.ts', 'utf8')
const invoiceDetailSource = readFileSync('src/pages/InvoiceDetail.tsx', 'utf8')
const idvsSheetViewSource = readFileSync('src/components/invoice/IdvsSheet.tsx', 'utf8')
const invoiceExportSource = readFileSync('src/lib/invoiceExport.ts', 'utf8')
const subtotalWiring = 'subtotalDifference(invoice.invoice_subtotal, invoice.verified_subtotal)'
check('IDVS subtotal variance excludes taxes in the shared sheet used by screen and PDF/XLSX outputs',
  subtotalDifference('100.00', '90.00') === 10 && idvsSheetSource.includes(subtotalWiring)
  && invoiceDetailSource.includes('<IdvsSheet') && idvsSheetViewSource.includes('buildIdvsSheet') && invoiceExportSource.includes('buildIdvsSheet'))

// Render the real shared IDVS model: register-only taxes stay off the sheet, an
// empty Block/Rig/Well prints "Common for All Blocks", and a blank signing row
// separates the sign-off roles from their names.
const { buildIdvsSheet, IDVS_TITLE } = await import('../../frontend/src/lib/idvsSheet')
const { COMMON_SCOPE_LABEL } = await import('../../frontend/src/lib/invoiceProcessing')
const baseInvoice = {
  idvs_number: 'IDVS-2026-00001', idvs_date: '2026-01-03', revision: 0,
  invoice_number: 'INV-001', invoice_date: '2026-01-01', invoice_received_date: '2026-01-03',
  vendor_id: 'v1', vendor_code: 'VEND-01', vendor_name: 'Example Oilfield Services',
  order_id: null, order_number: '', order_type: '',
  block_id: null, block_code: '', block_name: '', block_category: '',
  rig_id: null, rig_code: '', rig_name: '', well_id: null, well_code: '', well_name: '',
  location_id: 'l1', location_name: 'Port Harcourt', field_name: '', phase: 'Drilling', day_count_enabled: false,
  signature_space_mm: 15,
  description_category_id: null, description_category: '', service_description: 'Completion equipment',
  detailed_description: '', concerned_person: '', service_from: null, service_to: null, currency_code: 'USD',
  payment_term_id: null, payment_term_name: '', payment_tenure_days: 30, due_date: '2026-01-31',
  disallowed_amount: '0', advance_amount: '0', invoice_subtotal: '200', verified_subtotal: '180',
  invoice_tax_total: '5', verified_tax_total: '4.5', invoice_total: '205', verified_total: '184.5',
  adjusted_verified_amount: '184.5', net_payable_amount: '182.7', difference_amount: '20.5',
  status: 'draft', display_status: 'draft', is_overdue: false, approval_status: 'not_required',
  submitted_date: null, sent_to_accounts_date: null, epicor_received_date: null, epicor_approved_date: null,
  paid_date: null, payment_reference: '', remarks: '', line_count: 1, attachment_count: 0,
  payment_splits: [], is_deleted: false, deleted_at: null, created_by: 'Ada Okafor', updated_by: 'Ada Okafor',
  created_at: '2026-01-03T00:00:00Z', updated_at: '2026-01-03T00:00:00Z',
  lines: [{ description: 'Packers', invoice_quantity: '2', invoice_days: '1', invoice_unit_price: '100', invoice_total: '200',
    verified_quantity: '2', verified_days: '1', verified_unit_price: '90', verified_total: '180', difference_amount: '20', remarks: '' }],
  taxes: [
    { tax_name: 'VAT', rate_percent: '7.5', direction: 'addition', is_report_visible: true, is_net_payable: true, source: 'common', invoice_amount: '15', verified_amount: '13.5' },
    { tax_name: 'NCDMB Levy', rate_percent: '1', direction: 'deduction', is_report_visible: false, is_net_payable: true, source: 'common', invoice_amount: '2', verified_amount: '1.8' },
    { tax_name: 'Reference only', rate_percent: '2', direction: 'addition', is_report_visible: false, is_net_payable: false, source: 'common', invoice_amount: '4', verified_amount: '3.6' },
  ],
  history: [], attachments: [], signatures: [],
}
const sheet = buildIdvsSheet(baseInvoice)
const rowText = row => row.cells.map(cell => cell.text ?? '').join('|')
const taxRows = sheet.body.filter(row => row.cells.some(cell => /VAT|NCDMB|Reference only/.test(cell.text ?? '')))
check('IDVS sheet prints only report-visible taxes', taxRows.length === 1 && rowText(taxRows[0]).includes('VAT'), rowText(taxRows[0]) || 'none')
check('IDVS sheet reports the common scope when Block, Rig and Well are blank',
  sheet.infoRight.join(' ').includes(`Block: ${COMMON_SCOPE_LABEL}`)
  && sheet.infoRight.join(' ').includes(`Rig: ${COMMON_SCOPE_LABEL}`)
  && sheet.infoRight.join(' ').includes(`Well: ${COMMON_SCOPE_LABEL}`), sheet.infoRight.join(' | '))
const signatureRows = sheet.body.filter(row => row.kind === 'signature')
const signatureLabels = signatureRows.map(rowText)
const signingRows = signatureRows.filter(row => row.heightMm)
check('IDVS sheet leaves a blank signing space between the role row and the names',
  signatureRows.length === 4 && signatureLabels[0].includes('Prepared By')
  && signingRows.length === 1 && signatureRows.indexOf(signingRows[0]) === 1
  && signingRows[0].heightMm === 15 && signatureLabels[2].includes('Ada Okafor')
  && signatureLabels[3] === '|||', signatureLabels.join(' / '))
// A record under digital approval prints a name only for stages that have actually signed.
const digitalSheet = buildIdvsSheet({ ...baseInvoice, approval_status: 'in_progress',
  signatures: [{ role: 'prepared', name: 'Ada Okafor', designation: 'Cost Engineer', status: 'signed' }] })
const digitalNames = digitalSheet.body.filter(row => row.kind === 'signature').map(rowText)
check('IDVS sheet prints names only for digitally signed stages', digitalNames[2].includes('Ada Okafor')
  && (digitalNames[2].match(/Pending/g) ?? []).length === 3, digitalNames[2])
const tightSheet = buildIdvsSheet({ ...baseInvoice, signature_space_mm: 0, block_code: 'OML-01' })
check('IDVS sheet honours a zero signing space and a classified block',
  tightSheet.body.filter(row => row.kind === 'signature').length === 3
  && !tightSheet.body.some(row => row.heightMm)
  && tightSheet.infoRight.join(' ').includes('Block: OML-01'), tightSheet.infoRight.join(' | '))
check('IDVS title stays in one shared model', sheet.title === IDVS_TITLE)

const container = w.document.getElementById('root')
const root = createRoot(container)

for (const mode of ['light', 'dark']) {
  const cache = createCache({ key: 'csscheck', speedy: false }) // text nodes, so the CSS is readable
  await act(async () => {
    root.render(
      <CacheProvider value={cache}>
        <ThemeProvider theme={buildTheme(mode)}>
          <CssBaseline/>
          <Tag tone="warning">Pending</Tag>
          <ErrorMessage message="Row 3 failed"/>
          <FormDialog open danger title="Permanently delete entries?" subtitle="This cannot be undone." onClose={() => {}} onSubmit={() => {}} submitLabel="Permanently delete">
            <p>body</p>
          </FormDialog>
        </ThemeProvider>
      </CacheProvider>
    )
  })
  const doc = w.document
  const dialog = doc.querySelector('[role="dialog"]')
  const labelledBy = dialog?.getAttribute('aria-labelledby')
  const describedBy = dialog?.getAttribute('aria-describedby')
  const titleEl = labelledBy ? doc.getElementById(labelledBy) : null
  const subEl = describedBy ? doc.getElementById(describedBy) : null
  check(`${mode}: dialog exposes aria-labelledby`, Boolean(labelledBy) && Boolean(titleEl), `${labelledBy}`)
  check(`${mode}: accessible name is the title only`, titleEl?.textContent === 'Permanently delete entries?', JSON.stringify(titleEl?.textContent))
  check(`${mode}: aria-describedby points at the subtitle`, subEl?.textContent === 'This cannot be undone.', JSON.stringify(subEl?.textContent))
  const ids = [...doc.querySelectorAll('[id]')].map(e => e.id)
  check(`${mode}: no duplicate ids`, new Set(ids).size === ids.length, ids.join(','))
  const buttons = [...doc.querySelectorAll('[role="dialog"] button')]
  check(`${mode}: Cancel button present`, buttons.some(b => b.textContent === 'Cancel'), buttons.map(b => b.textContent).join('|'))
  const submit = buttons.find(b => b.textContent === 'Permanently delete')
  check(`${mode}: destructive submit uses the error colour`, Boolean(submit?.className.includes('MuiButton-containedError')), submit?.className.split(' ').filter(c => c.startsWith('MuiButton-contained')).join(','))
  check(`${mode}: dialog has no close icon`, doc.querySelectorAll('[role="dialog"] svg[data-testid="CloseIcon"]').length === 0)
  check(`${mode}: no nested heading in the dialog title`, doc.querySelectorAll('[role="dialog"] h2 h1, [role="dialog"] h2 h2, [role="dialog"] h2 h3, [role="dialog"] h2 h4, [role="dialog"] h2 h5, [role="dialog"] h2 h6').length === 0)
  check(`${mode}: dialog title element exists`, doc.querySelectorAll('[role="dialog"] h2').length === 1)
  const css = [...doc.querySelectorAll('style')].map(s => s.textContent).join('\n')
  check(`${mode}: focus ring injected into the document`, css.includes(':focus-visible{outline:2px solid'))
  check(`${mode}: chip colours resolve from CSS variables`, css.includes('var(--wcp-tone-warning-bg)'))
  check(`${mode}: error message announced`, Boolean(doc.querySelector('[role="alert"]')))
  check(`${mode}: dialog footer separated`, Boolean(doc.querySelector('.MuiDialogActions-root')))
}

// PanelDialog: same rules, footer button instead of a submit action.
const cache2 = createCache({ key: 'csscheck2', speedy: false })
await act(async () => {
  root.render(
    <CacheProvider value={cache2}>
      <ThemeProvider theme={buildTheme('light')}>
        <PanelDialog open title="Attachments" onClose={() => {}}>files</PanelDialog>
      </ThemeProvider>
    </CacheProvider>
  )
})
{
  const doc = w.document
  const dialog = doc.querySelector('[role="dialog"]')
  check('panel dialog labelled', Boolean(dialog?.getAttribute('aria-labelledby')))
  check('panel dialog has a close button', [...doc.querySelectorAll('[role="dialog"] button')].some(b => b.textContent === 'Close'))
}

// Render the real shared chart host, not only its source contract, so modular
// ECharts registrations and SVG output are exercised by the UI check.
await act(async () => {
  root.render(<InteractiveChart
    option={{ xAxis: { type: 'category', data: ['A'] }, yAxis: { type: 'value' }, tooltip: {}, series: [{ type: 'bar', data: [1] }] }}
    opts={{ width: 240, height: 160 }}
  />)
  await new Promise(resolve => setTimeout(resolve, 0))
})
check('shared chart host renders an SVG scene', Boolean(w.document.querySelector('[data-chart-renderer="svg"] svg')))

// Layout needs authenticated application context, so these source-level checks
// protect the shared shell without duplicating a mock permission model here.
const layoutSource = readFileSync('src/components/Layout.tsx', 'utf8')
const apiSource = readFileSync('src/lib/api.ts', 'utf8')
const dataTableSource = readFileSync('src/components/DataTable.tsx', 'utf8')
check('shell uses permission-aware side navigation', layoutSource.includes('aria-label="Primary navigation"') && layoutSource.includes('modulesForUser'))
check('desktop navigation can collapse and persists', layoutSource.includes('wcp-nav-expanded') && layoutSource.includes('Collapse navigation'))
check('mobile navigation uses a drawer', layoutSource.includes('<Drawer open={mobileOpen}'))
check('main work area has no fixed width cap', !layoutSource.includes('maxWidth: 1600'))
check('rail groups the work into eight groups, not database silos', ['Command', 'Work', 'Master data', 'Invoices', 'Rigs & wells', 'AFE & cost', 'Daily cost', 'Well operations', 'Reports', 'Workspace'].every(label => layoutSource.includes(label)) && !layoutSource.includes("label: 'Other Managements'") && !layoutSource.includes("label: 'Help & Guide'"))
check('the generic overview is a ⌘K destination, not a rail group', layoutSource.includes("label: 'Home overview', path: '/dashboard'"))
check('failed API actions emit visible feedback', apiSource.includes("CustomEvent('api-error'") && layoutSource.includes('<Snackbar open={!!apiNotice}'))
const dashboardSource = readFileSync('src/pages/BusinessDashboard.tsx', 'utf8')
check('Costing Dashboard scope lives in the URL', dashboardSource.includes('useSearchParams') && dashboardSource.includes('scopeFromParams') && dashboardSource.includes("params.set('all', '1')"))
check('grid popups render outside the application root', dataTableSource.includes("popupParent={typeof document === 'undefined' ? null : document.body}"))
check('register density is a remembered preference with a compact row', dataTableSource.includes("wcp-grid-density") && dataTableSource.includes('gridRowCompact'))
check('an empty register names its state and offers a next step', dataTableSource.includes('DatasetState') && dataTableSource.includes('ResetFiltersAction'))

// Every ECharts surface shares one zoom-aware SVG host. Canvas pointer
// coordinates drift under the app shell's CSS zoom, so a direct renderer import
// is a regression even when the individual chart options look correct.
const sourceFiles = []
const collectSources = directory => {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name)
    if (entry.isDirectory()) collectSources(path)
    else if (/\.tsx?$/.test(entry.name)) sourceFiles.push(path)
  }
}
collectSources('src')
const directEChartsUsers = sourceFiles.filter(path => path !== 'src/components/ui/InteractiveChart.tsx' && readFileSync(path, 'utf8').includes('echarts-for-react'))
const chartHostSource = readFileSync('src/components/ui/InteractiveChart.tsx', 'utf8')
const chartUses = paths => paths.reduce((count, path) => count + (readFileSync(path, 'utf8').match(/<InteractiveChart\b/g)?.length ?? 0), 0)
const operationsCharts = chartUses(sourceFiles.filter(path => path.startsWith('src/pages/operations/')))
const otherCharts = chartUses(sourceFiles.filter(path => !path.startsWith('src/pages/operations/')))
check('all interactive charts use the shared precision host', directEChartsUsers.length === 0 && otherCharts === 35 && operationsCharts === 3, `${otherCharts} existing + ${operationsCharts} Operations charts; direct renderers: ${directEChartsUsers.join(',') || 'none'}`)
check('chart host corrects zoomed pointer mapping with SVG', chartHostSource.includes("renderer: 'svg'") && chartHostSource.includes('transitionDuration: 0'))
for (const mode of ['light', 'dark']) {
  const colours = chartPalette(mode).series
  check(`${mode}: visualization palette has 12 distinct series colours`, colours.length === 12 && new Set(colours).size === colours.length)
}

// ---------------------------------------------------------------------------
// Colour and type contract (docs/ui-redesign/README.md §3)
//
// The palette is measured, not asserted. These checks recompute the WCAG 2.1
// relative-luminance ratio for every text pair the tokens claim and fail the
// build if a future edit lowers one below AA. They also hold the 1:1 type floor,
// the radius/density/motion scales and the absence of a root zoom.
// ---------------------------------------------------------------------------
const normaliseHex = value => {
  if (typeof value !== 'string') return null
  const hex = value.trim().replace(/^#/, '')
  if (/^[0-9a-f]{6}$/i.test(hex)) return `#${hex.toUpperCase()}`
  if (/^[0-9a-f]{3}$/i.test(hex)) return `#${hex.split('').map(c => c + c).join('').toUpperCase()}`
  return null
}
const channel = value => {
  const c = value / 255
  return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
}
const relativeLuminance = hex => {
  const value = normaliseHex(hex)
  if (!value) return null
  return 0.2126 * channel(parseInt(value.slice(1, 3), 16))
    + 0.7152 * channel(parseInt(value.slice(3, 5), 16))
    + 0.0722 * channel(parseInt(value.slice(5, 7), 16))
}
const contrastRatio = (foreground, background) => {
  const a = relativeLuminance(foreground)
  const b = relativeLuminance(background)
  if (a === null || b === null) return null
  const [lighter, darker] = a > b ? [a, b] : [b, a]
  return (lighter + 0.05) / (darker + 0.05)
}

const stylesSource = readFileSync('src/styles.css', 'utf8')
const tokenBlock = mode => {
  if (mode === 'light') return stylesSource.slice(0, stylesSource.indexOf("html[data-theme='dark']"))
  const start = stylesSource.indexOf("html[data-theme='dark']")
  return stylesSource.slice(start, stylesSource.indexOf('#root {', start))
}
const cssToken = (mode, name) => {
  const match = tokenBlock(mode).match(new RegExp(`--${name}:\\s*(#[0-9A-Fa-f]{3,6})\\b`))
  return match ? normaliseHex(match[1]) : null
}

for (const mode of ['light', 'dark']) {
  const s = surface(mode)
  const pairs = [
    ['primary text on paper', s.text, s.paper, 4.5],
    ['primary text on canvas', s.text, s.canvas, 4.5],
    ['secondary text on paper', s.textMuted, s.paper, 4.5],
    ['meta text (ink-3) on paper', s.textDisabled, s.paper, 4.5],
    ['meta text (ink-3) on canvas', s.textDisabled, s.canvas, 4.5],
    ['emphasis ink on paper', s.brassInk, s.paper, 4.5],
    ['emphasis ink on canvas', s.brassInk, s.canvas, 4.5],
    ['secondary text on inset', s.textMuted, s.inset, 4.5],
    ['meta text on inset', s.textDisabled, s.inset, 4.5],
    ['text on the selected row (lavender)', s.text, s.selected, 4.5],
    ['secondary text on the selected row', s.textMuted, s.selected, 4.5],
    ['primary action on paper', s.focus, s.paper, 4.5],
    ['primary action on canvas', s.focus, s.canvas, 3],
    ['rail text on the rail', s.railText, s.rail, 4.5],
    ['rail muted text on the rail', s.railMuted, s.rail, 4.5],
  ]
  for (const [label, fg, bg, minimum] of pairs) {
    const ratio = contrastRatio(fg, bg)
    check(`${mode}: ${label} clears ${minimum}:1`, ratio !== null && ratio >= minimum, ratio === null ? `${fg} / ${bg}` : `${ratio.toFixed(2)}:1`)
  }
  // Indigo is the only action colour: a primary button must be AA as a fill with
  // white (light) or slate ink (dark) on it, and the accent must read as text.
  const primary = buildTheme(mode).palette.primary
  for (const [label, fg, bg, minimum] of [
    ['primary button label on the primary fill', primary.contrastText, primary.main, 4.5],
    ['primary action ink on the accent tint', s.accentForeground, s.accentSurface, 4.5],
  ]) {
    const ratio = contrastRatio(fg, bg)
    check(`${mode}: ${label} clears ${minimum}:1`, ratio !== null && ratio >= minimum, ratio === null ? `${fg} / ${bg}` : `${ratio.toFixed(2)}:1`)
  }
  for (const tone of ['neutral', 'info', 'success', 'warning', 'error']) {
    const fg = cssToken(mode, `wcp-tone-${tone}-fg`)
    const bg = cssToken(mode, `wcp-tone-${tone}-bg`)
    const ratio = contrastRatio(fg, bg)
    check(`${mode}: status ${tone} chip label clears 4.5:1`, ratio !== null && ratio >= 4.5, ratio === null ? `${fg} / ${bg}` : `${ratio.toFixed(2)}:1`)
  }
  for (const [name, pair] of [['info', ['info.main', 'paper']], ['success', ['success.main', 'paper']], ['warning', ['warning.main', 'paper']], ['error', ['error.main', 'paper']]]) {
    const theme = buildTheme(mode)
    const ratio = contrastRatio(theme.palette[pair[0].split('.')[0]].main, s.paper)
    check(`${mode}: semantic ${name} on paper clears 4.5:1`, ratio !== null && ratio >= 4.5, ratio === null ? '' : `${ratio.toFixed(2)}:1`)
  }
}

check('theme draws at 1:1 (no #root density zoom)', !/#root\s*\{[^}]*zoom\s*:/i.test(stylesSource) && !stylesSource.includes('zoom: 0.875'))
check('type floor: caption is 11.5px', typeScale.caption.fontSize >= 11.5, String(typeScale.caption.fontSize))
check('type floor: body text is 13.5px', typeScale.body1.fontSize >= 13.5, String(typeScale.body1.fontSize))
check('page title is 22px at 1:1', typeScale.h1.fontSize === 22, String(typeScale.h1.fontSize))
check('eyebrow is the measured 10.5px label', typeScale.overline.fontSize === 10.5 && Math.abs(typeScale.overline.letterSpacing.replace('px', '') - 1.44) < 0.01, `${typeScale.overline.fontSize}px / ${typeScale.overline.letterSpacing}`)
check('type scale closes at six steps, h2 below h1', typeScale.h2.fontSize === 17 && typeScale.h3.fontSize === 14.5 && new Set([typeScale.h1.fontSize, typeScale.h2.fontSize, typeScale.h3.fontSize, typeScale.body1.fontSize, typeScale.body2.fontSize, typeScale.caption.fontSize, typeScale.overline.fontSize]).size === 7)
check('radius scale is 4 / 6 / 8 / 10 / 12 (one per component kind)', [radius.xs, radius.sm, radius.md, radius.overlay, radius.lg].join('/') === '4/6/8/10/12')
check('grid density is 44 comfortable / 36 compact with a 36 header', control.gridRow === 44 && control.gridRowCompact === 36 && control.gridHeader === 36)
check('shell geometry is 248 / 64 / 56', layout.railExpanded === 248 && layout.railCollapsed === 64 && layout.topBar === 56)
check('motion stops at 260ms and state feedback is 120/170ms', motion.fast === '120ms' && motion.base === '170ms' && motion.enterDuration === '260ms' && motion.slow === '220ms')

let failed = 0
for (const r of results) { if (!r.pass) failed++; console.log(`${r.pass ? 'PASS' : 'FAIL'}  ${r.label}${r.detail ? `  [${r.detail}]` : ''}`) }
console.log(failed === 0 ? `\nALL ${results.length} UI CHECKS PASSED` : `\n${failed} of ${results.length} CHECKS FAILED`)
process.exit(failed ? 1 : 0)
