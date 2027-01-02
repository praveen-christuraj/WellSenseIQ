# WellSenseIQ release verification and remediation plan

For the current Stage 8 assignment, use the [detailed verification plan](stage-8/README.md) and [online agent prompt](stage-8/AGENT-PROMPT.md). The PostgreSQL upgrade remains deferred.

## Scope and starting point

Read [Stage 7 follow-up](STAGE-7-FOLLOWUP.md), [original container decisions](STAGE-7-CONTAINERS.md), [Stage 6F](STAGE-6F.md), [integrated regression results](STAGE-6E.md), [database preflight](STAGE-6D-DAILY-COST.md) and [rollback conditions](IMPLEMENTATION-REPORT.md#deployment-conditions-and-rollback). Treat the historical findings as a comparison baseline. The release decision depends on the actual candidate.

Stage 8 is the remaining verification stage. Stages 9 and 10 below are proposed handoff milestones for staging and release. Complete one milestone per approval. A verification pass may produce evidence only. Fix a demonstrated defect in its owning component, add a focused regression check and repeat the affected gates. Report each failure with its owner, reproducing check, impact and retest result.

Keep PostgreSQL 18.6, existing ports, external proxy topology, volume identities, role separation, workspace isolation and business behavior. Leave Android, production credentials and live VM data untouched. Keep the optional security overlay separate. Never suppress advisories, lower thresholds, bypass package signatures, use diagnostic images for deployment or declare acceptance for IT.

## Stage 7 closure prerequisites

1. Fetch main. Record the full SHA, branch and clean status. Review changes since the last evidence commit. Check the workflow for the same SHA. An earlier green run cannot certify a rebuild.
2. Use a runner with BuildKit, Compose supporting `!reset`, sufficient free disk, access to the package registries and a current Trivy advisory database. Use a unique project, isolated network and disposable credentials in a restricted file outside the checkout. Use an approved HTTPS mirror only when required. Keep Alpine v3.24 and APK signature checks.
3. Render both Compose models without logging secrets. Compare service ports, volumes, networks, health checks, security settings and environment. Confirm both API and migrate select `postgres-runtime` and share an image. Confirm db selects `release`, runs as postgres with no added capabilities, and still uses the PostgreSQL 18 volume path. Check that base builds continue to support SQLite.
4. Build clean images per Stage 7. If a package floor fails, check the mirror index date, architecture and signed package availability. Use a maintained compatible package or image digest and recheck the installed version. Keep the build blocked while the required update is unavailable.
5. Resolve every fixable HIGH and CRITICAL match before promotion. For remaining matches, collect distribution and package version, advisory status, affected component, evidence of presence or absence, applicability, owner, mitigation, tracking ticket and next review date. Submit any proposed risk decision to IT. An unavailable fix and an accepted risk are separate states.

## Stage 8 — Release evidence and targeted fixes

### 8A. Exact candidate and workflow

- Review `.github/workflows/security.yml` and use the commands below with an authenticated read-only GitHub session. Keep downloads outside the worktree. If a job is skipped, cancelled or times out, identify the dependency or failing step and rerun after correction. All four jobs must pass, including the full backend suite even when containers finish first.

```sh
git fetch origin main
sha=$(git rev-parse origin/main)
gh run list --workflow security.yml --commit "$sha" --json databaseId,headSha,status,conclusion,url
# Select a push run for the exact SHA, then set RUN_ID to that run.
gh run view "$RUN_ID" --json headSha,event,status,conclusion,jobs
evidence=$(mktemp -d)
gh run download "$RUN_ID" -D "$evidence"
```

- Check secret scan, Python dependency and static reports, route inventory, migration head, unittests, pytest, npm audit, frontend security checks and production build. Compare failures and skips to Stage 6E/6F by test ID and purpose. Track warnings separately. Keep secrets, generated databases, full logs and unredacted artifacts out of Git.
- Compare each `*-image-identifier.txt` ID with the corresponding vulnerability report's Metadata.ImageID. Verify the image tags contain the selected SHA, the OS and architecture are expected and results are present. Check scanner version and database UpdatedAt and NextUpdate against scan time. If stale or missing, refresh from a trusted source and rescan all exact images. Record separate high/critical totals, unique CVEs and fixable counts. Include unfixed entries and package changes since Stage 7.
- A hosted runner's local image ID alone cannot reproduce an image. For promotion retain approved images by immutable registry digest or controlled image archive with checksums. If any image must be rebuilt, repeat the scans and runtime checks on that build. Require explicit authorization before publishing images externally.

### 8B. Runtime and data integrity

- On disposable empty storage, start the scanned stack with `--no-build --pull never`. Check initialization, role privileges, successful one-shot migrations and a single expected Alembic head. Confirm API, database and web health, unprivileged users, dropped capabilities, no-new-privileges and read-only API/web filesystems. Check API health through Nginx. Verify HTTP and HTTPS header behavior, invalid-host handling and allowed request methods using the repository smoke checks.
- Restart the same isolated project without deleting volumes. Verify a synthetic record persists, migrations are idempotent, and no extra users or databases appear. Rehearse a sanitized restore separately. Verify database ownership and permissions before startup. Stop on ownership mismatch, unexpected initialization, schema divergence, missing records, failed backups or precision loss.
- Verify the production PostgreSQL driver, scheduled backup, restore and export paths under runtime permissions. Confirm the PostgreSQL-only build has no SQLite dependency. Run the SQLite-backed local suite separately so local compatibility stays covered.
- Deliver a sanitized Stage 8 report with commit, run URL, image IDs/digests, timestamps, test outcomes, findings table, unresolved owners and go/hold recommendation. Stop for approval before staging.

## Stage 9 — Staging rehearsal and IT submission

1. Obtain authorization and a separate staging environment. Match the approved proxy, origins, secure cookies, workers, quotas and storage permissions. Verify certificate chain, forwarding headers, health checks and public hostnames. Confirm no database port is exposed. Verify login, refresh, sign-out, session expiry and authorization behavior with synthetic users in separate workspaces.
2. Use a sanitized restore and verify record counts, balances, history and reconciliation before and after migration. Apply the Stage 6D numeric preflight and compare the four unplanned totals with source-rate snapshots. Stop on any unexpected rounding or historical changes.
3. Recheck operational workflows with authorized fixtures. Cover PH/MH/ST counts and aggregated costs, completion activity progress, approved plan/SOW day and budget adjustments, retained historic rates, Brine and mud reconciliation, completed-well forecast suppression, final-review editing limits, reopening permissions and backdated exports. Check reports, downloads, sharing and audit events. Confirm mixed activity hours stay within 24 hours per date and convert using hours divided by 24.
4. Rehearse recovery on a separate copy and document recovery time. Submit a sanitized traceability matrix for the original IT findings with pass/fail evidence and a dated disposition for each residual issue. Keep external submission under owner control. Require written IT sign-off and release-owner approval before Stage 10.

## Stage 10 — Controlled rollout and rollback

- Planning only until the owner authorizes the production maintenance window. Record current project name, volume identities, image IDs and digests, configuration paths, rollback operator and stop conditions. Verify available space, a restorable backup, a write freeze and the previously rehearsed recovery plan.
- Promote only verified immutable images. Retain project name, ports and volumes. Confirm database identity, version, migration head, API readiness, proxy behavior, audit continuity, worker and backup status, and a small approved read-only business sample before enabling writes. Monitor errors, latency, restarts and storage through the agreed observation window.
- On a failed check, stop promotion, keep writes paused and notify the owner. Restore prior image/configuration selections only if schema compatibility is confirmed. Otherwise follow the approved database recovery procedure. Never remove volumes, silently downgrade schema or overwrite the only recovery copy.
- Close with a release record, approved exceptions and expiry dates, monitoring owner and next advisory review.

## Agent prompt

> Read AGENTS.md, repository memory and this complete plan before editing. Start at the first unverified Stage 7 prerequisite. Report the candidate SHA, evidence available and missing controls. Work through Stage 8 using the existing security workflow and an isolated PostgreSQL 18.6 stack. Fix only demonstrated release blockers. Preserve the base Compose configuration, all ports and data, and the default SQLite-capable build. Keep every scan and test gate enabled. Verify the final images and complete suite on the same candidate. Record exact pass, fail, skipped and blocked outcomes with sanitized evidence in docs/reviews/security-follow-up. Use a dedicated branch and open a reviewable change. Stop after the current approved milestone and ask for approval. Do not deploy, publish images, submit to IT, access production data or accept residual risk on the owner's behalf.

### Stage 8 addendum for the advisory feed outage

Check the [upstream publication status](https://github.com/aquasecurity/trivy-db/issues/731). On a fresh run review the Trivy database and three inventory annotations, plus the three Grype annotations and grype-*.json artifacts. Check Grype DB build time against its 48-hour limit. Compare scanners by package, version and advisory ID, including aliases. Do not sum overlapping counts. Investigate disagreements with the distribution vendor. Require both fresh inventories and passing runtime checks, including when a scanner previously had no fixes available. Record an external block while official feeds remain stale.

### First decision for the next agent

Read the [priority register](STAGE-7-PRIORITY.csv) and [latest decision](STAGE-7-FOLLOWUP.md#decision-required-before-further-remediation) first. The owner requires 18.6. Do not apply the following conditional change without explicit owner approval.

1. If the owner approves a PostgreSQL 18.7 patch, verify the official supported manifest and release notes for every target architecture. Agree whether approval covers the security overlay only or both the base and hardened stacks. Update the corresponding digest pins, PG_VERSION and version assertions in containers/postgres/Dockerfile, the overlay tag, all workflow references, smoke checks and active deployment documentation together. Search for old references including scripts. Preserve historical evidence. Keep PGDATA, existing volumes, ports and roles unchanged. Disallow implicit latest tags.
2. Rehearse from a disposable 18.6 restore with representative data. Check extensions, ownership, backups, migrations, comparisons of counts and financial totals, restart, rollback and restore. Confirm the running server version over SQL. Require a fresh scan showing all 38 package matches resolved. Do not extrapolate from a version string.
3. For the API review Debian support and upstream fixes for glibc and perl. Compare a supported clean candidate only with dependency locks, Python compatibility, exports, backups, PostgreSQL connectivity and full regressions verified. Validate remaining high matches in all images. Escalate unapplied vendor fixes or exceptions to IT with expiry and ownership. Keep Trivy freshness mandatory. If 18.6 remains required, keep the release blocked and document the constraint.
