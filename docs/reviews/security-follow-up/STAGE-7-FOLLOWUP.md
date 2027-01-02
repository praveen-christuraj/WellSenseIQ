# Stage 7 follow-up — PostgreSQL-only runtime and release evidence

**VM rollout remains on hold.** See [remaining stages and agent prompt](RELEASE-HANDOFF.md). No production deployment, schema change, port change or PostgreSQL upgrade was performed.

## Implementation

Commit [1955348](https://github.com/praveen-christuraj/WellSenseIQ/commit/1955348b06ce0f07c2e204c7ccc59cfc0f053dfc) adds the optional `postgres-runtime` API target selected by both API and migrate in the security overlay. It removes libsqlite3-0 using dpkg dependency checks and removes the Python SQLite extension. The final user is app. Keep using the default build for SQLite. Both builds retain PostgreSQL and compression support. Existing deployments need an explicit overlay selection to adopt this change.

Container checks can run while backend and frontend tests run. The full workflow still requires every job. The inventory check matches image IDs and stores the Trivy advisory database metadata with the three reports. The follow-up verifier rejects missing OS results, mismatched IDs and scan times outside the database validity period. It emits sanitized counts and IDs in GitHub check annotations. A local fixture check accepted current matching evidence and rejected stale and mismatched evidence.

## Local comparison

A derivative of the existing Stage 6F API image with the PostgreSQL-only build instructions yielded image ID `sha256:0f663e02544caf26162525eec4da690bb51a5efb6f676ffd3cd5257bdace8863`. Trivy 0.69.3 downloaded the same expired December 31 snapshot on January 2. This comparison measures the packaging change on a consistent snapshot. Use hosted scans for release review.

| Scope | High | Critical | Basis |
| --- | ---: | ---: | --- |
| Earlier API | 20 | 2 | Stage 7 baseline |
| PostgreSQL-only API derivative | 12 | 1 | Eight high and one critical SQLite matches removed |
| Earlier PostgreSQL | 70 | 1 | Stage 7 baseline |
| Intermediate PostgreSQL | 41 | 0 | Prior local verification before Alpine updates |

The disposable database retained the prior migration head. The migration image completed, API ran under UID 999 and returned HTTP 200 on /api/health. Local checks confirmed psycopg and zlib imports and absence of the SQLite extension. The isolated stack was stopped. The earlier disk limitation was resolved by reclaiming old build cache. Local Alpine downloads still returned 403.

The remaining local critical match CVE-2023-45853 concerns MiniZip. The installed zlib1g package contained libz, no MiniZip package was listed and no MiniZip-named files were found under /usr or /app. This inventory cannot exclude embedded copies. Keep the finding visible. Review [Debian's advisory](https://security-tracker.debian.org/tracker/CVE-2023-45853), component provenance and actual release contents with IT. The other 12 local high matches had no listed fix. No finding was waived.

## Hosted path

[Hosted run 53300004338](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53300004338) for 1955348 succeeded on all three image builds, inventory identity checks, fixable HIGH/CRITICAL scans, stack startup, non-root runtime checks, API entrypoint, Nginx configuration, HTTP controls, HTTPS header checks, artifact upload and stack shutdown. This resolves the local Alpine download obstacle for the hosted build. The frontend and secret jobs passed. The full backend suite was running when these results were recorded.

Artifact downloads from this environment returned 403. Use the subsequent run's container check annotations for counts, timestamps and IDs. Download the full artifact on an authorized runner and run `python3 /path/to/repo/scripts/verify-container-reports.py` from its extracted directory. Match the workflow SHA to every report tag before using the results. Keep each scan associated with its own build. An advisory with no available vendor fix can remain present after the CI gate passes.

## Hosted counts and external blocker

[Run 53300422670](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53300422670) on eb1bbfd rebuilt the three images. Check annotations verified these high/critical results using the expired Trivy snapshot. No listed fix remained among those matches.

| Image | High | Critical | Image ID (sha256) |
| --- | ---: | ---: | --- |
| API | 12 | 1 | 7b2fa4471e685bfc61edcfb2f8d550b6987d3102f9678bb0ce8b0bb3a24fc86e |
| Web | 0 | 0 | bf95c6b13cf09988beed362c6a261435a1fb03f1fc6028ae3699e6696824238d |
| PostgreSQL | 0 | 0 | 01df3235b9b24888bcc81e9ebe305f4a0eedcb9fec0816c27ee0e845433aabfc |

The freshness check blocked release on January 2. Both GHCR and Docker Hub served the same December 31 database layer with a January 1 refresh deadline. Track [upstream issue 731](https://github.com/aquasecurity/trivy-db/issues/731). Rerun the entire workflow on the release SHA when the publisher restores updates. Do not edit timestamps or waive stale results. The check now runs at the end so runtime evidence can still be collected. An independent Grype check uses a checksum-pinned scanner with its own age validation and scans the three local image IDs. Its findings are separate evidence. Both scanners must pass.

## Independent cross-check

[Run 53300870094](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53300870094) on 9e9cce6 passed hosted builds, all three Trivy fixable gates, runtime checks and HTTPS checks. It failed both Grype and the Trivy freshness gate. Grype's database was built January 2 at 06:18 UTC.

| Grype image | High | Critical | With a listed fix |
| --- | ---: | ---: | ---: |
| API | 39 | 4 | 0 |
| Web | 20 | 0 | 0 |
| PostgreSQL | 43 | 0 | 38 |

Do not combine these values with Trivy. Resolve the PostgreSQL package matches before sign-off. A different package catalog, distribution advisory status and component detection can produce different results. Review individual matches. The follow-up workflow includes package/version details for critical and fixable high findings in its annotations.

## Decision required before further remediation

[Run 53301583472](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53301583472) on 373bc9c reproduced the counts. [Priority register](STAGE-7-PRIORITY.csv) covers all 38 fixable high and four critical Grype package matches from job annotations. It excludes other unfixed high matches. Full artifacts require an authorized download outside this restricted network.

Every fixable match identifies postgresql 18.6 and lists 18.7 in the 18 series. No Alpine library upgrade can change this server version. The official postgres:18.7-alpine3.24 manifest resolved to sha256:35e905948140421ac0f2eb620a4c387d3d9de12d20e6654f14917dbd2851e0df during review. No change to the approved database version was made. Review vendor applicability against the PostgreSQL 18.7 release notes. Obtain explicit approval before changing the pin.

The four API critical matches concern three advisory IDs. CVE-2026-5450 appears against libc-bin and libc6. CVE-2026-151128 and CVE-2026-151129 concern perl-base. Grype lists no fix. Retain the separate Trivy zlib review. Avoid removing essential Debian packages or mixing distribution repositories. Require supported updates or documented IT disposition.

## Follow-up verification controls with PostgreSQL held at 18.6

- Only the optional hardened API and migration target changes from Bookworm to the pinned Python 3.15.2 Alpine 3.25 base. The target uses signed package upgrades, hash-verified packages (PyYAML builds from its pinned source on musl), UID/GID 999 and removes the Python SQLite extension and its runtime dependency. Verify on every target architecture. The default hosted/local build retains Debian and SQLite. Do not transfer security results between builds.
- CI downloads the checksum-pinned scanner and isolates its database from previous runs. If GHCR is expired or unreachable, try the official Docker Hub registry. Use one snapshot for all three full scans and enforcement scans. Keep the original metadata unchanged. The final verification rejects expired evidence even when both sources are stale. Both registries independently returned the December 31 snapshot on January 2. Re-run the complete workflow after publication resumes.
- Backend CI allows 60 minutes for the entire job. It runs all standalone checks and the full pytest suite, reporting counts from temporary JUnit XML. No cases were excluded. Distinguish a successful backend job from a failed container gate.
- The database version remains 18.6 by owner decision. The 38 server matches remain a release blocker. Keep reviewing findings against the exact image IDs in the latest run.
