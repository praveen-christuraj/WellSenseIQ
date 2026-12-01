import { formatKpiMoney, formatKpiMoneyFull, isKpiCompacted } from '../../lib/currency'

/** A compact KPI with its full value available on hover. */
export function KpiMoney({ value, currency, digits = 3 }: {
  value: string | number | null | undefined; currency?: string; digits?: number
}) {
  return <span title={isKpiCompacted(value) ? formatKpiMoneyFull(value, currency, digits) : undefined}>
    {formatKpiMoney(value, currency, digits)}
  </span>
}
