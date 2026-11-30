/**
 * Small, shared helpers for the three dashboards.
 *
 * The dashboards themselves are deliberately thin: they compose endpoints that
 * already exist, and they must not invent meaning. Everything that would be
 * duplicated three times — a date window, a capability sentence, a figure with a
 * missing value — lives here once.
 */

/** An ISO date `months` months before today, in the reader's local calendar. */
export function monthsAgoIso(months: number, today = new Date()): string {
  const date = new Date(today.getFullYear(), today.getMonth() - months, today.getDate())
  return isoDate(date)
}

/** An ISO date `days` days before today. */
export function daysAgoIso(days: number, today = new Date()): string {
  const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - days)
  return isoDate(date)
}

export function isoDate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

/**
 * The sentence a denied panel shows. It names the capability rather than saying
 * "access denied", because the reader's next action is to ask an administrator
 * for one specific grant.
 */
export function deniedCapability(capability: string): string {
  return `This panel needs the ${capability} capability. An administrator can grant it from Roles.`
}

/**
 * Format a number that may be absent. A missing figure prints as `-` (the
 * register convention for "not recorded") instead of `NaN` or `0`, and `0` is
 * never confused with "no data".
 */
export function figure(value: number | string | null | undefined, digits = 1): string {
  if (value === null || value === undefined || value === '') return '-'
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '-'
  return numeric.toFixed(digits)
}

/** A percentage that may be absent. */
export function share(value: number | string | null | undefined, digits = 1): string {
  if (value === null || value === undefined || value === '') return '-'
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '-'
  return `${numeric.toFixed(digits)}%`
}
