import { api } from './api'
import { exportCsv } from './export'
import { detailSheet, writeWorkbook } from './matrixWorkbook'
import { allocationName, auditSummaryExport, type OpsReport, type OpsWellSummary } from './operations'
import { formatWatDateTime, formatWatShort, WAT_LABEL, watTodayIso } from './time'
import type { ReportDocument } from './reportPdf'
import { ATTRIBUTED_SUMMARY_NOTE, isAttributed, type OpsAttribution } from './operationsAttribution'

const attributionIds = (row: OpsAttribution) => [row.path_id || 'Unassigned path', row.section_instance_id || 'No occurrence'].join(' / ')
const filterTitle = (summary: OpsWellSummary) => `Path filter: ${summary.path_id || 'All paths'} · Occurrence filter: ${summary.section_instance_id || 'All occurrences'}`

const fmtNum = (v: string | number | null | undefined, suffix = ''): string => {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (!Number.isFinite(n)) return String(v)
  const text = Number.isInteger(n) ? String(n) : n.toFixed(3).replace(/\.?0+$/, '')
  return `${text}${suffix}`
}

const signedNum = (v: string | number | null | undefined, suffix = '') => {
  if (v == null || v === '') return '—'
  const n = Number(v)
  return Number.isFinite(n) ? `${n > 0 ? '+' : ''}${fmtNum(n, suffix)}` : '—'
}

/** Milestone origins are stored as naive WAT wall times, unlike report instants. */
function formatMilestoneWat(value: string | null | undefined): string {
  if (!value) return 'Not recorded'
  if (!/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value)) return `${value.replace('T', ' ').slice(0, 16)} WAT`
  return formatWatDateTime(value)
}

export async function printDailyReport(report: OpsReport, brief: string) {
  await api(`/operations/reports/${report.id}/print-audit${report.is_deleted ? '?include_deleted=true' : ''}`, {
    method: 'POST',
  })
  const { exportReportPdf } = await import('./reportPdf')
  const headerFacts: [string, string][] = [
    ['Well', `${report.well_code_snapshot} · ${report.well_name_snapshot}`],
    ['Rig / Scope', `${report.rig_code_snapshot || '—'} · ${report.scope}`],
    ['Report', `${report.report_type} ${report.report_no_text || '—'} (${report.report_date})`],
    ['Status', `${report.status}${report.reopen_reason ? ` (Reopened: ${report.reopen_reason})` : ''}`],
    [
      'Period (WAT)',
      `${formatWatShort(report.period_start_at) || '—'} → ${formatWatShort(report.period_end_at) || '—'} (${report.period_minutes} min)`,
    ],
    [
      'Milestone Origin',
      `${report.origin_label || (report.scope === 'completion' ? 'Completion start date & time' : 'Spud date & time')}: ${formatMilestoneWat(report.origin_at)}`,
    ],
    [
      'Measured Depth (MD)',
      `${fmtNum(report.depth_start_m, ' m')} → ${fmtNum(report.depth_end_m, ' m')} (Progress: ${fmtNum(report.progress_m, ' m')})`,
    ],
    [
      'True Vertical Depth (TVD)',
      `${fmtNum(report.tvd_start_m, ' m')} → ${fmtNum(report.tvd_m, ' m')}${report.tvd_source ? ` [${report.tvd_source}]` : ''}`,
    ],
    [
      'Bit Depth / Auth. TD',
      `${fmtNum(report.bit_depth_m, ' m')} / ${fmtNum(report.md_auth_m, ' m')}`,
    ],
    [
      'Hole Section / Last Casing',
      `${Array.from(new Set(report.blocks.map((b) => b.hole_section_label).filter(Boolean))).join(', ') || (report.hole_size_in ? `${fmtNum(report.hole_size_in)}"` : '—')} · ${report.last_casing_size_in ? `${fmtNum(report.last_casing_size_in)}" @ ${fmtNum(report.last_casing_depth_m, ' m')}` : '—'}`,
    ],
    [
      'Rotating Hrs / Actual Days / POB',
      `${fmtNum(report.rotating_hours, ' h')} (Cum ${fmtNum(report.cum_rotating_hours, ' h')}) · Actual Days ${fmtNum(report.actual_days, ' d')} · POB ${report.pob_count ?? '—'}`,
    ],
    [
      'Per-report as-of lead / lag',
      `${signedNum(report.lead_hours, ' h')} · ${signedNum(report.lead_days, ' d')}${report.lead_provisional ? ' · provisional draft reading' : ''}${report.lead_basis ? ` · ${report.lead_basis}` : ''}`,
    ],
    ['SP (of PT · label only)', fmtNum(report.slow_progress_total_hours, ' h')],
    [
      'Scope total · latest verified',
      `${signedNum(report.scope_lead_hours, ' h')} · ${signedNum(report.scope_lead_days, ' d')}${report.scope_lead_as_of ? ` · as of ${formatWatDateTime(report.scope_lead_as_of)}` : ''}`,
    ],
    [
      'Mud Properties',
      report.mud_type || report.mud_weight_ppg
        ? `${report.mud_type || 'Mud'} · MW ${fmtNum(report.mud_weight_ppg, ' ppg')} · FV ${fmtNum(report.mud_viscosity_sec, ' s/qt')} · PV/YP ${fmtNum(report.mud_pv_cp)}/${fmtNum(report.mud_yp_lbf)}`
        : '—',
    ],
    ['BHA / Personnel', `${report.bha_summary || '—'}${report.supervisor ? ` · Supv: ${report.supervisor}` : ''}`],
  ]

  const narrativeNotes: string[] = []
  if (report.current_status) narrativeNotes.push(`Current Status: ${report.current_status}`)
  if (report.operation_summary) narrativeNotes.push(`24-Hr Operation Summary: ${report.operation_summary}`)
  if (report.forward_plan) narrativeNotes.push(`24-Hr Forecast / Planned Operations: ${report.forward_plan}`)
  if (report.hse_summary) narrativeNotes.push(`HSE & Safety Summary: ${report.hse_summary}`)
  if (report.remarks) narrativeNotes.push(`Engineer Remarks: ${report.remarks}`)

  await exportReportPdf({
    fileName: `${report.well_code_snapshot}-${report.report_type}-${report.report_date}`,
    title: `${report.report_type} ${report.report_no_text} · ${report.report_date}`,
    scope: `${report.rig_code_snapshot} / ${report.well_code_snapshot} / ${report.scope}`,
    notices: [
      `Status: ${report.is_deleted ? 'Deleted · ' : ''}${report.status}. All timestamps in ${WAT_LABEL}; depths in metres.`,
    ],
    sections: [
      {
        title: 'Wellbore, Depth & Fluid Summary',
        tables: [{ head: ['Parameter', 'Recorded Value'], body: headerFacts, wide: [1] }],
      },
      { title: 'Daily Engineering Brief', notes: brief.split('\n').filter(Boolean) },
      ...(narrativeNotes.length ? [{ title: 'Engineer Narratives & Forecast', notes: narrativeNotes }] : []),
      {
        title: `Activity Log (${WAT_LABEL})`,
        tables: [
          {
            head: [
              'From (WAT)',
              'To (WAT)',
              'Min',
              'Hole Section',
              'Phase',
              'Sub-Phase',
              'Activity',
              'Allocation',
              'Cause',
              'Operations',
              'Agency / Service Vendor',
              'responsible Agency',
              'MD (m)',
              'TVD (m)',
              'Operation',
              'Path / Occurrence IDs',
            ],
            body: report.blocks.map((b) => [
              formatWatShort(b.started_at),
              formatWatShort(b.ended_at),
              b.duration_minutes,
              b.hole_section_label || '—',
              b.phase_label || '—',
              b.sub_phase_label || '—',
              b.activity_label || '—',
              allocationName(b.allocation),
              b.cause_label || '—',
              b.operation_name || '—',
              b.responsible_party || '—',
              b.responsible_agency_label || '—',
              b.depth_from_m || b.depth_to_m ? `${fmtNum(b.depth_from_m)}–${fmtNum(b.depth_to_m)}` : '—',
              b.tvd_from_m || b.tvd_to_m ? `${fmtNum(b.tvd_from_m)}–${fmtNum(b.tvd_to_m)}` : '—',
              b.narrative,
              attributionIds(b),
            ]),
            wide: [14, 15],
          },
        ],
      },
      {
        title: 'Directional Surveys',
        tables: [
          {
            head: [
              'MD (m)',
              'TVD (m)',
              'Incl. (°)',
              'Azimuth (°)',
              'N/S (m)',
              'E/W (m)',
              'V. section (m)',
              'Dogleg (°/30 m)',
            ],
            body: report.surveys.map((s) =>
              (['md_m', 'tvd_m', 'inc_deg', 'azi_deg', 'ns_m', 'ew_m', 'vsec_m', 'dls_deg_per_30m'] as const).map(
                (k) => s[k] ?? '—',
              ),
            ),
          },
        ],
      },
      { title: 'Source Documents', notes: report.sources.map((d) => d.file_name) },
    ],
  })
}

function summaryBaseName(summary: OpsWellSummary): string {
  const safeWell = (summary.well_code || 'well').replace(/[^a-zA-Z0-9_-]+/g, '-')
  const safeScope = (summary.scope_label || 'all').toLowerCase().replace(/[^a-z0-9]+/g, '-')
  const selection = [summary.path_id, summary.section_instance_id].filter(Boolean).map(id => `-${id?.replace(/[^a-zA-Z0-9_-]/g, '-')}`).join('')
  return `${safeWell}-operation-summary-${safeScope}${selection}`
}

/** Build the single reading-order document used by both standalone and bundle PDFs. */
export function buildOperationSummaryDocument(
  summary: OpsWellSummary, { includeNarratives = true }: { includeNarratives?: boolean } = {},
): ReportDocument {
  const k = summary.kpis
  const milestoneOriginText = summary.milestone_origins.length
    ? summary.milestone_origins.map((origin) =>
        `${origin.scope}: ${origin.label} · ${formatMilestoneWat(origin.origin_at)} · Actual Days ${fmtNum(origin.actual_days, ' d')}${origin.date_only_legacy ? ' · date-only legacy' : ''}${origin.finding ? ` · ${origin.finding}` : ''}`,
      ).join(' | ')
    : 'No milestone origin recorded.'
  const leadReadingText = `${signedNum(k.lead_lag_hours, ' h')} · ${signedNum(k.lead_lag_days, ' d')}${k.lead_lag_provisional ? ' · provisional draft' : ''}${k.lead_lag_scope ? ` · ${k.lead_lag_scope}` : ''}${k.lead_lag_as_of ? ` · as of ${formatWatDateTime(k.lead_lag_as_of)}` : ''}`
  const scopeLeadText = `${signedNum(k.scope_lead_hours, ' h')} · ${signedNum(k.scope_lead_days, ' d')}${k.scope_lead_scope ? ` · ${k.scope_lead_scope}` : ''}${k.scope_lead_as_of ? ` · as of ${formatWatDateTime(k.scope_lead_as_of)}` : ''}`
  const overviewRows: [string, string][] = [
    ['Well', `${summary.well_code} — ${summary.well_name}`],
    ['Rig / Block / Field', `${summary.rig_code || '—'} · ${summary.block_text || '—'} · ${summary.field_site || '—'}`],
    ['Operator / UWI / Datum', `${summary.customer || '—'} · UWI: ${summary.uwi || '—'} · Datum: ${summary.datum || '—'}`],
    ['Scope & Window', `${summary.scope_label} · ${summary.first_report_date || '—'} to ${summary.last_report_date || '—'}`],
    ...(isAttributed(summary) ? [['Attribution filter', filterTitle(summary)] as [string, string]] : []),
    ['Milestone origins', milestoneOriginText],
    ['Report Count', `${k.total_reports} included (${k.approved_reports} approved, ${k.submitted_reports} submitted, ${k.draft_reports} draft${(k.rejected_reports ?? 0) > 0 ? `; ${k.rejected_reports} rejected excluded` : ''}; ${k.drilling_reports} drilling, ${k.completion_reports} completion)`],
    ['Per-report as-of lead / lag', leadReadingText],
    ['Actual Days / cumulative Actual Hours', `${fmtNum(k.actual_days, ' d')} · ${fmtNum(k.actual_hours, ' h')}`],
    ['SP (of PT · label only)', fmtNum(k.slow_progress_hours, ' h')],
    ['Scope total · latest verified (secondary)', scopeLeadText],
    isAttributed(summary)
      ? ['Selected logged time', `${fmtNum(k.total_logged_hours, ' h')} (${fmtNum(k.total_logged_days, ' d')})`]
      : ['Logged Time vs Baseline', `${fmtNum(k.total_logged_hours, ' h')} (${fmtNum(k.total_logged_days, ' d')}) · Baseline: ${fmtNum(k.planned_days, ' d')}`],
    ['Schedule position (secondary)', `${fmtNum(k.schedule_position_days, ' d')} (positive = lead) · ${k.schedule_position_basis || 'No elapsed basis'} · ${k.schedule_position_source || 'No checkpoint'}`],
    ['Sequence outcome', `${fmtNum(k.sequence_variance_days, ' d')} · Planned minus confirmed hours on finished codes ÷ 24`],
    ['Time Allocation', `PT ${fmtNum(k.pt_hours, ' h')} (${k.productive_pct}%) · UPA ${fmtNum(k.upa_hours, ' h')} (${k.upa_pct}%) · NPT ${fmtNum(k.npt_hours, ' h')} (${k.npt_pct}%) · SP ${fmtNum(k.sp_hours, ' h')} (${k.sp_pct}%)`],
    ['Measured Depth (MD)', `Start ${fmtNum(k.start_md_m, ' m')} · Current ${fmtNum(k.current_md_m, ' m')} · Max ${fmtNum(k.max_md_m, ' m')} · Auth TD ${fmtNum(k.authorized_md_m, ' m')}`],
    ['True Vertical Depth (TVD) & Bit', `Current TVD ${fmtNum(k.current_tvd_m, ' m')} · Max TVD ${fmtNum(k.max_tvd_m, ' m')} · Latest Bit ${fmtNum(k.latest_bit_depth_m, ' m')}`],
    [
      'Drilling Performance',
      k.completion_reports > 0 && k.drilling_reports === 0
        ? 'Avg ROP N/A (completion operation)'
        : `Footage ${fmtNum(k.total_footage_m, ' m')} · Rotating ${fmtNum(k.total_rotating_hours, ' h')} · Avg ROP ${fmtNum(k.avg_rop_m_per_hr, ' m/h')}`,
    ],
    ['Hole / Casing / Mud', `${summary.latest_hole_section || '—'} · Casing: ${summary.last_casing || '—'} · Mud: ${summary.latest_mud || '—'}`],
    ['Latest BHA / Status / POB', `${summary.latest_bha || '—'} · ${summary.latest_status || '—'} · POB: ${k.latest_pob ?? '—'}`],
  ]

  return {
    fileName: summaryBaseName(summary),
    title: `Well Operation Summary · ${summary.well_code} (${summary.well_name})`,
    scope: `${summary.rig_code || 'Rig —'} · ${summary.scope_label} · ${summary.timezone_label}`,
    notices: [
      `Generated ${formatWatDateTime(summary.generated_at)} (${summary.timezone_label}). ${summary.include_drafts ? 'Includes draft, submitted and approved reports.' : 'Submitted and approved reports only.'} Depths in metres.`,
      ...(isAttributed(summary) ? [ATTRIBUTED_SUMMARY_NOTE] : []),
    ],
    sections: [
      {
        title: '1. Well Identification & Cumulative KPIs',
        tables: [
          { head: ['Metric', 'Value'], body: overviewRows, wide: [1] },
          ...(summary.path_breakdown?.length ? [{ head: ['Scope', 'Path ID', 'Logged minutes', 'Logged hours', 'Logged days'],
            body: summary.path_breakdown.map(row => [row.scope, row.path_id || 'Unassigned path', row.logged_minutes, row.logged_hours, row.logged_days]), wide: [1] }] : []),
        ],
      },
      ...(includeNarratives ? [{
        title: '2. The Daily Record, in Words',
        subtitle: 'One block per operating day: the window and the day\'s figures, then the four narratives as the engineer wrote them.',
        notes: summary.daily_rollup.flatMap((day) => {
          const provisional = day.lead_provisional
          const header = [
            `Day ${day.day_number ?? '-'}`,
            `${day.report_type} ${day.report_no || '-'}`,
            provisional ? 'PROVISIONAL AS-OF' : day.status,
            day.scope,
            `${formatWatShort(day.period_start_at) || '-'} to ${formatWatShort(day.period_end_at) || '-'}`,
          ].join(' | ')
          const figures = [
            `Actual Days ${fmtNum(day.actual_days, ' d')} · Actual Hours ${fmtNum(day.actual_hours, ' h')}`,
            `Per-report lead/lag ${signedNum(day.lead_hours, ' h')} · ${signedNum(day.lead_days, ' d')}`,
            `Cumulative SP (of PT) ${fmtNum(day.slow_progress_hours, ' h')}`,
            `MD ${fmtNum(day.depth_start_m, ' m')} to ${fmtNum(day.depth_end_m, ' m')}`,
            `TVD ${fmtNum(day.tvd_m, ' m')}`,
            `Footage ${fmtNum(day.progress_m, ' m')}`,
            `Logged ${fmtNum(day.logged_hours, ' h')}`,
            `PT ${fmtNum(day.pt_hours, ' h')}`,
            `UPA ${fmtNum(day.upa_hours, ' h')}`,
            `NPT ${fmtNum(day.npt_hours, ' h')}`,
          ].join(' | ')
          return [
            { lead: day.report_date, body: header },
            { lead: '', body: figures },
            { lead: 'Status', body: day.current_status || 'Not recorded' },
            { lead: 'Operations', body: day.operation_summary || 'Not recorded' },
            { lead: 'Forecast', body: day.forward_plan || 'Not recorded' },
            { lead: 'HSE', body: day.hse_summary || 'Not recorded' },
          ]
        }),
      }] : []),
      {
        title: '3. Daily Report Rollup',
        tables: [
          {
            head: [
              'Date',
              'Type / #',
              'Status',
              'Actual Days',
              'Actual Hrs',
              'Lead / Lag (d)',
              'Lead / Lag (h)',
              'Cum SP (h)',
              'Section',
              'Start MD',
              'End MD',
              'TVD (m)',
              'Prog (m)',
              'ROP (m/h)',
              'MW (ppg)',
              'Hrs',
              'PT (h)',
              'UPA (h)',
              'NPT (h)',
              isAttributed(summary) ? 'Whole-report Summary' : '24-Hr Summary',
            ],
            body: summary.daily_rollup.map((d) => [
              d.report_date,
              `${d.report_type} ${d.report_no || ''}`.trim(),
              `${d.status}${d.lead_provisional ? ' · provisional lead/lag' : ''}`,
              fmtNum(d.actual_days),
              fmtNum(d.actual_hours),
              signedNum(d.lead_days),
              signedNum(d.lead_hours),
              fmtNum(d.slow_progress_hours),
              d.hole_section || '—',
              fmtNum(d.depth_start_m),
              fmtNum(d.depth_end_m),
              fmtNum(d.tvd_m),
              fmtNum(d.progress_m),
              d.scope === 'completion' ? 'N/A' : fmtNum(d.rop_m_per_hr),
              fmtNum(d.mud_weight_ppg),
              fmtNum(d.logged_hours),
              fmtNum(d.pt_hours),
              fmtNum(d.upa_hours),
              fmtNum(d.npt_hours),
              d.operation_summary || d.current_status || '—',
            ]),
            wide: [19],
          },
        ],
      },
      {
        title: `4. Chronological Activity Log (${summary.timezone_label})`,
        tables: [
          {
            head: ['#', 'From (WAT)', 'To (WAT)', 'Hrs', 'Cum d', 'Hole Section', 'Phase', 'Sub-Phase', 'Activity', 'Allocation', 'Cause', 'Operations', 'Agency', 'MD (m)', 'TVD (m)', 'Operation', 'Path / Occurrence IDs'],
            body: summary.activities.map((a) => [
              a.line_no,
              a.start_wat,
              a.end_wat,
              fmtNum(a.duration_hours),
              fmtNum(a.cum_days),
              a.hole_section_label || '—',
              a.phase_label || '—',
              a.sub_phase_label || '—',
              a.activity_label || '—',
              allocationName(a.allocation),
              a.cause || '—',
              a.operation_label || '—',
              a.responsible_party || '—',
              a.depth_from_m != null || a.depth_to_m != null ? `${fmtNum(a.depth_from_m)}–${fmtNum(a.depth_to_m)}` : '—',
              a.tvd_from_m != null || a.tvd_to_m != null ? `${fmtNum(a.tvd_from_m)}–${fmtNum(a.tvd_to_m)}` : '—',
              a.narrative,
              attributionIds(a),
            ]),
            wide: [15, 16],
          },
        ],
      },
      {
        title: '5. PT / UPA / NPT / SP Breakdown by Agency & Code',
        tables: [
          {
            head: ['Class', 'Alloc', 'Agency / Vendor', 'Code', 'Cause', 'Events', 'Hours', 'Days', '% Total', '% NPT', 'Sample Reason'],
            body: summary.pt_npt_breakdown.map((r) => [
              r.classification,
              allocationName(r.allocation),
              r.responsible_party,
              r.code,
              r.cause || '—',
              r.events,
              fmtNum(r.hours),
              fmtNum(r.days),
              `${r.pct_of_total}%`,
              r.allocation === 'NPT' ? `${r.pct_of_npt}%` : '—',
              r.sample_reason || '—',
            ]),
            wide: [2, 10],
          },
        ],
      },
      {
        title: '6. Phase & Hole Section Summary',
        tables: [
          {
            head: ['Phase', 'Hole Section', 'Blocks', 'Hours', 'Days', 'PT (h)', 'UPA (h)', 'NPT (h)', 'Prod %', 'Max MD (m)', 'Max TVD (m)', 'Footage (m)', 'Path / Occurrence IDs'],
            body: summary.phase_breakdown.map((p) => [
              p.phase,
              p.hole_section,
              p.events,
              fmtNum(p.total_hours),
              fmtNum(p.total_days),
              fmtNum(p.pt_hours),
              fmtNum(p.upa_hours),
              fmtNum(p.npt_hours),
              `${p.productive_pct}%`,
              fmtNum(p.max_md_m),
              fmtNum(p.max_tvd_m),
              fmtNum(p.footage_m),
              attributionIds(p),
            ]),
            wide: [12],
          },
        ],
      },
      ...[
            {
              title: '7. Directional Survey History',
              tables: [
                {
                  head: ['Date', 'Report #', 'MD (m)', 'TVD (m)', 'Inc (°)', 'Azi (°)', 'N/S (m)', 'E/W (m)', 'V.Sec (m)', 'DLS (°/30m)', 'Tool', 'Path / Occurrence IDs'],
                  body: summary.surveys.map((s) => [
                    s.report_date,
                    s.report_no || '—',
                    fmtNum(s.md_m),
                    fmtNum(s.tvd_m),
                    fmtNum(s.inc_deg),
                    fmtNum(s.azi_deg),
                    fmtNum(s.ns_m),
                    fmtNum(s.ew_m),
                    fmtNum(s.vsec_m),
                    fmtNum(s.dls_deg_per_30m),
                    s.tool || '—',
                    attributionIds(s),
                  ]),
                  wide: [11],
                },
              ],
            },
          ],
    ],
  }
}

/** Export the complete multi-day Well Operation Summary as a structured PDF report. */
export async function exportWellSummaryPdf(summary: OpsWellSummary) {
  await auditSummaryExport('pdf', summary.activities.length || summary.daily_rollup.length)
  const { exportReportPdf } = await import('./reportPdf')
  await exportReportPdf(buildOperationSummaryDocument(summary))
}

/** Export the complete multi-day Well Operation Summary as a 6-sheet .xlsx workbook. */
export async function exportWellSummaryXlsx(summary: OpsWellSummary) {
  const rowCount = summary.activities.length || summary.daily_rollup.length
  await auditSummaryExport('xlsx', rowCount)
  const k = summary.kpis
  const milestoneOrigins = summary.milestone_origins.map((origin) =>
    `${origin.scope}: ${origin.label} · ${formatMilestoneWat(origin.origin_at)} · Actual Days ${fmtNum(origin.actual_days, ' d')}${origin.date_only_legacy ? ' · date-only legacy' : ''}`,
  ).join(' | ')
  const latestLead = `${signedNum(k.lead_lag_hours, ' h')} · ${signedNum(k.lead_lag_days, ' d')}${k.lead_lag_provisional ? ' · provisional draft' : ''}${k.lead_lag_scope ? ` · ${k.lead_lag_scope}` : ''}${k.lead_lag_as_of ? ` · as of ${formatWatDateTime(k.lead_lag_as_of)}` : ''}`
  const scopeLead = `${signedNum(k.scope_lead_hours, ' h')} · ${signedNum(k.scope_lead_days, ' d')}${k.scope_lead_scope ? ` · ${k.scope_lead_scope}` : ''}${k.scope_lead_as_of ? ` · as of ${formatWatDateTime(k.scope_lead_as_of)}` : ''}`
  const overviewRecords = [
    { metric: 'Generated At (WAT)', value: formatWatDateTime(summary.generated_at) },
    { metric: 'Timezone', value: `${summary.timezone} — ${summary.timezone_label}` },
    { metric: 'Well Code', value: summary.well_code },
    { metric: 'Well Name', value: summary.well_name },
    { metric: 'Rig', value: `${summary.rig_code} ${summary.rig_name}`.trim() },
    { metric: 'Block / Field', value: [summary.block_text, summary.field_site].filter(Boolean).join(' · ') },
    { metric: 'Operator / Customer', value: summary.customer },
    { metric: 'UWI', value: summary.uwi },
    { metric: 'Depth Datum', value: summary.datum },
    { metric: 'Scope', value: summary.scope_label },
    ...(isAttributed(summary) ? [{ metric: 'Attribution filter', value: filterTitle(summary) }, { metric: 'Attribution basis', value: ATTRIBUTED_SUMMARY_NOTE }] : []),
    { metric: 'Milestone Origins', value: milestoneOrigins || 'No milestone origin recorded.' },
    { metric: 'Per-report as-of lead / lag', value: latestLead },
    { metric: 'Actual Days', value: k.actual_days != null ? String(k.actual_days) : '' },
    { metric: 'Cumulative Actual Hours', value: k.actual_hours != null ? String(k.actual_hours) : '' },
    { metric: 'SP (of PT · label only, h)', value: k.slow_progress_hours != null ? String(k.slow_progress_hours) : '' },
    { metric: 'Scope total · latest verified (secondary)', value: scopeLead },
    { metric: 'First Report Date', value: summary.first_report_date || '' },
    { metric: 'Last Report Date', value: summary.last_report_date || '' },
    { metric: 'Total Daily Reports', value: String(k.total_reports) },
    { metric: 'Approved / Submitted / Draft', value: `${k.approved_reports} / ${k.submitted_reports} / ${k.draft_reports}` },
    { metric: 'Total Activity Blocks', value: String(k.total_blocks) },
    { metric: 'Total Logged Hours', value: String(k.total_logged_hours) },
    { metric: 'Total Logged Days', value: String(k.total_logged_days) },
    { metric: 'Active Baseline Planned Days', value: k.planned_days != null ? String(k.planned_days) : '' },
    { metric: 'Schedule position (days, + lead)', value: k.schedule_position_days != null ? String(k.schedule_position_days) : '' },
    { metric: 'Schedule position basis', value: `${k.schedule_position_basis} · ${k.schedule_position_source}` },
    { metric: 'Sequence outcome (days)', value: k.sequence_variance_days != null ? String(k.sequence_variance_days) : '' },
    { metric: 'Productive Hours (PT)', value: String(k.pt_hours) },
    { metric: 'Unplanned Activity Hours (UPA)', value: String(k.upa_hours) },
    { metric: 'Non-Productive Hours (NPT)', value: String(k.npt_hours) },
    { metric: 'Slow Progress Hours (SP)', value: String(k.sp_hours) },
    { metric: 'Productive Time %', value: `${k.productive_pct}%` },
    { metric: 'NPT %', value: `${k.npt_pct}%` },
    { metric: 'Opening MD (m)', value: k.start_md_m != null ? String(k.start_md_m) : '' },
    { metric: 'Current MD (m)', value: k.current_md_m != null ? String(k.current_md_m) : '' },
    { metric: 'Max MD (m)', value: k.max_md_m != null ? String(k.max_md_m) : '' },
    { metric: 'Authorized MD (m)', value: k.authorized_md_m != null ? String(k.authorized_md_m) : '' },
    { metric: 'Current TVD (m)', value: k.current_tvd_m != null ? String(k.current_tvd_m) : '' },
    { metric: 'Max TVD (m)', value: k.max_tvd_m != null ? String(k.max_tvd_m) : '' },
    { metric: 'Latest Bit Depth (m)', value: k.latest_bit_depth_m != null ? String(k.latest_bit_depth_m) : '' },
    { metric: 'Total Footage Drilled (m)', value: String(k.total_footage_m) },
    { metric: 'Total Rotating Hours', value: String(k.total_rotating_hours) },
    {
      metric: 'Average ROP (m/hr)',
      value:
        k.completion_reports > 0 && k.drilling_reports === 0
          ? 'N/A'
          : k.avg_rop_m_per_hr != null
            ? String(k.avg_rop_m_per_hr)
            : '',
    },
    { metric: 'Latest Hole Section', value: summary.latest_hole_section },
    { metric: 'Last Casing Shoe', value: summary.last_casing },
    { metric: 'Latest Mud System', value: summary.latest_mud },
    { metric: 'Latest BHA', value: summary.latest_bha },
    { metric: 'Latest Status', value: summary.latest_status },
    { metric: 'Directional Surveys', value: String(k.survey_count) },
    { metric: 'Max Inclination (deg)', value: k.max_inc_deg != null ? String(k.max_inc_deg) : '' },
    { metric: 'Max Dogleg (deg/30m)', value: k.max_dls_deg_per_30m != null ? String(k.max_dls_deg_per_30m) : '' },
  ]

  const attributionColumns = [{ key: 'path_id', label: 'Path ID' }, { key: 'section_instance_id', label: 'Occurrence ID' }]
  const sheets = [
    detailSheet(
      'Overview & KPIs',
      [
        { key: 'metric', label: 'Parameter / KPI' },
        { key: 'value', label: 'Recorded Value' },
      ],
      overviewRecords,
    ),
    detailSheet(
      'Operations Log',
      [
        ...attributionColumns,
        { key: 'line_no', label: 'Line', numeric: true },
        { key: 'report_date', label: 'Report Date' },
        { key: 'scope', label: 'Scope' },
        { key: 'report_type', label: 'Type' },
        { key: 'report_no', label: 'Report #' },
        { key: 'report_status', label: 'Status' },
        { key: 'day_number', label: 'Day #', numeric: true },
        { key: 'start_wat', label: 'From (WAT)' },
        { key: 'end_wat', label: 'To (WAT)' },
        { key: 'duration_hours', label: 'Hrs', numeric: true },
        { key: 'cum_hours', label: 'Cum Hrs', numeric: true },
        { key: 'cum_days', label: 'Cum Days', numeric: true },
        { key: 'hole_section_label', label: 'Hole Section' },
        { key: 'phase_label', label: 'Phase' },
        { key: 'sub_phase_label', label: 'Sub-Phase' },
        { key: 'activity_label', label: 'Activity' },
        { key: 'activity_type', label: 'Activity Type' },
        { key: 'allocation', label: 'Allocation' },
        { key: 'cause', label: 'Cause' },
        { key: 'operation_label', label: 'Operations' },
        { key: 'responsible_party', label: 'Agency / Service Vendor' },
        { key: 'responsible_agency_label', label: 'responsible Agency' },
        { key: 'depth_from_m', label: 'MD From (m)', numeric: true },
        { key: 'depth_to_m', label: 'MD To (m)', numeric: true },
        { key: 'tvd_from_m', label: 'TVD From (m)', numeric: true },
        { key: 'tvd_to_m', label: 'TVD To (m)', numeric: true },
        { key: 'bit_depth_m', label: 'Bit Depth (m)', numeric: true },
        { key: 'footage_m', label: 'Footage (m)', numeric: true },
        { key: 'rotating_hours', label: 'Rot Hrs', numeric: true },
        { key: 'rop_m_per_hr', label: 'ROP (m/h)' },
        { key: 'mud_weight_ppg', label: 'MW (ppg)', numeric: true },
        { key: 'reason', label: 'NPT / Delay Reason' },
        { key: 'narrative', label: 'Operation Description' },
      ],
      summary.activities.map((a) => ({
        ...a,
        allocation: allocationName(a.allocation),
        rop_m_per_hr: a.scope === 'completion' ? 'N/A' : a.rop_m_per_hr,
      })) as unknown as Record<string, unknown>[],
    ),
    detailSheet(
      'Daily Rollup',
      [
        { key: 'report_date', label: 'Date' },
        { key: 'scope', label: 'Scope' },
        { key: 'report_type', label: 'Type' },
        { key: 'report_no', label: 'Report #' },
        { key: 'day_number', label: 'Day #', numeric: true },
        { key: 'actual_days', label: 'Actual Days (d)', numeric: true },
        { key: 'actual_hours', label: 'Cumulative Actual Hours', numeric: true },
        { key: 'lead_days', label: 'Per-report as-of lead / lag (d)', numeric: true },
        { key: 'lead_hours', label: 'Per-report as-of lead / lag (h)', numeric: true },
        { key: 'slow_progress_hours', label: 'Cumulative SP (of PT, h)', numeric: true },
        { key: 'lead_provisional', label: 'Lead / lag provisional' },
        { key: 'lead_basis', label: 'Lead / lag basis' },
        { key: 'schedule_position_days', label: 'Schedule position (d)', numeric: true },
        { key: 'status', label: 'Status' },
        { key: 'hole_section', label: 'Hole Section' },
        { key: 'depth_start_m', label: 'Start MD (m)', numeric: true },
        { key: 'depth_end_m', label: 'End MD (m)', numeric: true },
        { key: 'tvd_start_m', label: 'Start TVD (m)', numeric: true },
        { key: 'tvd_m', label: 'End TVD (m)', numeric: true },
        { key: 'tvd_source', label: 'TVD Basis' },
        { key: 'bit_depth_m', label: 'Bit Depth (m)', numeric: true },
        { key: 'progress_m', label: 'Progress (m)', numeric: true },
        { key: 'rotating_hours', label: 'Rot Hrs', numeric: true },
        { key: 'rop_m_per_hr', label: 'ROP (m/h)' },
        { key: 'mud_type', label: isAttributed(summary) ? 'Whole-report Mud Type' : 'Mud Type' },
        { key: 'mud_weight_ppg', label: isAttributed(summary) ? 'Whole-report MW (ppg)' : 'MW (ppg)', numeric: true },
        { key: 'last_casing', label: isAttributed(summary) ? 'Whole-report Last Casing' : 'Last Casing' },
        { key: 'pob_count', label: isAttributed(summary) ? 'Whole-report POB' : 'POB', numeric: true },
        { key: 'logged_hours', label: 'Logged Hrs', numeric: true },
        { key: 'pt_hours', label: 'PT Hrs', numeric: true },
        { key: 'upa_hours', label: 'UPA Hrs', numeric: true },
        { key: 'npt_hours', label: 'NPT Hrs', numeric: true },
        { key: 'sp_hours', label: 'SP Hrs', numeric: true },
        { key: 'productive_pct', label: 'Prod %', numeric: true },
        { key: 'current_status', label: 'Current Status' },
        { key: 'operation_summary', label: '24-Hr Operation Summary' },
        { key: 'forward_plan', label: '24-Hr Forecast' },
        { key: 'hse_summary', label: 'HSE Summary' },
      ],
      summary.daily_rollup.map((d) => ({
        ...d,
        rop_m_per_hr: d.scope === 'completion' ? 'N/A' : d.rop_m_per_hr,
      })) as unknown as Record<string, unknown>[],
    ),
    detailSheet(
      'PT-NPT Breakdown',
      [
        { key: 'classification', label: 'Activity Type' },
        { key: 'allocation', label: 'Allocation' },
        { key: 'responsible_party', label: 'Agency / Vendor' },
        { key: 'code', label: 'Code' },
        { key: 'cause', label: 'Cause' },
        { key: 'events', label: 'Events', numeric: true },
        { key: 'hours', label: 'Hours', numeric: true },
        { key: 'days', label: 'Days', numeric: true },
        { key: 'pct_of_total', label: '% Total Time', numeric: true },
        { key: 'pct_of_npt', label: '% NPT', numeric: true },
        { key: 'sample_reason', label: 'Sample Reason' },
      ],
      summary.pt_npt_breakdown.map((r) => ({ ...r, allocation: allocationName(r.allocation) })) as unknown as Record<string, unknown>[],
    ),
    detailSheet(
      'Phase Summary',
      [
        ...attributionColumns,
        { key: 'phase', label: 'Phase' },
        { key: 'hole_section', label: 'Hole Section' },
        { key: 'events', label: 'Blocks', numeric: true },
        { key: 'total_hours', label: 'Total Hrs', numeric: true },
        { key: 'total_days', label: 'Total Days', numeric: true },
        { key: 'pt_hours', label: 'PT Hrs', numeric: true },
        { key: 'upa_hours', label: 'UPA Hrs', numeric: true },
        { key: 'npt_hours', label: 'NPT Hrs', numeric: true },
        { key: 'sp_hours', label: 'SP Hrs', numeric: true },
        { key: 'productive_pct', label: 'Productive %', numeric: true },
        { key: 'max_md_m', label: 'Max MD (m)', numeric: true },
        { key: 'max_tvd_m', label: 'Max TVD (m)', numeric: true },
        { key: 'footage_m', label: 'Footage (m)', numeric: true },
      ],
      summary.phase_breakdown as unknown as Record<string, unknown>[],
    ),
    detailSheet(
      'Surveys',
      [
        ...attributionColumns,
        { key: 'report_date', label: 'Date' },
        { key: 'report_no', label: 'Report #' },
        { key: 'scope', label: 'Scope' },
        { key: 'md_m', label: 'MD (m)', numeric: true },
        { key: 'tvd_m', label: 'TVD (m)', numeric: true },
        { key: 'inc_deg', label: 'Inc (deg)', numeric: true },
        { key: 'azi_deg', label: 'Azi (deg)', numeric: true },
        { key: 'ns_m', label: 'N/S (m)', numeric: true },
        { key: 'ew_m', label: 'E/W (m)', numeric: true },
        { key: 'vsec_m', label: 'V.Sec (m)', numeric: true },
        { key: 'dls_deg_per_30m', label: 'DLS (deg/30m)', numeric: true },
        { key: 'tool', label: 'Tool' },
      ],
      summary.surveys as unknown as Record<string, unknown>[],
    ),
  ]

  if (summary.path_breakdown?.length) sheets.push(detailSheet('Logged time by path', [
    { key: 'scope', label: 'Scope' }, { key: 'path_id', label: 'Path ID' },
    { key: 'logged_minutes', label: 'Logged minutes', numeric: true },
    { key: 'logged_hours', label: 'Logged hours', numeric: true },
    { key: 'logged_days', label: 'Logged days', numeric: true },
  ], summary.path_breakdown.map(row => ({ ...row, path_id: row.path_id || 'Unassigned path' }))))
  await writeWorkbook(`${summaryBaseName(summary)}-${watTodayIso()}.xlsx`, sheets)
}

/** Export the complete multi-day Well Operation Summary as a formula-safe CSV file. */
export async function exportWellSummaryCsv(summary: OpsWellSummary, tab: 'activities' | 'daily' | 'breakdown' | 'phases' | 'surveys' = 'activities') {
  const stamp = watTodayIso()
  const base = summaryBaseName(summary)
  const str = (v: unknown) => (v === null || v === undefined ? '' : String(v))
  const filterColumns = isAttributed(summary) ? [
    { header: 'Path filter ID', value: () => summary.path_id || '' },
    { header: 'Occurrence filter ID', value: () => summary.section_instance_id || '' },
    { header: 'Attribution basis', value: () => ATTRIBUTED_SUMMARY_NOTE },
  ] : []
  const identityColumns = [
    { header: 'Path ID', value: (r: OpsAttribution) => str(r.path_id) },
    { header: 'Occurrence ID', value: (r: OpsAttribution) => str(r.section_instance_id) },
  ]

  if (tab === 'daily') {
    await auditSummaryExport('csv', summary.daily_rollup.length)
    exportCsv(`${base}-daily-rollup-${stamp}.csv`, summary.daily_rollup, [
      ...filterColumns,
      { header: 'Well Code', value: () => summary.well_code },
      { header: 'Report Date', value: (r) => r.report_date },
      { header: 'Scope', value: (r) => r.scope },
      { header: 'Type', value: (r) => r.report_type },
      { header: 'Report #', value: (r) => r.report_no },
      { header: 'Day #', value: (r) => str(r.day_number) },
      { header: 'Actual Days (d)', value: (r) => str(r.actual_days) },
      { header: 'Cumulative Actual Hours', value: (r) => str(r.actual_hours) },
      { header: 'Per-report as-of lead / lag (d)', value: (r) => signedNum(r.lead_days) },
      { header: 'Per-report as-of lead / lag (h)', value: (r) => signedNum(r.lead_hours) },
      { header: 'Cumulative SP (of PT, h)', value: (r) => str(r.slow_progress_hours) },
      { header: 'Lead / lag provisional', value: (r) => String(r.lead_provisional) },
      { header: 'Lead / lag basis', value: (r) => r.lead_basis },
      { header: 'Schedule position (d)', value: (r) => str(r.schedule_position_days) },
      { header: 'Status', value: (r) => r.status },
      { header: 'Hole Section', value: (r) => r.hole_section },
      { header: 'Start MD (m)', value: (r) => str(r.depth_start_m) },
      { header: 'End MD (m)', value: (r) => str(r.depth_end_m) },
      { header: 'Start TVD (m)', value: (r) => str(r.tvd_start_m) },
      { header: 'End TVD (m)', value: (r) => str(r.tvd_m) },
      { header: 'TVD Basis', value: (r) => r.tvd_source },
      { header: 'Bit Depth (m)', value: (r) => str(r.bit_depth_m) },
      { header: 'Progress (m)', value: (r) => str(r.progress_m) },
      { header: 'Rotating Hrs', value: (r) => str(r.rotating_hours) },
      { header: 'ROP (m/hr)', value: (r) => (r.scope === 'completion' ? 'N/A' : str(r.rop_m_per_hr)) },
      { header: 'Mud Type', value: (r) => r.mud_type },
      { header: 'MW (ppg)', value: (r) => str(r.mud_weight_ppg) },
      { header: 'Last Casing', value: (r) => r.last_casing },
      { header: 'POB', value: (r) => str(r.pob_count) },
      { header: 'Logged Hrs', value: (r) => str(r.logged_hours) },
      { header: 'PT Hrs', value: (r) => str(r.pt_hours) },
      { header: 'UPA Hrs', value: (r) => str(r.upa_hours) },
      { header: 'NPT Hrs', value: (r) => str(r.npt_hours) },
      { header: 'SP Hrs', value: (r) => str(r.sp_hours) },
      { header: 'Productive %', value: (r) => str(r.productive_pct) },
      { header: '24-Hr Operation Summary', value: (r) => r.operation_summary },
      { header: '24-Hr Forecast', value: (r) => r.forward_plan },
      { header: 'HSE Summary', value: (r) => r.hse_summary },
    ])
    return
  }

  if (tab === 'breakdown') {
    await auditSummaryExport('csv', summary.pt_npt_breakdown.length)
    exportCsv(`${base}-pt-npt-breakdown-${stamp}.csv`, summary.pt_npt_breakdown, [
      ...filterColumns,
      { header: 'Well Code', value: () => summary.well_code },
      { header: 'Classification', value: (r) => r.classification },
      { header: 'Allocation', value: (r) => allocationName(r.allocation) },
      { header: 'Agency / Vendor', value: (r) => r.responsible_party },
      { header: 'Code', value: (r) => r.code },
      { header: 'Cause', value: (r) => r.cause },
      { header: 'Events', value: (r) => str(r.events) },
      { header: 'Hours', value: (r) => str(r.hours) },
      { header: 'Days', value: (r) => str(r.days) },
      { header: '% Total Time', value: (r) => str(r.pct_of_total) },
      { header: '% NPT', value: (r) => str(r.pct_of_npt) },
      { header: 'Sample Reason', value: (r) => r.sample_reason },
    ])
    return
  }

  if (tab === 'phases') {
    await auditSummaryExport('csv', summary.phase_breakdown.length)
    exportCsv(`${base}-phase-summary-${stamp}.csv`, summary.phase_breakdown, [
      ...filterColumns,
      ...identityColumns,
      { header: 'Well Code', value: () => summary.well_code },
      { header: 'Phase', value: (r) => r.phase },
      { header: 'Hole Section', value: (r) => r.hole_section },
      { header: 'Blocks', value: (r) => str(r.events) },
      { header: 'Total Hrs', value: (r) => str(r.total_hours) },
      { header: 'Total Days', value: (r) => str(r.total_days) },
      { header: 'PT Hrs', value: (r) => str(r.pt_hours) },
      { header: 'UPA Hrs', value: (r) => str(r.upa_hours) },
      { header: 'NPT Hrs', value: (r) => str(r.npt_hours) },
      { header: 'SP Hrs', value: (r) => str(r.sp_hours) },
      { header: 'Productive %', value: (r) => str(r.productive_pct) },
      { header: 'Max MD (m)', value: (r) => str(r.max_md_m) },
      { header: 'Max TVD (m)', value: (r) => str(r.max_tvd_m) },
      { header: 'Footage (m)', value: (r) => str(r.footage_m) },
    ])
    return
  }

  if (tab === 'surveys') {
    await auditSummaryExport('csv', summary.surveys.length)
    exportCsv(`${base}-surveys-${stamp}.csv`, summary.surveys, [
      ...filterColumns,
      ...identityColumns,
      { header: 'Well Code', value: () => summary.well_code },
      { header: 'Report Date', value: (r) => r.report_date },
      { header: 'Report #', value: (r) => r.report_no },
      { header: 'Scope', value: (r) => r.scope },
      { header: 'MD (m)', value: (r) => str(r.md_m) },
      { header: 'TVD (m)', value: (r) => str(r.tvd_m) },
      { header: 'Inc (deg)', value: (r) => str(r.inc_deg) },
      { header: 'Azi (deg)', value: (r) => str(r.azi_deg) },
      { header: 'N/S (m)', value: (r) => str(r.ns_m) },
      { header: 'E/W (m)', value: (r) => str(r.ew_m) },
      { header: 'V.Sec (m)', value: (r) => str(r.vsec_m) },
      { header: 'DLS (deg/30m)', value: (r) => str(r.dls_deg_per_30m) },
      { header: 'Tool', value: (r) => r.tool },
    ])
    return
  }

  await auditSummaryExport('csv', summary.activities.length)
  exportCsv(`${base}-operations-log-${stamp}.csv`, summary.activities, [
    { header: 'Line', value: (r) => str(r.line_no) },
    ...filterColumns,
    ...identityColumns,
    { header: 'Well Code', value: () => summary.well_code },
    { header: 'Rig Code', value: () => summary.rig_code },
    { header: 'Report Date', value: (r) => r.report_date },
    { header: 'Scope', value: (r) => r.scope },
    { header: 'Report Type', value: (r) => r.report_type },
    { header: 'Report #', value: (r) => r.report_no },
    { header: 'Report Status', value: (r) => r.report_status },
    { header: 'Day #', value: (r) => str(r.day_number) },
    { header: 'From (WAT UTC+1:00)', value: (r) => r.start_wat },
    { header: 'To (WAT UTC+1:00)', value: (r) => r.end_wat },
    { header: 'Duration (min)', value: (r) => str(r.duration_minutes) },
    { header: 'Duration (hrs)', value: (r) => str(r.duration_hours) },
    { header: 'Cumulative (hrs)', value: (r) => str(r.cum_hours) },
    { header: 'Cumulative (days)', value: (r) => str(r.cum_days) },
    // Criteria in review order, with each one's own value beside it.
    { header: 'Hole Section', value: (r) => r.hole_section_label },
    { header: 'Phase', value: (r) => r.phase_label },
    { header: 'Sub-Phase', value: (r) => r.sub_phase_label },
    { header: 'Activity', value: (r) => r.activity_label },
    { header: 'Activity Type', value: (r) => r.activity_type },
    { header: 'Allocation', value: (r) => allocationName(r.allocation) },
    { header: 'Cause', value: (r) => r.cause },
    { header: 'Operations', value: (r) => r.operation_label },
    { header: 'Agency / Service Vendor', value: (r) => r.responsible_party },
    { header: 'responsible Agency', value: (r) => r.responsible_agency_label },
    { header: 'MD From (m)', value: (r) => str(r.depth_from_m) },
    { header: 'MD To (m)', value: (r) => str(r.depth_to_m) },
    { header: 'TVD From (m)', value: (r) => str(r.tvd_from_m) },
    { header: 'TVD To (m)', value: (r) => str(r.tvd_to_m) },
    { header: 'Bit Depth (m)', value: (r) => str(r.bit_depth_m) },
    { header: 'Footage (m)', value: (r) => str(r.footage_m) },
    { header: 'Rotating Hrs', value: (r) => str(r.rotating_hours) },
    { header: 'ROP (m/hr)', value: (r) => (r.scope === 'completion' ? 'N/A' : str(r.rop_m_per_hr)) },
    { header: 'Mud Weight (ppg)', value: (r) => str(r.mud_weight_ppg) },
    { header: 'Reason', value: (r) => r.reason },
    { header: 'Operation Description', value: (r) => r.narrative },
  ])
}
