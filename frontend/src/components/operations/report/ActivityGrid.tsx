import { useState } from 'react'
import {
  Box,
  Button,
  Divider,
  IconButton,
  Menu,
  MenuItem,
  Popover,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import { MoreHoriz } from '@mui/icons-material'
import { DataTable } from '../../DataTable'
import { allocationName, type OpsBlock, type OpsReportTimelineCodes } from '../../../lib/operations'
import { formatWatShort, fromWatDateTimeInput, parseInstant, toWatDateTimeInput, WAT_LABEL } from '../../../lib/time'
import { hours, STATE_LABELS } from './sequenceBudget'

/**
 * The day's activity log, compacted (rework plan §4.1, figure 01).
 *
 * Twenty-two columns that needed 3,450 px became nine that fit 1,050 px, without
 * dropping a field: everything the grid let go of lives in the inspector rail beside
 * it, and the two time fields became an inline popover on the row's own Time cell.
 *
 * Two rules keep the grid honest, and both are visible in the headers:
 *
 * * **“Hours left”** under the sequence is the **code's** balance, not this line's.
 *   A remainder stays on its sequence until that sequence is closed or skipped.
 * * **“Line ÷ code plan”** is this row's own hours against the code's budget
 *   (3.500 / 8.000). It is never the code's verdict: that belongs to the code, is
 *   printed once in the rail, and is never repeated on every line of the code.
 */

type Props = {
  blocks: OpsBlock[]
  editable: boolean
  codes: OpsReportTimelineCodes | null
  selectable: boolean
  selectionKey: number
  onSelectionChange?: (rows: OpsBlock[]) => void
  onInspect: (block: OpsBlock) => void
  onPatch: (blockId: string, patch: Partial<OpsBlock>) => void
  onRemove: (block: OpsBlock) => void
  onAssign: (block: OpsBlock) => void
  onSource?: (block: OpsBlock) => void
  canExport: boolean
  onExport?: (kind: 'csv' | 'xlsx' | 'pdf', recordCount: number) => Promise<void> | void
  exportName: string
}

/** The line's own hours: the engineer's corrected figure, else the logged duration. */
export function lineHours(block: OpsBlock): number | null {
  const edited = (block as unknown as { timeline_actual_hours?: string | null }).timeline_actual_hours
  if (edited !== null && edited !== undefined && edited !== '') return Number(edited)
  if (typeof block.duration_minutes === 'number') return block.duration_minutes / 60
  return null
}

function codesFor(codes: OpsReportTimelineCodes | null) {
  return new Map((codes?.codes ?? []).map((code) => [code.item_id, code]))
}

/**
 * The sequence cell: a split button showing the code and the **code's** hours left,
 * with the assignment picker one click away — not a dialog opened over another dialog.
 */
function SequenceCell({
  block,
  editable,
  codes,
  onAssign,
  onPatch,
}: {
  block: OpsBlock
  editable: boolean
  codes: OpsReportTimelineCodes | null
  onAssign: () => void
  onPatch: (patch: Partial<OpsBlock>) => void
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const byItem = codesFor(codes)
  const code = block.timeline_plan_item_id ? byItem.get(block.timeline_plan_item_id) : undefined
  const split = block.timeline_split_state === 'split'
  const label = block.timeline_code ? `Seq ${block.timeline_code}` : 'Unplanned'
  // The code's balance, not this line's: it stays on the sequence until it closes.
  const left = code?.left_hours ?? null
  const over = left !== null && Number(left) < 0

  return (
    <Box display="flex" flexDirection="column" gap={0.25} minWidth={0}>
      <Box display="flex" alignItems="center" gap={0.25} minWidth={0}>
        <Button
          size="small"
          variant="text"
          disabled={!editable}
          onClick={(e) => setAnchor(e.currentTarget)}
          aria-label={`Sequence for line ${block.sequence_no}: ${label}${split ? ', hours split between codes' : ''}`}
          sx={{ minWidth: 0, px: 0.5, justifyContent: 'flex-start', fontSize: 12 }}
        >
          <Typography fontSize={12} noWrap fontWeight={700} color={block.timeline_code ? 'text.primary' : 'warning.main'}>
            {label}
          </Typography>
        </Button>
        <IconButton size="small" aria-label={`Assign a sequence to line ${block.sequence_no}`} disabled={!editable} onClick={onAssign}>
          <MoreHoriz fontSize="inherit" />
        </IconButton>
      </Box>
      <Typography variant="caption" color={over ? 'warning.main' : 'text.secondary'} noWrap>
        {split
          ? 'split between codes'
          : !block.timeline_code
            ? 'reads as lag'
            : code
              ? `${hours(left)} h left${over ? ' (over plan)' : ''}`
              : `${hours(block.timeline_planned_hours)} h planned`}
      </Typography>
      {/* A fast path that writes only a single code; the picker is the honest one. */}
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        <MenuItem
          onClick={() => {
            setAnchor(null)
            onPatch({ timeline_code: null, timeline_plan_item_id: null, timeline_plan_step_no: null } as Partial<OpsBlock>)
          }}
        >
          <Typography variant="caption">Unplanned activity (reads as lag)</Typography>
        </MenuItem>
        {(codes?.codes ?? []).map((option) => (
          <MenuItem
            key={option.item_id}
            disabled={option.state === 'skipped' || option.state === 'complete'}
            onClick={() => {
              setAnchor(null)
              onPatch({
                timeline_code: String(option.sequence_no),
                timeline_plan_item_id: option.item_id,
                timeline_plan_step_no: option.sequence_no,
              } as Partial<OpsBlock>)
            }}
          >
            <Typography variant="caption" noWrap>
              {option.sequence_no} — {option.description}
              {option.left_hours !== null && option.left_hours !== undefined
                ? ` · ${hours(option.left_hours)} h left`
                : ''}
              {option.state === 'skipped'
                ? ' · skipped'
                : option.state === 'complete'
                  ? ' · finished, reopen first'
                  : ''}
            </Typography>
          </MenuItem>
        ))}
      </Menu>
    </Box>
  )
}

/** The two time fields, edited on the row the user is already looking at. */
function TimeCell({
  block,
  editable,
  onPatch,
}: {
  block: OpsBlock
  editable: boolean
  onPatch: (patch: Partial<OpsBlock>) => void
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')

  const minutes = (() => {
    const a = parseInstant(fromWatDateTimeInput(from) || '')
    const b = parseInstant(fromWatDateTimeInput(to) || '')
    if (!a || !b) return 0
    return Math.round((b.getTime() - a.getTime()) / 60000)
  })()

  const open = (element: HTMLElement) => {
    setFrom(toWatDateTimeInput(block.started_at))
    setTo(toWatDateTimeInput(block.ended_at))
    setAnchor(element)
  }

  return (
    <>
      <Box display="flex" flexDirection="column" gap={0.2} minWidth={0}>
        <Button
          size="small"
          variant="text"
          disabled={!editable}
          onClick={(e) => open(e.currentTarget)}
          aria-label={`From and to times for line ${block.sequence_no}`}
          sx={{ minWidth: 0, px: 0.5, justifyContent: 'flex-start' }}
        >
          <Typography fontSize={12} noWrap>
            {formatWatShort(block.started_at)}
          </Typography>
        </Button>
        <Typography variant="caption" color="text.secondary" noWrap>
          → {formatWatShort(block.ended_at)}
        </Typography>
      </Box>
      <Popover
        open={Boolean(anchor)}
        anchorEl={anchor}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
      >
        <Box sx={{ p: 1.75, width: 300 }}>
          <Typography fontWeight={700} fontSize={13} mb={1}>
            Line {block.sequence_no} · {WAT_LABEL}
          </Typography>
          <Stack spacing={1.25}>
            {(
              [
                ['From', from, setFrom],
                ['To', to, setTo],
              ] as const
            ).map(([label, value, setValue]) => (
              <TextField
                key={label}
                type="datetime-local"
                size="small"
                label={label}
                slotProps={{ inputLabel: { shrink: true } }}
                value={value}
                onChange={(e) => setValue(e.target.value)}
              />
            ))}
            <Typography variant="caption" color={minutes > 0 && minutes <= 1440 ? 'text.secondary' : 'error.main'}>
              {minutes > 0 && minutes <= 1440
                ? `Duration ${minutes} min (${(minutes / 60).toFixed(3)} h)`
                : 'A line must last longer than zero and no more than 1,440 minutes.'}
            </Typography>
            <Stack direction="row" gap={1} justifyContent="flex-end">
              <Button size="small" onClick={() => setAnchor(null)}>
                Cancel
              </Button>
              <Button
                size="small"
                variant="contained"
                disabled={!(minutes > 0 && minutes <= 1440)}
                onClick={() => {
                  onPatch({
                    started_at: fromWatDateTimeInput(from) ?? block.started_at,
                    ended_at: fromWatDateTimeInput(to) ?? block.ended_at,
                    duration_minutes: minutes,
                  })
                  setAnchor(null)
                }}
              >
                Apply
              </Button>
            </Stack>
          </Stack>
        </Box>
      </Popover>
    </>
  )
}

/** The row menu: every action the old modal carried, without opening it. */
function RowMenu({
  block,
  editable,
  onInspect,
  onAssign,
  onRemove,
  onPatch,
  onSource,
}: {
  block: OpsBlock
  editable: boolean
  onInspect: () => void
  onAssign: () => void
  onRemove: () => void
  onPatch: (patch: Partial<OpsBlock>) => void
  onSource?: () => void
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const close = () => setAnchor(null)
  const edited = (block as unknown as { timeline_actual_edited?: boolean }).timeline_actual_edited
  return (
    <>
      <IconButton
        size="small"
        aria-label={`Actions for line ${block.sequence_no}`}
        onClick={(e) => setAnchor(e.currentTarget)}
      >
        <MoreHoriz fontSize="small" />
      </IconButton>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={close}>
        <MenuItem
          onClick={() => {
            close()
            onInspect()
          }}
        >
          {editable ? 'Edit in the inspector' : 'Inspect'}
        </MenuItem>
        <MenuItem
          disabled={!editable}
          onClick={() => {
            close()
            onAssign()
          }}
        >
          Sequence budget &amp; assignment…
        </MenuItem>
        <Divider />
        <MenuItem
          disabled={!editable}
          onClick={() => {
            close()
            onPatch({ timeline_split_state: 'unplanned', timeline_code: null, timeline_plan_item_id: null } as Partial<OpsBlock>)
          }}
        >
          Mark the hours unplanned
        </MenuItem>
        <MenuItem
          disabled={!editable || !edited}
          onClick={() => {
            close()
            onPatch({
              timeline_actual_hours: (block as unknown as { timeline_system_actual_hours?: string | null })
                .timeline_system_actual_hours ?? null,
              timeline_actual_edited: false,
            } as Partial<OpsBlock>)
          }}
        >
          Restore the logged hours
        </MenuItem>
        <MenuItem
          disabled={!editable}
          onClick={() => {
            close()
            onPatch({ review_state: 'edited' } as Partial<OpsBlock>)
          }}
        >
          Mark as reviewed
        </MenuItem>
        {onSource && (
          <MenuItem
            onClick={() => {
              close()
              onSource()
            }}
          >
            Source page
          </MenuItem>
        )}
        <Divider />
        <MenuItem
          disabled={!editable}
          onClick={() => {
            close()
            onRemove()
          }}
          sx={{ color: 'error.main' }}
        >
          Remove line
        </MenuItem>
      </Menu>
    </>
  )
}

export function ActivityGrid({
  blocks,
  editable,
  codes,
  selectable,
  selectionKey,
  onSelectionChange,
  onInspect,
  onPatch,
  onRemove,
  onAssign,
  onSource,
  canExport,
  onExport,
  exportName,
}: Props) {
  const byItem = codesFor(codes)
  return (
    <DataTable
      rows={blocks}
      selectable={selectable}
      selectionResetKey={selectionKey}
      onSelectionChange={onSelectionChange as never}
      canExport={canExport}
      exportName={exportName}
      onExport={onExport}
      searchPlaceholder="Search the day’s lines…"
      columns={[
        {
          field: 'sequence_no',
          headerName: '#',
          width: 62,
          sortable: false,
          onCellClicked: ({ data }) => data && onInspect(data as OpsBlock),
        },
        {
          field: 'started_at',
          headerName: 'Time (WAT)',
          width: 96,
          sortable: false,
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? <TimeCell block={data} editable={editable} onPatch={(patch) => onPatch(data.id, patch)} /> : null,
          valueFormatter: (p) => formatWatShort(p.value),
        },
        {
          field: 'duration_minutes',
          headerName: 'Duration',
          width: 96,
          valueGetter: ({ data }) =>
            data ? `${data.duration_minutes} min · ${(data.duration_minutes / 60).toFixed(2)} h` : '—',
        },
        {
          field: 'activity_label',
          headerName: 'Activity',
          minWidth: 230,
          flex: 2,
          tooltipField: 'narrative',
          valueGetter: ({ data }) => data?.activity_label || data?.operation_name || '—',
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? (
              <Box minWidth={0} display="flex" flexDirection="column" justifyContent="center" height="100%">
                <Typography fontSize={12.5} fontWeight={600} noWrap title={data.narrative}>
                  {data.activity_label || data.operation_name || '—'}
                </Typography>
                {data.narrative && (
                  <Typography variant="caption" color="text.secondary" noWrap>
                    {data.narrative}
                  </Typography>
                )}
              </Box>
            ) : null,
        },
        {
          field: 'timeline_code',
          headerName: 'Sequence · hours left',
          width: 168,
          sortable: false,
          filter: false,
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? (
              <SequenceCell
                block={data}
                editable={editable}
                codes={codes}
                onAssign={() => onAssign(data)}
                onPatch={(patch) => onPatch(data.id, patch)}
              />
            ) : null,
        },
        {
          headerName: 'Line ÷ code plan',
          width: 138,
          sortable: false,
          filter: false,
          valueGetter: ({ data }) => {
            if (!data) return '—'
            const own = lineHours(data)
            const code = data.timeline_plan_item_id ? byItem.get(data.timeline_plan_item_id) : undefined
            if (!code) return own === null ? 'unplanned' : `${own.toFixed(3)} / —`
            return `${(own ?? 0).toFixed(3)} / ${Number(code.planned_hours ?? 0).toFixed(3)}`
          },
          cellRenderer: ({ data }: { data: OpsBlock }) => {
            if (!data) return null
            const own = lineHours(data)
            const code = data.timeline_plan_item_id ? byItem.get(data.timeline_plan_item_id) : undefined
            return (
              <Typography fontSize={12} noWrap color={code ? 'text.primary' : 'text.secondary'}>
                {code
                  ? `${(own ?? 0).toFixed(3)} / ${Number(code.planned_hours ?? 0).toFixed(3)}`
                  : 'unplanned activity'}
              </Typography>
            )
          },
        },
        {
          field: 'allocation',
          headerName: 'Allocation',
          width: 104,
          valueFormatter: (p) => allocationName(p.value),
        },
        {
          field: 'review_state',
          headerName: 'State',
          width: 128,
          valueGetter: ({ data }) => {
            if (!data) return ''
            const seq = data.timeline_sequence_state
            return `${data.review_state}${seq ? ` · ${STATE_LABELS[seq] ?? seq}` : ''}`
          },
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? (
              <Box minWidth={0} display="flex" flexDirection="column" justifyContent="center" height="100%">
                <Typography fontSize={12} noWrap>
                  {data.review_state}
                </Typography>
                <Typography variant="caption" color="text.secondary" noWrap>
                  {data.timeline_split_state === 'split'
                    ? 'split between codes'
                    : data.timeline_split_state === 'unplanned'
                      ? 'unplanned'
                      : data.timeline_sequence_state
                        ? STATE_LABELS[data.timeline_sequence_state as keyof typeof STATE_LABELS] ??
                          data.timeline_sequence_state
                        : '—'}
                </Typography>
              </Box>
            ) : null,
        },
        {
          headerName: '',
          width: 56,
          sortable: false,
          filter: false,
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? (
              <RowMenu
                block={data}
                editable={editable}
                onInspect={() => onInspect(data)}
                onAssign={() => onAssign(data)}
                onRemove={() => onRemove(data)}
                onPatch={(patch) => onPatch(data.id, patch)}
                onSource={onSource ? () => onSource(data) : undefined}
              />
            ) : null,
        },
      ]}
    />
  )
}

export default ActivityGrid
