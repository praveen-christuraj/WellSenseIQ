# Backend Database Architecture Audit

[Schema DDL](evidence/schema.csv) from the migrated disposable DB covers 20 ops tables and their SQLite indexes. [Function map](evidence/functions.csv) uses Python AST branch and loop counts, not a certified cyclomatic complexity score.

* models/operations.py:503–526 declares unique organization, well, scope and date even when a row is soft deleted. Report type is absent from this key. Duplicate handling should point to restoration rather than imply a new row. test_operations_workflow.py:299 expects 409. Primary source and baseline foreign keys use SET NULL. Retention also depends on service checks.
* Blocks belong to reports by CASCADE and have organization/report/sequence indexes. Separate code contributions and survey rows avoid embedding time records in opaque blobs. OpsDailyMetric stores derived values. Reconcile after reopen and changed policy. Existing snapshot labels support historical display.
* save_report:1462 locks the record, checks editable status, optional expected_updated_at and review permission before writing. ReportDetail:407 supplies the timestamp. Two clients without the timestamp were not simulated. SQLite cannot validate production row locks. A regression should load A and B, save A, require stale B with old stamp to get 409, confirm A and the associated audit record remain intact.
* activate_plan locks the organization/well/scope version set before changing statuses and committing an audit event. Compare simultaneous activation and reopen under PostgreSQL before relying on serialization. Deletion checks, restore and purge have separate entry points. No data loss established.
* extraction.extract mixes parsing, mapping and persistence, save_report combines lifecycle, validation, history and recalculation. analytics, elapsed and summary apply related time rules at distinct grains. First document the contract with characterization tests. Only then consider sharing a pure bucket function and isolating draft validation. Preserve transaction boundaries and audit identity.

Largest operation service functions by span (branch nodes include if expressions, try and match, not boolean operators):

| file | start | end | symbol | branch nodes | loops | calls with query names |
| --- | --- | --- | --- | --- | --- | --- |
| backend/app/services/operations/summary.py | 34 | 829 | well_operation_summary | 138 | 77 | 6 |
| backend/app/services/operations/extraction.py | 41 | 747 | extract | 126 | 21 | 13 |
| backend/app/services/operations/openwells.py | 362 | 1002 | parse_pdf | 135 | 19 | 0 |
| backend/app/services/operations/ops_ai.py | 245 | 739 | answer_ops_database | 38 | 16 | 3 |
| backend/app/services/operations/ops_ai.py | 1297 | 1707 | refine_report_prefill | 53 | 24 | 5 |
| backend/app/services/operations/reports.py | 1462 | 1850 | save_report | 72 | 14 | 3 |
| backend/app/services/operations/ops_ai.py | 1713 | 2062 | run_ai_review | 51 | 10 | 2 |
| backend/app/services/operations/workbooks.py | 194 | 505 | daily_workbook | 82 | 21 | 0 |
| backend/app/services/operations/well_path.py | 528 | 835 | well_path | 40 | 12 | 2 |
| backend/app/services/operations/analytics.py | 341 | 594 | time_depth | 29 | 13 | 5 |
