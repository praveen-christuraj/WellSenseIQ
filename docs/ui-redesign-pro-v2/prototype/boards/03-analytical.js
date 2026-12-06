/**
 * Artboard 03 — Well cost analysis (the analytical surface).
 *
 * Three layout moves, all lifted from Fiori's `object-page` + `dynamic-page`:
 *
 *  · A **header band** that states the object, its status, its four facts and
 *    its one action — everything else on the page is subordinate to it.
 *  · A **facet bar** (Fiori `facet` / iX `category-filter`) above the analysis,
 *    because an analyst changes the cut more often than the chart.
 *  · An **insight column** on the right, where every statement carries its
 *    evidence and the number it is worth. Analytics that do not end in a figure
 *    and a next step are decoration.
 *
 * The variance waterfall is drawn from primitives so its labels stay selectable
 * text in the render; the only image on the page is the sparkline geometry.
 */
import { palette, type, radius, control } from '../lib/tokens.js'
import { box, col, row, text, img, icon, spark, bar } from '../lib/primitives.js'
import { board, button, iconButton, chip } from '../lib/shell.js'
import { dataTable, stackCell, checkCell, money, segmented, caution } from '../lib/table.js'

/* Variance by category — geometry below in the board body. */

/* Variance by category, drawn on a centre axis: over plan extends right in
 * brass, under plan extends left in petrol, and the axis itself is the zero the
 * reader compares against. A waterfall was tried first and rejected — on a
 * 27.4M scale a 0.6M movement is 3px, which is a chart that lies about
 * magnitude. The two endpoint totals sit in a footer sentence instead.
 *
 * Colour follows PLAN.md §3: petrol = under plan, brass = over plan (measured,
 * not yet an error). Nothing here is red, because nothing here is a failure. */
const VARIANCE = [
  { label: 'Mud & chemicals', value: 1.40, over: true, note: '+1.40M' },
  { label: 'Drilling & bits', value: 0.60, over: true, note: '+0.60M' },
  { label: 'Fuel & logistics', value: 0.30, over: true, note: '+0.30M' },
  { label: 'LIH', value: 0.10, over: true, note: '+0.10M' },
  { label: 'Services', value: -0.50, over: false, note: '−0.50M' },
  { label: 'Other / accruals', value: -0.50, over: false, note: '−0.50M' },
  { label: 'Tangibles', value: -0.21, over: false, note: '−0.21M' },
]

export default function analytical(mode) {
  const p = palette(mode)
  const under = p.primary, over = p.brassFill, total = p.mode === 'dark' ? '#DDE7EC' : '#0C1820'

  const PLOT_W = 380      // px per side of the zero axis
  const MAXV = 1.6        // $M that fills one side
  const varianceBars = VARIANCE.map(v => {
    const w = Math.max(4, Math.round((Math.abs(v.value) / MAXV) * PLOT_W))
    return row({ display: 'flex', alignItems: 'center', height: 27, gap: 10 },
      text({ width: 132, fontSize: 11.5, color: p.ink2, display: 'flex', justifyContent: 'flex-end', textAlign: 'right', whiteSpace: 'nowrap' }, v.label),
      row({ width: PLOT_W * 2, display: 'flex', alignItems: 'center', position: 'relative', height: 27 },
        box({ position: 'absolute', left: PLOT_W, top: 0, bottom: 0, width: 1, background: p.line2 }),
        v.over
          ? box({ position: 'absolute', left: PLOT_W + 1, top: 7, height: 13, width: w, borderRadius: '0 3px 3px 0', background: over })
          : box({ position: 'absolute', left: PLOT_W - w, top: 7, height: 13, width: w, borderRadius: '3px 0 0 3px', background: under }),
      ),
      text({ width: 74, fontSize: 11.5, fontWeight: 650, color: v.over ? p.brassInk : p.primary, display: 'flex', fontVariantNumeric: 'tabular-nums' }, v.note),
    )
  })

  const header = {
    eyebrow: 'Cost analysis / Achara South 4MH',
    eyebrowIcon: 'chart',
    title: 'Achara South 4MH',
    lite: '— 9.2% over approved, 64% spent',
    sub: 'Rig 9 · Achara field · drilling · spudded 04 Aug 2026 · current section 12¼" at 3,120 m MD',
    actions: [
      chip(p, { value: 'At risk', tone: 'danger', removable: false }),
      button(p, { label: 'Compare wells', iconName: 'split' }),
      button(p, { label: 'Export analysis', iconName: 'download', variant: 'primary' }),
    ],
    tabs: [
      ['Variance', true], ['By cost line', false], ['By day', false], ['Against plan', false], ['Documents', false],
    ].map(([l, on]) => text({
      fontSize: 12, fontWeight: on ? 650 : 500, color: on ? p.ink : p.ink2, display: 'flex', whiteSpace: 'nowrap',
      padding: '0 10px 8px', borderBottom: `2.5px solid ${on ? p.primary : 'transparent'}`,
    }, l)),
  }

  /* Five facts, in the order a cost controller reconciles them. The band is a
   * Fiori `object-page` header: the object, its state, its arithmetic. */
  const facts = row({ gap: 0, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
    ...[['Approved AFE', '$42.8M', 'revision 3 · approved 12 Sep', 'ink'],
      ['Committed', '$31.6M', '74% of approved', 'ink'],
      ['Actual to date', '$27.4M', '64% of approved', 'ok'],
      ['Variance to plan', '+$1.24M', 'over, on 5 of 9 lines', 'danger'],
      ['Projected at TD', '$46.1M', '+7.7% against AFE', 'warn']].map(([l, v, sub, tone], i) =>
      col({ flex: 1, padding: '10px 14px', gap: 2, borderLeft: i ? `1px solid ${p.line3}` : 'none', display: 'flex' },
        text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.1, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, l),
        text({ fontSize: 21, fontWeight: 700, letterSpacing: '-0.6px', display: 'flex', fontVariantNumeric: 'tabular-nums',
          color: tone === 'danger' ? p.danger : tone === 'warn' ? p.warn : tone === 'ok' ? p.ok : p.ink }, v),
        text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, sub))),
  )

  const waterfallCard = col({ flex: 1, minWidth: 0, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
    row({ padding: '10px 14px', borderBottom: `1px solid ${p.line3}`, gap: 8, display: 'flex', alignItems: 'center' },
      img(icon('chart', 15, p.ink2)),
      col({ gap: 1, flex: 1, display: 'flex' },
        text({ fontSize: 12.5, fontWeight: 680, color: p.ink, display: 'flex' }, 'Where the variance came from'),
        text({ fontSize: 11, color: p.ink3, display: 'flex' }, 'Actual minus plan to date, by category, $M')),
      chip(p, { value: '5 of 9 over', tone: 'brass', removable: false }),
      segmented(p, { options: ['$', '%', 'per m'], active: '$', width: 132, height: 26 })),
    col({ padding: '12px 16px 2px', display: 'flex', gap: 1, flex: 1 },
      row({ display: 'flex', alignItems: 'center', height: 18, gap: 10, marginBottom: 3 },
        text({ width: 132, display: 'flex' }),
        row({ width: PLOT_W * 2, display: 'flex', justifyContent: 'space-between' },
          text({ fontSize: 9.5, fontWeight: 700, letterSpacing: 0.7, textTransform: 'uppercase', color: p.primary, display: 'flex' }, '◀ Under plan'),
          text({ fontSize: 9.5, fontWeight: 700, letterSpacing: 0.7, textTransform: 'uppercase', color: p.brassInk, display: 'flex' }, 'Over plan ▶')),
        text({ width: 74, display: 'flex' })),
      ...varianceBars,
      row({ display: 'flex', alignItems: 'center', height: 16, gap: 10 },
        text({ width: 132, display: 'flex' }),
        row({ width: PLOT_W * 2, display: 'flex', justifyContent: 'center' },
          text({ fontSize: 9.5, color: p.ink3, display: 'flex' }, '$0 · plan to date')),
        text({ width: 74, display: 'flex' })),
    ),
    row({ padding: '8px 14px 10px', gap: 9, borderTop: `1px solid ${p.line4}`, display: 'flex', alignItems: 'center', background: p.bg2 },
      text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, 'Plan to date'),
      text({ fontSize: 12, fontWeight: 650, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, '$26.2M'),
      img(icon('arrowR', 12, p.ink3)),
      text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, 'Actual'),
      text({ fontSize: 12, fontWeight: 650, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, '$27.4M'),
      img(icon('arrowR', 12, p.ink3)),
      text({ fontSize: 12, fontWeight: 700, color: p.danger, display: 'flex', fontVariantNumeric: 'tabular-nums' }, '+$1.24M'),
      box({ flex: 1 }),
      text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, 'Movements sum to the variance · FX at posting date'),
    ),
  )

  // ---- insight column
  const insights = col({ width: 336, flex: 'none', background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
    row({ padding: '10px 13px', borderBottom: `1px solid ${p.line3}`, gap: 7, display: 'flex', alignItems: 'center' },
      img(icon('spark', 14, p.primary)),
      text({ fontSize: 12.5, fontWeight: 680, color: p.ink, flex: 1, display: 'flex' }, 'What this means'),
      chip(p, { value: '3 findings', removable: false })),
    ...[
      { tone: 'danger', title: 'Mud chemistry is the largest overrun', body: 'Barite and OBM moved 11% above the AFE basis from 02 Nov; 9 of 12 loads came off a revised vendor sheet.', value: '+$1.62M', link: 'Open 9 lines' },
      { tone: 'warn', title: 'Drilling is running 1.4 days ahead', body: 'Section 12¼" has taken 6.4 days against a 5.0-day plan — $0.68M at the current rig day rate.', value: '+$0.68M', link: 'Open the timeline' },
      { tone: 'info', title: 'Projected at TD: $46.1M', body: 'A 7.7% overrun if the remaining sections behave like this one — above the 5% threshold that needs an AFE supplement.', value: 'AFE +$3.3M', link: 'Start a supplement' },
    ].map(f => {
      const c = { danger: p.danger, warn: p.warn, ok: p.ok, info: p.info }[f.tone]
      return col({ padding: '10px 13px 11px', gap: 3, borderTop: `1px solid ${p.line4}`, borderLeft: `3px solid ${c}`, display: 'flex' },
        row({ gap: 6, display: 'flex', alignItems: 'flex-start' },
          text({ fontSize: 12, fontWeight: 650, color: p.ink, flex: 1, lineHeight: 1.35, display: 'flex' }, f.title),
          text({ fontSize: 12, fontWeight: 700, color: c, display: 'flex', fontVariantNumeric: 'tabular-nums', flex: 'none' }, f.value)),
        text({ fontSize: 11, color: p.ink2, lineHeight: 1.5, display: 'flex' }, f.body),
        row({ gap: 4, marginTop: 2, display: 'flex', alignItems: 'center' },
          text({ fontSize: 11, fontWeight: 600, color: p.primary, display: 'flex' }, f.link),
          img(icon('arrowR', 11, p.primary))),
      )
    }),
    row({ padding: '9px 13px', gap: 6, borderTop: `1px solid ${p.line3}`, background: p.bg2, display: 'flex', alignItems: 'center' },
      img(icon('shield', 12, p.ink3)),
      text({ fontSize: 10.5, color: p.ink3, display: 'flex', flex: 1, lineHeight: 1.4 },
        'Figures are computed by the server for this scope. Nothing here is generated prose.')),
  )

  // ---- detail table
  const DETAIL_COLS = [
    { key: 'line', label: 'Cost line', width: 214, sortable: true },
    { key: 'cat', label: 'Category', width: 132 },
    { key: 'plan', label: 'Plan', width: 96, align: 'right' },
    { key: 'actual', label: 'Actual', width: 100, align: 'right', sortable: true },
    { key: 'var', label: 'Variance', width: 92, align: 'right' },
    { key: 'pct', label: 'vs plan', width: 78, align: 'right' },
    { key: 'check', label: 'Reading', width: 236 },
  ]
  const DETAIL = [
    ['MUD-042 · Barite, 4.20 sg', 'Mud & chemicals', '1,204,000', '1,836,400', '+632,400', '+52.5%', 'warn', 'Priced off revised vendor sheet', '9 loads · 2 disputed'],
    ['MUD-051 · OBM, 1.65 sg', 'Mud & chemicals', '3,120,000', '4,108,900', '+988,900', '+31.7%', 'danger', 'Above AFE basis from 02 Nov', '12 loads · unreviewed'],
    ['SRV-118 · Directional drilling', 'Services', '4,850,000', '4,317,300', '−532,700', '−11.0%', 'ok', 'Rig day rate held at award', '6.4 days billed'],
    ['DRB-006 · PDC bit 8½"', 'Drilling & bits', '1,940,000', '2,318,000', '+378,000', '+19.5%', 'warn', 'Two runs replaced early', '3 bits · 1 rebuild'],
    ['TNG-031 · Liner hanger 9⅝"', 'Tangibles', '738,000', '527,600', '−210,400', '−28.5%', 'ok', 'Re-negotiated at award', '2 sets · GRN 2214'],
    ['FUL-002 · Diesel, AGO', 'Fuel', '2,205,000', '2,912,400', '+707,400', '+32.1%', 'danger', 'Consumption 0.9 L/m above plan', '4,200 L on 16 Nov'],
  ]

  const detailCard = col({ height: 344, minWidth: 0, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
    row({ padding: '10px 13px', borderBottom: `1px solid ${p.line3}`, gap: 8, display: 'flex', alignItems: 'center' },
      img(icon('tableDens', 15, p.ink2)),
      text({ fontSize: 12.5, fontWeight: 680, color: p.ink, flex: 1, display: 'flex' }, 'Cost lines driving the variance'),
      text({ fontSize: 11, color: p.ink3, display: 'flex' }, '6 of 41 lines · sorted by variance'),
      button(p, { label: 'All 41 lines', iconName: 'arrowR', variant: 'tertiary', size: 'sm' })),
    dataTable(p, {
      selectable: false,
      dense: true,
      columns: DETAIL_COLS,
      rows: DETAIL.map(r => ({
        cells: {
          line: text({ fontSize: 11.5, fontWeight: 600, color: p.ink, display: 'flex', whiteSpace: 'nowrap' }, r[0]),
          cat: text({ fontSize: 11.5, color: p.ink2, display: 'flex' }, r[1]),
          plan: money(p, r[2], { strong: false }),
          actual: money(p, r[3]),
          var: text({ fontSize: 11.5, fontWeight: 650, color: r[4].startsWith('+') ? p.danger : p.ok, display: 'flex', justifyContent: 'flex-end', width: '100%', fontVariantNumeric: 'tabular-nums' }, r[4]),
          pct: text({ fontSize: 11.5, color: r[4].startsWith('+') ? p.danger : p.ok, display: 'flex', justifyContent: 'flex-end', width: '100%', fontVariantNumeric: 'tabular-nums' }, r[5]),
          check: checkCell(p, { tone: r[6], label: r[7], detail: r[8] }),
        },
      })),
    }),
    row({ padding: '8px 13px', borderTop: `1px solid ${p.line3}`, gap: 10, background: p.bg2, display: 'flex', alignItems: 'center' },
      text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, 'Variance = actual − plan, both at the posting FX rate. Positive means over plan.'),
      box({ flex: 1 }),
      text({ fontSize: 10.5, color: p.ink2, display: 'flex', fontVariantNumeric: 'tabular-nums' }, 'Σ variance $1.24M · 41 lines · counted 14:32')),
  )

  return board(p, {
    navActive: 'analysis',
    crumbs: [{ label: 'WellSenseIQ' }, { label: 'Cost control' }, { label: 'Cost analysis' }, { label: 'Achara South 4MH', here: true }],
    header,
    scope: {
      label: 'Facets',
      chips: [
        { value: 'Whole well', tone: 'primary' },
        { value: 'Submitted lines only' },
        { value: 'USD, posting rate' },
      ],
      right: '1,432 lines · 41 cost lines · 9 categories',
    },
    status: { left: 'Query 1,432 rows → 41 aggregates', right: 'server 61 ms · render 14 ms · data as at 16 Nov 2026, 14:32 WAT' },
    height: 1156,
    content: [
      facts,
      row({ gap: 12, display: 'flex', alignItems: 'stretch', height: 348 },
        waterfallCard, insights),
      detailCard,
    ],
  })
}
