/**
 * WellSenseIQ "Instrument" redesign — token set, v2 proposal.
 *
 * Every value here is either (a) copied from the shipped `frontend/src/designSystem.ts`
 * so the proposal stays recognisably the same product, or (b) a deliberate change
 * argued for in `docs/ui-redesign-pro-v2/PLAN.md` §3, with the SAP Fiori / Siemens iX
 * rule it comes from named in the comment.
 *
 * Contrast pairs are measured against the surface they are actually drawn on; the
 * numbers in the comments are WCAG 2.1 ratios computed from these hex values.
 */

export const hex = (h) => h

/* ---------------------------------------------------------------- brand ramp
 * Unchanged from the shipped tokens: deep petrol. The redesign does not re-brand;
 * it changes how the ramp is *used* (petrol becomes a control colour, not a wash).
 */
export const brand = {
  50: '#EEF7F7',
  100: '#D5EBEC',
  200: '#A8D4D8',
  300: '#6FB3BA',
  400: '#3F9099',
  500: '#1D737D',
  600: '#12626B',
  700: '#0F5C64',
  800: '#0A474E',
  900: '#07363C',
}

export const brass = {
  50: '#FBF5E9', 100: '#F3E7CE', 200: '#E6CFA0', 300: '#D6B271',
  400: '#C29344', 500: '#A87B2D', 600: '#8E6522', 700: '#6B4917',
}

/* ------------------------------------------------------------------ iX rule:
 * Siemens iX models colour as 5 background *layers* (0 = app floor, 4 = the
 * lifted layer inside a card) and 4 border weights (1 = high emphasis,
 * 4 = hairlines/dividers). The shipped app has three surfaces and two borders.
 * Adding layers 3–4 is what lets a workbench look layered without shadows.
 */
export const palette = (mode) => mode === 'dark' ? {
  mode: 'dark',
  bg0: '#071210',          // app floor
  bg1: '#0D1A1C',          // card / table surface
  bg2: '#132225',          // header strip, inset field
  bg3: '#17282B',          // popover
  bg4: '#1C2F32',          // selected row, active tile
  line1: '#3A565A',        // high-emphasis border
  line2: '#2C4548',        // default control border
  line3: '#213537',        // divider
  line4: '#182A2C',        // faint rule (group separator inside a card)
  ink: '#E9F0EF',          // 15.6:1 on bg1
  ink2: '#A6B8B9',         // 8.4:1
  ink3: '#7F9599',         // 5.4:1  (meta, units, axis labels)
  primary: '#5FB4BB',
  onPrimary: '#04201F',
  primarySoft: '#193032',
  primaryLine: 'rgba(95,180,187,0.34)',
  brassInk: '#D3AC6A',
  brassSoft: '#2D3129',
  brassFill: '#A87B2D',
  ok: '#6FC59A', okSoft: '#1B322E',
  warn: '#E0B36C', warnSoft: '#2B3027',
  danger: '#EE918A', dangerSoft: '#2D2B2B',
  info: '#8DBFE3', infoSoft: '#1F3138',
  rail: '#060F11', railText: '#DDE7EC', railMuted: '#80959A',
  railActive: 'rgba(95,180,187,0.16)', railActiveText: '#C8E9ED',
  track: '#1B2E31',
  shadow: '0 1px 2px rgba(0,0,0,0.40)',
  shadowRaised: '0 8px 24px -8px rgba(0,0,0,0.70)',
} : {
  mode: 'light',
  bg0: '#F1F4F3',
  bg1: '#FFFFFF',
  bg2: '#F7FAF9',
  bg3: '#FFFFFF',
  bg4: '#EAF1F0',
  line1: '#A9BAB9',
  line2: '#C6D3D2',
  line3: '#DCE5E4',
  line4: '#EDF2F1',
  ink: '#0C1820',          // 17.9:1 on bg1
  ink2: '#475A64',         // 7.2:1 on white, 6.5:1 on the floor  (Fiori's "secondary label", darker than shipped #4F616B)
  ink3: '#5F7079',         // 5.15:1
  primary: '#0F5C64',
  onPrimary: '#FFFFFF',
  primarySoft: '#EAF3F3',
  primaryLine: '#BFD9DA',
  brassInk: '#8E6522',
  brassSoft: '#FBF5E9',
  brassFill: '#A87B2D',
  ok: '#1E7A4C', okSoft: '#E9F4EE',
  warn: '#8A5A10', warnSoft: '#FBF3E2',
  danger: '#A62A22', dangerSoft: '#FBEBEA',
  info: '#1F5C86', infoSoft: '#E9F1F7',
  rail: '#0A171D', railText: '#DDE7EC', railMuted: '#8398A0',
  railActive: 'rgba(111,179,186,0.18)', railActiveText: '#CDEDF0',
  track: '#DDE7E6',
  shadow: '0 1px 2px rgba(12,24,32,0.05)',
  shadowRaised: '0 12px 32px -12px rgba(12,24,32,0.22)',
}

/* Fiori: type is a 6-step hierarchy with a *single* size per step — the design
 * system owns the size, pages never pick a number. 13.5/12.5 body retained. */
export const type = {
  display: { size: 30, line: 1.12, weight: 700, tracking: -0.9 },
  h1: { size: 22, line: 1.2, weight: 700, tracking: -0.6 },
  h2: { size: 17, line: 1.28, weight: 680, tracking: -0.35 },
  h3: { size: 14.5, line: 1.35, weight: 680, tracking: -0.1 },
  label: { size: 13.5, line: 1.45, weight: 400 },
  labelStrong: { size: 13.5, line: 1.45, weight: 600 },
  body: { size: 12.5, line: 1.5, weight: 400 },
  meta: { size: 11.5, line: 1.4, weight: 500 },
  micro: { size: 10.5, line: 1.35, weight: 600, tracking: 0.2 },
  eyebrow: { size: 10, line: 1.3, weight: 700, tracking: 1.5 },
  overline: { size: 10.5, line: 1.3, weight: 700, tracking: 1.1 },
  figureXl: { size: 26, line: 1.05, weight: 700, tracking: -0.8 },
  figure: { size: 15, line: 1.2, weight: 650, tracking: -0.2 },
  figureSm: { size: 12.5, line: 1.2, weight: 600 },
  table: { size: 12.5, line: 1.3, weight: 400 },
  tableHead: { size: 10.5, line: 1.2, weight: 700, tracking: 0.7 },
  mono: { size: 11.5, line: 1.3, weight: 500 },
}

/* 4pt rhythm — unchanged. iX spacing steps 10…140 map onto it exactly. */
export const space = { 1: 4, 2: 8, 3: 12, 4: 16, 5: 20, 6: 24, 7: 28, 8: 32, 10: 40, 12: 48, 14: 56 }

/* iX radii: xs 4 (badges/dots), sm 6 (inputs/buttons), d 8 (cards), lg 10,
 * pill. Change vs shipped: cards go 12 → 8. Fiori containers are squared-off;
 * 12px reads "marketing card", 8px reads "panel". One radius per component. */
export const radius = { xs: 4, sm: 6, md: 8, lg: 10, xl: 14, pill: 999 }

/* iX control heights: small 24/26, default 32, large 40 — the proposal keeps
 * 28/32/38 (WCAG 2.5.8 AA needs 24px, touch 44) but *aligns the table row to the
 * control system*: 36 compact / 44 comfortable, header 36. */
export const control = { sm: 26, md: 32, lg: 38, row: 44, rowCompact: 36, head: 36 }

export const layout = {
  railExpanded: 248,
  railCollapsed: 64,
  railFlyout: 248,
  topBar: 56,
  pageHeader: 92,
  scopeStrip: 44,
  statusBar: 26,
}

/* Motion: iX/Fiori both cap UI transitions at 120–200ms and use an easing that
 * decelerates. Same shape as shipped, one token fewer. */
export const motion = {
  fast: 110,
  base: 160,
  enter: 240,
  ease: 'cubic-bezier(0.2, 0, 0, 1)',
}
