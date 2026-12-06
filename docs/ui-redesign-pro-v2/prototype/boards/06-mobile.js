/**
 * Artboard 06 — Phone (390 × 844), light and dark.
 *
 * The mobile rule the app already believes in, made visible: **a register is a
 * metered action**. The home screen shows counts and the one thing that needs
 * the reader; the register itself is a button, because downloading 1,432 lines
 * over cellular is a budget decision, not a convenience.
 *
 * Layout changes below `md`: the rail becomes a bottom bar of five destinations
 * (two of them the reader's own work), the page header keeps its eyebrow and
 * title but drops the subtitle to two lines, the scope strip becomes a single
 * horizontally scrolling chip row, and tables become stacked fact rows.
 */
import { palette, radius, control } from '../lib/tokens.js'
import { box, col, row, text, img, icon, bar } from '../lib/primitives.js'
import { button, iconButton, chip } from '../lib/shell.js'

const W = 390, H = 844

function statusStrip(p) {
  return row({ height: 30, padding: '0 20px', justifyContent: 'space-between', alignItems: 'center', display: 'flex',
    background: p.bg0 },
    text({ fontSize: 11.5, fontWeight: 600, color: p.ink, display: 'flex' }, '9:41'),
    row({ gap: 4, display: 'flex', alignItems: 'center' },
      ...['▮▮▮', '◔', '▰'].map(s => text({ fontSize: 9, color: p.ink2, display: 'flex' }, s))))
}

function appBar(p, { title, back = true }) {
  return row({ height: 52, padding: '0 8px 0 4px', gap: 4, alignItems: 'center', display: 'flex',
    background: p.bg1, borderBottom: `1px solid ${p.line3}` },
    back ? iconButton(p, { iconName: 'chevronL', size: 40 }) : box({ width: 12 }),
    text({ fontSize: 15, fontWeight: 680, color: p.ink, flex: 1, display: 'flex', letterSpacing: '-0.2px' }, title),
    iconButton(p, { iconName: 'search', size: 40 }),
    iconButton(p, { iconName: 'bell', size: 40 }))
}

function bottomBar(p, active) {
  const items = [['gauge', 'Cost'], ['money', 'Sheets'], ['check', 'Approve', '4'], ['wells', 'Wells'], ['menu', 'More']]
  return row({ height: 62, borderTop: `1px solid ${p.line3}`, background: p.bg1, display: 'flex', alignItems: 'stretch',
    paddingBottom: 6 },
    ...items.map(([ic, label, badge]) => col({ flex: 1, alignItems: 'center', justifyContent: 'center', gap: 2, display: 'flex', position: 'relative' },
      img(icon(ic, 20, label === active ? p.primary : p.ink3)),
      text({ fontSize: 9.5, fontWeight: label === active ? 650 : 500, color: label === active ? p.primary : p.ink3, display: 'flex' }, label),
      badge ? row({ position: 'absolute', top: 6, right: 22, minWidth: 15, height: 15, borderRadius: 8, background: p.danger, color: '#FFFFFF',
        fontSize: 9, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '0 3px' }, badge) : null)))
}

/** A KPI pair at phone width: two figures per row, never five. */
function phoneKpi(p, { label, value, unit, delta, tone }) {
  return col({ flex: 1, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, padding: '10px 12px', gap: 2, display: 'flex' },
    text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, label),
    row({ alignItems: 'baseline', gap: 4, display: 'flex' },
      text({ fontSize: 23, fontWeight: 700, letterSpacing: '-0.7px', color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, value),
      text({ fontSize: 10.5, fontWeight: 600, color: p.ink3, display: 'flex' }, unit)),
    text({ fontSize: 10.5, fontWeight: 600, color: tone === 'danger' ? p.danger : tone === 'warn' ? p.warn : p.ok, display: 'flex' }, delta))
}

function phoneScreen(p, mode) {
  return col({ width: W, height: H, background: p.bg0, overflow: 'hidden', display: 'flex', borderRadius: 26,
    border: `10px solid ${p.mode === 'dark' ? '#1B262A' : '#243036'}`, boxShadow: p.shadowRaised },
    statusStrip(p),
    appBar(p, { title: 'Cost control', back: false }),
    col({ flex: 1, padding: '12px 14px', gap: 10, display: 'flex', overflow: 'hidden' },
      col({ gap: 3, display: 'flex' },
        row({ gap: 5, display: 'flex', alignItems: 'center' },
          img(icon('gauge', 11, p.brassInk)),
          text({ fontSize: 9.5, fontWeight: 700, letterSpacing: 1.2, textTransform: 'uppercase', color: p.brassInk, display: 'flex' }, 'Cost control / Portfolio')),
        text({ fontSize: 20, fontWeight: 700, letterSpacing: '-0.5px', color: p.ink, display: 'flex', lineHeight: 1.2 }, 'Good morning, Adeola.'),
        text({ fontSize: 20, fontWeight: 500, letterSpacing: '-0.5px', color: p.ink3, display: 'flex', lineHeight: 1.2, marginTop: -2 }, '4 need you.'),
        text({ fontSize: 11.5, color: p.ink2, display: 'flex', marginTop: 3 }, 'Q4 2026 · 12 wells · 16 Nov, 14:32'),
      ),
      // one strip, horizontally scrolling
      row({ gap: 6, display: 'flex', marginTop: 2 },
        chip(p, { value: 'Q4 2026', tone: 'primary' }),
        chip(p, { value: 'All rigs' }),
        chip(p, { value: 'USD' })),
      row({ gap: 8, display: 'flex' },
        phoneKpi(p, { label: 'Spent', value: '$27.4', unit: 'M', delta: '▲ 1.8% · 64% of AFE', tone: 'ok' }),
        phoneKpi(p, { label: 'At risk', value: '3', unit: 'of 12', delta: '▲ 1 since 1 Nov', tone: 'danger' })),
      // needs attention, first two
      col({ background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
        row({ padding: '9px 12px', borderBottom: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center', gap: 6 },
          img(icon('flag', 13, p.ink2)),
          text({ fontSize: 12, fontWeight: 680, color: p.ink, flex: 1, display: 'flex' }, 'Needs attention'),
          text({ fontSize: 11, fontWeight: 650, color: p.primary, display: 'flex' }, 'All 11 →')),
        ...[['danger', 'Committed 9.2% over approved', 'Achara S-4MH', '+$1.24M'],
          ['warn', 'C-12 mud chemistry changed', 'Vendor revised 2 of 9', '$86k']].map(([tone, t, d, v], i) => {
          const c = { danger: p.danger, warn: p.warn, info: p.info }[tone]
          return row({ padding: '9px 11px', gap: 8, borderTop: i ? `1px solid ${p.line4}` : 'none', display: 'flex', alignItems: 'flex-start' },
            box({ width: 3, height: 26, borderRadius: 2, background: c, marginTop: 1 }),
            col({ flex: 1, gap: 1, display: 'flex' },
              text({ fontSize: 12, fontWeight: 600, color: p.ink, display: 'flex', lineHeight: 1.3 }, t),
              text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, d)),
            text({ fontSize: 12, fontWeight: 700, color: c, display: 'flex', fontVariantNumeric: 'tabular-nums' }, v))
        })),
      // the metered register
      col({ background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, padding: '11px 12px', gap: 8, display: 'flex' },
        row({ gap: 7, display: 'flex', alignItems: 'center' },
          img(icon('money', 14, p.ink2)),
          text({ fontSize: 12, fontWeight: 650, color: p.ink, flex: 1, display: 'flex' }, 'Daily cost register'),
          text({ fontSize: 11, color: p.ink3, display: 'flex', fontVariantNumeric: 'tabular-nums' }, '1,432 lines')),
        row({ gap: 8, display: 'flex', alignItems: 'center' },
          img(icon('wifi', 13, p.ink3)),
          text({ fontSize: 10.5, color: p.ink3, flex: 1, display: 'flex', lineHeight: 1.4 }, 'Not loaded. About 2.4 MB on cellular.'),
          ),
        button(p, { label: 'Load this month', iconName: 'download', variant: 'soft', size: 'md' }),
      ),
      // what is waiting for this person, by name
      col({ background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
        row({ padding: '9px 12px', borderBottom: `1px solid ${p.line3}`, gap: 6, display: 'flex', alignItems: 'center' },
          img(icon('task', 13, p.ink2)),
          text({ fontSize: 12, fontWeight: 680, color: p.ink, flex: 1, display: 'flex' }, 'Your queue'),
          text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, '2 due today')),
        ...[['Daily sheet · Akuoyibo-4', 'Unsubmitted · closes 17:00', 'warn']].map(([t, d, tone], i) => {
          const c = { warn: p.warn, info: p.info }[tone]
          return row({ padding: '9px 11px', borderTop: i ? `1px solid ${p.line4}` : 'none', gap: 8, display: 'flex', alignItems: 'center' },
            box({ width: 3, height: 24, borderRadius: 2, background: c }),
            col({ flex: 1, gap: 1, display: 'flex' },
              text({ fontSize: 12, fontWeight: 600, color: p.ink, display: 'flex' }, t),
              text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, d)),
            img(icon('chevronR', 13, p.ink3)))
        })),
      row({ gap: 8, display: 'flex' },
        button(p, { label: 'New sheet', iconName: 'plus', variant: 'primary', size: 'md' }),
        button(p, { label: 'Scan', iconName: 'upload', size: 'md' })),
      box({ flex: 1 }),
    ),
    bottomBar(p, 'Cost'))
}

function phoneRegister(p) {
  return col({ width: W, height: H, background: p.bg0, overflow: 'hidden', display: 'flex', borderRadius: 26,
    border: `10px solid ${p.mode === 'dark' ? '#1B262A' : '#243036'}`, boxShadow: p.shadowRaised },
    statusStrip(p),
    appBar(p, { title: 'Daily cost' }),
    row({ padding: '8px 14px', gap: 6, display: 'flex', background: p.bg2, borderBottom: `1px solid ${p.line3}` },
      chip(p, { value: 'QTD', tone: 'primary' }),
      chip(p, { value: 'Achara S-4MH' }),
      chip(p, { value: 'Needs review', tone: 'brass' })),
    row({ padding: '9px 14px', gap: 10, borderBottom: `1px solid ${p.line3}`, background: p.bg1, display: 'flex', alignItems: 'center' },
      text({ fontSize: 11, color: p.ink3, flex: 1, display: 'flex' },
        row({ gap: 4, display: 'flex', alignItems: 'baseline' },
          text({ fontSize: 11.5, fontWeight: 700, color: p.ink, display: 'flex' }, '25'),
          text({ fontSize: 11, color: p.ink3, display: 'flex' }, 'of 1,432 · server-counted'))),
      img(icon('filter', 16, p.ink2)),
      img(icon('sliders', 16, p.ink2))),
    col({ flex: 1, display: 'flex', overflow: 'hidden' },
      ...[['Achara South 4MH', 'ACH-S-4MH · Rig 9', '16 Nov 2026', 'MUD-042 · Barite, 4.20 sg', '34,608.00', 'warn', 'Rate 1.4× usual'],
        ['Ogini-34', 'OG-34 · Rig 14', '16 Nov 2026', 'DRB-006 · PDC bit 8½"', '62,000.00', 'ok', 'Matches PO-2026-118'],
        ['Saka Creek-3', 'SKC-3 · Rig 15', '16 Nov 2026', 'FUL-002 · Diesel, AGO', '5,544.00', 'warn', 'Rate in USD; sheet NGN'],
        ['Achara South 4MH', 'ACH-S-4MH · Rig 9', '16 Nov 2026', 'SRV-118 · Directional drilling', '48,500.00', 'ok', 'Day rate locked at award'],
        ['Akuoyibo-4', 'AKB-4 · Rig 12', '15 Nov 2026', 'TNG-031 · Liner hanger 9⅝"', '36,800.00', 'ok', 'Delivered 14 Nov · GRN 2214']].map(([w, sub, d, line, amt, tone, note], i) => {
        const c = { warn: p.warn, ok: p.ok }[tone]
        return col({ padding: '10px 14px', gap: 3, borderBottom: `1px solid ${p.line4}`, background: i === 0 ? p.bg4 : p.bg1, display: 'flex' },
          row({ gap: 6, display: 'flex', alignItems: 'baseline' },
            text({ fontSize: 12.5, fontWeight: 650, color: p.ink, flex: 1, display: 'flex', whiteSpace: 'nowrap', overflow: 'hidden' }, w),
            text({ fontSize: 12.5, fontWeight: 700, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, amt)),
          row({ gap: 6, display: 'flex', alignItems: 'baseline' },
            text({ fontSize: 10.5, color: p.ink3, flex: 1, display: 'flex' }, `${sub} · ${d}`),
            text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, line.split(' · ')[0])),
          row({ gap: 5, display: 'flex', alignItems: 'center', marginTop: 1 },
            box({ width: 5, height: 5, borderRadius: 3, background: c }),
            text({ fontSize: 10.5, color: c, display: 'flex', flex: 1 }, note),
            img(icon('chevronR', 12, p.ink3))))
      })),
    box({ flex: 1 }),
    col({ margin: '0 14px 10px', background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex' },
      row({ padding: '8px 11px', borderBottom: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center' },
        text({ fontSize: 10, fontWeight: 750, letterSpacing: 1, textTransform: 'uppercase', color: p.ink3, flex: 1, display: 'flex' }, 'This page by category'),
        text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, '5 lines')),
      ...[['Mud & chemicals', '1.04M', 100], ['Directional drilling', '0.42M', 40], ['Drilling & bits', '0.31M', 30],
        ['Tangibles', '0.19M', 18], ['Fuel & logistics', '0.11M', 11]].map(([k, v, w], i) =>
        row({ padding: '6px 11px', gap: 8, borderTop: i ? `1px solid ${p.line4}` : 'none', display: 'flex', alignItems: 'center' },
          text({ fontSize: 10.5, color: p.ink2, flex: 1, display: 'flex' }, k),
          box({ width: w, height: 3, borderRadius: 2, background: p.primaryLine }),
          text({ fontSize: 10.5, fontWeight: 600, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums', width: 48, justifyContent: 'flex-end' }, v)))),
    row({ padding: '8px 14px', borderTop: `1px solid ${p.line3}`, background: p.bg1, display: 'flex', alignItems: 'center' },
      text({ fontSize: 10.5, color: p.ink3, flex: 1, display: 'flex', fontVariantNumeric: 'tabular-nums' }, 'Page total $486,932.45'),
      text({ fontSize: 10.5, fontWeight: 600, color: p.primary, display: 'flex' }, 'Next 25 →')),
    bottomBar(p, 'Sheets'))
}

export default function mobile(mode) {
  const p = palette(mode)
  return row({ width: 940, height: 920, background: p.mode === 'dark' ? '#05100F' : '#E6EBEA', display: 'flex',
    alignItems: 'center', justifyContent: 'center', gap: 40, padding: 30 },
    phoneScreen(p, mode),
    phoneRegister(p))
}
export const width = 940
export const heights = { light: 920, dark: 920 }
