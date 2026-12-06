/**
 * Design tokens — the single source of truth for the WellSenseIQ interface.
 *
 * Direction: **Slate & Indigo** — the *Tech & SaaS* palette from the attached
 * industry-colour guide, applied as a full enterprise system.
 *
 *   White          60%   surfaces: the page, the cards, the registers
 *   Slate Ink      25%   text, headings, the navigation frame
 *   Indigo         10%   the one action colour, and the focus ring
 *   Lavender Mist   5%   inset sections, selected rows, tinted state
 *
 * Those four share the page in the same proportion the guide prescribes, and the
 * remaining semantic colours (success / warning / danger / info) are chosen to sit
 * *on* them without competing with the accent. Indigo is the only action colour in
 * the product: brass is gone, so nothing on a page can be mistaken for a button.
 *
 * The palette is measured, not asserted. Every text pair below clears WCAG AA on
 * the surface it is actually drawn on — `make ui-check` recomputes the ratios from
 * these tokens, so a future edit cannot quietly break them. Ratios named in the
 * comments are measured on `paper` unless stated otherwise.
 *
 * The app draws at 1:1 (no `#root` density zoom). Type sizes are real CSS pixels:
 * 13.5 base, a 22px page title and a hard 11.5px floor for prose.
 *
 * `src/styles.css` mirrors every value as a `--wcp-*` custom property so plain CSS
 * (rail, cards, print, scrollbars) stays in step. `theme.ts` composes the MUI theme
 * from here; `DataTable` feeds the AG Grid theme from here. Pages never hardcode a
 * colour — they read a token or a `--wcp-*` variable.
 *
 * See docs/ui-redesign-pro-v2/PLAN.md and .agent/memory/design-system.md.
 */

export type Mode = 'light' | 'dark'

/**
 * Brand ramp — indigo. `600` (#4F46E5) is the palette's own accent hex and is the
 * primary action fill: white on it measures 6.29:1, so a primary button is AA at
 * every size. `700` (#4338CA, 7.90:1 on white) is the *ink* form used for text and
 * for the focus ring, because a 10% accent must never be set as body copy at 6.3:1
 * across a dense table. `100` (#E0E7FF) and `50` (#EEF2FF — Lavender Mist) are the
 * tinted surfaces.
 */
export const brand = {
  50: '#EEF2FF',
  100: '#E0E7FF',
  200: '#C7D2FE',
  300: '#A5B4FC',
  400: '#818CF8',
  500: '#6366F1',
  600: '#4F46E5',
  700: '#4338CA',
  800: '#3730A3',
  900: '#312E81',
  950: '#1E1B4B',
} as const

/**
 * Backwards-compatible alias: older files import the ramp as `navy`.
 * It is now the indigo ramp above; no call site needs to change.
 */
export const navy = brand

/**
 * Slate Ink ramp — the 25% of the palette that carries text. `950` (#0F172A) is the
 * palette's own text hex and the navigation frame; the lighter steps are secondary,
 * meta and disabled text, each measured in `surface()` below.
 */
export const slate = {
  50: '#F8FAFC',
  100: '#F1F5F9',
  200: '#E2E8F0',
  300: '#CBD5E1',
  400: '#94A3B8',
  500: '#64748B',
  600: '#475569',
  700: '#334155',
  800: '#1E293B',
  900: '#172033',
  950: '#0F172A',
} as const

/**
 * Lavender Mist — the 5% tint. `175` is the palette pick (#EEF2FF); `100`/`200` are
 * its one-step-deeper relatives for borders and the selected state.
 */
export const lavender = {
  50: '#F5F7FF',
  100: '#EEF2FF',
  200: '#E0E7FF',
  300: '#C7D2FE',
} as const

/**
 * Retained as the warm measured-emphasis family for printed sheets and the IDVS
 * workflow only. It is **no longer** part of the interface palette: indigo is the
 * single accent, so nothing brass may appear on screen chrome, charts or status.
 * The export exists because older modules still import the name.
 */
export const brass = {
  50: '#FBF5E9',
  100: '#F3E7CE',
  200: '#E6CFA0',
  300: '#D6B271',
  400: '#C29344',
  500: '#A87B2D',
  600: '#8E6522',
  700: '#6B4917',
} as const

export const fonts = {
  /** One bundled variable family keeps forms, tables and headings crisp and consistent. */
  ui: '"Inter Variable", Inter, system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif',
  /** Weight, size and spacing carry hierarchy without mixing typefaces. */
  display: '"Inter Variable", Inter, system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif',
  /** Codes, order numbers, checksums, CLI snippets. */
  mono: 'ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, "Liberation Mono", monospace',
} as const

/** 4pt rhythm. Every gap/padding in the app is a multiple of 4. */
export const space = { 0: 0, 1: 4, 2: 8, 3: 12, 4: 16, 5: 20, 6: 24, 7: 28, 8: 32, 10: 40 } as const

/**
 * Radii: 4 / 6 / 8 / 10 / 12 / pill — one radius per component kind, and two never
 * mix inside one component. Controls 6, surfaces (cards, tables, panels) 8,
 * overlays (dialogs, popovers) 10, the IDVS sheet and print 12. Cards moved from
 * 12 to 8 so a resting card stops competing with a dialog; see PLAN.md §3.3.
 */
export const radius = { xs: 4, sm: 6, md: 8, overlay: 10, lg: 12, xl: 12, pill: 999 } as const

/**
 * Density. Control heights 26 / 32 / 38 (Fiori's 2.25rem default and its 1.625rem
 * compact, with 38 kept for touch-forward actions). Grid rows are 44 comfortable
 * or 36 compact — the height at which a two-line cell plus a status line fits at
 * 12.5px — with a 36px header. Touch targets still grow to 44 under
 * `@media (pointer: coarse)`.
 */
export const control = { compact: 26, standard: 32, comfortable: 38, gridRow: 44, gridRowCompact: 36, gridHeader: 36 } as const

export const layout = { railExpanded: 248, railCollapsed: 64, topBar: 56, pageMax: 1680 } as const

/**
 * Motion is limited to state feedback (hover, focus, press, open/close) and is
 * switched off for `prefers-reduced-motion` in `styles.css`. No decorative or
 * looping motion anywhere in the product. Nothing exceeds 260ms; a list never
 * staggers more than five rows.
 */
export const motion = {
  instant: '80ms',
  fast: '120ms',
  base: '170ms',
  slow: '220ms',
  /** Overlays, trays and bottom sheets — enter only. */
  enterDuration: '260ms',
  /** Fast in, gentle settle — for anything that appears. */
  enter: 'cubic-bezier(0.16, 1, 0.3, 1)',
  /** Standard for small state changes such as hover and focus. */
  standard: 'cubic-bezier(0.2, 0, 0, 1)',
  ease: 'cubic-bezier(0.2, 0, 0, 1)',
  easeEnter: 'cubic-bezier(0.16, 1, 0.3, 1)',
} as const

/**
 * Printed and on-screen IDVS sheet. The sheet is true black on white in every app theme.
 * Trebuchet MS matches the reference workbook; the PDF uses Helvetica (Arial-metric) because jsPDF
 * bundles only the standard PDF fonts, and its sizes are the reference sizes scaled to fit A4 landscape.
 */
export const idvsSheet = {
  ink: '#000000',
  paper: '#FFFFFF',
  fontFamily: '"Trebuchet MS", Arial, Helvetica, sans-serif',
  excelFontName: 'Trebuchet MS',
  pdfFontFamily: 'helvetica',
  /** Reference workbook point sizes (RIG-11): title 18, headings and body 14, descriptions 13. */
  referencePt: { title: 18, heading: 14, body: 14, description: 13 },
  /** A4 landscape cannot hold the 14pt reference columns at 100%; the PDF applies this factor to the reference sizes. */
  pdfScale: 0.72,
} as const

/**
 * Type scale at 1:1 — six steps, one family. Inter Variable everywhere.
 *
 *   h1        22 / 700    the page title, once per page (was 25: a two-clause
 *                         title wrapped under its own actions at 1440px)
 *   h2        17 / 700    a section or panel title (was 21: it competed with h1)
 *   h3        14.5 / 680  a sub-section
 *   label     13.5 / 400-600  form labels, table prose, anything read while working
 *   body      12.5 / 400  secondary prose and table cells
 *   meta      11.5 / 500  units, footnotes, counts — the floor for anything readable
 *   micro     10.5 / 600  eyebrow, table header, axis ticks — labels, not prose
 *   figureXl  26 / 700    a KPI value
 *   figure    15 / 650    an inline total
 *
 * `overline` and `micro` are the same 10.5px label; the eyebrow keeps its measured
 * 1.44px tracking. Nothing a user must read may be set below 11.5px.
 *
 * Every figure — money, depth, counts, durations — carries
 * `font-variant-numeric: tabular-nums` through `.tnum` / `FinancialValue`, so
 * digits do not shimmer when a value updates.
 */
export const typeScale = {
  h1: { fontFamily: fonts.display, fontSize: 22, lineHeight: 1.2, fontWeight: 700, letterSpacing: '-0.028em' },
  h2: { fontFamily: fonts.display, fontSize: 17, lineHeight: 1.28, fontWeight: 700, letterSpacing: '-0.02em' },
  h3: { fontFamily: fonts.display, fontSize: 14.5, lineHeight: 1.34, fontWeight: 700, letterSpacing: '-0.01em' },
  h4: { fontFamily: fonts.display, fontSize: 14.5, lineHeight: 1.34, fontWeight: 700, letterSpacing: '-0.01em' },
  h5: { fontFamily: fonts.ui, fontSize: 13.5, lineHeight: 1.4, fontWeight: 650, letterSpacing: 0 },
  h6: { fontFamily: fonts.ui, fontSize: 12.5, lineHeight: 1.45, fontWeight: 650, letterSpacing: 0 },
  subtitle1: { fontFamily: fonts.ui, fontSize: 13.5, lineHeight: 1.45, fontWeight: 600, letterSpacing: 0 },
  subtitle2: { fontFamily: fonts.ui, fontSize: 12.5, lineHeight: 1.45, fontWeight: 600, letterSpacing: 0 },
  body1: { fontFamily: fonts.ui, fontSize: 13.5, lineHeight: 1.5, fontWeight: 400, letterSpacing: 0 },
  body2: { fontFamily: fonts.ui, fontSize: 12.5, lineHeight: 1.5, fontWeight: 400, letterSpacing: 0 },
  caption: { fontFamily: fonts.ui, fontSize: 11.5, lineHeight: 1.4, fontWeight: 500, letterSpacing: 0 },
  overline: { fontFamily: fonts.ui, fontSize: 10.5, lineHeight: 1.4, fontWeight: 700, letterSpacing: '1.44px' },
} as const

/** A KPI value and an inline total: the two figure roles the product needs. */
export const figure = {
  xl: { fontFamily: fonts.display, fontSize: 26, lineHeight: 1.06, fontWeight: 700, letterSpacing: '-0.03em' },
  md: { fontFamily: fonts.display, fontSize: 15, lineHeight: 1.2, fontWeight: 650, letterSpacing: '-0.012em' },
} as const

/**
 * The surface contract. Every colour a page can draw comes from here, and every
 * value is named for its *role*, not its shade, so a theme swap never needs a
 * component edit.
 *
 * Depth is carried by five background layers and four border weights — the Siemens
 * iX model (background-0…4, border-1…4) — so a card separates from the page with a
 * hairline and no shadow, and a dialog is structural depth rather than a drop
 * shadow.
 *
 *   canvas  floor      the page behind everything
 *   paper   surface    cards, tables, panels
 *   inset   inset      toolbars, query rails, nested fields, footer strips
 *   overlay overlay    dialogs, popovers, menus
 *   selected selected  a chosen row, tile or pressed control
 */
export type SurfaceTokens = {
  /** Page canvas, card surface, and the raised surface above it (menus, dialogs). */
  canvas: string
  paper: string
  /** Pop-overs and dialogs: the layer above `paper`. */
  raised: string
  /** Toolbars, query rails, nested fields and table footer strips. */
  inset: string
  hover: string
  selected: string
  /** Dividers are laid out 1→4, lightest last; `strong` is for control borders. */
  divider: string
  dividerStrong: string
  /** A hairline inside a card — a group separator, not a section rule. */
  dividerFaint: string
  text: string
  textMuted: string
  textDisabled: string
  /**
   * Measured-emphasis ink: the colour of a variance figure, a target line and the
   * eyebrow. It is the indigo `700` in light mode and the lavender `300` in dark,
   * so an emphasised number is never confusable with the action colour.
   */
  brassInk: string
  /** The fill form of the same emphasis, for a chart series or a bar. */
  brassFill: string
  /** Keyboard focus ring, drawn outside the control. */
  focus: string
  focusSoft: string
  /** Tinted field used behind KPI icons, chips and the login panel. */
  accentSurface: string
  accentForeground: string
  mutedSurface: string
  /** Ink navigation rail, the app's fixed frame in both themes. */
  rail: string
  railRaised: string
  railText: string
  railMuted: string
  railLine: string
  railHover: string
  railActive: string
  railActiveText: string
  railAccent: string
}

export const surface = (mode: Mode): SurfaceTokens =>
  mode === 'dark'
    ? {
        // Night shift. The rail is the *deepest* slate; the working surface lifts
        // off it in steps, and borders do the separating. Every ratio below is
        // measured against `paper` (#0F172A) unless it says otherwise.
        canvas: '#070B16',
        paper: '#0F172A',
        raised: '#16213C',
        inset: '#0B1222',
        hover: '#172241',
        selected: '#1E2A4D',
        divider: '#21304F',
        dividerStrong: '#31456B',
        dividerFaint: '#182340',
        text: '#F1F5F9',        // 16.30:1 on paper
        textMuted: '#C3CEDF',   // 11.23:1 — secondary prose
        textDisabled: '#AEBACE',// 9.11:1 — meta text, never a hole in the page
        brassInk: '#C4B5FD',    // 9.67:1 — lavender ink for a measured figure
        brassFill: '#A78BFA',   // 6.56:1 — the same emphasis as a fill/series
        focus: '#A5B4FC',       // 8.96:1 — the ring, always visible on every layer
        focusSoft: 'rgba(165, 180, 252, 0.24)',
        accentSurface: '#1E2A4D',
        accentForeground: '#C4B5FD',
        mutedSurface: '#0B1222',
        rail: '#070B16',
        railRaised: '#131C33',
        railText: '#E2E8F0',    // 14.48:1 on the rail
        railMuted: '#94A3B8',   // 6.96:1 on the rail
        railLine: 'rgba(199, 210, 254, 0.12)',
        railHover: 'rgba(199, 210, 254, 0.07)',
        railActive: 'rgba(129, 140, 248, 0.20)',
        railActiveText: '#E0E7FF',
        railAccent: '#A5B4FC',  // 8.96:1 on the rail
      }
    : {
        // Daylight. White is 60% of the page; the canvas is a half-step of Slate
        // so white cards separate from it without a shadow, and Lavender Mist is
        // the 5% inset. Ratios measured on `paper` (#FFFFFF).
        canvas: '#F6F7FB',
        paper: '#FFFFFF',
        raised: '#FFFFFF',
        inset: '#F8FAFC',
        hover: '#F4F6FC',
        selected: '#EEF2FF',
        divider: '#E4E8F2',
        dividerStrong: '#C9D1E3',
        dividerFaint: '#EEF1F8',
        text: '#0F172A',        // 17.85:1 on paper, 16.68:1 on canvas
        textMuted: '#475569',   // 7.58:1 on paper, 7.08:1 on canvas
        textDisabled: '#54627A',// 6.17:1 on paper, 5.76:1 on canvas
        brassInk: '#4338CA',    // 7.90:1 on paper, 7.07:1 on Lavender Mist
        brassFill: '#6366F1',   // a fill and a chart series only
        focus: '#4338CA',       // 7.90:1 on paper, 7.36:1 on the canvas
        focusSoft: 'rgba(67, 56, 202, 0.16)',
        accentSurface: '#EEF2FF',
        accentForeground: '#4338CA',
        mutedSurface: '#F8FAFC',
        rail: '#0F172A',
        railRaised: '#1A2440',
        railText: '#E2E8F0',    // 14.48:1 on the rail
        railMuted: '#94A3B8',   // 6.96:1 on the rail
        railLine: 'rgba(199, 210, 254, 0.14)',
        railHover: 'rgba(199, 210, 254, 0.08)',
        railActive: 'rgba(129, 140, 248, 0.22)',
        railActiveText: '#E0E7FF',
        railAccent: '#A5B4FC',  // 8.96:1 on the rail
      }

/**
 * Status colours live as `--wcp-tone-<name>-{bg,fg,border}` custom properties in
 * `styles.css` (neutral / info / success / warning / error). They are CSS variables
 * rather than JS tokens because status chips are also rendered inside AG Grid cell
 * renderers, where the React theme context is not guaranteed to be present.
 * Every tone `fg` on its own `bg` clears WCAG AA for the small label text.
 */

/**
 * Semantic palette for MUI (`error`, `warning`, `success`, `info`).
 *
 * These four are deliberately *not* indigo: a status may never be mistaken for an
 * action. Each `main` is AA as text on `paper` (5.02–7.16:1 light, 9.41–12.32:1
 * dark), and each `light` is the tint a chip or an alert is drawn on, with its
 * label in `main`.
 */
export const semantic = (mode: Mode) =>
  mode === 'dark'
    ? {
        error: { main: '#FCA5A5', dark: '#F87171', light: '#331B22', contrastText: '#2A0F14' },
        warning: { main: '#FBBF24', dark: '#F59E0B', light: '#2E2511', contrastText: '#241B04' },
        success: { main: '#4ADE80', dark: '#22C55E', light: '#12291D', contrastText: '#052012' },
        info: { main: '#67E8F9', dark: '#22D3EE', light: '#0E2A33', contrastText: '#04181E' },
      }
    : {
        error: { main: '#B42318', dark: '#912018', light: '#FEF1F0', contrastText: '#FFFFFF' },
        warning: { main: '#92400E', dark: '#7A350B', light: '#FEF6E7', contrastText: '#FFFFFF' },
        success: { main: '#15803D', dark: '#116632', light: '#EEF8F1', contrastText: '#FFFFFF' },
        info: { main: '#0E7490', dark: '#0B5C73', light: '#ECF6F9', contrastText: '#FFFFFF' },
      }

/**
 * Visualization-only colour order. Charts need more categorical separation than
 * the application chrome. Planned and actual are the two roles that carry meaning
 * — indigo for plan, slate for actual — and the rest is a colour-blind-aware
 * categorical sequence. Colour is assigned by category, never by rank, so
 * filtering a visual never repaints the world. These are not action or status
 * colours: no series may be read as "the button".
 */
export const chartPalette = (mode: Mode) => {
  const s = surface(mode)
  return {
    planned: mode === 'dark' ? '#A5B4FC' : '#4F46E5',
    actual: mode === 'dark' ? '#94A3B8' : '#334155',
    adjusted: mode === 'dark' ? '#67E8F9' : '#0E7490',
    series: mode === 'dark'
      ? [
          '#818CF8', '#67E8F9', '#94A3B8', '#4ADE80', '#FBBF24', '#F472B6',
          '#A78BFA', '#38BDF8', '#FCA5A5', '#2DD4BF', '#C4B5FD', '#FDBA74',
        ]
      : [
          '#4F46E5', '#0E7490', '#475569', '#15803D', '#B45309', '#BE185D',
          '#7C3AED', '#0369A1', '#B42318', '#0F766E', '#6D28D9', '#C2410C',
        ],
    axis: s.textMuted,
    grid: s.divider,
    surface: s.paper,
  }
}

/**
 * Three shadows only: a resting hairline, a hover lift and the overlay. A resting
 * card does not float — separation is `paper` on `canvas` plus a `divider`. Light
 * mode uses a slate-tinted shadow so a lift reads as depth, not as grey.
 */
export const shadow = (mode: Mode) => {
  const dark = mode === 'dark'
  return {
    /** Cards and outlined paper — a hairline, not a float. */
    subtle: dark ? '0 1px 2px rgba(3, 7, 18, 0.40)' : '0 1px 2px rgba(15, 23, 42, 0.05)',
    /** App bar and sticky toolbars. */
    bar: dark ? '0 1px 0 rgba(3, 7, 18, 0.5)' : '0 1px 2px rgba(15, 23, 42, 0.05)',
    /** Hover lift and menus/popovers. */
    raised: dark
      ? '0 8px 22px -8px rgba(3, 7, 18, 0.70)'
      : '0 8px 22px -8px rgba(15, 23, 42, 0.18)',
    /** Hover lift alias, for surfaces that distinguish rest from hover. */
    hover: dark ? '0 8px 22px -8px rgba(3, 7, 18, 0.70)' : '0 8px 22px -8px rgba(15, 23, 42, 0.16)',
    /** Dialogs and the modal backdrop edge. */
    overlay: dark
      ? '0 26px 56px -18px rgba(3, 7, 18, 0.78)'
      : '0 26px 56px -18px rgba(15, 23, 42, 0.30)',
  }
}

/** AG Grid theming params, kept here so the grid always matches the MUI surfaces. */
export const gridThemeParams = (mode: Mode) => {
  const s = surface(mode)
  const dark = mode === 'dark'
  return {
    accentColor: s.focus,
    backgroundColor: s.paper,
    borderColor: s.divider,
    foregroundColor: s.text,
    headerBackgroundColor: s.inset,
    headerTextColor: s.textMuted,
    headerFontWeight: 700,
    fontFamily: fonts.ui,
    fontSize: 12,
    rowHoverColor: s.hover,
    oddRowBackgroundColor: dark ? '#0C1324' : '#FBFCFE',
    chromeBackgroundColor: s.paper,
    // 8 (not the quartz default 10) tightens cell padding and the pagination bar
    // to match the 36/44px row heights above.
    spacing: 8,
  }
}

/**
 * Operations console — sub-tokens for the module-only workbench layer under
 * `/operations/*` (plan: docs/reviews/well-operations-console-plan.md §5).
 *
 * Deliberately additive and colour-free: every value references an existing
 * token, radius, motion step or font, so the console reads as the same product
 * at a denser setting — an ERP workbench, not a new brand. The CSS mirror lives
 * in `styles.css` as `--wcp-ops-*`; keep them in sync. Nothing outside
 * `/operations/*` consumes these.
 */
export const ops = {
  /** Rail scoped to one well/scope on console pages. */
  railWidth: 214,
  /** Workbench geometry. */
  rowHeight: 40,
  rowHeightStateful: 46,
  gridHeader: 40,
  /** Page header: taller than the app bar's default density on purpose. */
  pageHeaderHeight: 96,
  /** Type (IBM Plex Mono / Inter already loaded app-wide). */
  type: {
    title: { fontFamily: fonts.display, fontSize: 21, lineHeight: 1.25, fontWeight: 800, letterSpacing: '-0.028em' },
    fact: { fontFamily: fonts.ui, fontSize: 9.8, lineHeight: 1.4, fontWeight: 400 },
    eyebrow: { fontFamily: fonts.ui, fontSize: 8.8, lineHeight: 1.3, fontWeight: 700, letterSpacing: '1.1px' },
    body: { fontFamily: fonts.ui, fontSize: 11, lineHeight: 1.5, fontWeight: 400 },
    bodySmall: { fontFamily: fonts.ui, fontSize: 9.8, lineHeight: 1.4, fontWeight: 400 },
    figure: { fontFamily: fonts.mono, fontSize: 9.6, lineHeight: 1.3, fontWeight: 500 },
    kpi: { fontFamily: fonts.ui, fontSize: 25, lineHeight: 1.1, fontWeight: 800, letterSpacing: '-0.02em' },
    kpiRail: { fontFamily: fonts.ui, fontSize: 19, lineHeight: 1.1, fontWeight: 800, letterSpacing: '-0.02em' },
    tableHeader: { fontFamily: fonts.ui, fontSize: 8.8, lineHeight: 1.2, fontWeight: 700, letterSpacing: '0.9px' },
  },
  /** Spend-bar ramp. Accent = logged inside plan; deep indigo = this line's share; red = over plan. */
  spend: {
    logged: brand[600],
    loggedDark: brand[300],
    thisLine: brand[600],
    thisLineDark: brand[300],
    over: '#A3211A',
    overDark: '#E79C97',
    track: 'var(--wcp-ops-spend-track, rgba(13, 27, 34, 0.10))',
    /** The lag decomposition's NPT bucket — a slate that stays legible on both themes. */
    npt: '#3E4C54',
    nptDark: '#A8B6BC',
  },
  /** One scroll region per page; header/filters/footer pinned. */
  hitArea: 44,
} as const

export type OpsTokens = typeof ops

/**
 * Operations v2 — the density and type rules for `/operations/*`.
 *
 * Operations is not a second brand. It renders the same four colours (White, Slate
 * Ink, Indigo, Lavender Mist) at a tighter rhythm — see `styles/operationsV2.css`,
 * where every `--ops-*` token is an alias of a global `--wcp-*` one, and every
 * telemetry signal is the shared semantic family (info / warning / error / accent /
 * success) rather than a private hue.
 *
 * What stays module-specific is the *scale*: a page title inside a dense workbench
 * header, and an 11.5px floor on every label, header and tabular numeral because
 * these screens are read at a distance in a control room.
 */
export const opsV2 = {
  density: {
    compact: { row: 44, header: 36 },
    standard: { row: 52, header: 40 },
    comfortable: { row: 60, header: 42 },
  },
  type: {
    pageTitle: 22,
    sectionTitle: 14.5,
    body: 12.5,
    eyebrow: 11.5,
    mono: 12.5,
    kpi: 26,
  },
} as const
