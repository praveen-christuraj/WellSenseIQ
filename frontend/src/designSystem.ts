/**
 * Design tokens — the single source of truth for the WellSenseIQ interface.
 *
 * Aesthetic direction: **Petrol & Porcelain** — a quieter cockpit for heavy data.
 * An ink navigation frame around lit paper surfaces, petrol as the only action
 * colour, brass for measured emphasis, saturation reserved for exception. The
 * palette is measured, not asserted: every text pair below clears WCAG AA against
 * the surface it is actually drawn on, and `make ui-check` recomputes those ratios
 * from these tokens so a future edit cannot quietly break them.
 *
 * The app draws at 1:1 (no `#root` density zoom). Type sizes here are therefore
 * real CSS pixels: 13.5 base, a 25px page title and a hard 11.5px floor for
 * anything a user must read.
 *
 * The CSS custom properties in `src/styles.css` (`--wcp-*`) mirror these values so
 * plain CSS (rail, cards, print, scrollbars) stays in sync with the MUI theme.
 * `frontend/src/theme.ts` composes the MUI theme from here; `DataTable` feeds the
 * AG Grid theme from here. Do not hardcode colours in pages — read a token.
 *
 * See `.agent/memory/design-system.md` and `docs/ui-redesign/README.md` §3.
 */

export type Mode = 'light' | 'dark'

/**
 * Brand ramp — deep petrol. `700` (#0F5C64, 7.68:1 on white) is the primary
 * action colour in light mode; `300` is its counterpart on dark surfaces. The
 * ramp is intentionally blue-green: it reads as technical (drilling fluids,
 * instrumentation) without competing with the green success colour or the amber
 * warning colour.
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
} as const

/** Backwards-compatible alias: older files import the ramp as `navy`. */
export const navy = brand

/**
 * Brass — the one secondary accent. `brass[500]` (#A87B2D) is a fill and a chart
 * series only: as a glyph it measures 3.79:1 on white, below AA. Text that must be
 * brass uses `surface(mode).brassInk` (#8E6522, 5.20:1 on white) instead.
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
 * Radii: 4 / 6 / 8 / 12 / 16 / pill. Controls stay at 6–8, cards go 12,
 * overlays 16 — and two radii never mix inside one component.
 */
export const radius = { xs: 4, sm: 6, md: 8, lg: 12, xl: 16, pill: 999 } as const

/**
 * Density. Control heights are 28 / 32 / 38 at 1:1; touch targets still grow to
 * 44 under `@media (pointer: coarse)`. Grid rows are 42 comfortable or 34
 * compact (the user's choice, remembered per browser), with a 36px header.
 */
export const control = { compact: 28, standard: 32, comfortable: 38, gridRow: 42, gridRowCompact: 34, gridHeader: 36 } as const

/** Shell geometry, shared by the Layout and the CSS rail. */
export const layout = { railExpanded: 264, railCollapsed: 76, topBar: 58, pageMax: 1680 } as const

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
 * Type scale at 1:1. Inter Variable everywhere; 13.5 base, 1.45 line-height.
 * The page title is 25/700 at -0.032em, KPI values 25/690, table body 12.
 * A hard floor of 11.5 px applies to anything a user must read; below that is
 * reserved for legal micro-copy and chart axis ticks (the 9.75px eyebrow and the
 * 9.5px rail section labels are labels, not prose).
 *
 * Every figure — money, depth, counts, durations — carries
 * `font-variant-numeric: tabular-nums` through `.tnum` / `FinancialValue`, so
 * digits do not shimmer when a value updates.
 */
export const typeScale = {
  h1: { fontFamily: fonts.display, fontSize: 25, lineHeight: 1.2, fontWeight: 700, letterSpacing: '-0.032em' },
  h2: { fontFamily: fonts.display, fontSize: 21, lineHeight: 1.24, fontWeight: 700, letterSpacing: '-0.028em' },
  h3: { fontFamily: fonts.display, fontSize: 18, lineHeight: 1.3, fontWeight: 700, letterSpacing: '-0.022em' },
  h4: { fontFamily: fonts.display, fontSize: 16, lineHeight: 1.34, fontWeight: 700, letterSpacing: '-0.018em' },
  h5: { fontFamily: fonts.display, fontSize: 14.5, lineHeight: 1.4, fontWeight: 700, letterSpacing: '-0.012em' },
  h6: { fontFamily: fonts.ui, fontSize: 13.25, lineHeight: 1.45, fontWeight: 700, letterSpacing: 0 },
  subtitle1: { fontFamily: fonts.ui, fontSize: 13.5, lineHeight: 1.45, fontWeight: 600, letterSpacing: 0 },
  subtitle2: { fontFamily: fonts.ui, fontSize: 12.5, lineHeight: 1.45, fontWeight: 650, letterSpacing: 0 },
  body1: { fontFamily: fonts.ui, fontSize: 13.5, lineHeight: 1.5, fontWeight: 400, letterSpacing: 0 },
  body2: { fontFamily: fonts.ui, fontSize: 12.5, lineHeight: 1.5, fontWeight: 400, letterSpacing: 0 },
  caption: { fontFamily: fonts.ui, fontSize: 11.5, lineHeight: 1.4, fontWeight: 600, letterSpacing: 0 },
  overline: { fontFamily: fonts.ui, fontSize: 9.75, lineHeight: 1.4, fontWeight: 700, letterSpacing: '1.56px' },
} as const

export type SurfaceTokens = {
  /** Page canvas, card surface, and the raised surface above it (menus, dialogs). */
  canvas: string
  paper: string
  raised: string
  hover: string
  selected: string
  /** Hairline rules; `strong` is for control borders that must read on their own. */
  divider: string
  dividerStrong: string
  text: string
  textMuted: string
  textDisabled: string
  /**
   * Brass that is legible as *text* on this surface.
   *
   * `brass[500]` (#A87B2D) is a fine fill but only 3.79:1 on white, so it is never
   * used for a caption or a figure. These are the ink equivalents: 5.20:1 light,
   * 8.36:1 dark. Any text currently coloured `brass[500]`-on-paper should use this.
   */
  brassInk: string
  /** Keyboard focus ring, drawn outside the control. */
  focus: string
  focusSoft: string
  /** Tinted field used behind KPI/stat icons and the login panel. */
  accentSurface: string
  accentForeground: string
  mutedSurface: string
  /** Ink navigation rail; identical role in both themes, deeper in dark mode. */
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
        // Night shift: the canvas sits *below* the surfaces, borders do the
        // separating and every tone is re-picked against `paper` (#0D1A1C).
        canvas: '#071210',
        paper: '#0D1A1C',
        raised: '#132225',
        hover: '#142629',
        selected: '#1A2F32',
        divider: '#213537',
        dividerStrong: '#324A4D',
        text: '#E7EFEE',        // 15.22:1 on paper
        textMuted: '#9EB1B2',   // 7.94:1
        // Meta text, not just disabled controls: 5.23:1 on paper.
        textDisabled: '#7A8F94',
        brassInk: '#D3AC6A',    // 8.36:1
        focus: '#5FB4BB',
        focusSoft: 'rgba(95, 180, 187, 0.26)',
        accentSurface: '#102E30',
        accentForeground: '#7FC9CF',
        mutedSurface: '#102022',
        rail: '#060F11',
        railRaised: '#0A171A',
        railText: '#DDE7EC',
        railMuted: '#80959A',
        railLine: 'rgba(255, 255, 255, 0.08)',
        railHover: 'rgba(255, 255, 255, 0.055)',
        railActive: 'rgba(95, 180, 187, 0.16)',
        railActiveText: '#C8E9ED',
        railAccent: '#5FB4BB',
      }
    : {
        // Porcelain: a half-step warmer than white so white cards separate
        // without needing a shadow.
        canvas: '#F2F5F4',
        paper: '#FFFFFF',
        raised: '#FFFFFF',
        hover: '#F4F8F7',
        selected: '#E3EEEC',
        divider: '#E1E8E7',
        dividerStrong: '#C3D0CE',
        text: '#0C1820',        // 17.99:1 on paper, 16.40:1 on canvas
        textMuted: '#4F616B',   // 6.45:1 on paper
        // The old #84969D measured 3.07:1 and was being used for meta as well as
        // disabled controls. It is now reserved for genuinely disabled controls;
        // #5F7079 (5.15:1 on white / 4.69:1 on canvas) is what meta text uses.
        textDisabled: '#5F7079',
        brassInk: '#8E6522',    // 5.20:1 on white, 4.74:1 on canvas
        focus: brand[700],
        focusSoft: 'rgba(15, 92, 100, 0.16)',
        accentSurface: '#E7F2F2',
        accentForeground: brand[700],
        mutedSurface: '#F7FAF9',
        rail: '#0A171D',
        railRaised: '#0F2128',
        railText: '#DDE7EC',    // 14.50:1 on rail
        railMuted: '#8398A0',
        railLine: 'rgba(255, 255, 255, 0.09)',
        railHover: 'rgba(255, 255, 255, 0.06)',
        railActive: 'rgba(111, 179, 186, 0.16)',
        railActiveText: '#C8E9ED',
        railAccent: brand[300],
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
 * Light values are measured on white (5.33–7.16:1) and on their own tint
 * (4.67–6.21:1). Dark values are measured against `paper` #0D1A1C (7.66–9.17:1).
 */
export const semantic = (mode: Mode) =>
  mode === 'dark'
    ? {
        error: { main: '#EE918A', dark: '#E07F78', light: '#2E1B1A', contrastText: '#2E1210' },
        warning: { main: '#E0B36C', dark: '#CFA258', light: '#2C2416', contrastText: '#241B0C' },
        success: { main: '#6FC59A', dark: '#5AB487', light: '#12271D', contrastText: '#0A1F15' },
        info: { main: '#8DBFE3', dark: '#77ACD1', light: '#122430', contrastText: '#071722' },
      }
    : {
        error: { main: '#A62A22', dark: '#86201A', light: '#FBEBE9', contrastText: '#FFFFFF' },
        warning: { main: '#8A5A10', dark: '#704808', light: '#FBF3E2', contrastText: '#FFFFFF' },
        success: { main: '#1E7A4C', dark: '#17613C', light: '#E6F3EC', contrastText: '#FFFFFF' },
        info: { main: '#1F5C86', dark: '#18496A', light: '#E7F0F7', contrastText: '#FFFFFF' },
      }

/**
 * Visualization-only colour order. Charts need more categorical separation than
 * the application chrome: planned, actual and adjusted retain stable semantic
 * colours, while multi-series visuals may use the extended colour-blind-aware
 * sequence. These colours are not application action or status colours.
 */
export const chartPalette = (mode: Mode) => {
  const s = surface(mode)
  return {
    planned: mode === 'dark' ? '#5FB4BB' : '#0F5C64',
    actual: mode === 'dark' ? '#D3AC6A' : '#A87B2D',
    adjusted: mode === 'dark' ? '#7FB1D6' : '#3B6E8F',
    // Colour is assigned by category, never by rank, so filtering a chart does
    // not repaint the world. The first eight are the measured §3.1 sequence; the
    // last four extend it for categorical visuals with more than eight classes.
    series: mode === 'dark'
      ? [
          '#5FB4BB', '#D3AC6A', '#7FB1D6', '#9BC08A', '#C79AB0', '#E0A379',
          '#96A5AE', '#A9BCE0', '#6FAF8D', '#C6A377', '#9E9ED8', '#B9C77A',
        ]
      : [
          '#0F5C64', '#A87B2D', '#3B6E8F', '#6E8F5F', '#8A5A6E', '#C07A4A',
          '#54626C', '#7B8FB5', '#2F7F6F', '#9A6B3F', '#5E7FA6', '#7E8452',
        ],
    axis: s.textMuted,
    grid: s.divider,
    surface: s.paper,
  }
}

/**
 * Three shadows only: a resting hairline, a hover lift and the overlay. A resting
 * card does not float. On dark, shadows deepen and borders do the separating.
 */
export const shadow = (mode: Mode) => {
  const dark = mode === 'dark'
  return {
    /** Cards and outlined paper — a hairline, not a float. */
    subtle: dark ? '0 1px 2px rgba(0, 0, 0, 0.34)' : '0 1px 2px rgba(12, 24, 32, 0.045)',
    /** App bar and sticky toolbars. */
    bar: dark ? '0 1px 0 rgba(0, 0, 0, 0.4)' : '0 1px 2px rgba(12, 24, 32, 0.04)',
    /** Hover lift and menus/popovers. */
    raised: dark
      ? '0 6px 18px -6px rgba(0, 0, 0, 0.62)'
      : '0 6px 18px -6px rgba(12, 24, 32, 0.16)',
    /** Hover lift alias, for surfaces that distinguish rest from hover. */
    hover: dark ? '0 6px 18px -6px rgba(0, 0, 0, 0.62)' : '0 6px 18px -6px rgba(12, 24, 32, 0.14)',
    /** Dialogs and the modal backdrop edge. */
    overlay: dark
      ? '0 22px 48px -16px rgba(0, 0, 0, 0.72)'
      : '0 22px 48px -16px rgba(8, 20, 26, 0.28)',
  }
}

/** AG Grid theming params, kept here so the grid always matches the MUI surfaces. */
export const gridThemeParams = (mode: Mode) => {
  const s = surface(mode)
  const dark = mode === 'dark'
  return {
    accentColor: dark ? '#5FB4BB' : brand[700],
    backgroundColor: s.paper,
    borderColor: s.divider,
    foregroundColor: s.text,
    headerBackgroundColor: dark ? '#102022' : '#F7FAF9',
    headerTextColor: dark ? '#A9C2C8' : '#455B62',
    headerFontWeight: 700,
    fontFamily: fonts.ui,
    fontSize: 12,
    rowHoverColor: s.hover,
    oddRowBackgroundColor: dark ? '#0B1719' : '#FBFCFC',
    chromeBackgroundColor: s.paper,
    // 8 (not the quartz default 10) tightens cell padding and the pagination
    // bar to match the 34/42px row heights above.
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
  /** Spend-bar ramp. Brass = logged inside plan; brand = this line's share; red = over plan. */
  spend: {
    logged: brass[500],
    loggedDark: brass[300],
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
 * Operations v2 — "RigFloor Telemetry & Spatial Command" design tokens.
 *
 * Completely distinct visual identity mounted exclusively under `/operations/*`
 * via `.ops-v2`:
 * - Control Room Dark (`dark`): matte abyssal obsidian + graphite decks + crisp 1px steel borders.
 * - Daylight Field (`light`): mineral stone + matte drafting paper (zero harsh white glare).
 * - Semantic telemetry hues separate PT (cyan), SP (amber), NPT (crimson), UPA (violet), Lead (emerald).
 * - Readable floor: minimum 11.5px CSS across all UI labels, headers, and tabular numerals.
 */
export const opsV2 = {
  palette: (mode: Mode) =>
    mode === 'dark'
      ? {
          canvas: '#090D12',
          surface1: '#111720',
          surface2: '#17202B',
          surface3: '#1E2A38',
          hover: '#202D3C',
          selected: '#13313D',
          border: '#263344',
          borderStrong: '#394B61',
          text: '#EDF2F7',
          textSecondary: '#9FB0C3',
          textMuted: '#7C8FA4',
          signalCyan: '#22D3EE',
          signalCyanSoft: 'rgba(34, 211, 238, 0.14)',
          signalAmber: '#F59E0B',
          signalAmberSoft: 'rgba(245, 158, 11, 0.15)',
          signalEmerald: '#10B981',
          signalEmeraldSoft: 'rgba(16, 185, 129, 0.15)',
          signalCrimson: '#F43F5E',
          signalCrimsonSoft: 'rgba(244, 63, 94, 0.16)',
          signalViolet: '#A78BFA',
          signalVioletSoft: 'rgba(167, 139, 250, 0.16)',
        }
      : {
          canvas: '#ECEEEA',
          surface1: '#F7F8F6',
          surface2: '#FFFFFF',
          surface3: '#E3E6E0',
          hover: '#EEF1EC',
          selected: '#DDF0F4',
          border: '#CFD5CD',
          borderStrong: '#AEB8AC',
          text: '#11181F',
          textSecondary: '#3E4B56',
          textMuted: '#586670',
          signalCyan: '#0C6E82',
          signalCyanSoft: 'rgba(12, 110, 130, 0.11)',
          signalAmber: '#B45309',
          signalAmberSoft: 'rgba(180, 83, 9, 0.11)',
          signalEmerald: '#15803D',
          signalEmeraldSoft: 'rgba(21, 128, 61, 0.11)',
          signalCrimson: '#C81E32',
          signalCrimsonSoft: 'rgba(200, 30, 50, 0.11)',
          signalViolet: '#6D28D9',
          signalVioletSoft: 'rgba(109, 40, 217, 0.11)',
        },
  density: {
    compact: { row: 44, header: 40 },
    standard: { row: 56, header: 42 },
    comfortable: { row: 66, header: 44 },
  },
  type: {
    pageTitle: 24,
    sectionTitle: 14,
    body: 13,
    eyebrow: 11.5,
    mono: 12.5,
    kpi: 26,
  },
} as const
