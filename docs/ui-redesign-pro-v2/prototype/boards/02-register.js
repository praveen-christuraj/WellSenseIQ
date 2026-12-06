/**
 * Artboard 02 — Daily cost register (the list surface).
 *
 * The claim this board argues: a register is **not a page that fetches things**.
 * It opens as a query builder with a count already in hand, and only then asks
 * for a page of rows. Three things on this screen make that visible:
 *
 *  1. The left query rail (264px) — saved views, date range, rig/well scope,
 *     conditions. It is the same rail pattern as Fiori's `side-nav` inside a
 *     `dynamic-page`: navigation on the left, subject on the right.
 *  2. A toolbar that states "25 of 1,432 · server-counted" before the grid
 *     paints, and a footer that names the page total *and* the filtered total,
 *     because a total without its basis is how people reconcile to a wrong number.
 *  3. A selection bar that appears in place of the toolbar when rows are
 *     checked — the actions (approve, re-price, export) belong to the selection,
 *     not to the page.
 */
import { palette, type, radius, control } from '../lib/tokens.js'
import { box, col, row, text, img, icon } from '../lib/primitives.js'
import { board, button, iconButton, chip } from '../lib/shell.js'
import { dataTable, toolbar, pagination, stackCell, checkCell, money, field, select, segmented, caution } from '../lib/table.js'

/* Column widths are fixed, not `flex`, so the eye can learn the grid: 1,056px
 * of data at 1600 viewport. The AFE reference rides inside the cost-line cell
 * rather than taking a column of its own — it is scope for that line, not a
 * separate fact. `OPEN` is 40px: row click already opens the line, and the icon
 * exists so keyboard users get a real focusable target. */
const COLUMNS = [
  { key: 'well', label: 'Well · rig', width: 196, sortable: true },
  { key: 'date', label: 'Date', width: 96, sortable: true },
  { key: 'line', label: 'Cost line', width: 186, sortable: true },
  { key: 'qty', label: 'Qty', width: 74, align: 'right' },
  { key: 'rate', label: 'Rate', width: 84, align: 'right' },
  { key: 'amount', label: 'Amount', width: 100, align: 'right', sortable: true },
  { key: 'check', label: 'Entry check · AFE', width: 240 },
]

const ROWS = [
  { selected: true, well: ['Achara South 4MH', 'ACH-S-4MH · Rig 9'], date: '16 Nov 2026', line: ['MUD-042', 'Barite, 4.20 sg'], qty: '84 sx', rate: '412.00', amount: '34,608.00', afe: 'AFE-014', check: ['warn', 'Rate 1.4× usual for barite', 'AFE-014 · compare PO-2026-021'] },
  { selected: true, well: ['Ogini-34', 'OG-34 · Rig 14'], date: '16 Nov 2026', line: ['DRB-006', 'PDC bit 8½", 6-blade'], qty: '1 ea', rate: '62,000.00', amount: '62,000.00', afe: 'AFE-021', check: ['ok', 'Matches PO-2026-118', 'AFE-021 · three-way match'] },
  { selected: true, well: ['Saka Creek-3', 'SKC-3 · Rig 15'], date: '16 Nov 2026', line: ['FUL-002', 'Diesel, AGO'], qty: '4,200 L', rate: '1.32', amount: '5,544.00', afe: 'AFE-018', check: ['warn', 'Rate in USD; sheet is NGN', 'AFE-018 · confirm FX basis'] },
  { well: ['Achara South 4MH', 'ACH-S-4MH · Rig 9'], date: '16 Nov 2026', line: ['SRV-118', 'Directional drilling'], qty: '1 day', rate: '48,500.00', amount: '48,500.00', afe: 'AFE-014', check: ['ok', 'Day rate locked at PO award', 'AFE-014 · contract SRV-118-A'] },
  { well: ['Akuoyibo-4', 'AKB-4 · Rig 12'], date: '15 Nov 2026', line: ['TNG-031', 'Liner hanger, 9⅝"'], qty: '2 set', rate: '18,400.00', amount: '36,800.00', afe: 'AFE-009', check: ['ok', 'Delivered 14 Nov · GRN 2214', 'AFE-009 · signed by receiver'] },
  { well: ['Enyie SW-7ST', 'ENY-SW-7ST · Rig 5'], date: '15 Nov 2026', line: ['MUD-051', 'OBM, 1.65 sg'], qty: '320 bbl', rate: '128.50', amount: '41,120.00', afe: 'AFE-026', check: ['warn', 'Depth outside 12¼" section', 'AFE-026 · closed at 3,120 m'] },
  { well: ['Oguali-19', 'OGL-19 · Rig 3'], date: '15 Nov 2026', line: ['SRV-301', 'Cementing, 9⅞"'], qty: '1 job', rate: '58,200.00', amount: '58,200.00', afe: 'AFE-031', check: ['ok', 'Job ticket CT-8891', 'AFE-031 · pump time matches'] },
  { well: ['Saka Creek-3', 'SKC-3 · Rig 15'], date: '14 Nov 2026', line: ['TNG-044', 'Drill pipe, 5"'], qty: '60 jt', rate: '2,150.00', amount: '129,000.00', afe: 'AFE-018', check: ['warn', 'Qty 10× the usual per joint', 'AFE-018 · check joint count'] },
  { well: ['Akata-12', 'AKT-12 · Rig 8'], date: '14 Nov 2026', line: ['SRV-412', 'Wireline logging'], qty: '1 run', rate: '32,400.00', amount: '32,400.00', afe: 'AFE-012', check: ['ok', 'Run 3 · 2,890–3,120 m', 'AFE-012 · matches log header'] },
]

export default function register(mode) {
  const p = palette(mode)
  const header = {
    eyebrow: 'Daily cost / Register',
    eyebrowIcon: 'money',
    title: 'Daily cost register',
    lite: '— 1,432 lines in scope',
    sub: 'Every posted line for the current scope. Rows arrive only after a query: the rail on the left is where the question is asked.',
    actions: [
      button(p, { label: 'New daily sheet', iconName: 'plus', variant: 'primary' }),
      button(p, { label: 'Export', iconName: 'download' }),
      segmented(p, { options: ['Comfortable', 'Compact'], active: 'Comfortable', width: 176 }),
    ],
  }

  const queryRail = col({ width: 268, flex: 'none', display: 'flex', gap: 10 },
    col({ background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
      row({ padding: '9px 12px', borderBottom: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center', gap: 6 },
        img(icon('filter', 14, p.ink2)),
        text({ fontSize: 12.5, fontWeight: 680, color: p.ink, flex: 1, display: 'flex' }, 'Query builder'),
        chip(p, { value: '1,432 matched', removable: false })),
      // saved views
      col({ padding: '8px 8px 4px', gap: 1, display: 'flex' },
        text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.1, textTransform: 'uppercase', color: p.ink3, padding: '2px 6px 5px', display: 'flex' }, 'Saved views'),
        ...[['Q4 review — flagged lines', true], ['My wells, this month', false], ['Period close — unposted', false], ['Over-AFE lines', false]].map(([l, on]) =>
          row({ height: 28, padding: '0 7px', borderRadius: radius.sm, gap: 7, display: 'flex', alignItems: 'center',
            background: on ? p.primarySoft : 'transparent' },
            img(icon(on ? 'flag' : 'pin', 13, on ? p.primary : p.ink3)),
            text({ fontSize: 11.5, fontWeight: on ? 600 : 500, color: on ? p.primary : p.ink2, flex: 1, display: 'flex', whiteSpace: 'nowrap', overflow: 'hidden' }, l),
            on ? img(icon('check', 12, p.primary)) : null)),
        row({ height: 26, padding: '0 7px', gap: 6, display: 'flex', alignItems: 'center' },
          img(icon('plus', 12, p.ink3)),
          text({ fontSize: 11.5, color: p.ink3, display: 'flex' }, 'Save current query…')),
      ),
      box({ height: 1, background: p.line3, margin: '4px 0' }),
      col({ padding: '9px 12px', gap: 8, display: 'flex' },
        text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.1, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, 'Date range'),
        row({ gap: 5, display: 'flex' }, ...['Today', '7 days', 'MTD', 'QTD', 'YTD'].map(l =>
          box({ flex: 1, height: 25, borderRadius: radius.xs, display: 'flex', alignItems: 'center', justifyContent: 'center',
            background: l === 'QTD' ? p.primarySoft : p.bg2, border: `1px solid ${l === 'QTD' ? p.primaryLine : p.line3}` },
            text({ fontSize: 10.5, fontWeight: l === 'QTD' ? 650 : 500, color: l === 'QTD' ? p.primary : p.ink2, display: 'flex' }, l)))),
        row({ gap: 6, display: 'flex' },
          field(p, { label: '', value: '01 Oct 2026', width: 118, height: 30 }),
          field(p, { label: '', value: '31 Dec 2026', width: 118, height: 30 })),
      ),
      box({ height: 1, background: p.line3 }),
      col({ padding: '9px 12px', gap: 7, display: 'flex' },
        text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.1, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, 'Rig & well'),
        select(p, { label: '', value: 'All rigs', width: '100%', }),
        select(p, { label: '', value: 'All wells', width: '100%' }),
        select(p, { label: '', value: 'All cost categories', width: '100%' }),
      ),
      box({ height: 1, background: p.line3 }),
      col({ padding: '9px 12px', gap: 7, display: 'flex' },
        text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.1, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, 'Conditions'),
        row({ height: 26, padding: '0 7px', borderRadius: radius.xs, background: p.bg2, border: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center', gap: 5 },
          text({ fontSize: 10, fontWeight: 700, letterSpacing: 0.5, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, 'Status'),
          text({ fontSize: 11.5, color: p.ink, flex: 1, display: 'flex' }, 'needs review'),
          img(icon('close', 11, p.ink3))),
        row({ height: 26, padding: '0 7px', borderRadius: radius.xs, background: p.bg2, border: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center', gap: 5 },
          text({ fontSize: 10, fontWeight: 700, letterSpacing: 0.5, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, 'Amount'),
          text({ fontSize: 11.5, color: p.ink, flex: 1, display: 'flex' }, 'above 10,000'),
          img(icon('close', 11, p.ink3))),
        row({ height: 24, gap: 5, display: 'flex', alignItems: 'center' },
          img(icon('plus', 11, p.ink3)), text({ fontSize: 11, color: p.ink3, display: 'flex' }, 'Add condition')),
      ),
      row({ padding: '9px 12px 11px', gap: 6, borderTop: `1px solid ${p.line3}`, display: 'flex' },
        button(p, { label: 'Run query', iconName: 'play', variant: 'primary', size: 'md' }),
        iconButton(p, { iconName: 'refresh', size: 32 })),
      row({ padding: '12px 12px', borderTop: `1px solid ${p.line3}`, gap: 7, display: 'flex', alignItems: 'flex-start', background: p.bg2 },
        img(icon('bolt', 12, p.brassInk), { marginTop: 1, flex: 'none' }),
        text({ fontSize: 10.5, color: p.ink2, lineHeight: 1.5, display: 'flex' },
          'Queries run server-side. The table never pulls more than the page you see, and every count above comes from the same call as the rows.')),
    ),
  )

  const grid = col({ flex: 1, minWidth: 0, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
    // selection bar replaces the toolbar while rows are checked
    row({ padding: '7px 12px', gap: 10, background: p.bg2, borderBottom: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center' },
      text({ fontSize: 11.5, fontWeight: 700, color: p.ink, display: 'flex' }, '3 selected'),
      text({ fontSize: 11.5, color: p.ink3, display: 'flex' }, '· $148,840.45'),
      button(p, { label: 'Approve', iconName: 'check', variant: 'soft', size: 'sm' }),
      button(p, { label: 'Re-price', iconName: 'sliders', variant: 'tertiary', size: 'sm' }),
      button(p, { label: 'Export selection', iconName: 'download', variant: 'tertiary', size: 'sm' }),
      box({ flex: 1 }),
      text({ fontSize: 11.5, color: p.ink3, display: 'flex' }, 'Clear selection'),
    ),
    dataTable(p, {
      columns: COLUMNS,
      rows: ROWS.map(r => ({
        selected: r.selected,
        cells: {
          well: stackCell(p, { title: r.well[0], sub: r.well[1] }),
          date: text({ fontSize: 11.5, color: p.ink2, display: 'flex', fontVariantNumeric: 'tabular-nums' }, r.date),
          line: col({ display: 'flex', gap: 1 },
            text({ fontSize: 11.5, fontWeight: 600, color: p.ink, display: 'flex', fontFamily: 'ui-monospace, monospace', letterSpacing: 0.2 }, r.line[0]),
            text({ fontSize: 10.5, color: p.ink3, display: 'flex', whiteSpace: 'nowrap' }, r.line[1])),
          qty: text({ fontSize: 11.5, color: p.ink2, display: 'flex', justifyContent: 'flex-end', width: '100%', fontVariantNumeric: 'tabular-nums' }, r.qty),
          rate: money(p, r.rate, { strong: false }),
          amount: money(p, r.amount),
                check: checkCell(p, { tone: r.check[0], label: r.check[1], detail: r.check[2] }),
        },
      })),
      footer: [
        box({ flex: 1 }),
        text({ fontSize: 11, color: p.ink3, display: 'flex' }, 'Totals for this page (25 lines)'),
          text({ fontSize: 12.5, fontWeight: 700, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, '$486,932.45'),
        text({ fontSize: 11, color: p.ink3, display: 'flex', marginLeft: 10 }, 'Filtered set total: $31,204,881.60'),
      ],
    }),
    pagination(p, {
      rendered: 9, page: 1, pages: 58, size: 25, matched: 1432 }),
  )

  return board(p, {
    navActive: 'daily',
    crumbs: [{ label: 'WellSenseIQ' }, { label: 'Daily cost' }, { label: 'Register', here: true }],
    header,
    scope: {
      label: 'Query',
      chips: [
        { value: 'Q4 2026', tone: 'primary' },
        { value: 'All rigs' },
        { value: 'Status: needs review', tone: 'brass' },
      ],
      right: '1,432 matched · 4 conditions',
    },
    status: { left: 'Query 1,432 rows → 25 returned', right: 'server 42 ms · render 12 ms · page 1 of 58' },
    height: 1120,
    content: [
      row({ gap: 12, display: 'flex', alignItems: 'flex-start', flex: 1, minHeight: 0 },
        queryRail, grid),
    ],
  })
}

