/**
 * Table and form primitives.
 *
 * Both Fiori (`fd-table`, `fd-tool-header`) and iX (`ix-workflow-steps`,
 * `ix-input`) separate *the data* from *the chrome around it*: a table is a
 * header rule, zebra body, a footer that states its totals, and a toolbar that
 * carries the view controls. That is what these two functions draw.
 */
import { radius, control, type } from './tokens.js'
import { box, col, row, text, img, icon } from './primitives.js'
import { button, iconButton, chip } from './shell.js'

export const GRID_WIDTHS = {
  check: 32, action: 40,
}

/**
 * @param columns  [{ key, label, width, align, mono, sortable, numeric }]
 * @param rows     [{ id, cells: { key: node | string }, tone?, selected?, group? }]
 */
export function dataTable(p, { columns, rows, selectable = true, zebra = true, dense = false, rowHeight, footer }) {
  const h = rowHeight ?? (dense ? control.rowCompact : control.row)
  const totalW = columns.reduce((n, c) => n + c.width, 0) + (selectable ? GRID_WIDTHS.check : 0) + GRID_WIDTHS.action
  return col({ display: 'flex', width: '100%', background: p.bg1 },
    // header
    row({ height: control.head, borderTop: `1px solid ${p.line3}`, borderBottom: `1px solid ${p.line3}`, background: p.bg2, display: 'flex', alignItems: 'stretch' },
      selectable ? box({ width: GRID_WIDTHS.check, display: 'flex', alignItems: 'center', justifyContent: 'center' },
        box({ width: 13, height: 13, borderRadius: 3, border: `1.5px solid ${p.line2}`, background: p.bg1, display: 'flex' })) : null,
      ...columns.map(c => row({ width: c.width, padding: '0 10px', display: 'flex', alignItems: 'center', gap: 4,
        justifyContent: c.align === 'right' ? 'flex-end' : 'flex-start' },
        text({ fontSize: 10.5, fontWeight: 700, letterSpacing: 0.7, textTransform: 'uppercase', color: p.ink3, display: 'flex',
          whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }, c.label),
        c.sortable ? img(icon('chevronD', 10, p.ink3), { opacity: 0.6 }) : null,
      )),
      box({ width: GRID_WIDTHS.action, display: 'flex', alignItems: 'center', justifyContent: 'center' }),
    ),
    ...rows.map((r, i) => col({ display: 'flex' },
      row({ height: h, display: 'flex', alignItems: 'stretch',
        background: r.selected ? p.bg4 : zebra && i % 2 === 1 ? (p.mode === 'dark' ? 'rgba(255,255,255,0.014)' : '#FBFCFC') : p.bg1,
        borderBottom: `1px solid ${p.line4}` },
        selectable ? box({ width: GRID_WIDTHS.check, display: 'flex', alignItems: 'center', justifyContent: 'center' },
          r.selected
            ? box({ width: 13, height: 13, borderRadius: 3, background: p.primary, display: 'flex', alignItems: 'center', justifyContent: 'center' }, img(icon('check', 9, p.onPrimary, 2.4)))
            : box({ width: 13, height: 13, borderRadius: 3, border: `1.5px solid ${p.line2}`, background: p.bg1, display: 'flex' })) : null,
        ...columns.map(c => box({ width: c.width, padding: c.numeric || c.align === 'right' ? '0 10px' : '0 10px',
          display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: c.align === 'right' ? 'flex-end' : 'flex-start', minWidth: 0 },
          r.cells[c.key] ?? null)),
        box({ width: GRID_WIDTHS.action, display: 'flex', alignItems: 'center', justifyContent: 'center' },
          box({ width: 26, height: 26, borderRadius: radius.sm, border: `1px solid ${p.line3}`, background: p.bg1,
            display: 'flex', alignItems: 'center', justifyContent: 'center' }, img(icon('external', 12, p.ink2)))),
      ),
      r.after ? r.after : null,
    )),
    footer ? row({ borderTop: `1px solid ${p.line3}`, background: p.bg2, padding: '9px 14px', gap: 10, display: 'flex', alignItems: 'center' }, ...footer) : null,
  )
}

/** Two-line cell: a name and its scope. The densest useful cell in the product. */
export function stackCell(p, { title, sub, tone = 'default', width }) {
  return col({ minWidth: 0, width, display: 'flex', gap: 1 },
    row({ gap: 5, display: 'flex', alignItems: 'center', minWidth: 0 },
      text({ fontSize: 12.5, fontWeight: 600, color: p.ink, display: 'flex', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }, title),
    ),
    row({ gap: 5, display: 'flex', alignItems: 'center' },
      text({ fontSize: 10.5, color: p.ink3, display: 'flex', whiteSpace: 'nowrap', fontFamily: 'inherit' }, sub),
    ),
  )
}

/** A cell with a status chip and a second line of evidence. */
export function checkCell(p, { tone, label, detail }) {
  const c = { ok: p.ok, warn: p.warn, danger: p.danger, neutral: p.ink3 }[tone]
  return row({ gap: 5, display: 'flex', alignItems: 'flex-start', minWidth: 0 },
    box({ marginTop: 5, width: 5, height: 5, borderRadius: 3, background: c, flex: 'none' }),
    col({ gap: 1, minWidth: 0, display: 'flex' },
      text({ fontSize: 11.5, color: tone === 'neutral' ? p.ink2 : c, fontWeight: 550, display: 'flex', whiteSpace: 'nowrap' }, label),
      detail ? text({ fontSize: 10, color: p.ink3, display: 'flex', whiteSpace: 'nowrap' }, detail) : null,
    ),
  )
}

export function money(p, v, { strong = true, size = 12.5 } = {}) {
  return text({ fontSize: size, fontWeight: strong ? 620 : 450, color: p.ink, fontVariantNumeric: 'tabular-nums', display: 'flex',
    justifyContent: 'flex-end', width: '100%', whiteSpace: 'nowrap' }, v)
}

/* ------------------------------------------------------------------ forms */
export function field(p, { label, value, placeholder, width, helper, error, required, iconName, trailing, multiline, height, mono }) {
  return col({ width, gap: 4, display: 'flex' },
    row({ gap: 3, display: 'flex', alignItems: 'center' },
      text({ fontSize: 11.5, fontWeight: 600, color: error ? p.danger : p.ink2, display: 'flex' }, label),
      required ? text({ fontSize: 11.5, color: p.danger, display: 'flex' }, '*') : null,
    ),
    row({ height: height ?? control.md, borderRadius: radius.sm, background: p.bg1,
      border: `1px solid ${error ? p.danger : p.line2}`, padding: '0 9px', gap: 6, display: 'flex', alignItems: 'center' },
      iconName ? img(icon(iconName, 14, p.ink3)) : null,
      text({ fontSize: 12.5, color: value ? p.ink : p.ink3, flex: 1, display: 'flex', whiteSpace: 'nowrap', overflow: 'hidden',
        fontFamily: mono ? 'ui-monospace, monospace' : undefined }, value || placeholder || ''),
      trailing ? img(icon(trailing, 13, p.ink3)) : null,
    ),
    helper ? text({ fontSize: 10.5, color: error ? p.danger : p.ink3, display: 'flex', lineHeight: 1.4 }, helper) : null,
  )
}

export function select(p, { label, value, width, helper }) {
  return field(p, { label, value, width, helper, trailing: 'chevronD' })
}

export function segmented(p, { options, active, height = 28, width }) {
  return row({ height, width, borderRadius: radius.sm, border: `1px solid ${p.line2}`, background: p.bg2, padding: 2, gap: 1, display: 'flex' },
    ...options.map(o => box({ flex: 1, height: '100%', borderRadius: radius.xs, display: 'flex', alignItems: 'center', justifyContent: 'center',
      background: o === active ? p.bg1 : 'transparent', boxShadow: o === active ? p.shadow : 'none',
      border: o === active ? `1px solid ${p.line3}` : '1px solid transparent' },
      text({ fontSize: 11.5, fontWeight: o === active ? 650 : 500, color: o === active ? p.ink : p.ink2, display: 'flex' }, o))),
  )
}

/** A caution with the product's grammar: fact → consequence → action. */
export function caution(p, { tone = 'warn', fact, consequence, action, ifNothing }) {
  const map = { warn: [p.warnSoft, p.warn], danger: [p.dangerSoft, p.danger], info: [p.infoSoft, p.info], ok: [p.okSoft, p.ok] }
  const [bg, fg] = map[tone]
  return row({ gap: 9, padding: '9px 11px', borderRadius: radius.sm, background: bg, borderLeft: `3px solid ${fg}`, display: 'flex', alignItems: 'flex-start' },
    img(icon(tone === 'danger' ? 'warnOct' : tone === 'ok' ? 'check' : 'warnTri', 14, fg), { marginTop: 1, flex: 'none' }),
    col({ gap: 2, flex: 1, minWidth: 0, display: 'flex' },
      text({ fontSize: 12, fontWeight: 600, color: p.ink, display: 'flex', lineHeight: 1.4 }, fact),
      consequence ? text({ fontSize: 11, color: p.ink2, display: 'flex', lineHeight: 1.45 }, consequence) : null,
      ifNothing ? text({ fontSize: 10.5, color: p.ink3, display: 'flex', lineHeight: 1.45 }, ifNothing) : null,
    ),
    action ?? null,
  )
}

export function toolbar(p, { searchPlaceholder = 'Search records…', filters = 0, extras = [], count }) {
  return row({ padding: '8px 12px', gap: 8, borderBottom: `1px solid ${p.line3}`, background: p.bg1, display: 'flex', alignItems: 'center' },
    row({ width: 260, height: 30, borderRadius: radius.sm, border: `1px solid ${p.line2}`, background: p.bg1, padding: '0 8px', gap: 6, display: 'flex', alignItems: 'center' },
      img(icon('search', 14, p.ink3)),
      text({ fontSize: 12, color: p.ink3, flex: 1, display: 'flex' }, searchPlaceholder)),
    button(p, { label: filters ? `Filters · ${filters}` : 'Filters', iconName: 'filter', variant: filters ? 'soft' : 'tertiary', size: 'md' }),
    ...extras.map(e => e),
    box({ flex: 1 }),
    text({ fontSize: 11.5, color: p.ink3, display: 'flex', alignItems: 'center', gap: 5 },
      row({ gap: 4, display: 'flex', alignItems: 'center' },
        text({ fontSize: 11.5, fontWeight: 700, color: p.ink, display: 'flex', fontVariantNumeric: 'tabular-nums' }, count[0]),
        text({ fontSize: 11.5, color: p.ink3, display: 'flex' }, `of ${count[1]} records · server-counted`))),
  )
}

export function pagination(p, { page = 1, pages = 58, size = 25, rendered = 25, matched = 1432 }) {
  return row({ padding: '8px 12px', gap: 6, borderTop: `1px solid ${p.line3}`, background: p.bg1, display: 'flex', alignItems: 'center' },
    ...[1, 2, 3].map(n => box({ width: 26, height: 26, borderRadius: radius.xs, display: 'flex', alignItems: 'center', justifyContent: 'center',
      background: n === page ? p.primarySoft : 'transparent', border: `1px solid ${n === page ? p.primaryLine : 'transparent'}` },
      text({ fontSize: 11.5, fontWeight: n === page ? 700 : 500, color: n === page ? p.primary : p.ink2, display: 'flex' }, String(n)))),
    text({ fontSize: 11.5, color: p.ink3, display: 'flex', padding: '0 4px' }, '…'),
    box({ width: 26, height: 26, borderRadius: radius.xs, display: 'flex', alignItems: 'center', justifyContent: 'center' },
      text({ fontSize: 11.5, color: p.ink2, display: 'flex' }, String(pages))),
    row({ gap: 5, marginLeft: 10, alignItems: 'center', display: 'flex' },
      text({ fontSize: 11.5, color: p.ink3, display: 'flex' }, 'Rows'),
      row({ gap: 4, height: 26, padding: '0 7px', borderRadius: radius.xs, border: `1px solid ${p.line2}`, display: 'flex', alignItems: 'center' },
        text({ fontSize: 11.5, color: p.ink, display: 'flex' }, String(size)), img(icon('chevronD', 11, p.ink3))),
    ),
    box({ flex: 1 }),
    text({ fontSize: 11, color: p.ink3, display: 'flex' }, `Rendered ${rendered} of ${matched.toLocaleString()} matched · go to page 1 of ${pages}`),
  )
}
