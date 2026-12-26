import type { EChartsOption } from 'echarts'
import type { OpsTimeDepth, OpsWellPath } from './operations'
import { hasSeparatedSurveyRuns, type SurveyTrack } from './wellPath'
import { chartPalette } from '../designSystem'

export type TimeAllocationColors = {
  axis: string
  grid: string
  pt: string
  npt: string
  upa: string
  sp: string
}

/**
 * Hours per verified report, one grouped bar per bucket.
 *
 * Grouped, never stacked: SP is slow-progress time *inside* PT / NPT / UPA (a
 * line allocated SP counts in full, and slow-progress hours flagged on any other
 * line are added to SP as well), so a stack would count those hours twice. The
 * figures are the same ones the Operation summary prints for the report: NPT and
 * UPA by classification, PT by allocation, SP by the summary's formula.
 */
export function buildTimeAllocationOption(
  data: OpsTimeDepth,
  colors: TimeAllocationColors,
): EChartsOption | null {
  const rows = data.time_allocation_series ?? []
  if (!rows.length) return null
  const hours = (value: number) => `${Number(value ?? 0).toFixed(2)} h`
  const buckets = [
    { name: 'PT', key: 'pt_hours', color: colors.pt },
    { name: 'NPT', key: 'npt_hours', color: colors.npt },
    { name: 'UPA', key: 'upa_hours', color: colors.upa },
    { name: 'SP', key: 'sp_hours', color: colors.sp },
  ] as const
  return {
    animation: false,
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      confine: true,
      // Rich text, not HTML: the report number is typed by an engineer.
      renderMode: 'richText',
      formatter: raw => {
        const items = (Array.isArray(raw) ? raw : [raw]) as { dataIndex?: number }[]
        const row = rows[items[0]?.dataIndex ?? 0]
        if (!row) return ''
        return [
          `${row.report_date}${row.report_no ? ` · report ${row.report_no}` : ''}`,
          ...buckets.map(bucket => `${bucket.name}  ${hours(row[bucket.key])}`),
          `Logged  ${hours(row.logged_hours)}${row.unaccounted_hours > 0 ? `  ·  unaccounted ${hours(row.unaccounted_hours)}` : ''}`,
        ].join('\n')
      },
    },
    textStyle: { color: colors.axis },
    grid: { left: 24, right: 28, top: 48, bottom: 54, containLabel: true },
    legend: { top: 2, type: 'scroll', textStyle: { color: colors.axis } },
    xAxis: {
      type: 'category',
      data: rows.map(row => row.report_date),
      axisLabel: { hideOverlap: true, color: colors.axis },
    },
    yAxis: {
      type: 'value',
      name: 'Hours',
      nameTextStyle: { color: colors.axis },
      axisLabel: { color: colors.axis },
      splitLine: { lineStyle: { color: colors.grid } },
    },
    series: buckets.map(bucket => ({
      name: bucket.name,
      type: 'bar' as const,
      color: bucket.color,
      data: rows.map(row => ({ value: row[bucket.key], chartRowId: row.report_id })),
    })),
  }
}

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
  const colors = options.colors ?? { axis: '#475569', planned: '#4F46E5', actual: '#334155', adjusted: '#6366F1' }
  const y = (point: { depth_m: number | null; activity_no?: number | null }) =>
    activity ? point.activity_no ?? null : point.depth_m
  return {
    animation: false,
    tooltip: activity
      ? { trigger: 'item', renderMode: 'richText', confine: true, formatter: '{a}\n{b}' }
      : { trigger: 'axis', confine: true },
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
      { name: 'Active plan', type: 'line', step: activity ? 'end' : false, connectNulls: false, color: colors.planned,
        data: data.plan.map(p => activity
          ? { name: `Day ${p.cum_days} · Activity ${p.activity_no} · ${p.label}`, value: [p.cum_days, y(p)] }
          : [p.cum_days, y(p)]) },
      { name: 'Actual', type: 'line', step: activity ? 'end' : false, color: colors.actual,
        data: data.actual.map(p => ({ name: activity ? `${p.report_date ?? ''} · Day ${p.cum_days} · Activity ${p.activity_no} · ${p.label}` : undefined, value: [p.cum_days, y(p)], chartRowId: p.report_id })) },
      ...(!activity ? [{ name: 'ROP projection', type: 'line' as const, color: colors.adjusted,
        lineStyle: { type: 'dashed' as const }, data: data.projection.map(p => [p.cum_days, p.depth_m]) }] : []),
    ],
  }
}

export function buildSurveyRunOption(track: SurveyTrack): EChartsOption | null {
  if (!track.curve.length) return null
  const colors = chartPalette('light')
  return {
    animation: false,
    grid: { left: 28, right: 30, top: 16, bottom: 42, containLabel: true },
    xAxis: { type: 'value', name: 'Vertical section (m)' },
    yAxis: { type: 'value', name: 'TVD (m)', inverse: true },
    series: [{ name: track.label, type: 'line', showSymbol: true, smooth: false, connectNulls: false,
      data: track.curve.map(point => [point.vsec_m, point.tvd_m]),
      color: track.kind === 'planned' ? colors.planned : colors.actual,
      lineStyle: { type: track.kind === 'planned' ? 'dashed' : 'solid', width: 2.5 },
    }],
  }
}

export function buildWellTrajectoryOption(data: OpsWellPath): EChartsOption | null {
  // A whole-well legacy figure is not a valid export for separate runs.
  // Export callers must render each track with buildSurveyRunOption instead.
  if (hasSeparatedSurveyRuns(data)) return null
  if (data.curve.length < 2 && !(data.planned_trajectory?.curve.length ?? 0)) return null
  const latest = data.curve.at(-1)
  const currentTvd = data.depth.tvd_m
  const currentMd = data.depth.md_m
  const current = currentTvd == null || currentMd == null || data.position?.gap_m === null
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
        lineStyle: { color: '#6366F1', type: 'dashed' as const, width: 2 },
      }] : []),
      { name: 'Surveyed trajectory', type: 'line', showSymbol: true, smooth: false,
        data: data.curve.map(station => [station.vsec_m, station.tvd_m]),
        lineStyle: { color: '#4F46E5', width: 2.5 }, itemStyle: { color: '#334155' },
      },
      ...(current ? [{ name: 'Current report depth', type: 'scatter' as const, symbolSize: 12,
        data: [[current.vsec_m, currentTvd]], itemStyle: { color: '#B42318' },
      }] : []),
    ],
    graphic: latest && !current && currentMd != null ? [{ type: 'text', left: 12, bottom: 10,
      style: { text: `Current MD ${currentMd} m has no matching surveyed position; no trajectory point inferred.`, fill: '#334155', fontSize: 11.5 },
    }] : undefined,
  }
}
