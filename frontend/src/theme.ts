import { createTheme, type Theme } from '@mui/material/styles'
import { brand, fonts, motion, radius, semantic, shadow, slate, space, surface, typeScale } from './designSystem'

// Slate & Indigo: White / Slate Ink / Indigo / Lavender Mist (light) and its
// night-shift inversion (dark). Indigo is the only action colour.
// No decorative motion: transitions are limited to essential state changes and are
// disabled entirely for `prefers-reduced-motion` (see styles.css).
// Every value comes from src/designSystem.ts so the MUI theme, the CSS variables and
// the AG Grid skin cannot drift apart. This file is part of the UI design layer —
// see `.agent/memory/project.md` → "UI design layer (roll back if disliked)".
export const buildTheme = (mode: 'light' | 'dark'): Theme => {
  const light = mode === 'light'
  const s = surface(mode)
  const sh = shadow(mode)
  const sem = semantic(mode)
  const ring = { outline: `2px solid ${s.focus}`, outlineOffset: '2px' } as const
  const transition = (props: string, duration = motion.fast) => `${props} ${duration} ${motion.standard}`
  // MUI expects exactly 25 elevation slots; the app only ever floats a little.
  const shadows = ['none', ...Array(3).fill(sh.subtle), ...Array(19).fill(sh.raised), sh.overlay, sh.overlay] as unknown as Theme['shadows']

  return createTheme({
    palette: {
      mode,
      // The accent is 10% of the palette: white on `brand[600]` is 6.29:1, so a
      // primary button is AA at every size. On dark the fill inverts to lavender
      // (#A5B4FC) with slate ink (8.96:1) rather than a dark indigo button.
      primary: light
        ? { main: brand[600], dark: brand[700], light: brand[100], contrastText: '#FFFFFF' }
        : { main: brand[300], dark: brand[400], light: '#243057', contrastText: slate[950] },
      // Secondary is neutral by design: a second *accent* would break the 60/30/10.
      secondary: light ? { main: slate[700], dark: slate[800] } : { main: slate[300], dark: slate[200] },
      background: { default: s.canvas, paper: s.paper },
      text: { primary: s.text, secondary: s.textMuted, disabled: s.textDisabled },
      divider: s.divider,
      error: sem.error,
      warning: sem.warning,
      success: sem.success,
      info: sem.info,
      action: {
        hover: light ? 'rgba(79, 70, 229, 0.05)' : 'rgba(165, 180, 252, 0.09)',
        selected: light ? 'rgba(79, 70, 229, 0.09)' : 'rgba(165, 180, 252, 0.16)',
        disabled: s.textDisabled,
        disabledBackground: light ? slate[100] : '#1B2540',
      },
    },
    typography: {
      fontFamily: fonts.ui,
      ...typeScale,
      button: { fontFamily: fonts.ui, fontWeight: 700, textTransform: 'none', letterSpacing: 0 },
    },
    shape: { borderRadius: radius.md },
    spacing: 4,
    zIndex: {
      mobileStepper: 1000,
      fab: 1050,
      speedDial: 1050,
      appBar: 1100,
      drawer: 1200,
      modal: 1300,
      snackbar: 1450,
      tooltip: 1650,
    },
    shadows,
    components: {
      MuiCssBaseline: {
        // MUI merges this whole object into its global stylesheet, so every key here
        // must be a real selector (a bare `global` key would match nothing).
        styleOverrides: {
          html: {
            // Native widgets (date pickers, scrollbars, form controls) follow the theme.
            colorScheme: mode,
            scrollbarWidth: 'thin',
            scrollbarColor: `${s.dividerStrong} transparent`,
          },
          // One consistent keyboard focus ring; never removed with `outline: none`.
          ':focus-visible': ring,
          '.Mui-focusVisible': ring,
          // A dialog container that takes focus after a keyboard interaction must not draw the
          // ring around the whole panel: its border already separates it, and the FocusTrap puts
          // the visible focus on the first control inside.
          '.MuiDialog-container:focus-visible, [role="dialog"]:focus-visible': { outline: 'none' },
          '::selection': { background: light ? brand[100] : '#3A3F7A', color: light ? s.text : '#FFFFFF' },
          '::-webkit-scrollbar': { width: 11, height: 11 },
          '::-webkit-scrollbar-track': { background: 'transparent' },
          '::-webkit-scrollbar-thumb': {
            background: s.dividerStrong,
            borderRadius: radius.pill,
            border: '3px solid transparent',
            backgroundClip: 'padding-box',
          },
          '::-webkit-scrollbar-thumb:hover': { background: s.textDisabled, backgroundClip: 'padding-box' },
          '::-webkit-scrollbar-corner': { background: 'transparent' },
          // ----------------------------------------------------------
          // Operations console (module-only, /operations/*): denser MUI
          // controls under .ops-console. Every rule is scoped; the rest of
          // the application keeps its density and type exactly as before.
          // ----------------------------------------------------------
          '.ops-console .MuiButton-root': { fontSize: 11, fontWeight: 700, minHeight: 30, padding: '0 12px' },
          '.ops-console .MuiButton-containedPrimary': { boxShadow: 'none' },
          '.ops-console .MuiChip-root': { height: 22, fontSize: 11.5, fontWeight: 700 },
          '.ops-console .MuiTableCell-root': { padding: '0 10px', fontSize: 11, borderBottom: `1px solid ${s.divider}` },
          '.ops-console .MuiTableCell-head': {
            fontSize: 11.5, fontWeight: 700, letterSpacing: '0.9px', textTransform: 'uppercase',
            color: s.textMuted, height: 40, borderBottom: `1px solid ${s.dividerStrong}`,
          },
          '.ops-console .MuiInputBase-root': { fontSize: 11 },
          '.ops-console .MuiInputBase-input': { paddingTop: 7, paddingBottom: 7, fontSize: 11 },
          '.ops-console .MuiOutlinedInput-notchedOutline': { borderColor: s.dividerStrong },
          '.ops-console .MuiIconButton-sizeSmall': { padding: 6 },
          '.ops-console .MuiDivider-root': { borderColor: s.divider },
          '.ops-console .MuiPaper-root': { boxShadow: 'none' },
          // Autofill must not paint a light box into a dark-mode field.
          'input:-webkit-autofill, input:-webkit-autofill:hover, input:-webkit-autofill:focus, textarea:-webkit-autofill': {
            WebkitTextFillColor: s.text,
            caretColor: s.text,
            WebkitBoxShadow: `0 0 0 1000px ${s.paper} inset`,
          },
          'code, kbd, samp, pre': { fontFamily: fonts.mono, fontSize: '0.94em' },
        },
      },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: {
          root: {
            borderRadius: radius.sm,
            padding: '6px 13px',
            fontSize: 13,
            transition: transition('background-color, border-color, color'),
            '&.Mui-focusVisible': ring,
            '&.Mui-disabled': { color: s.textDisabled },
          },
          sizeSmall: { padding: '4px 10px', fontSize: 12 },
          sizeLarge: { padding: '10px 20px', fontSize: 14 },
          contained: {
            boxShadow: 'none',
            '&:hover': { boxShadow: 'none' },
            '&.Mui-disabled': { background: light ? slate[100] : '#1B2540' },
          },
          containedPrimary: { '&:hover': { backgroundColor: light ? brand[700] : brand[200] } },
          outlined: {
            borderColor: s.dividerStrong,
            '&:hover': { borderColor: s.focus, backgroundColor: s.hover },
            '&.Mui-disabled': { borderColor: s.divider },
          },
          text: { '&:hover': { backgroundColor: s.hover } },
        },
      },
      MuiIconButton: {
        styleOverrides: {
          root: {
            borderRadius: radius.md,
            transition: transition('background-color, color'),
            '&.Mui-focusVisible': ring,
            '&:hover': { backgroundColor: s.hover },
          },
        },
      },
      MuiButtonBase: { styleOverrides: { root: { '&.Mui-focusVisible': ring } } },
      MuiPaper: {
        styleOverrides: {
          root: { backgroundImage: 'none' },
          outlined: { borderColor: s.divider },
        },
      },
      MuiAppBar: { styleOverrides: { root: { backgroundImage: 'none' } } },
      MuiCard: {
        styleOverrides: { root: { backgroundImage: 'none', border: `1px solid ${s.divider}`, borderRadius: radius.md, boxShadow: 'none' } },
      },
      MuiDivider: { styleOverrides: { root: { borderColor: s.divider } } },
      // Inputs
      MuiTextField: { defaultProps: { size: 'small' } },
      MuiInputBase: {
        styleOverrides: {
          root: { fontSize: 13, transition: transition('border-color, box-shadow') },
          input: { '&::placeholder': { color: s.textDisabled, opacity: 1 } },
        },
      },
      MuiOutlinedInput: {
        styleOverrides: {
          root: {
            borderRadius: radius.sm,
            backgroundColor: light ? s.paper : s.inset,
            '& .MuiOutlinedInput-notchedOutline': { borderColor: s.dividerStrong },
            '&:hover .MuiOutlinedInput-notchedOutline': { borderColor: light ? slate[400] : '#5A6C8C' },
            '&.Mui-focused .MuiOutlinedInput-notchedOutline': { borderColor: s.focus },
            '&.Mui-focused': { boxShadow: `0 0 0 3px ${s.focusSoft}` },
            '&.Mui-disabled .MuiOutlinedInput-notchedOutline': { borderColor: s.divider },
          },
          input: { padding: '8.5px 12px' },
        },
      },
      MuiInputLabel: {
        styleOverrides: {
          root: { fontSize: 13, color: s.textMuted, '&.Mui-focused': { color: s.focus } },
        },
      },
      MuiFormHelperText: {
        styleOverrides: { root: { fontSize: 11.5, marginTop: 4, color: s.textMuted, '&.Mui-error': { color: sem.error.main } } },
      },
      MuiFormControlLabel: {
        styleOverrides: { root: { gap: space[1], '& .MuiTypography-root': { fontSize: 13 } } },
      },
      MuiInputAdornment: { styleOverrides: { root: { color: s.textMuted } } },
      MuiCheckbox: { styleOverrides: { root: { padding: 6 } } },
      MuiAutocomplete: {
        styleOverrides: {
          popper: { zIndex: 1520 },
          paper: { borderRadius: radius.overlay, border: `1px solid ${s.divider}`, boxShadow: sh.raised },
          listbox: { padding: 6 },
          option: {
            borderRadius: radius.sm,
            fontSize: 13,
            '&[aria-selected="true"]': { backgroundColor: s.selected },
            '&.Mui-focused': { backgroundColor: s.hover },
          },
        },
      },
      // Floating surfaces: dialogs, menus, tooltips
      MuiBackdrop: {
        styleOverrides: {
          root: { backgroundColor: light ? 'rgba(15, 23, 42, 0.44)' : 'rgba(3, 7, 18, 0.68)' },
          invisible: { backgroundColor: 'transparent' },
        },
      },
      MuiDialog: {
        defaultProps: {
          // Allow body-portaled AG Grid Page Size / filter popups and Autocomplete
          // poppers opened from inside dialogs to receive focus and clicks cleanly.
          disableEnforceFocus: true,
        },
        styleOverrides: {
          paper: { borderRadius: radius.overlay, border: `1px solid ${s.divider}`, boxShadow: sh.overlay },
        },
      },
      // Dropdowns, Select/TablePagination menus and Autocomplete poppers always sit
      // cleanly above Dialog/Modal surfaces (1300) and nested confirmation modals.
      MuiPopover: {
        styleOverrides: {
          root: { zIndex: 1500 },
        },
      },
      MuiMenu: {
        styleOverrides: {
          root: { zIndex: 1500 },
          paper: { borderRadius: radius.overlay, border: `1px solid ${s.divider}`, boxShadow: sh.raised, padding: 0 },
          list: { padding: 6 },
        },
      },
      MuiPopper: {
        styleOverrides: {
          root: { zIndex: 1520 },
        },
      },
      MuiTablePagination: {
        defaultProps: {
          slotProps: {
            select: {
              MenuProps: { sx: { zIndex: 1520 } },
            },
          },
        },
      },
      MuiList: { styleOverrides: { root: { padding: 6 } } },
      MuiListItem: { styleOverrides: { root: { borderRadius: radius.sm } } },
      MuiMenuItem: {
        styleOverrides: {
          root: {
            minHeight: 38,
            fontSize: 13,
            fontWeight: 600,
            borderRadius: radius.sm,
            '&.Mui-selected': { backgroundColor: s.selected, '&:hover': { backgroundColor: s.selected } },
          },
        },
      },
      MuiTooltip: {
        defaultProps: { arrow: true },
        styleOverrides: {
          popper: { zIndex: 1650 },
          tooltip: {
            backgroundColor: s.raised,
            color: s.text,
            border: `1px solid ${s.divider}`,
            boxShadow: sh.raised,
            borderRadius: radius.sm,
            fontSize: 11.5,
            fontWeight: 600,
            lineHeight: 1.45,
            padding: '6px 9px',
            maxWidth: 280,
          },
          arrow: { color: s.raised },
        },
      },
      // Data surfaces
      MuiTableHead: {
        styleOverrides: { root: { '& .MuiTableCell-root': { borderBottom: `1px solid ${s.divider}` } } },
      },
      MuiTableCell: {
        styleOverrides: {
          // Dense to match the AG Grid row height (`control.gridRow`): on-screen
          // MUI summaries/dialog tables should fit the same number of rows per
          // screen as the registers. Print sheets use their own .ps-* rules.
          root: { borderBottom: `1px solid ${s.divider}`, padding: '7px 12px', fontSize: 12.5 },
          sizeSmall: { padding: '5px 10px' },
          head: { fontWeight: 800, fontSize: 11, letterSpacing: '0.5px', textTransform: 'uppercase', color: s.textMuted },
        },
      },
      MuiTableRow: {
        styleOverrides: { root: { '&:last-child .MuiTableCell-root': { borderBottom: 0 } } },
      },
      MuiTabs: {
        // The sliding indicator is positioned by MUI from getBoundingClientRect()
        // (viewport pixels), which drifts under any host zoom and is wrong until web
        // fonts finish loading. The indicator is therefore hidden and the selected
        // tab draws its own underline (below): a CSS pseudo-element on the tab
        // itself is exact at any zoom, font or scroll position, including
        // scrollable tab strips.
        styleOverrides: { root: { minHeight: 46 }, indicator: { display: 'none' } },
      },
      MuiTab: {
        styleOverrides: {
          root: {
            position: 'relative',
            minHeight: 46,
            textTransform: 'none',
            fontSize: 12.5,
            fontWeight: 700,
            color: s.textMuted,
            padding: '8px 14px',
            '&::after': {
              content: '""',
              position: 'absolute',
              left: 0,
              right: 0,
              bottom: 0,
              height: 2.5,
              borderRadius: '2px 2px 0 0',
              backgroundColor: 'transparent',
              transition: transition('background-color'),
            },
            '&.Mui-selected': {
              color: s.focus,
              '&::after': { backgroundColor: s.focus },
            },
          },
        },
      },
      MuiToggleButtonGroup: { styleOverrides: { root: { gap: space[1] } } },
      MuiToggleButton: {
        styleOverrides: {
          root: {
            textTransform: 'none',
            fontSize: 12.5,
            fontWeight: 700,
            borderRadius: radius.sm,
            borderColor: s.dividerStrong,
            color: s.textMuted,
            '&.Mui-selected': {
              color: s.accentForeground,
              backgroundColor: s.accentSurface,
              borderColor: s.focusSoft,
              '&:hover': { backgroundColor: s.accentSurface },
            },
          },
        },
      },
      MuiChip: {
        styleOverrides: {
          root: { fontWeight: 700, borderRadius: radius.xs },
          label: { paddingLeft: 8, paddingRight: 8 },
        },
      },
      // MUI derives a dark-mode standard alert by darkening `palette.<tone>.light`
      // by 90%, which lands on near-black and reads as a hole punched in the page.
      // The four standard tones are therefore drawn explicitly from the design
      // tokens: a tinted surface, a hairline of the same family and the tone icon.
      MuiAlert: {
        styleOverrides: {
          root: {
            borderRadius: radius.md, fontSize: 12.5, alignItems: 'flex-start', padding: '9px 12px',
            border: '1px solid', color: s.text,
            '& .MuiAlert-message': { color: s.text, paddingTop: 1 },
            '& .MuiAlert-action': { alignItems: 'center', paddingTop: 0, marginRight: -4 },
          },
          standardInfo: {
            backgroundColor: sem.info.light,
            borderColor: light ? '#BFDCE6' : '#1D4453',
            '& .MuiAlert-icon': { color: sem.info.main },
          },
          standardSuccess: {
            backgroundColor: sem.success.light,
            borderColor: light ? '#BFDFC9' : '#1D4630',
            '& .MuiAlert-icon': { color: sem.success.main },
          },
          standardWarning: {
            backgroundColor: sem.warning.light,
            borderColor: light ? '#EFD9AF' : '#4B3A17',
            '& .MuiAlert-icon': { color: sem.warning.main },
          },
          standardError: {
            backgroundColor: sem.error.light,
            borderColor: light ? '#F2C8C4' : '#5A2A2C',
            '& .MuiAlert-icon': { color: sem.error.main },
          },
        },
      },
      MuiAvatar: {
        styleOverrides: { root: { backgroundColor: s.accentSurface, color: s.accentForeground, fontWeight: 800 } },
      },
      MuiCircularProgress: { defaultProps: { thickness: 3.4 } },
    },
  })
}
