# Workflow And Code Flow Analysis

All API suffixes below follow /api/v1/operations. See [method index](evidence/api.csv) for dependencies, response models and handler calls, [Graphify answer key](02_GRAPHIFY_INTEGRATION.md) for symbols and [diagrams](DIAGRAMS.md) for sequence.

|Entry / user action|Request and service|Records, response and failure handling|
|---|---|---|
|Reports, Plans, Documents open rig then well|GET /directory/{resource} and /records suffix, register.folders, scope.resolve|Well owns rig and scope. 422 for mismatch. Directory query preserves context on return.|
|Plans preview, save, activate|POST /plans, /plans/{plan_id}/import-preview, /items and /activate. workbooks.timeline_preview, plans.replace_items and activate_plan|OpsPlanVersion and OpsPlanItem. Verify sheet before persistence. Only positive populated draft activates. Earlier active becomes superseded within scope.|
|File, inspect, extract|POST /documents/upload then /reports/from-document or /reports/{report_id}/extract. extraction.extract dispatches to openwells.parse_pdf or workbooks.daily_workbook|OpsDocument and OpsExtractionJob associate original with report. Keep raw text, day choice, source evidence and review state distinct.|
|Manual creation and edits|POST /reports then GET and PUT /reports/{report_id}. reports.create_report, get_report and save_report|OpsDailyReport and OpsActivityBlock. Save response resets editor, refreshes brief/readiness. Invalid time 422, overlap/stale 409.|
|Review, assign and submit|POST /reports/bulk-assign/preview and /bulk-assign, /reports/{report_id}/timeline-review, GET /submit-readiness then POST /submit on report|Review selection, block criteria, sequence references and clock balance precede transition. See reports.py:1853,2122,2227,2301. ReportDetail.tsx:435–447 refuses transition on dirty local data.|
|Approval or correction|POST report /approve, /reject or /reopen. reports.py:2426–2525|Approval and submission differ. Reopen to draft clears approval, stores remarks, increments revision and refreshes metrics. Check verified-only aggregates again after resubmission.|
|Analyse|GET /dashboard, /analytics/time-depth, /summary, /elapsed-days, /well-path|analytics.dashboard, time_depth, summary.well_operation_summary and elapsed.elapsed_days_summary read daily headers, blocks, baselines and surveys. Distinguish fresh GETs from automatic UI refresh.|
|Reference setup|GET /default-codes, /masters/{kind}, /settings and guide|OpsCodeCorrelation, OpsCodeLink, OpsSettings, shared Activity and Well. apply_to_block and apply_code_links_to_block resolve suggestions.|
|Recovery|Document/report bulk restore, POST /plans/{plan_id}/restore|Check soft-delete state and report evidence. Permanent deletion is distinct. See documents.py:223 and plans.py:463.|

For a changed submit rule, trace ReportDetail.transition → lib/operations.ts:1907 → api/operations.py:957 → reports.submit_report → submit_refusals. Compare readiness and POST refusal for identical persisted input, then inspect time-depth, summary and audit. The graph alone cannot connect an interpolated URL to its handler.
