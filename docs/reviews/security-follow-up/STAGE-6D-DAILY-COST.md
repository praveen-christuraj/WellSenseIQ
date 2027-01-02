# Stage 6D — Unplanned Daily Cost precision

Revision `b74d2c1e905f` follows `a8413f2bd970`. It brings the four columns introduced in `d3e8f1a6b572` from NUMERIC(28,10) to the NUMERIC(28,3) used by their models. The two subtotals are already included in the sheet totals. Do not add them again. The two optional section endpoints are entered in metres. This change does not convert units, reprice charges, change the seven-place path measurements or alter the Backdated Records scale.

## Before deploying to PostgreSQL 18.6

1. Verify the deployed Alembic revision. Take a backup and rehearse restoration and upgrade on an isolated copy. If the four columns do not yet exist, run the checks on the copy after bringing it to the parent revision.
2. Run this read-only check on the parent schema, including deleted and historical rows. Each count must be zero for a lossless upgrade.

```sql
SELECT count(*) FILTER (WHERE unplanned_services_total <> trunc(unplanned_services_total, 3)
    OR abs(unplanned_services_total) >= 1e25) AS services_conflicts,
       count(*) FILTER (WHERE unplanned_consumables_total <> trunc(unplanned_consumables_total, 3)
    OR abs(unplanned_consumables_total) >= 1e25) AS consumables_conflicts
FROM daily_cost_entries;

SELECT count(*) FILTER (WHERE from_depth <> trunc(from_depth, 3)
    OR abs(from_depth) >= 1e25) AS from_conflicts,
       count(*) FILTER (WHERE to_depth <> trunc(to_depth, 3)
    OR abs(to_depth) >= 1e25) AS to_conflicts
FROM daily_cost_unplanned_sections;
```

3. If any count is positive, hold rollout. Review the source evidence with Finance or Engineering. Preserve original records and obtain a decision on corrections or retained precision. The migration reports column names and counts and stops before altering either table. Never bulk-round values or stamp the revision manually.
4. Compare row counts, subtotals per workspace, well and currency, and individual section depths before and after rehearsal. Check register and printed report totals on representative signed sheets. Verify enough working disk space for table rewrites. Schedule downtime and stop concurrent application traffic. PostgreSQL takes exclusive locks on both tables during validation and conversion.
5. Use the existing migration job. Verify Alembic head and confirm all four columns have precision 28 and scale 3 in information_schema.columns. Repeat the comparisons and check a new unplanned entry with a three-place metre value. A fourth non-zero fractional place must be rejected.

## Recovery

A failed preflight needs no data correction by the migration. Check the recorded revision before resuming service. If a rollback is required after a successful upgrade, rehearse on the restored copy first. Returning to NUMERIC(28,10) reduces the integral range to 18 digits. The downgrade refuses a value outside that range. If blocked, retain the schema and use the verified recovery plan. Do not cross earlier protected evidence migrations.
