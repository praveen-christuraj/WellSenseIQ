# Slow progress and KPI currency display

## Daily report slow progress

Assign a productive PT line to a programme sequence. In the line inspector, enter
slow-progress hours under Programme and save the report. The number is part of
that line's logged (or corrected) hours, not extra time: for example, 7.5 hours
logged with 2 hours of slow progress still uses 7.5 hours of the sequence budget.
Only non-negative values up to the line's hours are accepted. A line must have a
single sequence and be productive PT. Split lines cannot yet carry this field;
clear a line's slow progress before splitting, unassigning, moving or deleting it.
Bulk assignment does not assign slow progress.

A finished sequence must be reopened before its slow-progress hours can be
changed. Save outstanding report edits before reopening the sequence. Report
workflow permissions still apply; a submitted report must itself be reopened
before editing. A deliberate reopen suppresses automatic re-closing until the
sequence is explicitly finished again.

Slow progress is reported alongside PT as a subset, not an additional category.
Sequence figures distinguish draft from submitted hours under the existing ledger
rules. Historical or imported uncoded, split, or nonproductive SP lines remain legacy SP so
that an ambiguous distribution is never invented. The migration converts eligible
single-code SP lines to PT with their whole line flagged as slow progress. Because
partial slow progress has no equivalent in the old model, downgrade refuses where
it would lose that information or an automatic-close override.

## KPI amounts

Currency codes remain unchanged in data and APIs. KPI amounts use `$` for USD,
and compact absolute values at or above 10 million to two decimal places in M
or B. Hover a compact amount for its unshortened value. Tables and editing retain
their existing numeric precision.
