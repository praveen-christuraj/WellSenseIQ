import type { EChartsOption } from 'echarts'
import type { OpsTimeDepth, OpsWellPath } from './operations'

/** Paper-readable operations figures for the bundle; the tables remain the source of truth. */
export function buildTimeDepthOption(
  data: OpsTimeDepth,
  options: {
    ordinal?: boolean
    axes?: { xMin: number; xMax: number; xStep: number; yMin: number; yMax: number; yStep: number }
    colors?: { axis: string; planned: string; actual: string; adjusted: string }
  } = {},
): EChartsOption | null {
  if (!data.plan.length && !data.actual.length) return null
  const activity = options.ordinal ?? data.mode === 'activity'
  const { axes } = options
  const colors = options.colors ?? { axis: '#334155', planned: '#15515B', actual: '#2B6CB0', adjusted: '#B7791F' }
  const y = (point: { depth_m: number | null; activity_no?: number | null }) =>
    activity ? point.activity_no ?? null : point.depth_m
  return {
    animation: false,
    tooltip: { trigger: 'axis', confine: true },
    textStyle: { color: colors.axis },
    grid: { left: 24, right: 28, top: 48, bottom: 54, containLabel: true },
    legend: { top: 2, type: 'scroll', textStyle: { color: colors.axis } },
    xAxis: { type: 'value', name: 'Elapsed days', nameLocation: 'middle', nameGap: 32,
      min: axes?.xMin, max: axes?.xMax, interval: axes?.xStep,
      axisLabel: { hideOverlap: true, margin: 10,
        formatter: (v: number) => Number.isInteger(v) ? String(v) : Number(v.toFixed(2)).toString() },
    },
    yAxis: { type: 'value', name: activity ? 'Activity no.' : 'MD (m)', inverse: true,
      min: axes?.yMin, max: axes?.yMax, interval: axes?.yStep,
      ...(activity ? { minInterval: 1 } : {}),
      axisLabel: { hideOverlap: true, margin: 12, formatter: (v: number) => activity
        ? (Number.isInteger(v) ? String(v) : '')
        : v.toLocaleString('en-US', { maximumFractionDigits: 1 }) },
    },
    series: [
      { name: 'Active plan', type: 'line', connectNulls: false, color: colors.planned,
        data: data.plan.map(p => [p.cum_days, y(p)]) },
      { name: 'Actual', type: 'line', color: colors.actual,
        data: data.actual.map(p => ({ value: [p.cum_days, y(p)], chartRowId: p.report_id })) },
      ...(!activity ? [{ name: 'ROP projection', type: 'line' as const, color: colors.adjusted,
        lineStyle: { type: 'dashed' as const }, data: data.projection.map(p => [p.cum_days, p.depth_m]) }] : []),
    ],
  }
}

export function buildWellTrajectoryOption(data: OpsWellPath): EChartsOption | null {
  if (data.curve.length < 2 && !(data.planned_trajectory?.curve.length ?? 0)) return null
  const latest = data.curve.at(-1)
  const currentTvd = data.depth.tvd_m
  const currentMd = data.depth.md_m
  const current = currentTvd == null || currentMd == null
    ? null : data.curve.find(station => Math.abs(station.md_m - currentMd) < 0.001)
  return {
    animation: false,
    grid: { left: 28, right: 30, top: 36, bottom: 42, containLabel: true },
    legend: { top: 0 },
    xAxis: { type: 'value', name: 'Vertical section (m)' },
    yAxis: { type: 'value', name: 'TVD (m)', inverse: true },
    series: [
      ...(data.planned_trajectory?.curve.length ? [{ name: 'Planned trajectory', type: 'line' as const,
        showSymbol: false, smooth: false, data: data.planned_trajectory.curve.map(p => [p.vsec_m, p.tvd_m]),
        lineStyle: { color: '#B7791F', type: 'dashed' as const, width: 2 },
      }] : []),
      { name: 'Surveyed trajectory', type: 'line', showSymbol: true, smooth: false,
        data: data.curve.map(station => [station.vsec_m, station.tvd_m]),
        lineStyle: { color: '#15515B', width: 2.5 }, itemStyle: { color: '#2B6CB0' },
      },
      ...(current ? [{ name: 'Current report depth', type: 'scatter' as const, symbolSize: 12,
        data: [[current.vsec_m, currentTvd]], itemStyle: { color: '#C53030' },
      }] : []),
    ],
    graphic: latest && !current && currentMd != null ? [{ type: 'text', left: 12, bottom: 10,
      style: { text: `Current MD ${currentMd} m is not a surveyed station; no trajectory point inferred.`, fill: '#334155', fontSize: 10 },
    }] : undefined,
  }
}
