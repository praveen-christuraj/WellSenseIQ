# Completion progress in Well Operations

## Deployment

Apply Alembic revision `f8c31b6a029e` through the normal migration job before serving the updated API. The migration adds nullable target and unit columns to programme items and a nullable reading to current and revision blocks. No existing report needs resubmission. PostgreSQL version, ports and Compose settings are unchanged. Back up before migration. A schema downgrade removes the new measurements.

## Configure and record

1. Open a draft completion programme in Plans & Timeline. Keep planned hours on every activity. Choose **Closure only** for work that can only be accepted in full, **Quantity** for a measurable output, or **Milestone %** for an agreed sequence of stage percentages. Document the stage acceptance criteria in the programme description.
2. For quantity, supply a positive target and a unit such as joints. For milestones the target is 100. The completion import template supports `description,planned_hours,progress_target,progress_unit`. Leave both progress columns blank for closure only. Use `100,milestone %` for milestone readings.
3. Activate the programme. In a daily completion report, assign the productive line to one sequence, then open its line inspector. Enter the cumulative total at line end across all reports, in the activity's unit. If yesterday's total was 60 and today another 40 joints were run, enter **100**. Leave unmeasured lines blank. Split cross-boundary work first. A split between multiple sequences has no individual end times. Enter measurements on separate timed lines.
4. Save and verify through the usual submission or approval workflow. Check the measurement before signing. The total cannot decrease across verified reports or exceed the target. NPT and UPA intervals receive no measured progress. Slow progress remains part of the logged work.
5. Confirm activity closure as usual. A full reading does not close the sequence. An automatic hours-overrun verdict alone earns no physical credit. An engineer-confirmed finish credits the remaining weight once, even if the last intermediate reading was lower. For an older manual closure, use **Link verified report** on the programme when its finish can be established. A later checkpoint alone does not prove every earlier activity was completed.

## Read the three views

- **Progress curve** compares planned and earned work by elapsed day. The origin is the completion milestone, then programme start, then the first period as a labelled relative basis. Select the programme version to inspect historical data. Each version has its own effective denominator. A programme with no positive effective planned hours cannot produce a percentage.
- **Activity timeline** compares scheduled intervals above the logged work intervals. NPT and UPA are labelled separately. Select an actual endpoint to open the report when authorised.
- **Daily checkpoints** retains activity numbers and schedule review. Neither schedule position nor sequence variance is replaced by earned progress.

For each activity, multiply effective planned hours by the verified fraction achieved, then divide total earned hours by total effective planned hours for the percentage. Skips contribute no weight. The planned line assumes sequential work at the planned rate. The gap is actual minus planned in percentage points. Remaining days are unearned planned hours divided by 24, not an end-date forecast.

Only the markers are observations. A closure without a physical reading is credited by the verified report cut-off. The optional guide interpolates between readings over logged work, stays flat through recorded interruptions, breaks on missing coverage and stops at the last evidence. Never infer physical percentages from time consumed. The table and Command Centre show cumulative evidence as of each relevant report, including the most recent credited activity. The reporting date filter does not reset earned work.

## Example

A 36-hour tubing activity in a 144-hour programme contributes 25%. At 100 of 200 joints it earns 18 hours. With 72 hours of previous work confirmed, verified progress is 62.5%. At 96 hours the plan calls for 66.67%, giving a gap of approximately −4.17 percentage points.
