/**
 * Artboard 05 — Overlays: a form dialog, a panel dialog, a slide-over drill,
 * a toast stack and the command palette.
 *
 * The overlay rules are the part of the current UI most worth keeping, so the
 * proposal changes their *look* and not their *behaviour*:
 *
 *  · A dialog closes only through Cancel (or its primary action). There is no
 *    close icon, Escape and the backdrop do nothing. That is a deliberate
 *    product decision: these forms are long enough that an accidental dismiss
 *    costs real work.
 *  · Dialogs expose `aria-labelledby` (the title) and `aria-describedby` (the
 *    subtitle). The subtitle is therefore mandatory, not decoration.
 *  · The destructive variant only changes the primary button's tone, never the
 *    dialog's frame.
 *  · Sizes: sm 480, md 640, lg 880, xl 1080, and full-screen below 640px.
 *
 * New in v2 (from Fiori's `dynamic-side-content`): the **slide-over** for
 * drill-through, so a reader can inspect a line without losing the register
 * behind it, and the **command palette**, which is how the rail stays 8 groups.
 */
import { palette, radius, control } from '../lib/tokens.js'
import { box, col, row, text, img, icon, bar } from '../lib/primitives.js'
import { board, button, iconButton, chip, rail, topbar, pageHeader } from '../lib/shell.js'
import { field, select, caution, dataTable, stackCell, checkCell, money } from '../lib/table.js'

function scrim(p, children, { align = 'center', justify = 'center' } = {}) {
  return box({ position: 'absolute', left: 0, top: 0, right: 0, bottom: 0,
    background: p.mode === 'dark' ? 'rgba(3,10,11,0.62)' : 'rgba(12,24,32,0.34)',
    display: 'flex', alignItems: align, justifyContent: justify, padding: 24 }, children)
}

function dialog(p, { title, subtitle, width = 640, children, footer, danger }) {
  return col({ width, background: p.bg1, borderRadius: radius.lg, overflow: 'hidden', display: 'flex',
    boxShadow: p.shadowRaised, border: `1px solid ${p.line3}` },
    col({ padding: '16px 20px 12px', gap: 3, borderBottom: `1px solid ${p.line3}`, display: 'flex' },
      text({ fontSize: 16.5, fontWeight: 700, letterSpacing: '-0.3px', color: p.ink, display: 'flex' }, title),
      text({ fontSize: 12, color: p.ink2, display: 'flex', lineHeight: 1.5 }, subtitle)),
    col({ padding: '16px 20px', gap: 12, display: 'flex' }, children),
    row({ padding: '11px 20px', borderTop: `1px solid ${p.line3}`, background: p.bg2, gap: 8, justifyContent: 'flex-end', display: 'flex' },
      button(p, { label: 'Cancel', variant: 'tertiary' }),
      button(p, { label: danger ? 'Delete permanently' : 'Save daily sheet', variant: danger ? 'danger' : 'primary' })),
  )
}

function toast(p, { tone, title, body, action }) {
  const c = { ok: p.ok, warn: p.warn, danger: p.danger, info: p.info }[tone]
  return row({ width: 344, background: p.bg3, border: `1px solid ${p.line3}`, borderLeft: `3px solid ${c}`,
    borderRadius: radius.sm, padding: '10px 12px', gap: 9, boxShadow: p.shadowRaised, display: 'flex', alignItems: 'flex-start' },
    img(icon(tone === 'danger' ? 'error' : tone === 'warn' ? 'warnTri' : tone === 'ok' ? 'check' : 'info', 14, c), { marginTop: 1, flex: 'none' }),
    col({ gap: 2, flex: 1, display: 'flex' },
      text({ fontSize: 12, fontWeight: 650, color: p.ink, display: 'flex' }, title),
      text({ fontSize: 11, color: p.ink2, display: 'flex', lineHeight: 1.45 }, body),
      action ? text({ fontSize: 11, fontWeight: 600, color: p.primary, display: 'flex', marginTop: 2 }, action) : null),
    img(icon('close', 12, p.ink3), { marginTop: 1 }),
  )
}

export default function overlays(mode) {
  const p = palette(mode)

  const backdropPage = col({ flex: 1, minWidth: 0, display: 'flex', height: '100%' },
    topbar(p, { compact: true, crumbs: [{ label: 'WellSenseIQ' }, { label: 'Daily cost' }, { label: 'New sheet', here: true }] }),
    pageHeader(p, {
      eyebrow: 'Daily cost / New sheet', eyebrowIcon: 'money', title: 'Daily sheet',
      lite: '— Achara S-4MH',
      sub: 'One sheet per well per day. Lines come from the catalogue, a PO, or are typed.',
      actions: [button(p, { label: 'Add line', iconName: 'plus', variant: 'primary' })],
    }),
    col({ padding: '14px 20px', gap: 12, display: 'flex', flex: 1 },
      row({ gap: 12, display: 'flex' },
        ...[['Mud & chemicals', '4 lines', '$186k'], ['Tangibles', '2 lines', '$36.8k'], ['Services', '1 line', '$48.5k']].map(([a, b, c]) =>
          col({ flex: 1, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, padding: '10px 12px', gap: 3, display: 'flex' },
            text({ fontSize: 11.5, color: p.ink2, display: 'flex' }, a),
            text({ fontSize: 18, fontWeight: 700, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, c),
            text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, b)))),
    ),
  )

  const formDialog = dialog(p, {
    title: 'Add a cost line',
    subtitle: 'Achara South 4MH · 16 Nov 2026 · AFE-014. Every line is checked against the catalogue, the PO and the section depth before it posts.',
    children: [
      row({ gap: 10, display: 'flex' },
        field(p, { label: 'Cost line', value: 'MUD-042', width: 200, required: true, iconName: 'search' }),
        field(p, { label: 'Quantity', value: '84', width: 120, required: true }),
        select(p, { label: 'UoM', value: 'sx', width: 110 })),
      row({ gap: 10, display: 'flex' },
        field(p, { label: 'Rate (USD)', value: '412.00', width: 160, required: true }),
        field(p, { label: 'Amount', value: '34,608.00', width: 160, helper: 'Qty × rate, rounded to 2 dp.' }),
        select(p, { label: 'AFE', value: 'AFE-014 · Achara S-4MH', width: 240 })),
      field(p, { label: 'Description', value: 'Barite, 4.20 sg — 2 of 3 loads', width: '100%' }),
      caution(p, { tone: 'warn', fact: 'This rate is 1.4× the usual for barite in this workspace.',
        consequence: 'The AFE basis is $294/sx; the PO-2026-021 rate is $298/sx.',
        action: text({ fontSize: 11, fontWeight: 600, color: p.warn, display: 'flex' }, 'Compare') }),
    ],
  })

  const panelDialog = dialog(p, {
    title: 'Reconciliation adjustments',
    subtitle: 'Six date lines · proforma to actual invoice · nothing is written until you finalise.',
    width: 720,
    children: [
      row({ gap: 10, display: 'flex', alignItems: 'center' },
        chip(p, { value: 'Lump sum', tone: 'primary', removable: false }),
        chip(p, { value: 'Proportional allocation' }),
        chip(p, { value: 'Effective 18 Nov' }),
        box({ flex: 1 }),
        text({ fontSize: 11, color: p.ink3, display: 'flex' }, 'Revision 3 · draft')),
      dataTable(p, {
        selectable: false, dense: true,
        columns: [{ key: 'd', label: 'Date', width: 96 }, { key: 'r', label: 'Recorded', width: 100, align: 'right' },
          { key: 'a', label: 'Reconciled', width: 100, align: 'right' }, { key: 'x', label: 'Adjustment', width: 100, align: 'right' }],
        rows: [['16 Nov', '34,608.00', '31,204.40', '−3,403.60'], ['15 Nov', '41,120.00', '39,880.00', '−1,240.00'], ['14 Nov', '129,000.00', '122,400.00', '−6,600.00']].map(r => ({
          cells: { d: text({ fontSize: 11.5, color: p.ink2, display: 'flex' }, r[0]), r: money(p, r[1], { strong: false }),
            a: money(p, r[2]), x: text({ fontSize: 11.5, fontWeight: 650, color: p.ok, display: 'flex', justifyContent: 'flex-end', width: '100%' }, r[3]) },
        })),
      }),
    ],
  })

  const slideOver = col({ width: 460, height: '100%', background: p.bg1, borderLeft: `1px solid ${p.line3}`, boxShadow: p.shadowRaised, display: 'flex' },
    row({ padding: '12px 16px', gap: 8, borderBottom: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center' },
      img(icon('external', 14, p.ink3)),
      col({ flex: 1, gap: 1, display: 'flex' },
        text({ fontSize: 13, fontWeight: 680, color: p.ink, display: 'flex' }, 'MUD-042 · Barite, 4.20 sg'),
        text({ fontSize: 11, color: p.ink3, display: 'flex' }, 'Achara South 4MH · 16 Nov 2026')),
      iconButton(p, { iconName: 'close', size: 28 })),
    col({ padding: '12px 16px', gap: 10, display: 'flex' },
      row({ gap: 0, background: p.bg2, border: `1px solid ${p.line3}`, borderRadius: radius.sm, display: 'flex', overflow: 'hidden' },
        ...[['Amount', '$34,608.00'], ['Rate', '412.00'], ['Qty', '84 sx']].map(([l, v], i) =>
          col({ flex: 1, padding: '8px 10px', gap: 1, borderLeft: i ? `1px solid ${p.line3}` : 'none', display: 'flex' },
            text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, l),
            text({ fontSize: 13, fontWeight: 650, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, v)))),
      caution(p, { tone: 'warn', fact: 'Rate is 1.4× the usual for barite.',
        consequence: 'AFE basis $294/sx · PO-2026-021 at $298/sx.',
        ifNothing: 'It will post at 34,608 unless you re-price it.' }),
      text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.1, textTransform: 'uppercase', color: p.ink3, display: 'flex', marginTop: 2 }, 'Evidence'),
      ...[['Source', 'Daily cost sheet, 16 Nov · row 42'], ['Catalogue', 'Barite 4.20 sg · current rate $298/sx'], ['PO', 'PO-2026-021 · vendor M-I SWACO'], ['Section', '12¼" · 2,940–3,120 m MD']].map(([k, v]) =>
        row({ gap: 8, display: 'flex', alignItems: 'flex-start' },
          text({ width: 74, fontSize: 11, color: p.ink3, display: 'flex' }, k),
          text({ fontSize: 11.5, color: p.ink2, flex: 1, display: 'flex', lineHeight: 1.45 }, v))),
    ),
    text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.1, textTransform: 'uppercase', color: p.ink3, display: 'flex', padding: '4px 16px 0' }, 'History of this line'),
    col({ padding: '6px 16px 0', display: 'flex', gap: 0 },
      ...[['16 Nov 14:12', 'Posted from the daily sheet', 'Adeola Eze'],
        ['16 Nov 14:20', 'Entry check flagged the rate', 'system'],
        ['17 Nov 09:04', 'Vendor sheet M-I SWACO revised', 'Chidi Okonkwo']].map(([t, what, who], i) =>
        row({ gap: 9, paddingBottom: 9, display: 'flex', alignItems: 'flex-start' },
          col({ gap: 0, alignItems: 'center', display: 'flex', width: 10 },
            box({ width: 7, height: 7, borderRadius: 4, background: i === 2 ? p.warn : p.line2, marginTop: 4 }),
            i < 2 ? box({ width: 1, height: 26, background: p.line3 }) : null),
          col({ gap: 1, display: 'flex', flex: 1 },
            text({ fontSize: 11.5, color: p.ink, display: 'flex' }, what),
            text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, `${t} · ${who}`))))),
    box({ flex: 1 }),
    row({ padding: '10px 16px', gap: 8, borderTop: `1px solid ${p.line3}`, background: p.bg2, display: 'flex' },
      button(p, { label: 'Re-price', iconName: 'sliders', variant: 'primary' }),
      button(p, { label: 'Open full record', iconName: 'arrowR' }),
      box({ flex: 1 }),
      iconButton(p, { iconName: 'flag', size: 30 })),
  )

  const paletteBox = null

  // Two compositions side by side, each with its own scrim.
  return row({ width: 1600, height: 1120, background: p.bg0, fontFamily: 'Inter', display: 'flex', alignItems: 'stretch' },
    // left: dialogs over a page
    box({ width: 880, height: '100%', position: 'relative', display: 'flex', overflow: 'hidden' },
      row({ width: 880, height: '100%', display: 'flex' }, rail(p, { active: 'daily' }), backdropPage),
      scrim(p, formDialog),
      box({ position: 'absolute', right: 14, bottom: 14, display: 'flex', flexDirection: 'column', gap: 8 },
        toast(p, { tone: 'ok', title: 'Daily sheet saved', body: '9 lines · $486,932.45 · posted at the day’s rate.', action: 'Open the sheet' }),
        toast(p, { tone: 'danger', title: 'Reconciliation could not finalise', body: 'Two date lines overlap an existing target. Nothing was written.', action: 'Review the overlap' })),
    ),
    // right: a slide-over drill on top of the register it came from
    box({ width: 720, height: '100%', position: 'relative', display: 'flex', overflow: 'hidden', borderLeft: `1px solid ${p.line3}` },
      row({ width: 720, height: '100%', display: 'flex' },
        rail(p, { active: 'daily', collapsed: true }),
        col({ flex: 1, minWidth: 0, display: 'flex', background: p.bg0, height: '100%' },
          topbar(p, { compact: true, crumbs: [{ label: 'Daily cost' }, { label: 'Register', here: true }] }),
          pageHeader(p, {
            eyebrow: 'Daily cost / Register', eyebrowIcon: 'money', title: 'Register', lite: '— 1,432',
            sub: 'A line opened from the grid stays linked to its row.',
          }),
          col({ padding: '10px 14px', display: 'flex', gap: 8, flex: 1 },
            ...['MUD-042 · Barite', 'DRB-006 · PDC bit', 'FUL-002 · Diesel', 'SRV-118 · Directional', 'TNG-031 · Liner hanger', 'MUD-051 · OBM'].map((l, i) =>
              row({ height: 42, borderBottom: `1px solid ${p.line4}`, gap: 10, display: 'flex', alignItems: 'center' },
                text({ fontSize: 11.5, fontWeight: 600, color: p.ink, flex: 1, display: 'flex' }, l),
                text({ fontSize: 11, color: p.ink3, display: 'flex', fontVariantNumeric: 'tabular-nums' }, ['34,608.00', '62,000.00', '5,544.00', '48,500.00', '36,800.00', '41,120.00'][i])))),
        )),
      // scrim only over the register, so the slide-over reads as a layer above it
      box({ position: 'absolute', left: 0, top: 0, width: 300, bottom: 0, background: p.mode === 'dark' ? 'rgba(3,10,11,0.55)' : 'rgba(12,24,32,0.26)' }),
      box({ position: 'absolute', right: 0, top: 0, bottom: 0, display: 'flex' }, slideOver)),
  )
}
