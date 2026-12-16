# Operational Calculation Audit

[Independent assertions](tools/check_math.py) and [observations](evidence/math.txt). From backend run PYTHONPATH=. ../.venv/bin/python ../docs/audits/well-operations/1e88706/tools/check_math.py. It uses pure functions and a schema object, no database changes.

|Measure|Derivation and independent example|Evidence under backend/app|
|---|---|---|
|Planned time|12 h + 24 h = 1.5 days, cumulative hours divided once by 24. Unknown target MD stays unknown.|services/operations/plans.py:274–276,313–315|
|Day|06 Lagos is 05 UTC. Two hours across midnight = 120 minutes. Adjacent valid, overlap 409, zero/out-of-window 422. 1,439 is the only printed-close candidate for 1,440 and the final clock must match.|domain/operations/durations.py:24–108 and services/operations/reports.py:268–347|
|Completeness|1,380 logged gives 60 missing, DMR with no rows gives zero. Tolerance can permit a short day, distinct from the raw missing minutes. Excess must be checked separately.|metrics.period_balance, reports.submit_refusals|
|Depth and ROP|Report end MD minus start overrides progress. Otherwise sum complete matched pairs. 120/2 and 80/6 combine to 200/8 = 25 m/h, not the mean of the two rates. 99 m with zero hours excluded. No completion ROP. Decimal half-up precision.|domain/operations/metrics.py:14–45, services/operations/analytics.py:143–155|
|Elapsed|Milestone → planned start → relative first report. Future origin can return unknown. Printed DFS validation only. One day since milestone wins over 54 since programme start in probe.|domain/operations/schedule.py:58–100, WO-CALC-02|
|Schedule|Effective checkpoint days minus elapsed. 4.5 − 3 = +1.5 ahead. 3 − 5 = −2 behind. Missing anchor ≠ zero.|metrics.lag_days and schedule.position, sequence.effective_cum_days|
|Sequence|24 planned, 18 confirmed gives 6 remaining while open, not earned lead. 27 confirmed is 3 over. Skipped budget leaves curve once. Check auto-confirm setting on submission. Unplanned work has no plan credit.|sequence.py:399,455,474,891; reports.py:2362|
|NPT and UPA|Classification, allocation and productive flag are separate. One schema-valid Planned/NPT hour counts 0 NPT hours in report_hours and enters npt in elapsed._bucket. Summary rows use classification, grouped detail uses either. Only helper-level divergence proven.|analytics.py:44–69, elapsed.py:33–39, summary.py:254–262,487–496|
|Survey|Minimum curvature uses inclination and azimuth half-angle terms clamped to [0,1]. 0→3° inclination over 30 m gives 3°/30 m. 359→1° at 90° gives 2°, not 358°. Convert °/100 ft by 30/30.48. TVD is integrated, not MD.|domain/operations/trajectory.py:152–205,260–337|

Distinguish totals, denominator and rounding at each export. The failed workflow stopped at cum_days, so its later lag assertions were not executed. Test arithmetic against saved inputs, chart points and exported cells before certifying any issued KPI.
