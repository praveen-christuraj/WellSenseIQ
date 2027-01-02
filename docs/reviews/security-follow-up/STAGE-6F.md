# Stage 6F security and deployment verification

**Decision — hold VM rollout.** Application baseline `1679ac33d8e86805018cfef14aa004f933f618fd`. This stage updates CI verification, the route inventory and evidence. No application, image pin, Compose setting, port, migration or VM was changed. Android excluded.

## Verification results

| Control | Local evidence | Boundary |
|---|---|---|
| Backend | 101 security cases passed with 38 warnings. Hosted startup script syntax passed. One migration head, `b74d2c1e905f`. | See [Stage 6E](STAGE-6E.md) for the 778-case integrated inventory and PostgreSQL restore rehearsal. |
| Mounted routes | 849 method/path entries, 842 with authentication dependency and 7 explicitly public. Zero inventory violations. Previous total 819. | Added 30 routes and refreshed 4 existing entries beyond line-number changes. Dependency inspection alone cannot establish tenant or record-level authorization. |
| Python | pip-audit 2.10.1 reported zero known advisories against 40 runtime, 48 development and 39 tooling lock entries. No skipped entries. | Audited fully pinned lists directly with --no-deps and --disable-pip. Counts overlap across lists. |
| Static analysis | Bandit 1.9.4 normal and ignoring suppressions returned zero findings, errors and skipped tests. Gitleaks reported zero matches across 337 commits and the non-mobile tracked snapshot. | Results cover these tools and scope only. |
| Frontend | npm audit reported zero advisories. Clean npm ci, security tests and production build passed. | Warnings remain for install scripts, the Node-only workbook fallback and large chunks. |
| Compose | Configuration validated. The API entrypoint was executable. PostgreSQL 18.6 initialized app and migrator roles without superuser, role creation or database creation privileges. The migration reached head. | Disposable data, temporary database storage and sequential migration. The web image was diagnostic. |
| Runtime | API UID 999 and web UID 101, both read-only with capabilities dropped and no-new-privileges. Both healthy. Nginx configuration passed. Root and API health returned 200, API 0.52.0. | Loopback rehearsal only. The stack was stopped and removed. |
| Web checks | Plain HTTP omitted TLS-only headers. TRACE returned 405, GET on the POST-only login route returned 403 and an invalid host produced no HTTP response. HTTPS-mode origin emitted HSTS and the CSP upgrade directive. | Tested origin responses using diagnostic builds. The external TLS certificate, proxy and live browser session were not tested. |

The CI workflow now checks real response headers instead of searching Nginx configuration text for HTTP syntax. It checks both rejection of TRACE and enforcement of the POST-only login route. Route inventory comparison ignores source-line movement but checks route metadata. The changed checks were exercised locally. Hosted Actions results require separate confirmation.

## Image evidence

[Package-level results](STAGE-6F-IMAGE-FINDINGS.csv) are from Trivy 0.69.3 on Linux amd64. Counts are package/advisory matches. A scanner status of “fixed” indicates a listed remediation upstream. It does not establish installation in this image or applicability at runtime.

| Image | High | Critical | Unique advisories | Matches with a listed fix |
|---|---:|---:|---:|---:|
| API, committed Dockerfile with cached layers | 20 | 2 | 17 | 0 |
| PostgreSQL 18.6 Alpine 3.24, pinned digest | 70 | 1 | 63 | 71 |
| Diagnostic HTTP web only | 9 | 0 | 3 | 9 |
| Release web | Unknown | Unknown | Unknown | Build blocked |

Two downloads on 2027-01-02 UTC produced the same database updated 2026-12-31 07:08 UTC, past its 2027-01-01 refresh time. Both scans agreed. Use a current advisory database for clearance. The API's zero fixable matches satisfy only the configured ignore-unfixed filter. PostgreSQL was checked separately from the workflow's API and web gates.

- API image ID `sha256:68182244ce50a3ac7bcd4f412df7491d49b222d8adf767e4e4bd1fa758147f68`. IT review remains open for CVE-2025-7458 in libsqlite3-0 and CVE-2023-45853 in zlib1g. Check Debian applicability and actual component use.
- PostgreSQL image ID `sha256:38b9ffe2d4c13d7c445b66306be6763dfa6f503689ea0c5b9f84544ccf3ca8e4`. Of 71 matches, 41 concern Alpine packages and 30 concern the bundled gosu binary. Critical CVE-2025-68121 is attributed to its Go standard library. This finding does not establish a PostgreSQL server engine defect. Review a vendor-maintained rebuild compatible with the approved PostgreSQL 18.6 requirement or document a risk decision with IT before release.
- Diagnostic HTTP web ID `sha256:cfe8a0a00c2990e2fa1148d72cae7325bf8cb6ccf2716cd507a0f58e8c8e88ca`. Both release build attempts received HTTP 403 for the official Alpine 3.24 main and community package indexes. A separate diagnostic build hit disk limits. After reclaiming temporary test space, runtime checks used the pinned Nginx base, the locally built frontend and the repository configuration without the unavailable Alpine upgrade. **Never deploy that diagnostic image.** The nine matches have no status as release web findings.

## Gates before deployment

1. Build clean API and web images on a runner with sufficient disk and access to the signed Alpine repositories. Preserve package upgrades and signature verification. Record image digests, refresh the advisory database, rescan the exact API, web and PostgreSQL images and retain full reports. Resolve or document IT dispositions for remaining findings.
2. Require successful hosted checks on the release commit. Repeat startup and HTTP checks with those exact images. Validate the external HTTPS proxy, exact origins, secure cookies, backup storage permissions, worker configuration and browser session/report behavior on staging.
3. Follow the [Stage 6D preflight](STAGE-6D-DAILY-COST.md) against the actual data. Confirm recoverable backup, available space and maintenance window. Rehearse on a sanitized restore. Stop on incompatible precision, missing history or reconciliation differences.
4. Verify workspace-specific sharing, permissions, audit continuity, storage quotas and restore readiness under the [deployment conditions](IMPLEMENTATION-REPORT.md#deployment-conditions-and-rollback). Obtain IT sign-off before changing the VM.
