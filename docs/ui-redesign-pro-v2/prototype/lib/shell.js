/**
 * The shell: navigation rail, top bar, page header, scope strip, status bar.
 *
 * The proposal's structural claim lives here — see PLAN.md §4. What changed
 * against the shipped shell, and why:
 *
 *  1. Rail 264 → 248, collapsible to 64 (iX `size-160`/`size-130`), and the
 *     *collapsed* state gets a hover flyout instead of a pop-up menu, so a
 *     user can still read labels while the rail is narrow (Fiori side-nav).
 *  2. Eight groups instead of ten; "help & guide" and the one-screen
 *     "other managements" stop being rail groups and become ⌘K entries plus a
 *     Workspace section, exactly as Fiori's shell does.
 *  3. The top bar carries breadcrumb + global search + a *count-aware* bell;
 *     page actions never live up here.
 *  4. A 92px page header: eyebrow (where), title (what) + a lighter clause
 *     (why it matters today), one 12.5px subtitle line (scope), actions right.
 *  5. A scope strip under the header — chips for period/rig/well/status, then
 *     "1,432 rows · counted 14:32" on the right. Fiori's `tool-header` turns
 *     this into a sticky bar on scroll; we do the same.
 *  6. A 26px status bar: rows in → rows rendered, server ms, render ms, data
 *     timestamp. It is the fastest way to win an argument about performance.
 */
import { palette, type, layout, radius, control, motion } from './tokens.js'
import { box, col, row, text, img, icon } from './primitives.js'

export const NAV = [
  { label: 'Command', items: [
    { key: 'overview', icon: 'overview', label: 'Overview' },
    { key: 'my-work', icon: 'task', label: 'My work', badge: '7' },
  ] },
  { label: 'Cost control', items: [
    { key: 'dashboard', icon: 'gauge', label: 'Costing dashboard' },
    { key: 'afe', icon: 'ledger', label: 'AFE register' },
    { key: 'daily', icon: 'money', label: 'Daily cost' },
    { key: 'reconcile', icon: 'balance', label: 'Reconciliation', badge: '3' },
    { key: 'mud', icon: 'droplet', label: 'Mud & chemicals' },
    { key: 'analysis', icon: 'chart', label: 'Cost analysis' },
  ] },
  { label: 'Operations', items: [
    { key: 'ops', icon: 'target', label: 'Command centre', flag: true },
    { key: 'reports', icon: 'clipboard', label: 'Daily reports' },
    { key: 'summary', icon: 'tableDens', label: 'Operation summary' },
    { key: 'documents', icon: 'doc', label: 'Documents' },
  ] },
  { label: 'Assets', items: [
    { key: 'rigs', icon: 'factory', label: 'Rigs & portfolio' },
    { key: 'wells', icon: 'wells', label: 'Wells' },
    { key: 'master', icon: 'database', label: 'Master data' },
  ] },
  { label: 'Invoices', items: [
    { key: 'invoices', icon: 'receipt', label: 'Invoice register' },
    { key: 'approvals', icon: 'check', label: 'Approvals', badge: '4', flag: true },
  ] },
  { label: 'Reports', items: [
    { key: 'builder', icon: 'report', label: 'Report builder' },
    { key: 'intel', icon: 'spark', label: 'Cost intelligence' },
    { key: 'usage', icon: 'chart', label: 'Usage reports' },
  ] },
  { label: 'Workspace', items: [
    { key: 'people', icon: 'users', label: 'People & roles' },
    { key: 'security', icon: 'shield', label: 'Security' },
    { key: 'audit', icon: 'history', label: 'Audit log' },
    { key: 'settings', icon: 'settings', label: 'Settings' },
  ] },
]

export function rail(p, { active, collapsed = false }) {
  const ink = p.railText
  const groups = NAV.map(group => col({ marginTop: 8 },
    collapsed
      ? box({ height: 1, background: 'rgba(255,255,255,0.09)', margin: '8px 10px' })
      : text({
        fontSize: 9.5, fontWeight: 700, letterSpacing: 1.35, textTransform: 'uppercase',
        color: p.railMuted, padding: '0 12px 6px', display: 'flex',
      }, group.label),
    ...group.items.map(item => {
      const on = item.key === active
      if (collapsed) return row({ width: 36, height: 32, margin: '1px auto', borderRadius: radius.sm, display: 'flex',
        alignItems: 'center', justifyContent: 'center', background: on ? p.railActive : 'transparent' },
        img(icon(item.icon, 17, on ? p.railActiveText : p.railMuted)))
      return row({
        height: 28, borderRadius: radius.sm, padding: '0 10px', gap: 9,
        background: on ? p.railActive : 'transparent',
        color: on ? p.railActiveText : ink,
      },
        img(icon(item.icon, 16, on ? p.railActiveText : p.railMuted), { flex: 'none' }),
        text({ fontSize: 12.5, fontWeight: on ? 600 : 450, letterSpacing: -0.05, flex: 1, minWidth: 0,
          display: 'flex', alignItems: 'center', overflow: 'hidden', whiteSpace: 'nowrap', textOverflow: 'ellipsis' }, item.label),
        item.flag ? box({ width: 5, height: 5, borderRadius: 3, background: on ? p.railActiveText : p.railMuted, opacity: 0.85 }) : null,
        item.badge ? box({
          minWidth: 17, height: 17, borderRadius: 9, background: 'rgba(211,172,106,0.22)', color: '#EBD3A4',
          fontSize: 10, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '0 4px',
        }, item.badge) : null,
      )
    })
  ))

  return col({
    width: collapsed ? layout.railCollapsed : layout.railExpanded, flex: 'none',
    height: '100%', background: p.rail, color: ink, display: 'flex',
  },
    // Brand
    row({ height: 58, padding: collapsed ? '0' : '0 16px', gap: 10, alignItems: 'center', justifyContent: collapsed ? 'center' : 'flex-start',
      borderBottom: '1px solid rgba(255,255,255,0.07)' },
      box({ width: 26, height: 26, borderRadius: 7, background: 'rgba(111,179,186,0.18)', border: '1px solid rgba(111,179,186,0.34)',
        display: 'flex', alignItems: 'center', justifyContent: 'center' },
        img(icon('gaugeState', 16, '#8FD3D8', 1.7))),
      collapsed ? null : col({ gap: 0 },
        text({ fontSize: 14.5, fontWeight: 700, letterSpacing: -0.3, color: '#F2F8F8', lineHeight: 1.15, display: 'flex' }, 'WellSenseIQ'),
        text({ fontSize: 9, fontWeight: 650, letterSpacing: 1.5, textTransform: 'uppercase', color: p.railMuted, marginTop: 2, display: 'flex' }, 'Well operations'),
      ),
    ),
    // Workspace switcher
    collapsed ? null : row({ margin: '10px 10px 4px', padding: '7px 9px', gap: 9, borderRadius: radius.md,
      background: 'rgba(255,255,255,0.05)', border: '1px solid rgba(255,255,255,0.09)' },
      box({ width: 24, height: 24, borderRadius: 6, background: 'rgba(211,172,106,0.16)', color: '#EBD3A4', fontSize: 9.5, fontWeight: 700,
        display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none' }, 'NU'),
      col({ flex: 1, minWidth: 0 },
        text({ fontSize: 12, fontWeight: 600, color: '#E4ECEE', display: 'flex', whiteSpace: 'nowrap', overflow: 'hidden' }, 'Niger Delta Upstream'),
        text({ fontSize: 9, color: p.railMuted, letterSpacing: 0.9, textTransform: 'uppercase', fontWeight: 650, marginTop: 1, display: 'flex' }, 'Production · NG'),
      ),
      img(icon('chevronD', 13, p.railMuted)),
    ),
    col({ flex: 1, padding: collapsed ? '4px 6px 8px' : '2px 8px 8px', display: 'flex', overflow: 'hidden' }, groups),
    // Footer
    row({ padding: collapsed ? '10px 0' : '10px 12px', gap: 9, borderTop: '1px solid rgba(255,255,255,0.08)', justifyContent: collapsed ? 'center' : 'flex-start' },
      box({ width: 26, height: 26, borderRadius: 13, background: 'rgba(111,179,186,0.16)', color: '#CDEDF0', fontSize: 10, fontWeight: 700,
        display: 'flex', alignItems: 'center', justifyContent: 'center', border: '1px solid rgba(111,179,186,0.3)' }, 'AE'),
      collapsed ? null : col({ flex: 1 },
        text({ fontSize: 11.5, fontWeight: 600, color: '#E4ECEE', display: 'flex' }, 'Adeola Eze'),
        text({ fontSize: 9.5, color: p.railMuted, display: 'flex', marginTop: 1 }, 'Workspace owner'),
      ),
      collapsed ? null : img(icon('chevronD', 13, p.railMuted)),
    ),
  )
}

export function topbar(p, { crumbs, compact = false }) {
  return row({ height: layout.topBar, flex: 'none', padding: '0 16px 0 18px', gap: 12,
    background: p.bg1, borderBottom: `1px solid ${p.line3}`, display: 'flex' },
    row({ gap: 7, flex: 1, minWidth: 0 },
      ...crumbs.flatMap((c, i) => [
        i ? text({ fontSize: 12, color: p.ink3, display: 'flex' }, '/') : null,
        c.here
          ? text({ fontSize: 12.5, fontWeight: 650, color: p.ink, display: 'flex', whiteSpace: 'nowrap' }, c.label)
          : text({ fontSize: 12.5, color: p.ink2, display: 'flex', whiteSpace: 'nowrap' }, c.label),
      ]).filter(Boolean),
    ),
    // Global search — Fiori shellbar keeps it here and nowhere else.
    compact ? null : row({ width: 268, height: 32, borderRadius: radius.sm, border: `1px solid ${p.line2}`, background: p.bg2, padding: '0 8px', gap: 7 },
      img(icon('search', 15, p.ink3)),
      text({ fontSize: 12, color: p.ink3, flex: 1, display: 'flex' }, 'Search or jump to…'),
      row({ gap: 3 },
        box({ padding: '1px 5px', borderRadius: 4, border: `1px solid ${p.line2}`, fontSize: 9.5, color: p.ink3, fontWeight: 600, display: 'flex' }, 'Ctrl'),
        box({ padding: '1px 5px', borderRadius: 4, border: `1px solid ${p.line2}`, fontSize: 9.5, color: p.ink3, fontWeight: 600, display: 'flex' }, 'K'),
      ),
    ),
    ...[['help', null], ['bell', '4'], ['moon', null]].map(([name, badge]) => box({
      width: 32, height: 32, borderRadius: radius.sm, display: 'flex', alignItems: 'center', justifyContent: 'center', position: 'relative',
    },
      img(icon(name, 17, p.ink2)),
      badge ? row({ position: 'absolute', top: 2, right: 1, minWidth: 14, height: 14, borderRadius: 7, background: p.danger, color: '#FFFFFF',
        fontSize: 8.5, fontWeight: 700, padding: '0 3px', display: 'flex', alignItems: 'center', justifyContent: 'center',
        border: `1.5px solid ${p.bg1}` }, badge) : null,
    )),
    box({ width: 1, height: 20, background: p.line3, margin: '0 2px' }),
    row({ gap: 8 },
      box({ width: 28, height: 28, borderRadius: 14, background: p.primarySoft, color: p.primary, border: `1px solid ${p.primaryLine}`,
        fontSize: 10, fontWeight: 700, display: 'flex', alignItems: 'center', justifyContent: 'center' }, 'AE'),
      img(icon('chevronD', 13, p.ink3)),
    ),
  )
}

/**
 * Page header. `lite` is the part of the title that is a *sentence fragment*
 * rather than a label ("Good morning, Adeola." + "4 need you.") — it is the same
 * size as the title but in `ink3`, because it is the one piece of copy on the
 * page allowed to be a human voice. Fiori calls this a "dynamic page title".
 */
export function pageHeader(p, { eyebrow, eyebrowIcon, title, lite, sub, actions = [], tone = 'brass', tabs }) {
  return col({ padding: '14px 20px 0', background: p.bg1, borderBottom: `1px solid ${p.line3}`, flex: 'none' },
    row({ gap: 8, marginBottom: 5 },
      eyebrowIcon ? img(icon(eyebrowIcon, 12, tone === 'brass' ? p.brassInk : p.primary), {}) : null,
      text({ fontSize: 10, fontWeight: 700, letterSpacing: 1.45, textTransform: 'uppercase', color: tone === 'brass' ? p.brassInk : p.primary, display: 'flex' }, eyebrow),
    ),
    row({ alignItems: 'flex-end', gap: 14, flexWrap: 'wrap' },
      row({ gap: 10, alignItems: 'baseline', flex: '1 1 420px', minWidth: 0, display: 'flex' },
        text({ fontSize: type.h1.size, fontWeight: 700, letterSpacing: `${type.h1.tracking}px`, color: p.ink, lineHeight: 1.12, display: 'flex' }, title),
        lite ? text({ fontSize: type.h1.size, fontWeight: 500, letterSpacing: '-0.5px', color: p.ink3, lineHeight: 1.12, display: 'flex' }, lite) : null,
      ),
      row({ gap: 8, flexWrap: 'wrap', paddingBottom: 2 }, ...actions),
    ),
    sub ? text({ fontSize: 12.5, color: p.ink2, marginTop: 5, lineHeight: 1.5, display: 'flex', maxWidth: 980 }, sub) : null,
    row({ gap: 4, marginTop: 12, display: 'flex', alignItems: 'flex-end' }, ...(tabs ?? [])),
  )
}

/** Scope strip — the query, always visible above the answer it governs. */
export function scopeStrip(p, { label = 'Scope', chips = [], right }) {
  return row({ padding: '8px 20px', gap: 7, background: p.bg2, borderBottom: `1px solid ${p.line3}`, display: 'flex', alignItems: 'center' },
    row({ gap: 5, marginRight: 3 },
      img(icon('filter', 13, p.ink3)),
      text({ fontSize: 9.5, fontWeight: 750, letterSpacing: 1.2, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, label),
    ),
    ...chips.map(c => chip(p, c)),
    row({ height: 24, padding: '0 8px', gap: 4, borderRadius: radius.sm, border: `1px dashed ${p.line2}`, color: p.ink2 },
      img(icon('plus', 12, p.ink2)),
      text({ fontSize: 11.5, fontWeight: 550, display: 'flex' }, 'Add filter'),
    ),
    box({ flex: 1 }),
    right ? text({ fontSize: 11.5, color: p.ink2, display: 'flex', alignItems: 'center', gap: 6 }, right) : null,
  )
}

export function chip(p, { label, value, tone = 'neutral', removable = true }) {
  const toneMap = { neutral: [p.bg1, p.line2, p.ink], brass: [p.brassSoft, p.primaryLine, p.brassInk], primary: [p.primarySoft, p.primaryLine, p.primary],
    warn: [p.warnSoft, p.warn, p.warn], danger: [p.dangerSoft, p.danger, p.danger] }
  const [bg, br, fg] = toneMap[tone]
  return row({ height: 24, borderRadius: radius.sm, border: `1px solid ${tone === 'neutral' ? p.line2 : br}`,
    background: tone === 'neutral' ? p.bg1 : bg, padding: removable ? '0 5px 0 8px' : '0 8px', gap: 5 },
    label ? text({ fontSize: 9.5, fontWeight: 700, letterSpacing: 0.7, textTransform: 'uppercase', color: p.ink3, display: 'flex' }, label) : null,
    value ? text({ fontSize: 11.5, fontWeight: 600, color: fg, display: 'flex', whiteSpace: 'nowrap' }, value) : null,
    removable ? img(icon('close', 11, p.ink3), { marginLeft: 1 }) : null,
  )
}

export function statusBar(p, { left, right }) {
  return row({ height: layout.statusBar, flex: 'none', padding: '0 14px', gap: 14, background: p.bg2, borderTop: `1px solid ${p.line3}` },
    text({ fontSize: 10.5, color: p.ink3, display: 'flex', gap: 6, alignItems: 'center' }, left),
    box({ flex: 1 }),
    text({ fontSize: 10.5, color: p.ink3, display: 'flex' }, right),
  )
}

/* ------------------------------------------------------------------ buttons
 * Four variants only, matching iX `ix-button`: primary (filled accent), secondary
 * (outlined), tertiary (ghost), danger. Sizes 28/32/38. Icon buttons are square.
 */
export function button(p, { label, iconName, variant = 'secondary', size = 'md', disabled, mono }) {
  const hgt = size === 'sm' ? control.sm : size === 'lg' ? control.lg : control.md
  const pad = size === 'sm' ? '0 9px' : size === 'lg' ? '0 16px' : '0 12px'
  const fs = size === 'sm' ? 11.5 : 12.5
  const map = {
    primary: { bg: p.primary, fg: p.onPrimary, bd: p.primary },
    secondary: { bg: p.bg1, fg: p.ink, bd: p.line2 },
    tertiary: { bg: 'transparent', fg: p.ink2, bd: 'transparent' },
    danger: { bg: p.bg1, fg: p.danger, bd: p.line2 },
    soft: { bg: p.primarySoft, fg: p.primary, bd: p.primaryLine },
  }[variant]
  return row({ height: hgt, padding: pad, gap: 6, borderRadius: radius.sm, background: map.bg, border: `1px solid ${map.bd}`,
    opacity: disabled ? 0.5 : 1, flex: 'none' },
    iconName ? img(icon(iconName, size === 'sm' ? 14 : 15, map.fg)) : null,
    text({ fontSize: fs, fontWeight: variant === 'primary' ? 600 : 550, color: map.fg, display: 'flex', whiteSpace: 'nowrap',
      fontFamily: mono ? 'JetBrains Mono, monospace' : undefined }, label),
  )
}

export function iconButton(p, { iconName, size = 32, active, label }) {
  return box({ width: size, height: size, borderRadius: radius.sm, display: 'flex', alignItems: 'center', justifyContent: 'center',
    border: active ? `1px solid ${p.primaryLine}` : '1px solid transparent', background: active ? p.primarySoft : 'transparent' },
    img(icon(iconName, 16, active ? p.primary : p.ink2)),
  )
}

/** Card: one subject, a hairline, a header rule, no shadow at rest. */
export function card(p, { title, iconName, sub, meta, action, children, footer, padding = 0, style = {} }) {
  return col({ background: p.bg1, border: `1px solid ${p.line3}`, borderRadius: radius.md, overflow: 'hidden', display: 'flex', ...style },
    title ? row({ padding: '11px 14px', gap: 8, borderBottom: `1px solid ${p.line3}`, alignItems: 'center' },
      iconName ? img(icon(iconName, 15, p.ink2)) : null,
      col({ gap: 1, flex: 1, minWidth: 0 },
        text({ fontSize: 12.5, fontWeight: 680, color: p.ink, letterSpacing: -0.1, display: 'flex' }, title),
        sub ? text({ fontSize: 11, color: p.ink3, display: 'flex' }, sub) : null,
      ),
      meta, action) : null,
    box({ padding, flex: 1, display: 'flex', flexDirection: 'column' }, children),
    footer ? row({ padding: '8px 14px', borderTop: `1px solid ${p.line3}`, background: p.bg2, gap: 8 }, footer) : null,
  )
}

/** Frame every artboard shares. */
export function board(p, { navActive, crumbs, header, scope, content, status, height }) {
  return row({ width: 1600, height, background: p.bg0, fontFamily: 'Inter', display: 'flex', alignItems: 'stretch' },
    rail(p, { active: navActive }),
    col({ flex: 1, minWidth: 0, display: 'flex', height: '100%' },
      topbar(p, { crumbs }),
      pageHeader(p, header),
      scope ? scopeStrip(p, scope) : null,
      col({ flex: 1, padding: '14px 20px', gap: 14, display: 'flex', overflow: 'hidden' }, content),
      status ? statusBar(p, status) : null,
    ),
  )
}
