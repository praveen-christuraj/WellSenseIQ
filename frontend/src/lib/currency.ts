import { formatBusinessDecimal } from './precision'

/**
 * Shared currency display helpers for WellSenseIQ.
 *
 * Standing rule: the workspace default currency is USD, and KPI cards show it
 * as `$` rather than the ISO code. Currencies without a known symbol keep
 * their ISO code so a figure is never ambiguous. Stored currency codes stay
 * `USD` everywhere — this is display only.
 *
 * KPI cards compact large amounts: at or above 10,000,000 the figure prints
 * as e.g. `$10.00M` (2 decimals) instead of the full number. The exact value
 * stays recoverable via `formatKpiMoneyFull` (used as the card `title`).
 */

export const CURRENCY_SYMBOLS: Record<string, string> = {
  USD: '$',
  'US$': '$',
  EUR: '€',
  GBP: '£',
  NGN: '₦',
  CAD: 'C$',
  AUD: 'A$',
  ZAR: 'R',
  INR: '₹',
  AED: 'AED ',
}

/** Amounts at or above this threshold compact to `M`/`B` on KPI cards. */
export const KPI_COMPACT_THRESHOLD = 10_000_000

/** Symbol for a currency code, or the code itself when no symbol is known. */
export function currencySymbol(code: string | null | undefined): string {
  const cleaned = (code ?? '').trim().toUpperCase()
  if (!cleaned) return ''
  return CURRENCY_SYMBOLS[cleaned] ?? `${cleaned} `
}

/** True when a KPI figure would be compacted (for tooltip / aria decisions). */
export function isKpiCompacted(value: string | number | null | undefined): boolean {
  if (value === null || value === undefined || value === '') return false
  const amount = Number(value)
  return Number.isFinite(amount) && Math.abs(amount) >= KPI_COMPACT_THRESHOLD
}

/**
 * Full-precision KPI text with the currency symbol, e.g. `$12,345.678`.
 * Used as the `title` tooltip on compacted cards so the exact figure is
 * always recoverable.
 */
export function formatKpiMoneyFull(
  value: string | number | null | undefined,
  currency = '',
  digits = 3,
): string {
  if (value === null || value === undefined || value === '') return '—'
  const amount = Number(value)
  if (!Number.isFinite(amount)) return '—'
  const formatted = formatBusinessDecimal(value, digits)
  const symbol = currencySymbol(currency)
  return formatted.startsWith('−') ? `−${symbol}${formatted.slice(1)}` : `${symbol}${formatted}`
}

/**
 * KPI-card text: full precision below 10,000,000, compact `M`/`B` with
 * 2 decimals at or above it, e.g. `$10.00M`, `−$1.23B`.
 */
export function formatKpiMoney(
  value: string | number | null | undefined,
  currency = '',
  digits = 3,
): string {
  if (value === null || value === undefined || value === '') return '—'
  const amount = Number(value)
  if (!Number.isFinite(amount)) return '—'
  const abs = Math.abs(amount)
  const symbol = currencySymbol(currency)
  const sign = amount < 0 ? '−' : ''
  if (abs >= 1_000_000_000) return `${sign}${symbol}${(abs / 1_000_000_000).toFixed(2)}B`
  if (abs >= KPI_COMPACT_THRESHOLD) return `${sign}${symbol}${(abs / 1_000_000).toFixed(2)}M`
  return formatKpiMoneyFull(value, currency, digits)
}
