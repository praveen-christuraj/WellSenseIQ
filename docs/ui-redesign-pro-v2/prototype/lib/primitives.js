/**
 * Rendering primitives for the v2 artboards.
 *
 * Satori renders JSX-like trees to SVG. It supports flexbox, borders, radii,
 * shadows, gradients, transforms and absolutely-positioned children — everything
 * a static artboard needs — but it draws no SVG, so icons and charts are emitted
 * as `background-image` data URIs (which satori passes straight through).
 *
 * This is a *drawing harness*, not app code: nothing here is imported by the
 * frontend. It exists so the plan can be argued with pictures.
 */

export const h = (type, style, children) => ({
  type,
  props: style && Object.keys(style).length ? { style, children } : (children ? { children } : {}),
})
export const box = (style, ...children) => h('div', style, children.length === 1 ? children[0] : children)
export const row = (style, ...children) => h('div', { display: 'flex', alignItems: 'center', ...style }, children.length === 1 ? children[0] : children)
export const col = (style, ...children) => h('div', { display: 'flex', flexDirection: 'column', ...style }, children.length === 1 ? children[0] : children)
export const text = (style, content) => h('div', style, content)

/* Satori passes data URIs straight through to the SVG it emits, so the payload
 * must itself be valid ASCII: encodeURIComponent first, then escape any stray
 * character that would break attribute parsing. */
const svgUri = (svg) => {
  // Escape every non-ASCII code unit so the payload survives satori's btoa()
  // re-encoding when it inlines the image.
  const ascii = svg.replace(/[\u0080-\uffff]/g, c => `&#${c.codePointAt(0)};`)
  const encoded = encodeURIComponent(ascii.replace(/\s+/g, ' ').trim())
  return `data:image/svg+xml;charset=utf-8,${encoded.replace(/'/g, '%27').replace(/"/g, '%22')}`
}

/* ------------------------------------------------------------------ icons
 * One set, 24px grid, 1.6 stroke, round joins, currentColor replaced by a literal
 * because an <img> cannot inherit. Same path language as `samples/shell.js`
 * (1.7 stroke) tightened to 1.6 so it matches iX's `icon-md` optical weight.
 */
export const PATHS = {
  overview: '<path d="M3.5 3.5h7v5.5h-7zM13.5 3.5h7v9h-7zM13.5 16.5h7v4h-7zM3.5 12.5h7v8h-7z"/>',
  money: '<rect x="2.8" y="6" width="18.4" height="12" rx="2"/><circle cx="12" cy="12" r="2.6"/><path d="M6 9.6v4.8M18 9.6v4.8"/>',
  ledger: '<path d="M5.5 4h13v16.5l-3-1.7-3 1.7-3-1.7-3 1.7z"/><path d="M8.5 8.5h7M8.5 12h7M8.5 15.5h4"/>',
  droplet: '<path d="M12 3.6s5.8 6 5.8 9.9A5.8 5.8 0 1 1 6.2 13.5C6.2 9.6 12 3.6 12 3.6z"/>',
  chart: '<path d="M4 20V4M4 20h16.2"/><path d="M8 16.4v-4.2M12 16.4V8.6M16 16.4v-6.1M20 16.4v-9"/>',
  drill: '<path d="M9 3.5h6v4.3l-2.2 1.8v5.6L17 17.1v3.4H7v-3.4l4.2-1.9v-5.6L9 7.8z"/>',
  layers: '<path d="m12 3.5 8.4 4.5L12 12.5 3.6 8z"/><path d="m4.6 11.9 7.4 4 7.4-4M4.6 15.7l7.4 4 7.4-4"/>',
  receipt: '<path d="M6 3.6h12v17l-2-1.4-2 1.4-2-1.4-2 1.4-2-1.4-2 1.4z"/><path d="M9 8.2h6M9 11.7h6M9 15.2h3.6"/>',
  report: '<path d="M7 3.5h7l4 4v13H7z"/><path d="M14 3.5v4h4M10 12h5M10 15.5h5"/>',
  search: '<circle cx="11" cy="11" r="6.3"/><path d="m20 20-4.3-4.3"/>',
  bell: '<path d="M6 16.6V11a6 6 0 1 1 12 0v5.6l1.6 2H4.4z"/><path d="M10 20.4a2.2 2.2 0 0 0 4 0"/>',
  help: '<circle cx="12" cy="12" r="8.5"/><path d="M9.7 9.6a2.4 2.4 0 1 1 3.3 2.2c-.7.3-1 .9-1 1.6v.3"/><circle cx="12" cy="16.6" r=".5"/>',
  chevronR: '<path d="m9.6 6 6 6-6 6"/>',
  chevronD: '<path d="m6 9.6 6 6 6-6"/>',
  chevronL: '<path d="m14.4 6-6 6 6 6"/>',
  arrowR: '<path d="M4.5 12h15M13.6 6.1l5.9 5.9-5.9 5.9"/>',
  arrowUpR: '<path d="M7 17 17 7M9.2 7H17v7.8"/>',
  filter: '<path d="M4 5.6h16l-6.2 7.3v5.5L10.2 20v-7.1z"/>',
  sliders: '<path d="M4.5 7.5h8M16.5 7.5h3M4.5 12h3M11.5 12h8M4.5 16.5h10.5M19 16.5h.5"/><circle cx="14.4" cy="7.5" r="2"/><circle cx="9.4" cy="12" r="2"/><circle cx="17.2" cy="16.5" r="2"/>',
  plus: '<path d="M12 5.2v13.6M5.2 12h13.6"/>',
  close: '<path d="m6.4 6.4 11.2 11.2M17.6 6.4 6.4 17.6"/>',
  check: '<path d="m4.8 12.6 4.7 4.7 9.7-10.6"/>',
  download: '<path d="M12 4.2v10.9M7.6 10.9 12 15.3l4.4-4.4"/><path d="M5 19.6h14"/>',
  upload: '<path d="M12 15.2V4.3M7.6 8.7 12 4.3l4.4 4.4"/><path d="M5 19.6h14"/>',
  columns: '<rect x="3.5" y="4.5" width="17" height="15" rx="1.8"/><path d="M9.2 4.5v15M14.8 4.5v15"/>',
  tableDens: '<rect x="3.5" y="4.5" width="17" height="15" rx="1.8"/><path d="M3.5 9.4h17M3.5 14.3h17"/>',
  rows: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  warnTri: '<path d="M12 3.9 20.8 20H3.2z"/><path d="M12 9.4v4.7"/><circle cx="12" cy="17" r=".55"/>',
  warnOct: '<path d="M9.4 3.6h5.2l5.8 5.8v5.2l-5.8 5.8H9.4L3.6 14.6V9.4z"/><path d="M12 7.8v5"/><circle cx="12" cy="16" r=".55"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.4"/><circle cx="12" cy="8" r=".55"/>',
  error: '<circle cx="12" cy="12" r="8.5"/><path d="m9.2 9.2 5.6 5.6M14.8 9.2l-5.6 5.6"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.3V12l3.2 2"/>',
  calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 9.8h17M8 3v3.6M16 3v3.6"/>',
  refresh: '<path d="M19.6 12a7.6 7.6 0 1 1-2.3-5.4L19.6 8.9"/><path d="M19.6 4.4v4.5h-4.5"/>',
  print: '<path d="M7 8V3.6h10V8"/><rect x="3.6" y="8" width="16.8" height="8.4" rx="1.6"/><path d="M7 13.4h10v7H7z"/>',
  save: '<path d="M5 4h10.6L19 7.4V20H5z"/><path d="M8 4v5h7.2V4M8 20v-6h8v6"/>',
  pin: '<path d="m9 3.9 6.1 2-1.4 5.3 3.4 2.8-7.1 1-1.5 6.1-2-7.6L4 11.1l3.6-1.4z"/>',
  spark: '<path d="M12 3.6 13.8 9l5.5 1.8-5.5 1.8L12 18.2l-1.8-5.6L4.7 10.8 10.2 9z"/><path d="M18.6 3.6v3M17.1 5.1h3"/>',
  user: '<circle cx="12" cy="8.4" r="3.4"/><path d="M5 20c.8-3.6 3.6-5.4 7-5.4s6.2 1.8 7 5.4"/>',
  users: '<circle cx="9" cy="8.3" r="3.1"/><path d="M3.6 20c.6-3.3 2.8-5 5.4-5s4.8 1.7 5.4 5"/><path d="M16 5.4a3 3 0 0 1 0 5.6M17.8 15.3c1.8.6 2.9 2.1 3.3 4.7"/>',
  settings: '<circle cx="12" cy="12" r="2.7"/><path d="M12 3.6v2.1M12 18.3v2.1M5 7.7l1.8 1.1M17.2 15.2l1.8 1.1M5 16.3l1.8-1.1M17.2 8.8l1.8-1.1"/>',
  sun: '<circle cx="12" cy="12" r="3.9"/><path d="M12 2.9v2.3M12 18.8v2.3M3 12h2.3M18.7 12h2.3M5.4 5.4l1.6 1.6M17 17l1.6 1.6M18.6 5.4 17 7M7 17l-1.6 1.6"/>',
  moon: '<path d="M20 14.2A8.1 8.1 0 0 1 9.8 4 8.3 8.3 0 1 0 20 14.2z"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  expand: '<path d="M9.2 4.6H4.6v4.6M14.8 4.6h4.6v4.6M9.2 19.4H4.6v-4.6M14.8 19.4h4.6v-4.6"/>',
  external: '<path d="M13.6 4.5h5.9v5.9"/><path d="m19.2 5.1-8.4 8.4"/><path d="M17 14v5.5H4.5V7H10"/>',
  doc: '<path d="M7 3.5h7l4 4v13H7z"/><path d="M14 3.5v4h4"/>',
  link: '<path d="M10.2 13.9a4 4 0 0 0 5.6 0l2.7-2.7a4 4 0 0 0-5.6-5.6l-1.3 1.3"/><path d="M13.8 10.1a4 4 0 0 0-5.6 0l-2.7 2.7a4 4 0 0 0 5.6 5.6l1.3-1.3"/>',
  flag: '<path d="M6 20.4V4"/><path d="M6 4.5h11.2l-2.6 4 2.6 4H6"/>',
  target: '<circle cx="12" cy="12" r="8.3"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1.1"/>',
  bolt: '<path d="M13.2 3.2 5.6 13.6h5.4l-.9 7.2 7.6-10.4H12z"/>',
  gauge: '<path d="M3.9 17.2a8.4 8.4 0 1 1 16.2 0"/><path d="m12 13.2 3.9-3.7"/><circle cx="12" cy="17.2" r="1.4"/>',
  copy: '<rect x="8.6" y="8.6" width="11.6" height="11.6" rx="2"/><path d="M15.4 8.6V5H3.8v11.6h3.6"/>',
  history: '<path d="M4 12a8 8 0 1 0 2.4-5.7L4 8.6"/><path d="M4 4v4.6h4.6"/><path d="M12 8.1v4.2l3 1.8"/>',
  tree: '<rect x="9" y="3.5" width="6" height="4.4" rx="1.2"/><rect x="3" y="15.6" width="6" height="4.4" rx="1.2"/><rect x="15" y="15.6" width="6" height="4.4" rx="1.2"/><path d="M12 7.9v3.4M6 15.6v-2.3h12v2.3"/>',
  database: '<ellipse cx="12" cy="5.8" rx="6.9" ry="2.6"/><path d="M5.1 5.8v12.4c0 1.4 3.1 2.6 6.9 2.6s6.9-1.2 6.9-2.6V5.8"/><path d="M5.1 12c0 1.4 3.1 2.6 6.9 2.6s6.9-1.2 6.9-2.6"/>',
  shield: '<path d="M12 3.3 5.2 5.9v5.5c0 4.3 2.9 7.5 6.8 9.3 3.9-1.8 6.8-5 6.8-9.3V5.9z"/><path d="m9.1 11.6 2 2 3.9-4.3"/>',
  key: '<circle cx="8.4" cy="8.4" r="3.9"/><path d="m11.2 11.2 8 8M16 16l2-2M18.4 18.4l2-2"/>',
  clipboard: '<rect x="5" y="4.4" width="14" height="17" rx="2"/><path d="M9 4.4V2.9h6v1.5M9 10h6M9 13.4h6M9 17h3.4"/>',
  factory: '<path d="M3.4 20.4V9.6l5.4 3.2V9.6l5.4 3.2V5.6h5.4v14.8z"/><path d="M2.2 20.4h19.6"/>',
  wells: '<path d="M4.4 20.4V8.6M4.4 8.6 8 4M4.4 8.6 1 4"/><path d="M12 20.4V6.4M12 6.4l3.4-3.2M12 6.4 8.6 3.2"/><path d="M19.6 20.4V10.6M19.6 10.6l3-3"/>',
  fuel: '<rect x="4" y="4.4" width="9" height="16.2" rx="1.5"/><path d="M6.4 7.4h4.2M13 9.2h2.4l1.8 2v6.1a1.8 1.8 0 0 1-3.6 0v-4.5"/>',
  balance: '<path d="M12 4.2v15.6M7 19.8h10"/><path d="M12 6.6 4.6 9.4l2.6 4.6 2.6-4.6z"/><path d="m12 6.6 7.4 2.8-2.6 4.6-2.6-4.6z"/>',
  microscope: '<path d="M9 4.6h3.4v6.6H9z"/><path d="M10.7 11.2v3.2"/><path d="M6.4 20.4h12"/><path d="M7.6 20.4a6 6 0 0 1 8.2-8.5"/>',
  water: '<path d="M12 3.6c2.6 3 5 6.4 5 9.6a5 5 0 0 1-10 0c0-3.2 2.4-6.6 5-9.6z"/><path d="M9.4 14.4a2.6 2.6 0 0 0 2.6 2.4"/>',
  cube: '<path d="m12 3.4 7.6 4.1v9.1L12 20.6l-7.6-4V7.5z"/><path d="M4.4 7.5 12 11.6l7.6-4.1M12 11.6v9"/>',
  task: '<rect x="3.8" y="4.2" width="16.4" height="16.4" rx="2.4"/><path d="m7.8 12.2 2.7 2.7 5.7-6"/>',
  send: '<path d="M20.4 3.6 3.9 10.2l6.6 2.4 2.4 6.6z"/><path d="m10.5 12.6 4.5-4.5"/>',
  gaugeState: '<circle cx="12" cy="12" r="8.4"/><path d="M12 12l3.6-3.4"/>',
  drag: '<circle cx="9" cy="8" r="1.1"/><circle cx="15" cy="8" r="1.1"/><circle cx="9" cy="12" r="1.1"/><circle cx="15" cy="12" r="1.1"/><circle cx="9" cy="16" r="1.1"/><circle cx="15" cy="16" r="1.1"/>',
  split: '<rect x="3.5" y="6.6" width="10.6" height="10.8" rx="1.8"/><path d="M14.1 12h3.1M17.2 9.2 20.2 12l-3 2.8"/>',
  book: '<path d="M4.4 5.2c2.6-.9 5.3-.9 7.6.6v14c-2.3-1.5-5-1.5-7.6-.6z"/><path d="M19.6 5.2c-2.6-.9-5.3-.9-7.6.6v14c2.3-1.5 5-1.5 7.6-.6z"/>',
}

export const icon = (name, size = 16, color = '#0C1820', stroke = 1.6) => {
  const path = PATHS[name] || PATHS.info
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="${color}" stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round">${path}</svg>`
  return { uri: svgUri(svg), size }
}
export const img = (ic, style) => ({
  type: 'img',
  props: { src: ic.uri, width: ic.size, height: ic.size, style: style ?? {} },
})

/* ------------------------------------------------------------------ meters
 * A horizontal track + fill, drawn as one SVG so it scales to any width. Both
 * Fiori (`object-number` with a bar) and iX (`ix-kpi`) put a share bar under a
 * KPI figure: it is the cheapest way to say "of what".
 */
export function bar({ width, height = 4, value, track, fill, radius = 2, ticks = [] }) {
  const w = 240
  const pct = Math.max(0, Math.min(1, value))
  const tickMarkup = ticks.map(t => `<rect x="${(w * Math.max(0, Math.min(1, t))).toFixed(2)}" y="0" width="1" height="${height}" fill="#FFFFFF" opacity="0.85"/>`).join('')
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${height}" preserveAspectRatio="none" width="${width}" height="${height}">
    <rect x="0" y="0" width="${w}" height="${height}" rx="${radius}" fill="${track}"/>
    <rect x="0" y="0" width="${(w * pct).toFixed(2)}" height="${height}" rx="${radius}" fill="${fill}"/>
    ${tickMarkup}
  </svg>`
  return { uri: svgUri(svg) }
}

/** A sparkline. `points` are 0…1. */
export function spark({ width, height, points, color, fill, dashed = false, area = false }) {
  const w = 300, hh = 100
  const d = points.map((p, i) => {
    const x = (i / (points.length - 1)) * w
    const y = hh - Math.max(0.02, Math.min(1, p)) * (hh - 6) - 3
    return `${i === 0 ? 'M' : 'L'}${x.toFixed(2)} ${y.toFixed(2)}`
  }).join(' ')
  const areaPath = `${d} L${w} ${hh} L0 ${hh} Z`
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${hh}" preserveAspectRatio="none" width="${width}" height="${height}">
    ${area && fill ? `<path d="${areaPath}" fill="${fill}"/>` : ''}
    <path d="${d}" fill="none" stroke="${color}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" ${dashed ? 'stroke-dasharray="5 4"' : ''}/>
  </svg>`
  return { uri: svgUri(svg) }
}

/**
 * Horizontal bars, drawn from satori primitives rather than a nested SVG.
 *
 * Nested SVG images rasterise without text in the PNG pipeline (resvg parses
 * them with its own empty font database), so anything with a label — a bar, an
 * axis, a legend — is composed from real elements: text nodes plus positioned
 * divs. Only geometry-only art (a sparkline path, a dot) stays an image.
 */
export function hbarsBlock(p, { rows, labelWidth = 150, plotWidth, colors, planColor, overColor, ink, ink2, rowH = 27, barH = 13 }) {
  const max = Math.max(...rows.map(r => Math.max(r.value, r.plan ?? 0)))
  const scale = (v) => Math.max(3, Math.round((v / max) * plotWidth))
  return rows.map((r, i) => {
    const over = r.plan != null && r.value > r.plan
    const planW = r.plan != null ? scale(r.plan) : 0
    const barW = scale(r.value)
    const fill = colors[i % colors.length]
    return box({ display: 'flex', alignItems: 'center', height: rowH, gap: 10 },
      text({ width: labelWidth, fontSize: 11.5, color: ink2, display: 'flex', justifyContent: 'flex-end', textAlign: 'right' }, r.label),
      box({ width: plotWidth, height: barH, position: 'relative', display: 'flex', flex: 'none' },
        // Pale band = approved estimate, drawn *behind* the actual bar.
        planW ? box({ position: 'absolute', left: 0, top: 1, width: planW, height: barH - 2, borderRadius: 2, background: planColor }) : null,
        box({ position: 'absolute', left: 0, top: 0, width: barW, height: barH, borderRadius: 3, background: fill }),
        // The over-plan *portion* is brass: colour marks the excess, not the whole bar.
        over ? box({ position: 'absolute', left: planW, top: 0, width: barW - planW, height: barH, borderRadius: '0 3px 3px 0', background: overColor }) : null,
      ),
      row({ gap: 4, display: 'flex', alignItems: 'center', flex: 'none' },
        text({ fontSize: 11.5, fontWeight: 600, color: ink, fontVariantNumeric: 'tabular-nums', display: 'flex', whiteSpace: 'nowrap' }, r.note ?? ''),
        over ? box({ width: 0, height: 0, borderLeft: '4px solid transparent', borderRight: '4px solid transparent', borderBottom: `7px solid ${overColor}`, display: 'flex', marginTop: 2 }) : null,
      ),
    )
  })
}

const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')

export { esc, svgUri }

/**
 * An alpha tint of a hex colour, flattened onto the surface it sits on.
 * satori's PNG pass drops rgba() fills, so a "14% of the tone over card" tint has
 * to be computed as an opaque hex — this is that computation, so the board shows
 * exactly the colour the component will use.
 */
export function tint(hex, on, alpha = 0.14) {
  const to = c => [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16))
  const ha = to(hex), oa = to(on)
  const mix = ha.map((v, i) => Math.round(v * alpha + oa[i] * (1 - alpha)))
  return '#' + mix.map(v => v.toString(16).padStart(2, '0')).join('').toUpperCase()
}
