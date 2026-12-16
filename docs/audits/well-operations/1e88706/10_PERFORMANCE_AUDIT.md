# Performance Audit

## Scoped measurements
Linux container, 5 visible CPUs, 32 GiB cgroup limit, pinned Python. Run from backend with PYTHONPATH=. ../.venv/bin/python ../docs/audits/well-operations/1e88706/tools/scale.py. SQLite in memory, ORM-only headers and four six-hour productive blocks per day, synthetic IDs without parent rig/well fixtures. No HTTP, joins to populated well metadata, authentication or real document load. Results are service cost, not production response times.

| Reports | Blocks | Trial | SQL statements | ms | Verified logged h |
| --- | --- | --- | --- | --- | --- |
| 10 | 40 | 1 | 5 | 718.3 | 240.0 |
| 10 | 40 | 2 | 5 | 2.9 | 240.0 |
| 10 | 40 | 3 | 5 | 4.6 | 240.0 |
| 100 | 400 | 1 | 5 | 15.7 | 2400.0 |
| 100 | 400 | 2 | 5 | 13.1 | 2400.0 |
| 100 | 400 | 3 | 5 | 12.4 | 2400.0 |
| 1000 | 4000 | 1 | 5 | 480.7 | 24000.0 |
| 1000 | 4000 | 2 | 5 | 164.2 | 24000.0 |
| 1000 | 4000 | 3 | 5 | 366.5 | 24000.0 |

Five statements stayed constant across these calls. First trial includes cold initialization. Three timings cannot establish percentiles. analytics.py:110–155 materializes the filtered reports and corresponding blocks including drafts before excluding unverified performance rows. An unrestricted range can increase memory, serialization and render cost even without N+1 SQL. register.py:43 groups server-side then records narrows by rig/well. Inspect the date and organization indexes on realistic PostgreSQL before suggesting new ones.

[Interval microbenchmarks](evidence/math.txt) cover reversed adjacent synthetic ranges through 14,400 blocks, beyond one report's real limits. They test sorting, not editor throughput. Vite warned about large chunks and browser externalization of node:fs/promises in matrixWorkbook.ts. Verify relevant export paths before drawing conclusions.

Proposed gate for review: at 1,000 reports and 4,000 blocks repeat 50 warm filtered and unfiltered GETs, p95 under 1 s, exact totals, no SQL growth per row and measured peak RSS. Compare output, query plans and browser response before considering server aggregation, bounded detail reads or lazy charts. No SLA or production incident inferred.
