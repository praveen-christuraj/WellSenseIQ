/**
 * Application-wide West Africa Time (Africa/Lagos, WAT = UTC+01:00) helpers.
 *
 * Nigeria / West Africa Time observes UTC+01:00 permanently with no daylight
 * saving transitions. The database stores timezone-aware UTC instants; every
 * display string, datetime-local input, register table, and PDF/Excel/CSV
 * export converts through these helpers so timestamps are always shown and
 * entered in WAT regardless of the browser machine's OS timezone setting.
 */

export const WAT_TIMEZONE = 'Africa/Lagos'
export const WAT_LABEL = 'WAT (UTC+1:00)'
export const WAT_SHORT = 'WAT'
const WAT_OFFSET_MS = 3_600_000

const HAS_TZ_RE = /(?:Z|[+-]\d{2}:?\d{2})$/i
const DATE_ONLY_RE = /^\d{4}-\d{2}-\d{2}$/

const pad2 = (n: number) => String(n).padStart(2, '0')

/** Parse an API timestamp (or Date) into a valid Date; naive strings are stored UTC. */
export function parseInstant(value: string | Date | null | undefined): Date | null {
  if (!value) return null
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value
  const text = String(value).trim()
  if (!text) return null
  if (DATE_ONLY_RE.test(text)) {
    const d = new Date(`${text}T00:00:00+01:00`)
    return Number.isNaN(d.getTime()) ? null : d
  }
  const normalised = text.includes('T') ? text : text.replace(' ', 'T')
  const withTz = HAS_TZ_RE.test(normalised) ? normalised : `${normalised}Z`
  const parsed = new Date(withTz)
  return Number.isNaN(parsed.getTime()) ? null : parsed
}

function watParts(date: Date) {
  const shifted = new Date(date.getTime() + WAT_OFFSET_MS)
  return {
    year: shifted.getUTCFullYear(),
    month: pad2(shifted.getUTCMonth() + 1),
    day: pad2(shifted.getUTCDate()),
    hour: pad2(shifted.getUTCHours()),
    minute: pad2(shifted.getUTCMinutes()),
    second: pad2(shifted.getUTCSeconds()),
  }
}

/** Format an instant as `YYYY-MM-DD HH:mm WAT` (or with seconds when requested). */
export function formatWatDateTime(
  value: string | Date | null | undefined,
  options?: { seconds?: boolean; suffix?: boolean },
): string {
  const date = parseInstant(value)
  if (!date) return ''
  const p = watParts(date)
  const time = options?.seconds ? `${p.hour}:${p.minute}:${p.second}` : `${p.hour}:${p.minute}`
  const suffix = options?.suffix === false ? '' : ` ${WAT_SHORT}`
  return `${p.year}-${p.month}-${p.day} ${time}${suffix}`
}

/** Compact `YYYY-MM-DD HH:mm` in WAT (for columns whose header already displays `(WAT)`). */
export function formatWatShort(value: string | Date | null | undefined): string {
  return formatWatDateTime(value, { suffix: false })
}

/** Date-only `YYYY-MM-DD` in West Africa Time (UTC+01:00) for stored timestamps. */
export function formatWatDate(value: string | Date | null | undefined): string {
  const date = parseInstant(value)
  if (!date) return ''
  const p = watParts(date)
  return `${p.year}-${p.month}-${p.day}`
}

/** Clock-only `HH:mm` (or `HH:mm WAT`) in West Africa Time. */
export function formatWatClock(value: string | Date | null | undefined, withSuffix = false): string {
  const date = parseInstant(value)
  if (!date) return ''
  const p = watParts(date)
  return withSuffix ? `${p.hour}:${p.minute} ${WAT_SHORT}` : `${p.hour}:${p.minute}`
}

/** Convert a stored instant to `YYYY-MM-DDTHH:mm` for `<input type="datetime-local">` in WAT. */
export function toWatDateTimeInput(value: string | Date | null | undefined): string {
  const date = parseInstant(value)
  if (!date) return ''
  const p = watParts(date)
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`
}

/** Convert a WAT `<input type="datetime-local">` string into an ISO-8601 instant (`+01:00` -> UTC). */
export function fromWatDateTimeInput(localValue: string | null | undefined): string | null {
  const text = (localValue || '').trim()
  if (!text) return null
  if (HAS_TZ_RE.test(text)) {
    const direct = new Date(text)
    return Number.isNaN(direct.getTime()) ? null : direct.toISOString()
  }
  const withSeconds = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(text) ? `${text}:00` : text
  const parsed = new Date(`${withSeconds}+01:00`)
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString()
}

/** Current date `YYYY-MM-DD` in West Africa Time (UTC+01:00). */
export function watTodayIso(): string {
  const p = watParts(new Date())
  return `${p.year}-${p.month}-${p.day}`
}

/** Current timestamp `YYYY-MM-DD HH:mm WAT` for export headers, footers, and live badges. */
export function watNowFormatted(): string {
  return formatWatDateTime(new Date())
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function watDetailed(date: Date) {
  const shifted = new Date(date.getTime() + WAT_OFFSET_MS)
  return {
    year: shifted.getUTCFullYear(),
    monthIndex: shifted.getUTCMonth(),
    monthName: MONTHS[shifted.getUTCMonth()],
    weekday: WEEKDAYS[shifted.getUTCDay()],
    dayNum: shifted.getUTCDate(),
    day: pad2(shifted.getUTCDate()),
    month: pad2(shifted.getUTCMonth() + 1),
    hour: pad2(shifted.getUTCHours()),
    minute: pad2(shifted.getUTCMinutes()),
    isoDate: `${shifted.getUTCFullYear()}-${pad2(shifted.getUTCMonth() + 1)}-${pad2(shifted.getUTCDate())}`,
    clock: `${pad2(shifted.getUTCHours())}:${pad2(shifted.getUTCMinutes())}`,
  }
}

/** Human-clear date in WAT: `Mon 16 Nov 2026`. Never shifts to browser timezone. */
export function formatWatDisplayDate(value: string | Date | null | undefined, withWeekday = true): string {
  const date = parseInstant(value)
  if (!date) return ''
  const p = watDetailed(date)
  return withWeekday ? `${p.weekday} ${p.day} ${p.monthName} ${p.year}` : `${p.day} ${p.monthName} ${p.year}`
}

/** Short WAT day label: `16 Nov`. */
export function formatWatDayShort(value: string | Date | null | undefined): string {
  const date = parseInstant(value)
  if (!date) return ''
  const p = watDetailed(date)
  return `${p.day} ${p.monthName}`
}

/** Format an operational time interval cleanly in WAT, explicitly marking cross-midnight transitions. */
export function formatWatInterval(
  start: string | Date | null | undefined,
  end: string | Date | null | undefined,
  durationMinutes?: number | null,
): {
  clockRange: string
  dateRange: string
  crossesMidnight: boolean
  fullLabel: string
  hoursLabel: string
} {
  const s = parseInstant(start)
  const e = parseInstant(end)
  const hours =
    typeof durationMinutes === 'number' && Number.isFinite(durationMinutes)
      ? durationMinutes / 60
      : s && e
        ? Math.max(0, (e.getTime() - s.getTime()) / 3_600_000)
        : null
  const hoursLabel = hours !== null ? `${hours.toFixed(3)} h` : '—'
  if (!s && !e) {
    return { clockRange: '—', dateRange: '—', crossesMidnight: false, fullLabel: '—', hoursLabel }
  }
  if (s && !e) {
    const sp = watDetailed(s)
    return {
      clockRange: `${sp.clock} – —`,
      dateRange: `${sp.day} ${sp.monthName}`,
      crossesMidnight: false,
      fullLabel: `${sp.day} ${sp.monthName} ${sp.clock} WAT`,
      hoursLabel,
    }
  }
  if (!s && e) {
    const ep = watDetailed(e)
    return {
      clockRange: `— – ${ep.clock}`,
      dateRange: `${ep.day} ${ep.monthName}`,
      crossesMidnight: false,
      fullLabel: `→ ${ep.day} ${ep.monthName} ${ep.clock} WAT`,
      hoursLabel,
    }
  }
  const sp = watDetailed(s as Date)
  const ep = watDetailed(e as Date)
  const crossesMidnight = sp.isoDate !== ep.isoDate
  const clockRange = crossesMidnight ? `${sp.clock} → ${ep.day} ${ep.monthName} ${ep.clock}` : `${sp.clock} – ${ep.clock}`
  const dateRange = crossesMidnight ? `${sp.day} ${sp.monthName} → ${ep.day} ${ep.monthName}` : `${sp.day} ${sp.monthName} ${sp.year}`
  const fullLabel = crossesMidnight
    ? `${sp.day} ${sp.monthName} ${sp.clock} → ${ep.day} ${ep.monthName} ${ep.clock} WAT`
    : `${sp.day} ${sp.monthName} ${sp.year} · ${sp.clock} – ${ep.clock} WAT`
  return { clockRange, dateRange, crossesMidnight, fullLabel, hoursLabel }
}

/** Explicit 24-hour drilling tour window in WAT (`16 Nov 06:00 → 17 Nov 06:00 WAT`). */
export function formatTourWindow(
  periodStart: string | null | undefined,
  periodEnd: string | null | undefined,
  reportDate?: string | null,
  boundaryHour = 6,
): string {
  let start = parseInstant(periodStart)
  let end = parseInstant(periodEnd)
  if ((!start || !end) && reportDate && DATE_ONLY_RE.test(reportDate)) {
    const hh = pad2(Math.max(0, Math.min(23, boundaryHour)))
    start = parseInstant(`${reportDate}T${hh}:00:00+01:00`)
    if (start) end = new Date(start.getTime() + 86_400_000)
  }
  if (!start || !end) return reportDate ? `${formatWatDisplayDate(reportDate)} · ${WAT_SHORT}` : WAT_LABEL
  const sp = watDetailed(start)
  const ep = watDetailed(end)
  const spanHours = ((end.getTime() - start.getTime()) / 3_600_000).toFixed(1)
  if (sp.isoDate === ep.isoDate) {
    return `${sp.day} ${sp.monthName} ${sp.year} · ${sp.clock} → ${ep.clock} WAT (${spanHours}h)`
  }
  return `${sp.day} ${sp.monthName} ${sp.clock} → ${ep.day} ${ep.monthName} ${ep.clock} WAT (${spanHours}h)`
}

/** Format an audit/workflow timestamp cleanly with relative age in WAT. */
export function formatWatAudit(value: string | Date | null | undefined): {
  primary: string
  relative: string
  utcIso: string
} {
  const date = parseInstant(value)
  if (!date) return { primary: '—', relative: '', utcIso: '' }
  const p = watDetailed(date)
  const diffMin = Math.round((Date.now() - date.getTime()) / 60_000)
  let relative = ''
  if (Math.abs(diffMin) < 1) relative = 'just now'
  else if (diffMin > 0 && diffMin < 60) relative = `${diffMin}m ago`
  else if (diffMin >= 60 && diffMin < 1440) relative = `${Math.floor(diffMin / 60)}h ago`
  else if (diffMin >= 1440 && diffMin < 1440 * 30) relative = `${Math.floor(diffMin / 1440)}d ago`
  else if (diffMin < 0 && diffMin > -60) relative = `in ${Math.abs(diffMin)}m`
  return {
    primary: `${p.day} ${p.monthName} ${p.year} · ${p.clock} WAT`,
    relative,
    utcIso: date.toISOString(),
  }
}

/** Split an instant into WAT date (`YYYY-MM-DD`) and WAT clock (`HH:mm`). */
export function toWatDateAndClock(value: string | Date | null | undefined): { date: string; clock: string } {
  const parsed = parseInstant(value)
  if (!parsed) return { date: '', clock: '00:00' }
  const p = watDetailed(parsed)
  return { date: p.isoDate, clock: p.clock }
}

/** Combine a WAT date (`YYYY-MM-DD`) and clock (`HH:mm`) into a UTC ISO string. */
export function fromWatDateAndClock(date: string, clock: string): string | null {
  if (!DATE_ONLY_RE.test(date) || !/^\d{2}:\d{2}$/.test(clock)) return null
  const parsed = new Date(`${date}T${clock}:00+01:00`)
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString()
}
