/**
 * Artboard 01 — Costing dashboard.
 *
 * The evolution of `BusinessDashboard.tsx`, re-framed. What is different from the
 * shipped page and from the previous proposal (`docs/ui-redesign`):
 *
 *  · KPI row: five figures, each with a share bar and a delta. The row is read as
 *    a sentence (approved → committed → spent → at risk → NPT), and each card has
 *    a 3px severity spine only when the figure is an exception. Fiori's
 *    `object-number` + iX `kpi` merged into one component.
 *  · The chart is a control: bars are clickable, the pale band is the approved
 *    estimate, over-plan bars are brass *and* named in a chip. No legend box.
 *  · "Needs attention" is a ranked queue by money at stake, with a severity spine,
 *    a one-line consequence and a right-hand value. This replaces the prose
 *    caution list.
 *  · The heat matrix prints numbers, not colour alone, and every cell drills.
 *  · A 26px status bar names rows-in / rows-rendered / server ms.
 */
import { palette, type, radius, control } from '../lib/tokens.js'
import { box, col, row, text, img, icon, bar, spark, hbarsBlock } from '../lib/primitives.js'
import { board, button, card, iconButton, chip } from '../lib/shell.js'

const MONEY = (v, cur = '$') => `${cur}${v}`

function kpi(p, { label, value, unit, delta, deltaTone, share, shareTone, note, spine }) {
  const toneColor = { ok: p.ok, warn: p.warn, danger: p.danger, neutral: p.primary }[shareTone ?? 'neutral']
  return col({
    flex: 1, minWidth: 0, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md,
    padding: '10px 12px 11px', gap: 0, position: 'relative', overflow: 'hidden', display: 'flex',
  },
    spine ? box({ position: 'absolute', left: 0, top: 10, bottom: 10, width: 3, borderRadius: 2, background: { ok: p.ok, warn: p.warn, danger: p.danger }[spine] }) : null,
    row({ gap: 6, alignItems: 'center', marginBottom: 4 },
      text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.15, textTransform: 'uppercase', color: p.ink3, display: 'flex', flex: 1, whiteSpace: 'nowrap' }, label),
    ),
    row({ alignItems: 'baseline', gap: 4, display: 'flex' },
      text({ fontSize: type.figureXl.size, fontWeight: 700, letterSpacing: '-0.9px', color: p.ink, lineHeight: 1.02, display: 'flex', fontVariantNumeric: 'tabular-nums' }, value),
      unit ? text({ fontSize: 11.5, fontWeight: 600, color: p.ink3, display: 'flex', letterSpacing: 0.2 }, unit) : null,
    ),
    row({ gap: 6, marginTop: 5, display: 'flex', alignItems: 'center' },
      text({ fontSize: 10.5, fontWeight: 650, color: { ok: p.ok, warn: p.warn, danger: p.danger, neutral: p.ink2 }[deltaTone ?? 'neutral'], display: 'flex' }, delta),
      note ? text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, note) : null,
    ),
    share != null ? box({ marginTop: 7, height: 4, width: '100%', backgroundImage: `url("${bar({ width: 260, height: 4, value: share, track: p.track, fill: toneColor }).uri}")`,
      backgroundSize: '100% 4px', backgroundRepeat: 'no-repeat' }) : null,
  )
}

function queueRow(p, { tone, title, detail, value, sub }) {
  const c = { danger: p.danger, warn: p.warn, info: p.info, ok: p.ok }[tone]
  return row({ padding: '9px 12px 9px 10px', gap: 9, borderTop: `1px solid ${p.line4}`, alignItems: 'flex-start', display: 'flex' },
    box({ width: 3, height: 30, borderRadius: 2, background: c, flex: 'none', marginTop: 1 }),
    col({ flex: 1, minWidth: 0, gap: 2 },
      text({ fontSize: 12.5, fontWeight: 600, color: p.ink, display: 'flex', lineHeight: 1.35 }, title),
      text({ fontSize: 11, color: p.ink3, display: 'flex', lineHeight: 1.4 }, detail),
    ),
    col({ alignItems: 'flex-end', gap: 1, flex: 'none' },
      text({ fontSize: 12.5, fontWeight: 680, color: c, fontVariantNumeric: 'tabular-nums', display: 'flex' }, value),
      sub ? text({ fontSize: 10, color: p.ink3, display: 'flex' }, sub) : null,
    ),
  )
}

/* Heat cell: the number is the message, the tint is the second channel. Opacity
 * is derived from the value against the column maximum so a reader can scan a
 * column, and the figure stays legible at every step (>=5:1 either way). */
function heatCell(p, label, t) {
  return box({ flex: 1, height: 26, borderRadius: radius.xs, display: 'flex', alignItems: 'center', justifyContent: 'center',
    border: `1px solid ${p.mode === 'dark' ? 'rgba(95,180,187,0.30)' : 'rgba(15,92,100,0.16)'}`,
    backgroundColor: p.mode === 'dark'
      ? `rgba(95,180,187,${(0.06 + t * 0.34).toFixed(3)})`
      : `rgba(15,92,100,${(0.04 + t * 0.26).toFixed(3)})`,
    fontSize: 11, fontWeight: 650, color: p.ink, fontVariantNumeric: 'tabular-nums' }, label)
}

const HEAT = [
  [['2.4M', 1.00], ['1.9M', 0.79], ['1.2M', 0.50], ['0.6M', 0.25], ['0.4M', 0.17]],
  [['2.0M', 0.83], ['1.1M', 0.46], ['0.8M', 0.33], ['0.3M', 0.13], ['0.2M', 0.09]],
  [['1.7M', 0.71], ['0.9M', 0.38], ['0.6M', 0.25], ['0.2M', 0.09], ['0.1M', 0.05]],
  [['1.1M', 0.46], ['0.6M', 0.25], ['0.4M', 0.17], ['0.1M', 0.05], ['62k', 0.03]],
  [['0.8M', 0.33], ['0.4M', 0.17], ['0.3M', 0.13], ['94k', 0.04], ['41k', 0.02]],
]

export default function dashboard(mode) {
  const p = palette(mode)
  const head = {
    eyebrow: 'Cost control / Portfolio',
    eyebrowIcon: 'gauge',
    title: 'Good morning, Adeola.',
    lite: '4 need you.',
    sub: 'Q4 2026 · 12 active wells across 4 rigs · spend posted to 16 Nov 2026, 14:32 WAT',
    actions: [
      row({ gap: 0, height: control.md, borderRadius: radius.sm, border: `1px solid ${p.line2}`, overflow: 'hidden' },
        ...[['MTD', false], ['QTD', false], ['YTD', true], ['FY 26', false]].map(([l, on]) =>
          box({ padding: '0 10px', height: '100%', display: 'flex', alignItems: 'center', fontSize: 11.5, fontWeight: on ? 650 : 500,
            color: on ? p.ink : p.ink2, background: on ? p.bg4 : p.bg1, borderRight: `1px solid ${p.line2}` }, l))),
      button(p, { label: 'Export', iconName: 'download' }),
      button(p, { label: 'Scope', iconName: 'filter', variant: 'primary' }),
    ],
    tabs: [
      ['Approved vs actual', true], ['Daily cost', false], ['Reconciliation', false], ['Per metre', false], ['Variance', false],
    ].map(([l, on]) => text({
      fontSize: 12, fontWeight: on ? 650 : 500, color: on ? p.ink : p.ink2, display: 'flex', whiteSpace: 'nowrap',
      padding: '0 10px 8px', borderBottom: `2.5px solid ${on ? p.primary : 'transparent'}`,
    }, l)),
  }

  const kpis = row({ gap: 10, display: 'flex' },
    kpi(p, { label: 'Approved AFE', value: '$42.8', unit: 'M', delta: '▲ 2.4%', deltaTone: 'ok', note: 'vs prior quarter', share: 0.86, shareTone: 'neutral' }),
    kpi(p, { label: 'Committed', value: '$31.6', unit: 'M', delta: '▲ 3.1%', deltaTone: 'warn', note: '74% of AFE', share: 0.74, shareTone: 'neutral' }),
    kpi(p, { label: 'Spent to 16 Nov', value: '$27.4', unit: 'M', delta: '▲ 1.8%', deltaTone: 'ok', note: '64% of AFE', share: 0.64, shareTone: 'ok' }),
    kpi(p, { label: 'At risk', value: '3', unit: 'of 12 wells', delta: '▲ 1', deltaTone: 'danger', note: 'since 1 Nov', shareTone: 'danger', spine: 'danger' }),
    kpi(p, { label: 'NPT this month', value: '68', unit: 'hrs', delta: '▲ 22%', deltaTone: 'danger', note: '≈$310k exposure', shareTone: 'warn', spine: 'warn' }),
  )

  const SPEND_ROWS = [
    { label: 'Drilling & bits', value: 7.2, plan: 6.0, note: '$7.2M' },
    { label: 'Mud & chemicals', value: 8.1, plan: 6.4, note: '$8.1M' },
    { label: 'Services — third party', value: 6.4, plan: 6.9, note: '$6.4M' },
    { label: 'Fuel & logistics', value: 3.9, plan: 3.2, note: '$3.9M' },
    { label: 'Tangibles', value: 2.9, plan: 3.1, note: '$2.9M' },
    { label: 'LIH', value: 2.0, plan: 1.8, note: '$2.0M' },
    { label: 'NDT & inspections', value: 1.6, plan: 1.6, note: '$1.6M' },
    { label: 'Other / accruals', value: 1.3, plan: 1.3, note: '$1.3M' },
  ]
  const spend = hbarsBlock(p, {
    rows: SPEND_ROWS, plotWidth: 420, labelWidth: 152, rowH: 27, barH: 13,
    colors: [p.primary],
    planColor: p.mode === 'dark' ? 'rgba(95,180,187,0.15)' : '#E1EDED',
    overColor: p.brassFill, ink: p.ink, ink2: p.ink2,
  })

  const chartCard = card(p, {
    title: 'Spend by cost category', iconName: 'chart',
    sub: 'Bar = actual spend · pale band = approved estimate · ▲ = over plan',
    meta: chip(p, { label: '', value: '5 of 9 over plan', tone: 'brass', removable: false }),
    action: text({ fontSize: 11, color: p.primary, fontWeight: 600, display: 'flex', alignItems: 'center', gap: 4 }, 'Open register', img(icon('arrowR', 12, p.primary))),
    padding: '10px 14px 4px',
    children: col({ gap: 0 },
      ...spend,
      row({ marginTop: 8, gap: 14, display: 'flex', alignItems: 'center', borderTop: `1px solid ${p.line4}`, paddingTop: 8 },
        ...[['Actual spend', p.primary, 'fill'], ['Approved estimate', p.mode === 'dark' ? 'rgba(95,180,187,0.3)' : '#DCE9E9', 'fill'], ['Over estimate', p.brassFill, 'tri']].map(([l, c, kind]) =>
          row({ gap: 5 },
            kind === 'tri'
              ? box({ width: 0, height: 0, borderLeft: '4px solid transparent', borderRight: '4px solid transparent', borderBottom: `7px solid ${c}`, display: 'flex' })
              : box({ width: 9, height: 4, borderRadius: 2, background: c }),
            text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, l))),
        box({ flex: 1 }),
        text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, 'Aggregated server-side — the page never receives the 1,432 lines'),
      ),
    ),
    footer: null,
  })

  const attention = card(p, {
    title: 'Needs attention', iconName: 'flag',
    sub: 'Ranked by money at stake',
    meta: chip(p, { label: '', value: '4 open', tone: 'neutral', removable: false }),
    padding: 0,
    children: col({ gap: 0 },
      queueRow(p, { tone: 'danger', title: 'Committed is 9.2% over approved', detail: 'Achara S-4MH · spend +11.5% · amend pending', value: '+$1.24M', sub: 'risk' }),
      queueRow(p, { tone: 'warn', title: 'C-12 mud chemistry returned changed', detail: 'Vendor revised 2 of 9 quantities · re-price', value: '$86k', sub: 'delta' }),
      queueRow(p, { tone: 'info', title: '7 daily sheets wait for review', detail: 'Closes 30 Nov · 3 have failed entry checks', value: '7', sub: 'sheets' }),
      queueRow(p, { tone: 'ok', title: 'OGINI-34 reached TD ahead of plan', detail: '12¼" section · 40 m ahead · no NPT', value: '−1.5', sub: 'days' }),
      row({ padding: '9px 12px', borderTop: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center' },
        img(icon('info', 12, p.ink3)),
        text({ fontSize: 10.5, color: p.ink3, marginLeft: 6, display: 'flex', flex: 1 }, 'Derived from AFE, cost and operations data'),
        text({ fontSize: 11, fontWeight: 600, color: p.primary, display: 'flex', alignItems: 'center', gap: 4 }, 'All 11', img(icon('arrowR', 11, p.primary))),
      ),
    ),
  })

  const matrix = card(p, {
    title: 'Well × category', iconName: 'tableDens',
    sub: 'Click a cell to drill into those cost lines',
    padding: '8px 14px 12px',
    children: col({ gap: 0 },
      row({ gap: 6, padding: '2px 0 5px', display: 'flex' },
        box({ width: 116 }),
        ...['Drilling', 'Mud', 'Services', 'Fuel', 'Tangibles'].map(c => text({ flex: 1, fontSize: 9.5, fontWeight: 700, letterSpacing: 0.7, textTransform: 'uppercase', color: p.ink3, display: 'flex', justifyContent: 'center' }, c))),
      ...['Achara S-4MH', 'Ogini-34', 'Saka Creek-3', 'Akuoyibo-4', 'Enyie SW-7ST'].map((w, i) => row({ gap: 6, marginBottom: 5, display: 'flex', alignItems: 'center' },
        text({ width: 116, fontSize: 11.5, color: p.ink2, display: 'flex' }, w),
        ...HEAT[i].map(([v, t]) => heatCell(p, v, t)))),
      row({ gap: 5, marginTop: 4, display: 'flex', alignItems: 'center' },
        text({ fontSize: 10, color: p.ink3, display: 'flex' }, 'Less'),
        ...[0.18, 0.3, 0.44, 0.6, 0.8].map(o => box({ width: 16, height: 8, borderRadius: 2, background: p.primary, opacity: o })),
        text({ fontSize: 10, color: p.ink3, display: 'flex', marginLeft: 2 }, 'More'),
        box({ flex: 1 }),
        text({ fontSize: 10, color: p.ink3, display: 'flex' }, 'Five wells with the largest exposure'),
      ),
    ),
  })

  const burn = card(p, {
    title: 'Spend against plan', iconName: 'chart',
    sub: 'Cumulative portfolio spend, weekly',
    padding: '10px 14px 8px',
    children: col({ gap: 0 },
      box({ width: '100%', height: 150, position: 'relative', display: 'flex' },
        box({ position: 'absolute', left: 0, top: 0, width: '100%', height: 150,
          backgroundImage: `url("${spark({ width: 480, height: 150, points: [0.06, 0.14, 0.22, 0.3, 0.39, 0.47, 0.56, 0.66, 0.75, 0.84, 0.92], color: p.primary, fill: p.mode === 'dark' ? 'rgba(95,180,187,0.10)' : 'rgba(15,92,100,0.07)', area: true }).uri}")`,
          backgroundSize: '100% 150px', backgroundRepeat: 'no-repeat' }),
        box({ position: 'absolute', left: 0, top: 0, width: '100%', height: 150,
          backgroundImage: `url("${spark({ width: 480, height: 150, points: [0.08, 0.16, 0.25, 0.33, 0.42, 0.5, 0.58, 0.67, 0.74, 0.8, 0.86], color: p.ink3, dashed: true }).uri}")`,
          backgroundSize: '100% 150px', backgroundRepeat: 'no-repeat' }),
      ),
      row({ marginTop: 6, gap: 14, display: 'flex', alignItems: 'center' },
        row({ gap: 5 }, box({ width: 12, height: 2, background: p.primary }), text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, 'Actual')),
        row({ gap: 5 }, box({ width: 12, height: 2, background: p.ink3, opacity: 0.7 }), text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, 'Planned')),
        box({ flex: 1 }),
        text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, 'Wk 27 → 46'),
      ),
    ),
  })

  const byRig = card(p, {
    title: 'Portfolio by rig', iconName: 'factory',
    sub: 'Spend to date, $M',
    padding: '10px 14px 12px',
    children: col({ gap: 9 },
      ...[['Rig 9 · Achara', '12.4', 1.0, p.primary], ['Rig 10 · Achara', '9.6', 0.77, p.brassFill], ['Rig 15 · Saka', '7.1', 0.57, p.primary],
        ['Rig 12 · Akuoyibo', '4.0', 0.32, p.primary], ['Rig 7 · Saka Ck', '3.3', 0.27, p.primary]].map(([l, v, frac, c]) =>
        row({ gap: 8, display: 'flex', alignItems: 'center' },
          text({ width: 108, fontSize: 11.5, color: p.ink2, display: 'flex' }, l),
          box({ flex: 1, height: 6, borderRadius: 3, background: p.track, position: 'relative', display: 'flex' },
            box({ position: 'absolute', left: 0, top: 0, height: 6, borderRadius: 3, width: `${frac * 100}%`, background: c })),
          text({ width: 42, fontSize: 11.5, fontWeight: 650, color: p.ink, textAlign: 'right', display: 'flex', justifyContent: 'flex-end', fontVariantNumeric: 'tabular-nums' }, `$${v}M`),
        )),
      box({ height: 1, background: p.line4, margin: '3px 0' }),
      text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.2, textTransform: 'uppercase', color: p.ink3, display: 'flex', marginBottom: 2 }, 'Today at a glance'),
      ...[['Sheets posted today', '3 of 3'], ['Entry-check flags', '2 to resolve'], ['NPT recorded', '4.5 hrs']].map(([l, v]) =>
        row({ display: 'flex', alignItems: 'center' },
          text({ fontSize: 11, color: p.ink2, flex: 1, display: 'flex' }, l),
          text({ fontSize: 11, fontWeight: 650, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, v))),
    ),
  })

  return board(p, {
    navActive: 'dashboard',
    crumbs: [{ label: 'WellSenseIQ' }, { label: 'Cost control' }, { label: 'Dashboard', here: true }],
    header: head,
    scope: {
      label: 'Scope',
      chips: [
        { label: '', value: 'Q4 2026', tone: 'primary' },
        { label: '', value: 'All rigs' },
        { label: '', value: 'All wells' },
        { label: '', value: 'USD' },
      ],
      right: '1,432 rows · counted 14:32',
    },
    status: {
      left: 'Query 1,432 rows → 5 aggregates + 8 rows',
      right: 'server 42 ms · render 12 ms · data as at 16 Nov 2026, 14:32 WAT',
    },
    height: 1120,
    content: [
      kpis,
      row({ gap: 12, display: 'flex', alignItems: 'stretch', height: 352 },
        col({ flex: '1.85 1 0', minWidth: 0, display: 'flex' }, chartCard),
        col({ flex: '1 1 0', minWidth: 0, display: 'flex' }, attention),
      ),
      row({ gap: 12, display: 'flex', alignItems: 'stretch', height: 330 },
        col({ flex: '1.2 1 0', minWidth: 0, display: 'flex' }, matrix),
        col({ flex: '1 1 0', minWidth: 0, display: 'flex' }, burn),
        col({ flex: '0.95 1 0', minWidth: 0, display: 'flex' }, byRig),
      ),
    ],
  })
}
