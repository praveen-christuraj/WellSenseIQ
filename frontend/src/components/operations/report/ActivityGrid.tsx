import { useMemo, useState } from 'react'
import {
  Box,
  Button,
  Divider,
  IconButton,
  Menu,
  MenuItem,
  Typography,
} from '@mui/material'
import { MoreHoriz } from '@mui/icons-material'
import { DataTable } from '../../DataTable'
import { allocationName, type OpsBlock, type OpsReportTimelineCodes } from '../../../lib/operations'
import { formatWatInterval } from '../../../lib/time'
import { hours, STATE_LABELS } from './sequenceBudget'
import { SplitCodeButton } from '../console'
import { OpsAllocationBadge, WatIntervalPicker } from '../v2'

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
  /**
   * The day's unaccounted (or over-logged) minutes, printed as a synthetic
   * final row so the gap is data in the grid — assignable or correctable —
   * instead of a footnote. Null/undefined hides the row.
   */
  unaccountedMinutes?: number | null
  tourEndAt?: string | null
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
  // The code's balance, not this line's: it stays on the sequence until it closes.
  const left = code?.left_hours ?? null
  const over = left !== null && Number(left) < 0
  const skipped = code?.state === 'skipped'

  if (isUnaccounted(block)) {
    return (
      <Typography variant="caption" color="warning.main" fontWeight={700} noWrap>
        unaccounted
      </Typography>
    )
  }

  return (
    <Box display="flex" flexDirection="column" gap={0.25} minWidth={0}>
      <SplitCodeButton
        code={block.timeline_code ? String(block.timeline_code) : null}
        balance={left === null || left === undefined ? null : hours(left)}
        released={skipped}
        onOpen={onAssign}
        onCodeClick={editable ? (event) => setAnchor(event.currentTarget) : undefined}
        disabled={!editable}
      />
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

/** The two time fields, edited on the row the user is already looking at via unambiguous WAT interval picker. */
function TimeCell({
  block,
  editable,
  tourEndAt,
  onPatch,
}: {
  block: OpsBlock
  editable: boolean
  tourEndAt?: string | null
  onPatch: (patch: Partial<OpsBlock>) => void
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  if (isUnaccounted(block)) {
    return (
      <Typography sx={{ fontSize: 12, color: 'var(--ops-text-muted)', fontWeight: 700 }}>
        —
      </Typography>
    )
  }

  const iv = formatWatInterval(block.started_at, block.ended_at, block.duration_minutes)

  return (
    <>
      <Box display="flex" flexDirection="column" justifyContent="center" gap={0.25} minWidth={0} width="100%">
        <Button
          size="small"
          variant="text"
          disabled={!editable}
          onClick={(e) => {
            e.stopPropagation()
            setAnchor(e.currentTarget)
          }}
          aria-label={`From and to times for line ${block.sequence_no}`}
          sx={{
            minWidth: 0,
            px: 0.5,
            py: 0.1,
            justifyContent: 'flex-start',
            textTransform: 'none',
            color: 'var(--ops-text)',
          }}
        >
          <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700 }} noWrap>
            {iv.clockRange}
          </Typography>
        </Button>
        <Typography
          sx={{
            fontSize: 11.5,
            px: 0.5,
            color: iv.crossesMidnight ? 'var(--ops-amber)' : 'var(--ops-text-muted)',
            fontWeight: iv.crossesMidnight ? 700 : 500,
          }}
          noWrap
        >
          {iv.crossesMidnight ? `${iv.dateRange} · +1d WAT` : `${iv.dateRange} WAT`}
        </Typography>
      </Box>
      <WatIntervalPicker
        anchorEl={anchor}
        open={Boolean(anchor)}
        startAt={block.started_at}
        endAt={block.ended_at}
        tourEndAt={tourEndAt}
        onClose={() => setAnchor(null)}
        onApply={(nextStartIso, nextEndIso) => {
          const mins = Math.max(1, Math.round((new Date(nextEndIso).getTime() - new Date(nextStartIso).getTime()) / 60_000))
          onPatch({
            started_at: nextStartIso,
            ended_at: nextEndIso,
            duration_minutes: mins,
          })
        }}
      />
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
  if (isUnaccounted(block)) {
    return (
      <Typography variant="caption" color="text.secondary" aria-hidden>
        ·
      </Typography>
    )
  }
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

export const UNACCOUNTED_ROW_ID = 'unaccounted'

const unaccountedRow = (minutes: number): OpsBlock =>
  ({
    id: UNACCOUNTED_ROW_ID,
    sequence_no: '—',
    started_at: null,
    ended_at: null,
    duration_minutes: Math.abs(minutes),
    activity_label:
      minutes >= 0
        ? 'Unaccounted time — no line claims it'
        : 'Over-logged time — lines exceed the period',
    narrative: 'Assign it to a line, or correct a line — nothing here is written to the ledger until you do.',
    allocation: 'PT',
    classification: 'Planned',
    classification_source: 'reviewer',
    is_productive: false,
    review_state: 'needs_review',
    timeline_code: null,
    timeline_plan_item_id: null,
    timeline_split_state: 'unplanned',
    confidence: '1',
  } as unknown as OpsBlock)

const isUnaccounted = (row: OpsBlock | undefined): boolean =>
  !!row && row.id === UNACCOUNTED_ROW_ID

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
  unaccountedMinutes = null,
  tourEndAt = null,
}: Props) {
  const byItem = codesFor(codes)
  const showUnaccounted = unaccountedMinutes !== null && unaccountedMinutes !== undefined && Math.abs(unaccountedMinutes) >= 1
  const rows = useMemo(
    () => (showUnaccounted ? [...blocks, unaccountedRow(unaccountedMinutes as number)] : blocks),
    [blocks, showUnaccounted, unaccountedMinutes],
  )
  return (
    <DataTable
      rows={rows}
      rowHeight={60}
      selectable={selectable}
      selectionResetKey={selectionKey}
      isRowSelectable={(row) => row.id !== UNACCOUNTED_ROW_ID}
      onSelectionChange={((selected: OpsBlock[]) =>
        onSelectionChange?.(selected.filter((row) => row.id !== UNACCOUNTED_ROW_ID))) as never}
      onRowClicked={(row) => {
        if (!isUnaccounted(row)) onInspect(row)
      }}
      canExport={canExport}
      exportName={exportName}
      onExport={onExport}
      searchPlaceholder="Search the day’s lines…"
      columns={[
        {
          field: 'sequence_no',
          headerName: '#',
          width: 58,
          minWidth: 54,
          sortable: false,
          valueGetter: ({ data }) => (isUnaccounted(data as OpsBlock | undefined) ? '—' : (data as OpsBlock | undefined)?.sequence_no),
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? (
              <Typography className="ops2-mono" sx={{ fontSize: 12.5, fontWeight: 700, color: isUnaccounted(data) ? 'var(--ops-amber)' : 'var(--ops-text-secondary)' }}>
                {isUnaccounted(data) ? '—' : String(data.sequence_no).padStart(2, '0')}
              </Typography>
            ) : null,
        },
        {
          field: 'started_at',
          headerName: 'Time (WAT)',
          width: 178,
          minWidth: 168,
          sortable: false,
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? <TimeCell block={data} editable={editable} tourEndAt={tourEndAt} onPatch={(patch) => onPatch(data.id, patch)} /> : null,
          valueFormatter: (p) => formatWatInterval(p.data?.started_at, p.data?.ended_at, p.data?.duration_minutes).fullLabel,
        },
        {
          field: 'duration_minutes',
          headerName: 'Duration',
          width: 112,
          minWidth: 104,
          valueGetter: ({ data }) =>
            data ? `${(data.duration_minutes / 60).toFixed(2)} h · ${data.duration_minutes}m` : '—',
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? (
              <Box display="flex" flexDirection="column" justifyContent="center">
                <Typography
                  className="ops2-mono"
                  sx={{
                    fontSize: 12.5,
                    fontWeight: 700,
                    color: isUnaccounted(data) ? 'var(--ops-amber)' : 'var(--ops-text)',
                  }}
                >
                  {(data.duration_minutes / 60).toFixed(2)} h
                </Typography>
                <Typography className="ops2-mono" sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)' }}>
                  {data.duration_minutes} min
                </Typography>
              </Box>
            ) : null,
        },
        {
          field: 'activity_label',
          headerName: 'Activity',
          minWidth: 240,
          flex: 2,
          tooltipField: 'narrative',
          valueGetter: ({ data }) => data?.activity_label || data?.operation_name || '—',
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? (
              <Box minWidth={0} display="flex" flexDirection="column" justifyContent="center" gap={0.25} width="100%">
                <Typography
                  sx={{
                    fontSize: 13.5,
                    fontWeight: 700,
                    color: isUnaccounted(data) ? 'var(--ops-amber)' : 'var(--ops-text)',
                  }}
                  noWrap
                  title={data.narrative}
                >
                  {data.activity_label || data.operation_name || '—'}
                </Typography>
                {data.narrative && (
                  <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-secondary)' }} noWrap title={data.narrative}>
                    {data.narrative}
                  </Typography>
                )}
              </Box>
            ) : null,
        },
        {
          field: 'timeline_code',
          headerName: 'Sequence · hours left',
          width: 196,
          minWidth: 184,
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
          headerName: 'Line ÷ plan',
          width: 126,
          minWidth: 118,
          sortable: false,
          filter: false,
          valueGetter: ({ data }) => {
            if (!data) return '—'
            if (isUnaccounted(data)) return 'unaccounted'
            const own = lineHours(data)
            const code = data.timeline_plan_item_id ? byItem.get(data.timeline_plan_item_id) : undefined
            if (!code) return own === null ? 'unplanned' : `${own.toFixed(3)} / —`
            return `${(own ?? 0).toFixed(3)} / ${Number(code.planned_hours ?? 0).toFixed(3)}`
          },
          cellRenderer: ({ data }: { data: OpsBlock }) => {
            if (!data) return null
            if (isUnaccounted(data)) {
              return (
                <Typography sx={{ fontSize: 12, fontWeight: 700, color: 'var(--ops-amber)' }} noWrap>
                  unaccounted
                </Typography>
              )
            }
            const own = lineHours(data)
            const code = data.timeline_plan_item_id ? byItem.get(data.timeline_plan_item_id) : undefined
            return (
              <Typography
                className="ops2-mono"
                sx={{ fontSize: 12.5, color: code ? 'var(--ops-text)' : 'var(--ops-text-muted)' }}
                noWrap
              >
                {code
                  ? `${(own ?? 0).toFixed(2)} / ${Number(code.planned_hours ?? 0).toFixed(2)} h`
                  : 'unplanned'}
              </Typography>
            )
          },
        },
        {
          field: 'allocation',
          headerName: 'Allocation',
          width: 96,
          minWidth: 90,
          valueFormatter: (p) => (p.value ? allocationName(p.value) : '—'),
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data && !isUnaccounted(data) ? <OpsAllocationBadge allocation={data.allocation} /> : null,
        },
        {
          field: 'review_state',
          headerName: 'State',
          width: 140,
          minWidth: 132,
          valueGetter: ({ data }) => {
            if (!data) return ''
            if (isUnaccounted(data)) return 'needs an activity'
            const seq = data.timeline_sequence_state
            return `${data.review_state}${seq ? ` · ${STATE_LABELS[seq] ?? seq}` : ''}`
          },
          cellRenderer: ({ data }: { data: OpsBlock }) =>
            data ? (
              <Box minWidth={0} display="flex" flexDirection="column" justifyContent="center" gap={0.2} width="100%">
                <Typography
                  sx={{
                    fontSize: 12.5,
                    color: isUnaccounted(data) ? 'var(--ops-amber)' : 'var(--ops-text)',
                    fontWeight: isUnaccounted(data) ? 700 : 600,
                    textTransform: 'capitalize',
                  }}
                  noWrap
                >
                  {isUnaccounted(data) ? 'needs activity' : data.review_state.replace(/_/g, ' ')}
                </Typography>
                <Typography sx={{ fontSize: 11.5, color: 'var(--ops-text-muted)' }} noWrap>
                  {data.timeline_split_state === 'split'
                    ? 'split codes'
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
          minWidth: 52,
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
