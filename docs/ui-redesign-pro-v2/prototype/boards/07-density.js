/**
 * Artboard 07 — The same register at three densities and two states.
 *
 * This board exists to answer one question during review: *is the densest
 * screen still readable?* It draws one table four ways at the true pixel sizes,
 * side by side, at 100% — not a zoomed crop.
 *
 *   1. Comfortable, 44px rows, 13.5px labels (the default for a keyboard user
 *      working a queue).
 *   2. Compact, 36px rows, 12.5px labels (for scanning a long register), with
 *      the same information, not less.
 *   3. The same compact grid in dark mode.
 *   4. A settled state: nothing loading, nothing empty, the footer naming the
 *      basis of every number on screen.
 */
import { palette, radius, control } from '../lib/tokens.js'
import { box, col, row, text, img, icon } from '../lib/primitives.js'
import { board, button, iconButton, chip } from '../lib/shell.js'
import { dataTable, stackCell, checkCell, money, pagination } from '../lib/table.js'

const COLS = [
  { key: 'well', label: 'Well · rig', width: 176, sortable: true },
  { key: 'date', label: 'Date', width: 92, sortable: true },
  { key: 'line', label: 'Cost line', width: 168, sortable: true },
  { key: 'qty', label: 'Qty', width: 68, align: 'right' },
  { key: 'amount', label: 'Amount', width: 96, align: 'right', sortable: true },
  { key: 'check', label: 'Entry check · AFE', width: 214 },
]

const ROWS = [
  ['Achara South 4MH', 'ACH-S-4MH · Rig 9', '16 Nov', 'MUD-042 · Barite, 4.20 sg', '84 sx', '34,608.00', 'warn', 'Rate 1.4× usual', 'AFE-014'],
  ['Ogini-34', 'OG-34 · Rig 14', '16 Nov', 'DRB-006 · PDC bit 8½"', '1 ea', '62,000.00', 'ok', 'Matches PO-2026-118', 'AFE-021'],
  ['Saka Creek-3', 'SKC-3 · Rig 15', '16 Nov', 'FUL-002 · Diesel, AGO', '4,200 L', '5,544.00', 'warn', 'Rate in USD; sheet NGN', 'AFE-018'],
  ['Achara South 4MH', 'ACH-S-4MH · Rig 9', '16 Nov', 'SRV-118 · Directional drilling', '1 day', '48,500.00', 'ok', 'Day rate locked at award', 'AFE-014'],
  ['Akuoyibo-4', 'AKB-4 · Rig 12', '15 Nov', 'TNG-031 · Liner hanger 9⅝"', '2 set', '36,800.00', 'ok', 'Delivered · GRN 2214', 'AFE-009'],
  ['Enyie SW-7ST', 'ENY-SW-7ST · Rig 5', '15 Nov', 'MUD-051 · OBM, 1.65 sg', '320 bbl', '41,120.00', 'warn', 'Depth outside 12¼" section', 'AFE-026'],
]

export default function density(mode) {
  const p = palette(mode)

  const grid = ({ dense, height, cols = COLS, rows = ROWS, scale = 1 }) => dataTable(p, {
    selectable: false, dense, rowHeight: height,
    columns: cols.map(c => ({ ...c, width: Math.round(c.width * scale) })),
    rows: rows.map(r => ({
      cells: {
        well: stackCell(p, { title: r[0], sub: r[1] }),
        date: text({ fontSize: dense ? 11.5 : 12, color: p.ink2, display: 'flex', whiteSpace: 'nowrap' }, r[2]),
        line: text({ fontSize: dense ? 11.5 : 12, fontWeight: 600, color: p.ink, display: 'flex', whiteSpace: 'nowrap', overflow: 'hidden' }, r[3]),
        qty: text({ fontSize: 11.5, color: p.ink2, display: 'flex', justifyContent: 'flex-end', width: '100%' }, r[4]),
        amount: money(p, r[5], { size: dense ? 11.5 : 12.5 }),
        check: checkCell(p, { tone: r[6], label: r[7], detail: r[8] }),
      },
    })),
  })

  const panel = (title, spec, child, { width, footer }) => col({ width, flex: 'none', background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
    row({ padding: '9px 12px', borderBottom: `1px solid ${p.line3}`, gap: 8, display: 'flex', alignItems: 'center' },
      text({ fontSize: 12, fontWeight: 650, color: p.ink, flex: 1, display: 'flex', whiteSpace: 'nowrap' }, title),
      text({ fontSize: 10, color: p.ink3, display: 'flex', fontFamily: 'ui-monospace, monospace', whiteSpace: 'nowrap' }, spec)),
    child,
    footer ? row({ padding: '7px 12px', borderTop: `1px solid ${p.line3}`, background: p.bg2, display: 'flex', alignItems: 'center', gap: 8 },
      text({ fontSize: 10, color: p.ink2, display: 'flex', fontVariantNumeric: 'tabular-nums' }, footer)) : null,
  )

  return board(p, {
    navActive: 'daily',
    crumbs: [{ label: 'WellSenseIQ' }, { label: 'Design system' }, { label: 'Density', here: true }],
    header: {
      eyebrow: 'Design system / v2 · Instrument',
      eyebrowIcon: 'tableDens',
      title: 'Density',
      lite: '— one register, three settings, no lost information',
      sub: 'The same six lines at 100%, at the two row heights the product ships, in both themes. Compact removes air, never a column, a check or a footnote.',
      actions: [button(p, { label: 'Comfortable', iconName: 'tableDens' }), button(p, { label: 'Compact', iconName: 'rows' })],
    },
    scope: {
      label: 'Rules',
      chips: [{ value: 'row 44 / 36' }, { value: 'head 36' }, { value: 'label 13.5 min' }, { value: 'tap 44' }],
      right: 'measured at 100% · no page-level horizontal scroll',
    },
    status: { left: 'Query 1,432 rows → 25 returned', right: 'server 42 ms · render 12 ms' },
    height: 1010,
    content: [
      row({ gap: 12, display: 'flex', alignItems: 'flex-start', flex: 1, minHeight: 0 },
        col({ flex: 1, minWidth: 0, gap: 12, display: 'flex' },
          panel('Comfortable', 'row 44 · 13.5', grid({ dense: false, height: 44 }), {
            width: '100%', footer: 'Totals for this page · $486,932.45 · filtered set $31,204,881.60 · counted 14:32',
          }),
          panel('Compact', 'row 36 · 12.5', grid({ dense: true, height: 36, rows: ROWS.slice(0, 5) }), {
            width: '100%', footer: 'Same columns, same checks — 36px rows, not fewer facts.',
          }),
          row({ gap: 12, display: 'flex' },
            ...[['Rows', '44 comfortable · 36 compact', 'The user’s choice, remembered per browser.'],
              ['Text floor', '11.5 px anything read', '13.5 for labels read while working.'],
              ['Targets', '24 pointer · 44 touch', 'WCAG 2.5.8 AA, iX size-70/80.']].map(([k, v, d]) =>
              col({ flex: 1, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, padding: '9px 11px', gap: 2, display: 'flex' },
                text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.1, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, k),
                text({ fontSize: 12, fontWeight: 600, color: p.ink, display: 'flex' }, v),
                text({ fontSize: 10.5, color: p.ink3, display: 'flex', lineHeight: 1.4 }, d))))),
        col({ width: 512, flex: 'none', gap: 12, display: 'flex' },
          panel('Narrow column', 'row 36 · 512px',
            grid({ dense: true, height: 36, cols: [COLS[0], COLS[4], COLS[5]], rows: ROWS.slice(0, 6), scale: 1.06 }), {
            width: '100%', footer: 'Three columns floor. Below 512px the grid scrolls inside its frame.',
          })),
      ),
    ],
  })
}

export const height = 1010
