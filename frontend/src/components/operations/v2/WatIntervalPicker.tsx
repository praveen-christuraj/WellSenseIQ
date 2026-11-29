import { useEffect, useMemo, useState } from 'react'
import { Box, Button, Chip, Popover, Stack, TextField, Typography } from '@mui/material'
import { fromWatDateAndClock, parseInstant, toWatDateAndClock } from '../../../lib/time'

const PRESET_MINUTES = [30, 60, 120, 240]

/**
 * Unambiguous WAT clock + date interval editor inspired by Notion Calendar time-blocking.
 * Keeps start & end dates explicit so midnight crossings never silently lose or invert hours.
 */
export function WatIntervalPicker({
  anchorEl,
  open,
  startAt,
  endAt,
  tourEndAt,
  onClose,
  onApply,
}: {
  anchorEl: HTMLElement | null
  open: boolean
  startAt: string | null | undefined
  endAt: string | null | undefined
  tourEndAt?: string | null
  onClose: () => void
  onApply: (nextStartIso: string, nextEndIso: string) => void
}) {
  const [startDate, setStartDate] = useState('')
  const [startClock, setStartClock] = useState('06:00')
  const [endDate, setEndDate] = useState('')
  const [endClock, setEndClock] = useState('07:00')

  useEffect(() => {
    if (!open) return
    const s = toWatDateAndClock(startAt)
    const e = toWatDateAndClock(endAt)
    setStartDate(s.date)
    setStartClock(s.clock)
    setEndDate(e.date || s.date)
    setEndClock(e.clock || s.clock)
  }, [open, startAt, endAt])

  const startIso = useMemo(() => fromWatDateAndClock(startDate, startClock), [startDate, startClock])
  const endIso = useMemo(() => fromWatDateAndClock(endDate, endClock), [endDate, endClock])

  const validation = useMemo(() => {
    if (!startIso || !endIso) return { ok: false, message: 'Enter valid WAT dates and 24h clocks.' }
    const s = new Date(startIso).getTime()
    const e = new Date(endIso).getTime()
    if (e <= s) return { ok: false, message: 'End instant must be after start instant.' }
    const mins = Math.round((e - s) / 60_000)
    if (mins > 1440) return { ok: false, message: 'Single block exceeds 24 hours.' }
    return {
      ok: true,
      mins,
      hoursLabel: `${(mins / 60).toFixed(3)} h`,
      crossesMidnight: startDate !== endDate,
    }
  }, [startIso, endIso, startDate, endDate])

  const applyDurationPreset = (minutes: number) => {
    const s = parseInstant(startIso)
    if (!s) return
    const nextEnd = new Date(s.getTime() + minutes * 60_000)
    const ep = toWatDateAndClock(nextEnd)
    setEndDate(ep.date)
    setEndClock(ep.clock)
  }

  const snapToTourEnd = () => {
    const te = parseInstant(tourEndAt)
    if (!te) return
    const ep = toWatDateAndClock(te)
    setEndDate(ep.date)
    setEndClock(ep.clock)
  }

  return (
    <Popover
      open={open}
      anchorEl={anchorEl}
      onClose={onClose}
      anchorOrigin={{ vertical: 'bottom', horizontal: 'left' }}
      slotProps={{
        paper: {
          sx: {
            p: 2,
            width: 340,
            bgcolor: 'var(--ops-surface-1)',
            color: 'var(--ops-text)',
            border: '1px solid var(--ops-border-strong)',
          },
        },
      }}
    >
      <Stack spacing={1.5}>
        <Box display="flex" justifyContent="space-between" alignItems="center">
          <Typography sx={{ fontSize: 13, fontWeight: 700 }}>Edit WAT Interval (UTC+01:00)</Typography>
          {validation.ok && (
            <Chip
              size="small"
              label={validation.hoursLabel}
              className="ops2-mono"
              sx={{ bgcolor: 'var(--ops-cyan-soft)', color: 'var(--ops-cyan)' }}
            />
          )}
        </Box>

        <Box display="grid" gridTemplateColumns="1fr 112px" gap={1}>
          <TextField
            size="small"
            type="date"
            label="Start date (WAT)"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            size="small"
            type="time"
            label="Start time"
            value={startClock}
            onChange={(e) => setStartClock(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            size="small"
            type="date"
            label="End date (WAT)"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
          <TextField
            size="small"
            type="time"
            label="End time"
            value={endClock}
            onChange={(e) => setEndClock(e.target.value)}
            slotProps={{ inputLabel: { shrink: true } }}
          />
        </Box>

        <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap>
          {PRESET_MINUTES.map((m) => (
            <Chip
              key={m}
              size="small"
              variant="outlined"
              label={m >= 60 ? `+${m / 60}h` : `+${m}m`}
              onClick={() => applyDurationPreset(m)}
            />
          ))}
          {tourEndAt && (
            <Chip
              size="small"
              variant="outlined"
              label="To tour end"
              onClick={snapToTourEnd}
            />
          )}
        </Stack>

        {validation.ok && validation.crossesMidnight && (
          <Typography sx={{ fontSize: 12, color: 'var(--ops-amber)', fontWeight: 600 }}>
            Crosses midnight in WAT ({startDate} → {endDate})
          </Typography>
        )}
        {!validation.ok && (
          <Typography sx={{ fontSize: 12, color: 'var(--ops-crimson)', fontWeight: 600 }}>
            {validation.message}
          </Typography>
        )}

        <Stack direction="row" justifyContent="flex-end" spacing={1}>
          <Button size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button
            size="small"
            variant="contained"
            disabled={!validation.ok || !startIso || !endIso}
            onClick={() => {
              if (startIso && endIso && validation.ok) {
                onApply(startIso, endIso)
                onClose()
              }
            }}
          >
            Apply interval
          </Button>
        </Stack>
      </Stack>
    </Popover>
  )
}
