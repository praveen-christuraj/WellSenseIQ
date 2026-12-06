/**
 * Artboard 04 — Component sheet.
 *
 * This is the board to argue with during implementation: every control the
 * product actually uses, at the size it is drawn, with its states. Anything a
 * page composes has to be assembled from these parts.
 *
 * The set is deliberately small (24 primitives). Fiori has ~90 components and
 * iX ~121; both are libraries for unknown products. This is one product with a
 * known vocabulary, so the sheet is closed: if a screen needs something that is
 * not here, we add it here first.
 */
import { palette, radius, control } from '../lib/tokens.js'
import { box, col, row, text, img, icon, bar, tint } from '../lib/primitives.js'
import { rail, topbar, pageHeader, scopeStrip, statusBar, button, iconButton, chip } from '../lib/shell.js'
import { field, select, segmented, caution, dataTable, stackCell, checkCell, money, pagination } from '../lib/table.js'

function spec(p, label, note) {
  return col({ gap: 2, display: 'flex' },
    text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.15, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, label),
    note ? text({ fontSize: 10.5, color: p.ink3, display: 'flex', lineHeight: 1.4 }, note) : null,
  )
}

function cell(p, { title, spec: specText, children, span = 1, height = '100%' }) {
  return col({ flex: span, minWidth: 0, background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex', height },
    row({ padding: '9px 12px', gap: 8, borderBottom: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center' },
      text({ fontSize: 12, fontWeight: 650, color: p.ink, flex: 1, display: 'flex' }, title),
      specText ? text({ fontSize: 10, color: p.ink3, display: 'flex', fontFamily: 'ui-monospace, monospace' }, specText) : null),
    box({ padding: 12, display: 'flex', flexDirection: 'column', gap: 10, flex: 1, justifyContent: 'center' }, children),
  )
}

export default function components(mode) {
  const p = palette(mode)

  const soft = (tone) => p.mode === 'dark' ? tint(tone, p.bg1, 0.14) : tone
  const swatch = (name, hex, fg, extra) => col({ flex: 1, gap: 3, display: 'flex' },
    box({ height: 40, borderRadius: radius.sm, background: hex, border: `1px solid ${p.line3}`, display: 'flex', alignItems: 'flex-end', justifyContent: 'flex-start', padding: 5 },
      text({ fontSize: 8.5, fontWeight: 700, color: fg, display: 'flex', letterSpacing: 0.3 }, hex)),
    text({ fontSize: 9.5, color: p.ink2, display: 'flex', whiteSpace: 'nowrap' }, name),
    extra ? text({ fontSize: 8.5, color: p.ink3, display: 'flex', whiteSpace: 'nowrap' }, extra) : null,
  )

  const tag = (label, tone) => {
    const map = {
      neutral: [p.bg2, p.ink2, p.line2], ok: [p.okSoft, p.ok, p.ok], warn: [p.warnSoft, p.warn, p.warn],
      danger: [p.dangerSoft, p.danger, p.danger], info: [p.infoSoft, p.info, p.info], brass: [p.brassSoft, p.brassInk, p.brassFill],
      primary: [p.primarySoft, p.primary, p.primaryLine],
    }[tone]
    return row({ height: 22, padding: '0 8px 0 7px', gap: 5, borderRadius: 4, background: map[0], border: `1px solid ${map[2]}`,
      display: 'flex', alignItems: 'center' },
      box({ width: 5, height: 5, borderRadius: 3, background: map[1] }),
      text({ fontSize: 10.5, fontWeight: 600, color: map[1], display: 'flex', whiteSpace: 'nowrap' }, label))
  }

  const content = [
    // ---- colour
    cell(p, {
      title: 'Colour — five surfaces, four borders, seven tones',
      spec: 'iX layer model', span: 3,
      children: [
        col({ gap: 6, display: 'flex' },
          text({ fontSize: 10, fontWeight: 650, color: p.ink2, display: 'flex' }, 'Surfaces (bg0 → bg4) and borders (line1 → line4)'),
          row({ gap: 8, display: 'flex' },
            swatch('bg0 floor', p.bg0, p.ink), swatch('bg1 card', p.bg1, p.ink), swatch('bg2 inset', p.bg2, p.ink),
            swatch('bg3 popover', p.bg3, p.ink), swatch('bg4 selected', p.bg4, p.ink),
            swatch('line1 strong', p.line1, p.mode === 'dark' ? '#071210' : '#FFFFFF'), swatch('line2 control', p.line2, p.mode === 'dark' ? '#071210' : '#FFFFFF'),
            swatch('line3 divider', p.line3, p.ink), swatch('line4 faint', p.line4, p.ink))),
        col({ gap: 6, display: 'flex' },
          text({ fontSize: 10, fontWeight: 650, color: p.ink2, display: 'flex' }, 'Text and emphasis'),
          row({ gap: 8, display: 'flex' },
            swatch('ink 17.9:1', p.ink, p.bg1), swatch('ink2 7.2:1', p.ink2, p.bg1), swatch('ink3 5.2:1', p.ink3, p.bg1),
            swatch('primary', p.primary, p.onPrimary), swatch('brass text', p.brassInk, p.bg1), swatch('brass fill', p.brassFill, '#FFFFFF'))),
        col({ gap: 6, display: 'flex' },
          text({ fontSize: 10, fontWeight: 650, color: p.ink2, display: 'flex' }, 'Status — a tone is a fg + a tint, never a saturated fill behind body text'),
          row({ gap: 8, display: 'flex' },
            swatch('ok', p.ok, p.bg1), swatch('warn', p.warn, p.bg1), swatch('danger', p.danger, p.bg1), swatch('info', p.info, p.bg1),
            swatch('ok tint', p.okSoft, p.ok), swatch('warn tint', p.warnSoft, p.warn), swatch('danger tint', p.dangerSoft, p.danger), swatch('info tint', p.infoSoft, p.info))),
      ],
    }),

    // ---- type
    cell(p, {
      title: 'Type — six steps, one family', spec: 'Inter · 13.5 base · 11.5 floor', span: 2,
      children: [
        row({ alignItems: 'baseline', gap: 10, display: 'flex' },
          text({ fontSize: 22, fontWeight: 700, letterSpacing: '-0.6px', color: p.ink, display: 'flex' }, 'Page title 22/700'),
          text({ fontSize: 10, color: p.ink3, display: 'flex', fontFamily: 'ui-monospace, monospace' }, 'h1')),
        row({ alignItems: 'baseline', gap: 10, display: 'flex' },
          text({ fontSize: 17, fontWeight: 680, letterSpacing: '-0.35px', color: p.ink, display: 'flex' }, 'Section 17/680'),
          text({ fontSize: 10, color: p.ink3, display: 'flex', fontFamily: 'ui-monospace, monospace' }, 'h2')),
        row({ alignItems: 'baseline', gap: 10, display: 'flex' },
          text({ fontSize: 13.5, fontWeight: 600, color: p.ink, display: 'flex' }, 'Label strong 13.5/600 · '),
          text({ fontSize: 13.5, fontWeight: 400, color: p.ink2, display: 'flex' }, 'body 13.5/400 reads for eight hours'),
          text({ fontSize: 10, color: p.ink3, display: 'flex', fontFamily: 'ui-monospace, monospace' }, 'label')),
        row({ alignItems: 'baseline', gap: 10, display: 'flex' },
          text({ fontSize: 12.5, color: p.ink2, display: 'flex' }, 'Table body 12.5 · meta 11.5 · micro 10.5 · eyebrow 10 +1.5px tracking'),
          text({ fontSize: 10, color: p.ink3, display: 'flex', fontFamily: 'ui-monospace, monospace' }, 'body/meta')),
        row({ alignItems: 'baseline', gap: 10, display: 'flex' },
          text({ fontSize: 26, fontWeight: 700, letterSpacing: '-0.8px', color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, '$42,804,116.40'),
          text({ fontSize: 10, color: p.ink3, display: 'flex' }, 'every figure is tabular-nums')),
      ],
    }),

    // ---- buttons
    cell(p, {
      title: 'Buttons — four variants, three sizes', spec: 'h 26/32/38 · r 6',
      children: [
        row({ gap: 8, display: 'flex', flexWrap: 'wrap' },
          button(p, { label: 'Primary', variant: 'primary' }), button(p, { label: 'Secondary' }), button(p, { label: 'Tertiary', variant: 'tertiary' }),
          button(p, { label: 'Danger', variant: 'danger', iconName: 'close' })),
        row({ gap: 8, display: 'flex', alignItems: 'center' },
          button(p, { label: 'Small', size: 'sm' }), button(p, { label: 'Large', size: 'lg', variant: 'primary' }),
          button(p, { label: 'Disabled', disabled: true }), iconButton(p, { iconName: 'sliders' }), iconButton(p, { iconName: 'columns', active: true })),
        spec(p, 'Rule', 'One primary per view. Icon buttons are square and always carry an aria-label.'),
      ],
    }),

    // ---- inputs
    cell(p, {
      title: 'Inputs', spec: 'label above · helper below', span: 1,
      children: [
        field(p, { label: 'Cost line', value: 'MUD-042', required: true, width: '100%', iconName: 'search' }),
        field(p, { label: 'Amount (USD)', value: '', placeholder: '0.00', width: '100%', helper: 'Posted at the day’s rate.' }),
        field(p, { label: 'Quantity', value: '84', width: '100%', error: true, helper: 'Quantity is above the plan for this line.' }),
        select(p, { label: 'Rig', value: 'Rig 9 · Achara', width: '100%' }),
      ],
    }),

    // ---- selection
    cell(p, {
      title: 'Selection & toggles', spec: 'hit area ≥ 24, touch 44',
      children: [
        row({ gap: 16, display: 'flex', alignItems: 'center' },
          row({ gap: 7, display: 'flex', alignItems: 'center' },
            box({ width: 16, height: 16, borderRadius: 3, background: p.primary, display: 'flex', alignItems: 'center', justifyContent: 'center' }, img(icon('check', 10, p.onPrimary, 2.6))),
            text({ fontSize: 12.5, color: p.ink, display: 'flex' }, 'Checked')),
          row({ gap: 7, display: 'flex', alignItems: 'center' },
            box({ width: 16, height: 16, borderRadius: 3, border: `1.5px solid ${p.line2}`, display: 'flex' }), text({ fontSize: 12.5, color: p.ink, display: 'flex' }, 'Unchecked')),
          row({ gap: 7, display: 'flex', alignItems: 'center' },
            box({ width: 16, height: 16, borderRadius: 3, border: `1.5px solid ${p.line2}`, background: p.bg2 }, ), text({ fontSize: 12.5, color: p.ink3, display: 'flex' }, 'Disabled')),
          row({ gap: 7, display: 'flex', alignItems: 'center' },
            box({ width: 16, height: 16, borderRadius: 9, border: `1.5px solid ${p.primary}`, display: 'flex', alignItems: 'center', justifyContent: 'center' },
              box({ width: 8, height: 8, borderRadius: 4, background: p.primary })),
            text({ fontSize: 12.5, color: p.ink, display: 'flex' }, 'Radio')),
        ),
        row({ gap: 14, display: 'flex', alignItems: 'center' },
          row({ width: 36, height: 20, borderRadius: 10, background: p.primary, display: 'flex', alignItems: 'center', justifyContent: 'flex-end', padding: 2 },
            box({ width: 16, height: 16, borderRadius: 8, background: p.bg1 })),
          text({ fontSize: 12.5, color: p.ink, display: 'flex' }, 'Switch on'),
          col({ gap: 3, display: 'flex' },
            segmented(p, { options: ['Day', 'Week', 'Month'], active: 'Week', width: 168 }),
            text({ fontSize: 10, color: p.ink3, display: 'flex' }, '≤ 4 mutually exclusive views')),
        ),
      ],
    }),

    // ---- status vocabulary
    cell(p, {
      title: 'Status vocabulary', spec: 'dot + word, never colour alone', span: 2,
      children: [
        row({ gap: 8, display: 'flex', flexWrap: 'wrap' },
          tag('Approved', 'ok'), tag('Pending check', 'warn'), tag('Returned', 'danger'), tag('Draft', 'neutral'),
          tag('In progress', 'info'), tag('Over plan', 'brass'), tag('Selected', 'primary')),
        row({ gap: 10, display: 'flex', alignItems: 'center' },
          text({ fontSize: 10.5, color: p.ink3, display: 'flex', flex: 1, lineHeight: 1.5 },
            'Seven tones cover the whole product: neutral (no judgement), info (in flight), ok, warn (needs a look), danger (stop / blocked), brass (measured variance), primary (this is the selected scope). A tag never appears twice in one row.')),
      ],
    }),

    // ---- buttons/caution
    cell(p, {
      title: 'Cautions — fact → consequence → action', spec: 'grammar, not prose', span: 2,
      children: [
        caution(p, { tone: 'warn', fact: 'Two lines were priced from a revised vendor sheet.', consequence: 'This adds $86k against the AFE basis.', action: text({ fontSize: 11, fontWeight: 600, color: p.warn, display: 'flex' }, 'Review 2 lines') }),
        caution(p, { tone: 'danger', fact: 'Finalising locks this reconciliation.', consequence: 'Adjustments can only be made after reopening it.', action: text({ fontSize: 11, fontWeight: 600, color: p.danger, display: 'flex' }, 'Reopen policy') }),
        caution(p, { tone: 'info', fact: 'Figures exclude 3 unsubmitted sheets.', ifNothing: 'They appear here once the engineers submit.' }),
      ],
    }),

    // ---- dataset states
    cell(p, {
      title: 'Dataset states — four, always', span: 1,
      children: ['empty', 'loading', 'error', 'denied'].map(kind => {
        const map = {
          empty: ['clipboard', p.ink2, 'No records match this view', 'Remove a condition to broaden it.'],
          loading: ['clock', p.ink2, 'Loading 25 of 1,432', 'Skeleton holds the column widths.'],
          error: ['error', p.danger, 'The query failed', 'Server timed out after 8 s. Narrow the range.'],
          denied: ['shield', p.warn, 'Your role cannot read this', 'Ask an owner for costing:read.'],
        }[kind]
        return row({ gap: 7, display: 'flex', alignItems: 'flex-start' },
          img(icon(map[0], 13, map[1]), { marginTop: 1 }),
          col({ gap: 1, display: 'flex' },
            text({ fontSize: 11.5, fontWeight: 600, color: kind === 'error' ? p.danger : p.ink, display: 'flex' }, map[2]),
            text({ fontSize: 10.5, color: p.ink3, display: 'flex', lineHeight: 1.4 }, map[3])))
      }),
    }),

    // ---- table
    cell(p, {
      title: 'Table cells — the three shapes that cover every register',
      spec: 'row 44 / 36 · head 36', span: 3,
      children: [
        row({ gap: 26, display: 'flex', alignItems: 'flex-start' },
          stackCell(p, { title: 'Achara South 4MH', sub: 'ACH-S-4MH · Rig 9' }),
          checkCell(p, { tone: 'warn', label: 'Rate 1.4× usual for barite', detail: 'AFE-014 · compare PO-2026-021' }),
          col({ gap: 1, display: 'flex', alignItems: 'flex-end' },
            money(p, '34,608.00'),
            text({ fontSize: 10, color: p.ink3, display: 'flex' }, '84 sx @ 412.00')),
        ),
        dataTable(p, {
          selectable: false, dense: true, zebra: false,
          columns: [{ key: 'a', label: 'Well · rig', width: 210 }, { key: 'b', label: 'Amount', width: 130, align: 'right' },
            { key: 'c', label: 'Entry check · AFE', width: 300 }],
          rows: [
            { cells: {
              a: stackCell(p, { title: 'Achara South 4MH', sub: 'ACH-S-4MH · Rig 9' }),
              b: money(p, '34,608.00', { size: 11.5 }),
              c: checkCell(p, { tone: 'warn', label: 'Rate 1.4× usual', detail: 'AFE-014 · compare PO-2026-021' }) } },
            { cells: {
              a: stackCell(p, { title: 'Ogini-34', sub: 'OG-34 · Rig 14' }),
              b: money(p, '62,000.00', { size: 11.5 }),
              c: checkCell(p, { tone: 'ok', label: 'Matches PO-2026-118', detail: 'AFE-021 · vendor rate locked' }) } },
          ],
        }),
      ],
    }),

    // ---- spacing / radius / elevation
    cell(p, {
      title: 'Space, radius, elevation', spec: '4pt · r 4/6/8/10/pill', span: 1,
      children: [
        row({ gap: 4, display: 'flex', alignItems: 'flex-end' },
          ...[4, 8, 12, 16, 20, 24, 32, 40].map(v => col({ gap: 3, display: 'flex', alignItems: 'center' },
            box({ width: v, height: v, background: p.primarySoft, border: `1px solid ${p.primaryLine}`, borderRadius: 2 }),
            text({ fontSize: 8.5, color: p.ink3, display: 'flex' }, String(v))))),
        row({ gap: 8, display: 'flex', alignItems: 'center' },
          ...[4, 6, 8, 10].map(r => box({ width: 34, height: 26, borderRadius: r, border: `1px solid ${p.line3}`, background: p.bg2, display: 'flex', alignItems: 'center', justifyContent: 'center',
            }, text({ fontSize: 9, color: p.ink3, display: 'flex' }, String(r)))),
          box({ width: 60, height: 26, borderRadius: 13, border: `1px solid ${p.line3}`, background: p.bg2, display: 'flex', alignItems: 'center', justifyContent: 'center' },
            text({ fontSize: 9, color: p.ink3, display: 'flex' }, 'pill'))),
        spec(p, 'Elevation', 'Three shadows: hairline (resting), lift (hover only), overlay (dialogs). A resting card never floats.'),
      ],
    }),
  ]

  return row({ width: 1600, height: 1560, background: p.bg0, fontFamily: 'Inter', display: 'flex', alignItems: 'stretch' },
    rail(p, { active: null, collapsed: false }),
    col({ flex: 1, minWidth: 0, display: 'flex', height: '100%' },
      topbar(p, { crumbs: [{ label: 'WellSenseIQ' }, { label: 'Design system' }, { label: 'Components', here: true }] }),
      pageHeader(p, {
        eyebrow: 'Design system / v2 · Instrument',
        eyebrowIcon: 'layers',
        title: 'Components',
        lite: '— 24 primitives, a closed set',
        sub: 'Every screen in the product is assembled from the parts below. If a page needs a control that is not on this sheet, the control is added here first — pages never invent one.',
        actions: [button(p, { label: 'Tokens', iconName: 'book' }), button(p, { label: 'Copy CSS variables', iconName: 'copy', variant: 'primary' })],
      }),
      scopeStrip(p, {
        label: 'Mode',
        chips: [{ value: mode === 'dark' ? 'Dark — night shift' : 'Light — porcelain', tone: 'primary' }, { value: 'Density: comfortable' }, { value: 'Motion: reduced' }],
        right: '42 contrast pairs re-measured per theme',
      }),
      col({ flex: 1, padding: '14px 20px', gap: 12, display: 'flex', overflow: 'hidden', height: '100%' },
        row({ gap: 12, display: 'flex', height: 340, alignItems: 'stretch' }, content[0]),
        row({ gap: 12, display: 'flex', height: 210, alignItems: 'stretch' }, content[1], content[2]),
        row({ gap: 12, display: 'flex', height: 226, alignItems: 'stretch' }, content[3], content[5], content[4]),
        row({ gap: 12, display: 'flex', height: 236, alignItems: 'stretch' }, content[6], content[7], content[9]),
        row({ gap: 12, display: 'flex', flex: 1, minHeight: 0, alignItems: 'stretch' }, content[8]),
      ),
      statusBar(p, { left: '24 primitives · 6 type steps · 7 tones · 4 borders', right: 'wcag 2.1 aa · light + dark measured · prefers-reduced-motion honoured' }),
    ),
  )
}

export const height = 1560
