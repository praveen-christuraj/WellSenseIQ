# Stage 8 — Final security verification and release evidence

**Starting decision — HOLD.** Execute the independent checks even while release is blocked. A complete audit can conclude HOLD. The highest positive recommendation in this stage is READY FOR STAGING REVIEW. Only the owner can authorize Stage 9.

[Copy the agent prompt](AGENT-PROMPT.md) · [Gate checklist](GATES.csv) · [IT checklist](IT-CHECKLIST.csv) · [Package register](FINDINGS.csv)

## Reference evidence to compare

The last application baseline is [1b0d57a](https://github.com/praveen-christuraj/WellSenseIQ/commit/1b0d57a117efc819142ebb5d29c8653a7f355809). [Run 53303229657](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53303229657) completed with three passing jobs and a failed container job. These are historical observations. Start the new checklists empty of conclusions.

| Check | Recorded evidence | Reverification required |
|---|---|---|
| [Backend](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53303229657/job/165073557862) | 778 pytest cases, 776 passed, two skipped, no failures or errors. Nine separate PostgreSQL checks passed locally including both skipped cases. | Reconcile exact IDs, including any new, removed or skipped cases. |
| Frontend and secrets | Both jobs passed. | Check reports and build output on the candidate. |
| [Containers](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53303229657/job/165073615790) | Clean builds, startup and runtime smoke checks succeeded. Grype and Trivy freshness failed. | Confirm every step and artifact on the actual candidate. |
| Grype | January 2, 2027 at 06:18 UTC. API 5 high, web 20 high, PostgreSQL 43 high. Zero critical. 38 PostgreSQL matches had fixes listed in 18.7. | Retain all 68 high matches in the comparison. Investigate each remaining or changed result. |
| Trivy | All three returned zero high and critical using data updated December 31, 2026 at 07:08 UTC, due January 1. | Expired evidence cannot clear the images. Check [upstream status](https://github.com/aquasecurity/trivy-db/issues/731) and actual metadata. |

Follow this Stage 8 scope over any older conditional upgrade instructions. Preserve PostgreSQL **18.6**, all ports, existing volumes, network boundaries and the default SQLite-capable build. No VM, production data, Android, real credentials, external distribution, migrations on existing databases or image publication. Keep the intentional live-published draft editing and audience filter. Commit sanitized evidence only. Document proposed corrections separately for owner review.

## 8A — Freeze the candidate and select the deployment profile

1. Read AGENTS.md, .agent/README.md, .agent/memory/project.md, [Stage 7 follow-up](../STAGE-7-FOLLOWUP.md), [release handoff](../RELEASE-HANDOFF.md) and [.github/workflows/security.yml](../../../../.github/workflows/security.yml). Use the online agent's own evidence branch. Preserve unrelated work.
2. Use a clean checkout and record time in UTC, full candidate SHA, runner OS, architecture, tool versions, workflow run ID and attempt. Compare the baseline to the candidate. Capture changes to source, dependency locks, Dockerfiles, Compose files, migrations, tests and workflow. Record documentation-only differences too.

```sh
git fetch origin main
candidate=$(git rev-parse origin/main)
git status --short
git diff --stat 1b0d57a117efc819142ebb5d29c8653a7f355809 "$candidate"
gh run list --workflow security.yml --commit "$candidate" --event push \
  --json databaseId,headSha,status,conclusion,url
```

3. Use a push run on main for this SHA. Verify branch and attempt in the run details. If unavailable, record the gap, perform local equivalents in isolation and keep hosted gates blocked. A PR merge SHA and an evidence-only commit have separate identities. If main moves, report the exact tested SHA and re-evaluate changes before claiming current coverage.
4. Compare rendered base Compose with the base plus docker-compose.security.yml using ephemeral credentials. Keep rendered secrets out of logs. Verify service names, ports, paths, health checks, credentials separation and private networks. CI tests the hardened overlay. Check API and migrate share backend/Dockerfile.postgres and the postgres-runtime image, db selects release and web retains the intended build settings. The base Debian image and hosted deployment need separate checks if proposed for rollout. Record the intended profile or mark selection pending.

## 8B — Replay the verification record

Set RUN_ID to the chosen numeric run ID. Use a read-only authenticated environment. On completion, collect evidence even if the workflow failed.

```sh
gh run view "$RUN_ID" --json headSha,headBranch,event,attempt,status,conclusion,jobs,url
test "$(gh run view "$RUN_ID" --json headSha --jq .headSha)" = "$candidate"
evidence=$(mktemp -d)
gh run download "$RUN_ID" -D "$evidence"
```

- Review all steps for secret-scan, backend, frontend and containers. Record each skipped, failed, timed-out or cancelled step. Retain checksums and references within the 14-day report retention window. If access expires or returns 403, use job annotations for partial evidence and mark missing raw reports BLOCKED. Never copy signed URLs or tokens.
- Inspect python-security-reports for production, development and tooling pip audits, plus Bandit including suppressed findings. Check coverage, skipped packages, exceptions, tool errors and the actual enforced scan. Confirm history secret scanning. Inspect npm-audit-report including development dependencies. Use locked installs, the pinned tool versions and the commands from the same workflow.
- Confirm the hosted entrypoint is executable, shell syntax passes, Alembic has one head and standalone Operations tests passed. Verify the full backend pytest result using the count annotation. For missing skip details run the complete suite in the isolated test environment from backend with `python -m pytest -q -rs`. Compare with [Stage 6E IDs](../STAGE-6E-RESULTS.csv). Account for all IDs without adding duplicate reruns to the total.
- On a **disposable** PostgreSQL 18.6 instance, confirm the server version via SQL. Use separate clean test databases for the migration chain and application tests. Set DATABASE_URL, TEST_DATABASE_URL and TEST_POSTGRES_URL to the dedicated test database only. Run the following from backend in the corresponding environments. Include the SQLite occurrence test in the full suite.

```sh
# Disposable migration database
python -m pytest -q tests/test_schema_migration_r311.py -k 'not sqlite_occurrence'
# Switch all test URLs to a separate empty application test database
python -m pytest -q \
  tests/test_custom_data.py::test_parallel_grid_updates_commit_exactly_one_revision \
  tests/test_independent_review_upgrade.py::test_postgres_owner_grants_on_populated_workspaces \
  tests/test_unplanned_cost_precision.py
```

- Confirm clean frontend install, audit, security checks and production build. Distinguish type errors, runtime defects, module externalization warnings and bundle size warnings. Track new warnings and their impact. Preserve tests exactly.

## 8C — Close the IT evidence gaps

Read the [original tracker](../../wellsenseiq-sast-revalidation-2026-12-28.md), [implementation report](../../sast-revalidation-implementation-report.md) and [follow-up report](../IMPLEMENTATION-REPORT.md). Copy IT-CHECKLIST.csv. Keep IDs as text. It contains 27 parent controls and 43 original observations. The original severity belongs to the parent. Record current file and symbol, test name, expected result, observed result, evidence reference and open action on every row. Assess controls that had no observations as well. No parent passes with unresolved children.

Use synthetic users in two isolated workspaces and existing authorized regression fixtures. Verify both allowed and refused outcomes, unchanged persisted data after refusal and expected audit records. Group the checks as follows.

| IDs | Required evidence |
|---|---|
| 01–05 | Clean installation, restore integrity, role permissions, upload and PDF handling limits, session termination. |
| 06–10 | Legacy holds persist through recovery, queue visibility respects roles, exports have complete audit records, old backups restore safely, retention preserves required history. |
| 11–15 | Archive ownership and checksums, compression budgets, stale-job recovery, tooltip encoding, draft audience/filter behavior and correct audit date boundaries. |
| 16–20 | Device and tab session behavior, concurrent sign-in accounting, first-read history, authorized import previews and spreadsheet text preservation. |
| 21–24 | Attachment limits, timeline create/update audit counts including bulk saves, restricted AFE and cost visibility, independent approvals and role limits. |
| 25–27 | Reproducible dependency controls, guide permissions and file storage boundaries. |

Compare mounted routes with docs/SECURITY_ROUTE_INVENTORY.json using the workflow normalization. Stage 6F recorded 849 method/path pairs including seven public. Explain additions and removals. Check role and workspace enforcement through existing application tests. Do not regenerate the inventory simply to silence differences.

## 8D — Validate the actual images and reconcile scanners

1. Locate the extracted container-identifiers directory. Require identifiers for api, web and postgres, three Trivy inventories, trivy-database.json, grype-database.json and three Grype reports. Inspect the workflow to confirm the same local images were scanned and started. Compare repository tag, expected candidate SHA, platform, image ID and each scanner's image metadata. Record a registry digest independently when available. A local ID does not identify a subsequent rebuild.
2. Run the repository verifier from the extracted directory. Preserve exit status and error text after redaction.

```sh
repo=$(git rev-parse --show-toplevel)
(cd "$evidence/container-identifiers" && python3 "$repo/scripts/verify-container-reports.py")
```

3. Verify Trivy UpdatedAt ≤ each scan time < NextUpdate in UTC. Check version and both source attempts when fallback was needed. Inspect full inventories including unfixed matches. On stale data record BLOCKED and rerun the whole workflow when official publication resumes. Do not modify dates, disable age checks or infer safety from diagnostic zeros.
4. Verify Grype scanner version, checksum, DB build time, 48-hour age limit and image identity. Check full JSON and fix states. Require zero fixable HIGH or CRITICAL matches per image per scanner. Compare against [historical priority entries](../STAGE-7-PRIORITY.csv). Verify the former Debian critical packages are absent from the hardened API. Keep any default Debian deployment assessment separate.
5. Populate FINDINGS.csv with one row per scanner, image, package, version and advisory. Capture alias mappings and package locations when duplicate components exist. Distinguish packages removed, fixes installed, changed advisories, unmatched records and genuine new issues. Never add scanner totals together. Explain the five API, twenty web and forty-three PostgreSQL high matches from the prior Grype snapshot or document unavailable evidence. Review the 38 identified PostgreSQL matches separately. Preserve the version freeze and keep this gate failed if they remain.
6. For unresolved entries include vendor reference, relevance, fix availability, proposed mitigation, owner, due date and IT decision reference. Only IT can approve residual risk. No automatic exception for unavailable versions. A fresh scanner cannot override another scanner's failing gate.

## 8E — Runtime, migration and recovery rehearsal

Use isolated temporary infrastructure. Never connect to the live VM. If the CI images no longer exist, use [the clean build procedure](../STAGE-7-CONTAINERS.md) with a unique project and image tag. Capture new IDs and rerun both scans and all runtime checks against those new images. Never reuse CI results for rebuilt images.

- Start with empty storage using the same Compose files and project as the build and `up --no-build --pull never -d --wait --wait-timeout 180`. Inspect the migration exit code and current schema head. Verify PostgreSQL 18.6 via SQL, role separation, no application superuser, DB user postgres, zero effective DB capabilities, API UID/GID 999, non-root web and configured read-only filesystems. Check actual health and backup directory permissions.
- Check /api/health through Nginx, invalid-host rejection, allowed methods and HTTP header behavior using the repository probes. Reproduce the separate HTTPS-enabled origin build and verify HSTS and CSP. Report external TLS and proxy verification separately as Stage 9 work.
- Use synthetic records with known totals. Restart without deleting storage. Require stable identities, persisted values, no duplicate initialization and idempotent migrations. On a separate populated copy follow [Stage 6D](../STAGE-6D-DAILY-COST.md). Stop on precision loss, unresolved historical ownership or unexpected schema changes.
- Create and restore a backup to another disposable database. Compare row counts, exact financial totals, metre endpoints, approval records, first-read history and audit continuity. Verify export and backup behavior under actual application permissions. Rehearse recovery on an isolated copy. Record elapsed times and discrepancies. Stop only the isolated project, preserve existing volumes and follow approved cleanup procedures for temporary sensitive files.

## 8F — Business regression matrix

Run existing automated cases first. Use synthetic acceptance fixtures for missing cases. Record inputs, expected and actual values, report date, scope and rounding for every comparison.

| Scenario | Expected result |
|---|---|
| PH then MH, MH alone, MH added during PH, unplanned ST | One well with continuous Operations history. Correct path and drilling section counts. Maintain separate cost and AFE attribution and reconcile to the well total once. |
| Plan and SOW revisions | A 10-to-8-day approved reduction at a constant eligible daily rate reduces budget by two rates. Preserve the original approved history. Compare actuals against the adjusted baseline only after approval. |
| Time and distance | 10 planned + 10 UPA + 4 NPT hours total one day. Reject 25 hours for the date. Check slow progress treatment without double counting. Verify 100 ft equals 30.48 m across inputs and reports. |
| Chemical rates and reconciliation | Preserve five saved daily sheets after a backdated rate change. Apply the revised rate to eligible new entries. Verify newly added masters, section and mud-type reconciliation, and no double counting across screens. |
| Completion reporting | Activity-based progress and checkpoint agree with the plan. No drilling bore count. Brine follows WBM treatment. Page one omits the three drilling mud tables and expands services without clipping or changing drilling layout. |
| Lifecycle and authorization | Upcoming blocks creation. Active allows authorized work. Final review allows existing edits only. Completed locks edits and removes forecast until authorized reopening. Verify late tangible booking and backdated import/export permissions. |

## 8G — Evidence delivery and decision

Create a new folder under docs/reviews/security-follow-up/stage-8/results/ named for the tested short SHA and run ID. Do not overwrite earlier runs or these templates. Include the following files.

- **SUMMARY.md** — decision first, exact SHA and profile, run URL and attempt, UTC timestamps, environment, counts, deltas, unresolved risks, next steps and explicit exclusions.
- **GATES.csv**, **IT-CHECKLIST.csv**, **FINDINGS.csv** — completed copies. Use PASS, FAIL, BLOCKED, NOT_RUN or N/A for checks. Explain every exception and cite a test or evidence ID. Use FAIL for observed violations and BLOCKED for missing dependencies. Never infer PASS from silence.
- **CASES.csv** — case ID, module, fixture, role, environment, expected, observed, status and evidence ID. Reconcile skipped cases explicitly.
- **EVIDENCE.md** — map each ID to the job, step, redacted output, SHA-256 checksum, image ID, restricted storage reference and retention deadline. Keep raw reports, rendered configuration, credentials, tokens, real identifiers, backups and signed links outside Git. Verify links, CSV safety, unique IDs and staged diff. Scan the staged documents for secrets.

**HOLD** if any required job fails, any mandatory test lacks evidence, scanner data is stale, a fixable high/critical match remains, residual risks lack required disposition, or integrity checks differ. A successful audit with a HOLD outcome is a valid deliverable. Do not change policy to obtain a green result.

**READY FOR STAGING REVIEW** requires four green jobs on the same candidate, complete and current image evidence, all mandatory checks passed, documented IT decisions and successful restore reconciliation. Do not deploy. Return the evidence branch, commit, report paths and outstanding decisions to the owner. Stop before Stage 9.
