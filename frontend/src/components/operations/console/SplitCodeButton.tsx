/**
 * The split button in a line's Sequence cell (figure 12).
 *
 * Left half: the sequence code. Right half: the code's own hours left — the
 * answer to "is there room on sequence 12?" without leaving the row. The
 * chevron opens the assign page/picker for the line. The two halves never
 * print a verdict; they print budget only.
 */
import type React from 'react'
import { Box, ButtonBase, Typography } from '@mui/material'
import { KeyboardArrowDownRounded } from '@mui/icons-material'

export function SplitCodeButton({
  code,
  balance,
  released = false,
  onOpen,
  onCodeClick,
  disabled,
}: {
  /** Printed code, e.g. `12`. Empty for an uncoded/unplanned line. */
  code?: string | null
  /** `left_hours` of the code, formatted; printed verbatim with `h left`. */
  balance?: string | null
  /** True when the code is skipped (the cell prints "released"). */
  released?: boolean
  /** The chevron: open the assign page for this line. */
  onOpen: () => void
  /**
   * The code half (D3, decision b): a compact in-cell menu for re-coding one
   * line without leaving the grid. The passed event anchors the menu.
   */
  onCodeClick?: (event: React.MouseEvent<HTMLButtonElement>) => void
  disabled?: boolean
}) {
  const mono = { fontFamily: 'var(--wcp-font-mono)', fontVariantNumeric: 'tabular-nums' } as const
  if (!code) {
    return (
      <ButtonBase
        onClick={onOpen}
        disabled={disabled}
        aria-label="Assign a sequence code to this line"
        sx={{
          height: 28, px: 1.25, borderRadius: 1, border: '1px dashed', borderColor: 'warning.main',
          color: 'warning.main', fontSize: 11.5, fontWeight: 700, gap: 0.5, whiteSpace: 'nowrap',
        }}
      >
        Unplanned · no code
      </ButtonBase>
    )
  }
  return (
    <Box
      role="group"
      aria-label={`Sequence ${code}, ${balance ?? '—'} h left. Open the sequence picker.`}
      sx={{ display: 'inline-flex', height: 28, borderRadius: 1, overflow: 'hidden', border: '1px solid', borderColor: 'divider' }}
    >
      {onCodeClick ? (
        <ButtonBase
          onClick={onCodeClick}
          disabled={disabled}
          aria-label={`Quick-code line: sequence ${code}. Open the in-cell list.`}
          sx={{
            display: 'flex', alignItems: 'center', px: 1, bgcolor: 'action.selected',
            borderRight: '1px solid', borderColor: 'divider',
          }}
        >
          <Typography component="span" sx={{ ...mono, fontSize: 12.5, fontWeight: 700 }}>{code}</Typography>
        </ButtonBase>
      ) : (
        <Box
          sx={{
            display: 'flex', alignItems: 'center', px: 1, bgcolor: 'action.selected',
            borderRight: '1px solid', borderColor: 'divider',
          }}
        >
          <Typography component="span" sx={{ ...mono, fontSize: 12.5, fontWeight: 700 }}>{code}</Typography>
        </Box>
      )}
      <Box sx={{ display: 'flex', alignItems: 'center', pl: 0.85, pr: 0.35, gap: 0.35, bgcolor: 'background.paper' }}>
        <Typography component="span" sx={{ ...mono, fontSize: 11.5, color: released ? 'text.secondary' : 'text.primary', whiteSpace: 'nowrap' }}>
          {released ? 'released' : balance !== null && balance !== undefined ? `${balance} h left` : '—'}
        </Typography>
        <ButtonBase
          onClick={onOpen}
          disabled={disabled}
          aria-label={`Open the sequence picker for sequence ${code}`}
          sx={{ width: 22, height: 24, borderRadius: 0.5, color: 'text.secondary' }}
        >
          <KeyboardArrowDownRounded sx={{ fontSize: 18 }} />
        </ButtonBase>
      </Box>
    </Box>
  )
}
