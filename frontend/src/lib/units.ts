/**
 * Shared unit & FX helpers for WellSenseIQ.
 *
 * Conversion contract (Revision 2, section 4.6):
 *  - The international foot is exactly 0.3048 metres. New engineering
 *    calculations convert with `feet * 0.3048`; an entered metre value is
 *    already canonical. The reverse conversion is `metres / 0.3048` directly.
 *  - The legacy `feet / 3.281` approximation is retained only to reproduce
 *    historical as-issued figures (`legacyDepthToMeters`); never for new
 *    results.
 *  - Displayed engineering values are rounded once to three decimal places.
 *  - `USD` is the default and standard reporting currency across all wells.
 */

/** Exact international foot: 1 ft = 0.3048 m (new calculations). */
export const FEET_TO_METERS = 0.3048
/** Metres per foot, exact: 1 / 0.3048 (input convenience only). */
export const METERS_TO_FEET = 1 / FEET_TO_METERS
export const CONVERSION_VERSION = 'intl-ft-0.3048'
/** Legacy approximation — historical reproduction only. */
export const LEGACY_FEET_PER_METER = 3.281
export const LEGACY_CONVERSION_VERSION = 'legacy-ft-3.281'

/** @deprecated use FEET_TO_METERS (exact 0.3048); kept for import compatibility. */
export const FEET_PER_METER = FEET_TO_METERS

export const DEFAULT_CURRENCY = 'USD'
export type DepthUnit = 'm' | 'ft'

export function normalizeDepthUnit(unit: string | null | undefined): DepthUnit {
  const cleaned = (unit ?? '').trim().toLowerCase()
  if (cleaned === 'ft' || cleaned === 'feet' || cleaned === 'foot') return 'ft'
  return 'm'
}

/**
 * Exact conversion of a feet value to metres (`feet * 0.3048`) with no
 * display rounding — use for engineering maths and validation.
 */
export function feetToMetersExact(value: string | number | null | undefined): number | null {
  if (value === null || value === undefined || value === '') return null
  const num = Number(value)
  if (!Number.isFinite(num)) return null
  return num * FEET_TO_METERS
}

/**
 * Convert a depth to standardized metres. Uses the exact international foot
 * (`feet * 0.3048`) and rounds once to three places — the repository's
 * presentation precision — so previews match server fixtures.
 */
export function depthToMeters(
  value: string | number | null | undefined,
  unit: string | null | undefined = 'm',
): number | null {
  if (value === null || value === undefined || value === '') return null
  const num = Number(value)
  if (!Number.isFinite(num)) return null
  const meters = normalizeDepthUnit(unit) === 'ft' ? num * FEET_TO_METERS : num
  return Math.round((meters + Number.EPSILON) * 1000) / 1000
}

/**
 * Reproduce a historical as-issued value under the legacy `feet / 3.281`
 * convention (section 9.4). Never use for a new calculation.
 */
export function legacyDepthToMeters(
  value: string | number | null | undefined,
  unit: string | null | undefined = 'm',
): number | null {
  if (value === null || value === undefined || value === '') return null
  const num = Number(value)
  if (!Number.isFinite(num)) return null
  const meters = normalizeDepthUnit(unit) === 'ft' ? num / LEGACY_FEET_PER_METER : num
  return Math.round((meters + Number.EPSILON) * 1000) / 1000
}

export function formatDepthMeters(
  value: string | number | null | undefined,
  unit: string | null | undefined = 'm',
): string {
  const meters = depthToMeters(value, unit)
  if (meters === null) return '—'
  return `${meters.toLocaleString(undefined, { minimumFractionDigits: 3, maximumFractionDigits: 3 })} m`
}
