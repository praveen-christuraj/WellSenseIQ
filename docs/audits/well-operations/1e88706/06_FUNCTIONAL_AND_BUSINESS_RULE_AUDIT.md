# Functional And Business Rule Audit

## Decision table

|Condition|Current decision and evidence|What must be tested|
|---|---|---|
|Deleted or unconfigured scope|scope.py:23–45 accepts configured/completed, checks rig|Same well, separate drilling/completion baselines, 422 for unavailable scope|
|Draft without items or positive days|plans.py:395–441 rejects activation, locks scope versions in ID order|Race two valid activations in PostgreSQL, verify one active|
|Active or superseded programme|plans.py:363–394 permits deliberate reopen with reason ≥3 characters|Compare historical exports before/after edits. Clarify whether issued versions should stay immutable|
|PDF or workbook suggestions|extraction.py:41 and classify.py:43 distinguish evidence and advice|A saved edit alone must not clear outstanding review. Confirm only after source comparison|
|Planned|requirements.py:46–55 requires section, phase, activity and allocation|No cause required. Do not infer planned time from PT alone|
|UPA or NPT|Adds cause. reports.py:2177–2197 conditionally adds operation, agency and reason|Exercise both settings values. requirements.py header describes these as optional without explaining overrides|
|Slow progress|reports.py:1660–1676 limits to productive PT on a sequence, disallows splits and excess duration|Compare overlay with base hours, never add twice|
|Missing time|reports.py:2122–2176 checks period, tolerance, daily maximum and review; measurement-only DMR has an exception|Separate drafts from submit refusals and genuine short days from printed closes|
|Uncoded or split activity|sequence.py:474 onward and reports.py:919–934|Check sum of contributions, residual unplanned, released skips and one outcome per code|
|Reopen after 30 days|reports.py:2450–2502 derives age using wat_today. More than 30 needs amend in addition to reopen|30 vs 31, approved vs submitted, revision and actor history|
|Referenced original|documents.py:223–249 checks legal hold and direct/extraction references|Verify restores before any irreversible operation in disposable tests only|

See [scenario evidence](evidence/scenarios.csv). Draft duplicate and multi-user risks remain test questions. No claim of lost edits, double activation or missing records based on code shape.
