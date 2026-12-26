import type { EChartsOption, LineSeriesOption } from 'echarts'
import type { CompletionProgramme } from './operations'
import { chartPalette, semantic, type Mode } from '../designSystem'

type Pair = [number, number]

// The guide has no tooltip or report identity. Interpolate in productive time,
// freezing the guide during interruptions. Unlogged spans break the line.
export function progressGuide(p: CompletionProgramme, smooth: boolean): (Pair | null)[] {
  const logs = [...p.intervals].sort((a, b) => a.start - b.start)
  const guide: (Pair | null)[] = []
  let cursor = 0
  let start = 0, pct = 0
  const rates = p.points.map((point, i) => {
    const prev = p.points[i - 1]
    const dt = point.day - (prev?.day ?? 0)
    return dt > 0 ? (point.pct - (prev?.pct ?? 0)) / dt : 0
  })
  for (const [index, point] of p.points.entries()) {
    const end = point.day
    while (cursor < logs.length && logs[cursor].end <= start) cursor++
    const spans: { a: number; b: number; working: boolean }[] = []
    let duration = 0
    let covered = start
    for (let i = cursor; i < logs.length && logs[i].start < end; i++) {
      const a = Math.max(start, logs[i].start)
      const b = Math.min(end, logs[i].end)
      if (b <= a) continue
      // Do not infer a continuous rate across missing or overlapping observations.
      if (Math.abs(a - covered) > 0.001) break
      const working = logs[i].kind === 'Work'
      if (working) duration += b - a
      spans.push({ a, b, working })
      covered = b
    }
    if (end - covered > 0.001 || (!duration && point.pct !== pct)) {
      guide.push(null, [end, point.pct])
    } else {
      const rate = rates[index]
      const left = rate ? Math.min(rate, rates[index - 1] ?? rate) / rate : 0
      const right = rate ? Math.min(rate, rates[index + 1] ?? rate) / rate : 0
      let used = 0
      for (const { a, b, working } of spans) {
        const steps = smooth && working ? 8 : 1
        for (let i = 0; i <= steps; i++) {
          const offset = (b - a) * i / steps
          const t = duration ? Math.min(1, (used + (working ? offset : 0)) / duration) : 0
          // Cubic Hermite basis. Limited slopes prevent overshooting either observation.
          const ratio = smooth ? t*t*(3 - 2*t) + t*(1-t)*((1-t)*left - t*right) : t
          guide.push([a + offset, pct + (point.pct - pct) * ratio])
        }
        if (working) used += b - a
      }
    }
    start = end
    pct = point.pct
  }
  return guide
}

export function completionChart(p: CompletionProgramme, smooth = true, mode: Mode = 'light'): EChartsOption {
  const c = chartPalette(mode), s = semantic(mode)
  const last = p.snapshots.at(-1)
  const tasks = p.tasks
  const bands = p.intervals.filter(i => i.kind !== 'Work')
  return {
    animation: false, textStyle: { color: c.axis },
    tooltip: { trigger: 'item', confine: true, renderMode: 'richText', formatter: '{a}\n{b}' },
    grid: { top: 60, bottom: 52, left: 16, right: 32, containLabel: true },
    legend: { top: 0, textStyle: { color: c.axis } },
    xAxis: { type: 'value', min: 0, max: Math.max(p.hours / 24, last?.day ?? 0, 0.001),
      name: 'Elapsed days', nameLocation: 'middle', nameGap: 30, axisLabel: { hideOverlap: true } },
    yAxis: { type: 'value', min: 0, max: 100, axisLabel: { formatter: '{value}%' }, splitLine: { lineStyle: { color: c.grid } } },
    series: [
      { type: 'line', name: 'Planned', color: c.planned, lineStyle: { type: 'dashed', width: 2 },
        data: [{ value: [0, 0], name: 'Start' }, ...tasks.map((task, i) => ({
          value: [task.end, i === tasks.length - 1 ? 100 : Math.min(100, task.cumulative)],
          name: `${task.seq} · ${task.label}\nDay ${task.end} · Weight ${task.weight}%`,
        }))],
        markLine: last ? { silent: true, symbol: 'none', label: { formatter: 'Cut-off', color: c.axis },
          data: [{ xAxis: last.day }] } : undefined,
        markArea: { silent: true, label: { show: false }, data: bands.map(i => [
          { xAxis: i.start, itemStyle: { color: i.kind === 'NPT' ? s.error.main : s.warning.main, opacity: 0.16 } },
          { xAxis: i.end },
        ]) } },
      { type: 'line', name: 'Verified', silent: true, showSymbol: false, color: c.adjusted,
        data: progressGuide(p, smooth), lineStyle: { width: 2.5 }, connectNulls: false },
      { type: 'scatter', name: 'Verified', symbolSize: 9, color: c.adjusted, z: 5,
        data: p.points.map(pt => ({ value: [pt.day, pt.pct], name: `${pt.label}\nDay ${pt.day} · ${pt.pct}%`, chartRowId: pt.report })) },
    ],
  }
}

export function completionTimeline(p: CompletionProgramme, mode: Mode): EChartsOption {
  const c = chartPalette(mode), s = semantic(mode)
  const rows = new Map(p.tasks.map((task, i) => [task.id, i]))
  const labels = [...p.tasks.map(t => `${t.seq} · ${t.label}`), 'Unassigned / split']
  const groups = ['Planned', 'Work', 'NPT', 'UPA']
  const series: LineSeriesOption[] = groups.map((name, index) => {
    const data: NonNullable<LineSeriesOption['data']> = []
    function bar(start: number, end: number, row: number, report?: string) {
      const y = row + (index ? 0.14 : -0.14)
      const meta = { name: `${labels[row]}\nDay ${start} – ${end} · ${((end-start)*24).toFixed(2)} h`, chartRowId: report }
      data.push({ ...meta, value: [start, y] }, { ...meta, value: [end, y] }, null)
    }
    if (!index) p.tasks.forEach((t, i) => bar(t.start, t.end, i))
    else for (const iv of p.intervals) {
      if (iv.kind === name) bar(iv.start, iv.end, rows.get(iv.item ?? '') ?? p.tasks.length, iv.report)
    }
    return { name, data, type: 'line', connectNulls: false, symbol: 'circle', symbolSize: 6,
      color: [c.planned, c.adjusted, s.error.main, s.warning.main][index], lineStyle: { width: 6 } }
  })
  return {
    animation: false, textStyle: { color: c.axis },
    legend: { top: 0, type: 'scroll', textStyle: { color: c.axis } },
    tooltip: { trigger: 'item', renderMode: 'richText', confine: true, formatter: '{a}\n{b}' },
    grid: { left: 18, right: 52, top: 46, bottom: 54, containLabel: true },
    xAxis: { type: 'value', axisLine: { onZero: false }, min: 0, name: 'Elapsed days', nameLocation: 'middle', nameGap: 32 },
    yAxis: { type: 'value', inverse: true, min: -1, max: labels.length, interval: 1,
      axisLabel: { width: 174, overflow: 'truncate', formatter: (v: number) => labels[v] ?? '' } },
    dataZoom: labels.length > 12 ? [{ type: 'slider', yAxisIndex: 0, startValue: -1, endValue: 12, filterMode: 'none', showDetail: false }] : [],
    series,
  }
}
