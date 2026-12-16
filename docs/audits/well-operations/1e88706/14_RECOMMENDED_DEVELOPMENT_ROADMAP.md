# Recommended Development Roadmap

Proposal only. Establish characterization tests before changing production behavior. S = localized, M = cross-component. Risk describes future change impact.

| Phase | Objective and benefit | Finding IDs | Prerequisite | Component | Effort / risk | Acceptance test |
| --- | --- | --- | --- | --- | --- | --- |
| A | Establish an authoritative benchmark for daily and cumulative time | WO-CALC-01/02 | D1 and D2 | schedule, metrics, elapsed | M / high | Independent signed example agrees at every grain |
| B | Keep concurrent edits and correction history traceable | WO-WF-01 | D3 and A | reports, OpsPlanItem | M / high | Two editors, reopen and revise without duplicated credit |
| C | Reconcile views and exports | WO-CALC-01/02, WO-TEST-02 | A and B | summary, time_depth, sequence | M / high | Mixed allocations, multi-day code, skip and ROP totals agree with stated basis |
| D | Reduce failed submissions | WO-DOC-01, WO-TEST-01 | Approved criteria matrix | Settings, ReportDetail, bulk_assign | S / medium | Preview, readiness and submit agree for each policy |
| E | Improve first-use direction | WO-UX-01, WO-TEST-04 | Review wording | ScopeDirectory, CorrelationsPanel | S / low | New vs filtered workspace, accessible explanation and keyboard checks |
| F | Label chart origins and actual vs provisional outcomes | WO-CALC-02, WO-WF-01 | A–C | Analytics and OperationsDashboard | M / medium | Verify empty, missing, drilling and completion charts against API |
| G | Bound resource growth | WO-PERF-01 | D4 and parity fixtures | analytics.dashboard | M / medium | Profile PostgreSQL with the proposed 10 gate and verify totals |
| H | Make regression runs diagnostic | WO-TEST-01 through 04 | Start harness work now, expected values after A–F | pytest, jsdom, Keploy | M / medium | 12 failures classified individually, both frontend runners complete, repeat disposable replay |
