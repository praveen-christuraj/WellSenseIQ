/**
 * WorkBench — the ERP table shell (figure 12/13/17).
 *
 * Panel + header row (left-aligned; right for figures) + a pinned footer strip.
 * The table declares its column budget through the `columns` prop and scrolls
 * horizontally inside the card only when the budget demands it — never the page.
 */
import type { ReactNode } from 'react'
import { Box, Paper } from '@mui/material'

export type WorkbenchColumn = {
  /** Header label; uppercase is applied by the stylesheet. */
  header: ReactNode
  align?: 'left' | 'right' | 'center'
  width?: number | string
  minWidth?: number | string
}

export function Workbench({
  title,
  eyebrow,
  actions,
  columns,
  children,
  footer,
  sx,
}: {
  title?: ReactNode
  eyebrow?: ReactNode
  actions?: ReactNode
  columns: WorkbenchColumn[]
  /** `<tbody>` rows. Kept explicit so callers carry their own selection state. */
  children: ReactNode
  footer?: ReactNode
  sx?: object
}) {
  return (
    <Paper variant="outlined" className="ops-panel" sx={{ display: 'flex', flexDirection: 'column', minHeight: 0, overflow: 'hidden', ...sx }}>
      {(title || eyebrow || actions) && (
        <Box className="ops-panel-head">
          <Box minWidth={0}>
            {eyebrow && <Box className="ops-eyebrow">{eyebrow}</Box>}
            {title && <Box sx={{ fontSize: 11, fontWeight: 700 }}>{title}</Box>}
          </Box>
          {actions && <Box display="flex" gap={1} alignItems="center" sx={{ flexShrink: 0 }}>{actions}</Box>}
        </Box>
      )}
      <Box sx={{ overflow: 'auto', minHeight: 0, flex: 1 }}>
        <table className="ops-workbench">
          <thead>
            <tr>
              {columns.map((column, index) => (
                <th
                  key={index}
                  className={column.align === 'right' ? 'ops-num' : undefined}
                  style={{ width: column.width, minWidth: column.minWidth, textAlign: column.align ?? 'left' }}
                >
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          {children}
        </table>
      </Box>
      {footer && <Box className="ops-footer-strip">{footer}</Box>}
    </Paper>
  )
}
