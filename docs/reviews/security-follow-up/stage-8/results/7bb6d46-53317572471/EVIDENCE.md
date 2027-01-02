# Verification evidence for 7bb6d4650803fa8d0768fc822966c04d1e981051

Local observations began 2027-01-02 15:30 UTC. The isolated Debian 13 x86_64 runner used Python 3.12.16, Node 22.23.4, npm 11.19.1, Docker 29.9.2 and Compose 2.40.3. Hosted jobs used Ubuntu 24.04. All times below are UTC.

## A1 Candidate and profile

The checkout was clean at branch creation. Against 1b0d57a117efc819142ebb5d29c8653a7f355809, git diff counted 233 insertions in RELEASE-HANDOFF.md and five Stage 8 instructions/templates. No source, test, workflow, lock, Android, migration, Dockerfile or Compose delta. [Candidate run](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53317572471) was a main push, attempt 1. No evidence commit is in that run.

Both profiles rendered with disposable distinct admin, migration, runtime and signing values outside Git. Only web publishes 127.0.0.1 port 8080. All four services use backend_net and only web adds edge_net. Database and API have health checks. Migration runs to completion. Paths remain /var/lib/postgresql, /docker-entrypoint-initdb.d/10-roles.sh and /app/backups. The Debian base API and migrate use backend/Dockerfile. Base db uses postgres:18.6-alpine3.24 at sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b. CI overlay selects backend/Dockerfile.postgres target postgres-runtime with one shared API tag, db release as postgres without added capabilities, and web retains NGINX_SERVER_NAMES with an Alpine mirror argument. The deployment owner has yet to select a profile. No clearance transfers to Debian or hosted variants.

## B1 Run and tests

| Job | Attempt 1 result | Steps other than success |
|---|---|---|
| [secret-scan](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53317572471/job/165118565858) | success | None |
| [frontend](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53317572471/job/165118566161) | success | None |
| [backend](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53317572471/job/165118566180) | success | None |
| [containers](https://github.com/praveen-christuraj/WellSenseIQ/actions/runs/53317572471/job/165118655998) | failure | Cross-check local images with an independent Grype database (failure), Require current Trivy evidence before release (failure) |

The hosted backend count annotation reports 778 tests, two skipped, zero errors and zero failures. Stage 6E initially recorded 766 passes, one failure, nine setup errors and two skips. Its corrected group and PostgreSQL runs covered 778. Baseline run 53303229657 had 776 passes and two skips, identical to this push.

Local backend command was python -m pytest -q -rs with JUnit XML from backend. Compare CASES.csv using the repository-relative module beneath backend and function. Parameterized variants are numbered by sorted original ID within function per STAGE-6E.md. All 778 match, including the SQLite occurrence downgrade. N/A records the two SQLite skips only. The PG rows exercise both plus seven reruns. Operations used unittest discovery under backend/checks, 20 of 20 passed as in Stage 6E. No reruns added to unique coverage. Fixtures and named assertions are in the identified source functions. A fixture-defined role refers to the test's own login or actor setup.

## B2 Disposable PostgreSQL

SHOW server_version returned 18.6 on the base digest in A1. The first migration selection had three passes and one settings failure because the local test process lacked a signing key. The first application selection passed five. Repeated on two new databases with an ephemeral key and all three URL settings pointing only to the active fixture. In test_schema_migration_r311.py the non-SQLite selection passed four with one deselected. Grid concurrency, owner grants and unplanned precision passed five. The grid committed one revision and the grants test exercised populated workspaces. The earlier configuration failure is excluded from final counts. No application fix was needed.

## B3 Supply chain and frontend

The history scan job used full history. Local checkout is shallow. Hosted artifact downloads returned Forbidden after redirect, including a retry after completion. The hashes below are GitHub metadata, not independently computed archive checksums. CI owner should obtain raw files before expiry, verify hashes and preserve a restricted copy. No secrets, signed locations, rendered environment, raw databases or full logs belong in this directory.

| Artifact | ID | GitHub SHA-256 | Expires UTC |
|---|---|---|---|
| npm-audit-report | 18474460127 | sha256:cc5dd71b85e156e17ce819a25fccd459cffb5789e809cc45bcd069c175600b07 | 2027-01-16T15:28:31Z |
| container-identifiers | 18474250731 | sha256:f0fb2c6a4ffa40e64d8a2f8735b4456417a751d86b6922db23deeda1e2e51484 | 2027-01-16T15:33:01Z |
| gitleaks-results.sarif | 18474150846 | sha256:ee9034e9737d9eac42e90876480bbb05c497c16e63ed134fc4cdf5f203b145bf | 2027-04-02T15:28:10Z |
| python-security-reports | 18473946090 | sha256:9fbd09e65d4e01f0f020f6843321183257644f383ff86b73b691e4d18309f3d6 | 2027-01-16T15:29:18Z |

Local hash-locked pip installations succeeded. pip-audit 2.10.1 returned zero known vulnerabilities and zero skips across 40 production, 48 development and 37 tooling packages in separate reports. Bandit 1.9.4 enforced -r backend/app -l with exit 0 and no files skipped. The additional --ignore-nosec inventory counted 134374 lines, no findings and no errors. Executable start-hosted.sh passed sh -n. Alembic reported only b74d2c1e905f.

Frontend npm ci succeeded. npm audit counted 265 dependencies including 135 dev and zero known vulnerabilities. Security checks passed export, import, formula, workbook text, retry identity, offline sign-out, reload and refresh. TypeScript and Vite 7.3.8 built successfully. The prior node:fs/promises externalization in matrixWorkbook.ts and minified chunks over 500 kB remain. Check browser workbook saving and loading performance before rollout. No type failure or demonstrated runtime break from those warnings.

## C1 Access and observation review

app.core.route_inventory matched docs/SECURITY_ROUTE_INVENTORY.json after dropping only source_line. Stage 6F and current both have 849 method/path pairs, seven public, zero violations and no additions or removals. Dependency coverage alone cannot prove authorization. See test_security_workflows, test_report_builder, test_database_browser, test_rbac, test_export_receipts, test_audit and test_assistant_authorization in CASES.csv. Export replay used two workspaces. Changed actor or count returned 409 and repeated valid requests produced one audit event per case. Historical account and read migration ran twice. A separate JSDOM render of ImportDialog showed an ordinary CSV cell and masked the sensitive cell and returned error. The harness needed ShadowRoot and dynamic module resolution before it could load the component and CSV parser. Tests also exercise owner protection, unrelated tenant grants, report visibility and derived AFE figures.

IT-CHECKLIST.csv preserves original parent severity and observation text. A related passing regression with NOT_RUN means the full stated acceptance condition lacks a direct test. BLOCKED needs external evidence, representative data or infrastructure. Live published edits and draft filtering are intentional. Do not change that behavior to close an observation.

## D1 Image provenance and scanner comparison

CI built without cache. Tags are wellcostiq-api:ci-SHA, wellcostiq-web:ci-SHA and wellcostiq-postgres:18.6-ci-SHA with SHA replaced by the full candidate. Workflow inspection shows tag checks before Trivy, startup without pulling or rebuilding, and Grype using the recorded IDs. The inventory annotations supplied these IDs and scan times. No independent registry digest, raw Grype metadata, platform confirmation or byte-for-byte verifier replay was available. The repository verifier failed in CI. Local replay requires the missing container-identifiers directory.

| Image | Inventory ID | Trivy scan UTC | Grype high before → now | Fix listed now |
|---|---|---|---|---|
| api | sha256:99edf4d57f695d6253ef2d7ca4d8560ac474c21b09479dc9fce06539424c4863 | 2027-01-02T15:30:37.572243+00:00 | 5 → 5 | 0 |
| web | sha256:8f8cde4acd22d9aaa28ccd51cbb4c515b095878b26a848707c6ce8d1dd31cdbe | 2027-01-02T15:30:38.477302+00:00 | 20 → 20 | 0 |
| postgres | sha256:6bd4036b9d106b3efb24e7e035961b754f0413da29b14b441a041fca62bc1f4b | 2027-01-02T15:30:42.535165+00:00 | 43 → 43 | 38 |

Trivy 0.69.3 reported zero high and critical per image as before. Every scan followed NextUpdate 2027-01-01 07:08:14, with UpdatedAt 2026-12-31 07:08:14. Both GHCR and Docker Hub independently reproduced that expired timestamp locally. [Upstream issue 731](https://github.com/aquasecurity/trivy-db/issues/731) was open. Treat all three diagnostic results as blocked and the enforced freshness check as failed.

Grype 0.124.0 used a database built 2027-01-02 06:18:27, under 48 hours at the hosted job. Exact Grype scan instants and database checksum remain unavailable. The pinned binary SHA-256 was independently checked locally for both scanners. Grype database listing access at grype.anchore.io returned Forbidden twice. Hosted critical count remained zero for every image. The 38 PostgreSQL advisory IDs exactly match STAGE-7-PRIORITY.csv with fixes listed for 18.7. The active 18.6 freeze precludes those changes. Review [vendor security notices](https://www.postgresql.org/support/security/) with IT. The five API, twenty web and five other database highs lack package details in annotations. Three aggregate placeholders preserve counts without inventing identities. Four older Debian critical entries remain comparison obligations only. Require exact package locations, aliases, image platform, fix state and vendor disposition before closure. Do not add scanners together. Review date records this assessment. All decisions are due before staging.

## E1 Runtime

CI passed clean build, startup, PostgreSQL binary 18.6 as non-root postgres with zero effective capabilities, non-root API and web, no SQLite module in API, Nginx validation and health routing. HTTP checks included invalid host, TRACE, login method and absence of HTTPS-only headers. Dedicated HTTPS-origin build passed HSTS and CSP. Exact API UID/GID 999, release DB privileges, read-only filesystems and backup mount access need runtime inspection.

On a fresh local base database scripts/postgres-init-roles.sh created distinct roles. The migrator applied the full chain. Both roles lacked superuser, createdb and createrole. Only the migrator could create in public. The application role had SELECT and INSERT on organizations. Using that role on the migrated database, a separate synthetic fixture seeded two tenants following test_backup.py. Direct calls to test_workspace_backup_writes_a_readable_archive and test_restore_round_trip_brings_back_deleted_rows_and_removes_later_ones passed. The archive downloaded as gzip with audit entries. The reviewer validated the restore, wrong confirmation returned 422, correct execution restored the original vendor and removed its later replacement. Safety backup and restore audit assertions passed. These are supplemental probes, outside the nine-case count. External TLS and proxy checks remain Stage 9.

Separate local project s87bb6d46 used an isolated tag and the unchanged overlay. All three clean builds failed at official Alpine index HTTP 403 on cdn.alpinelinux.org or dl-cdn.alpinelinux.org. Retry also failed. No release images were created to scan or start. Platform must restore authenticated artifact access and approved vendor connectivity, rebuild, record new IDs, scan both inventories and repeat smoke and restart checks.

## E2 Recovery and precision

A separate PostgreSQL 18.6 base container received a custom-format pg_dump of migration2. Dump took 2 seconds and pg_restore took 10 seconds. Compared counts and ordered row digests across 224 public tables including 43 rows in 20 populated tables. Restore and subsequent database restart matched exactly at b74d2c1e905f. This detects fixture drift, not backup authenticity. The fixture contained one workspace and AFE with SOW records. It lacked the full approval, first-read and audit chain. The application tests separately cover restore ownership, checksums, preservation, round trips and independent reviewers.

A second synthetic database used the legacy migration fixture, parent a8413f2bd970, one sheet and one unplanned section. Restored a separate copy and ran the Stage 6D preflight, all four conflicts zero. Upgrade and replay to b74d2c1e905f preserved USD 123.456 services plus 0.001 consumables as total 123.457 exactly once and endpoints 0.000 to 1234.567 metres. SQL verified all four target columns at precision 28 scale 3. test_migration_preserves_unplanned_values_and_matches_models separately refused excess precision without changing values. Still require release-image backup and export, complete historical reconciliation, full stack restart and recovery exercise using actual release images.


## F1 Business comparisons

Synthetic fixtures reviewed on 2027-01-02 UTC. Use the exact test function in CASES.csv for input dates and fixture-specific scope. Monetary values use decimal arithmetic. The additional checks below ran outside repository tests. Component evidence leaves six end-to-end reviews open.

| Scenario | Input and expected | Observed scope and remaining check |
|---|---|---|
| Paths | One well with distinct PH, MH and ST funding | test_a24_late_mh_is_added_once_and_never_extends_the_original_plan and test_a25_sidetrack_gates_and_unplanned_origin_for_life cover branch creation. Managed worksheet A09/A10 rejects borrowing another AFE with 409. Reconcile all path / section counts against a continuous history including MH alone. |
| Revision | PA-01 drilling, 10 to 8 days at 100 per day, delta −200 | test_plan_financial_impact compares draft preview, approved impact and foreign workspace 404. No default draft impact. Check all historical rendered report versions after approval. |
| Time and distance | 600/600/240 minutes, one day at three decimals. 1500 minutes invalid. 100 ft × 0.3048 | Extra domain fixture returned 0.417 + 0.417 + 0.166 = 1.000, rejected a 60-minute excess, converted 30.480 m. Draft toggle excluded rejected reports. Slow progress checks passed in standalone suite. Cross-export parity pending. |
| Rates | One USD well and AFE, quantity 2 daily on October 10–15 2026. Change 10 to 12 effective October 1 after saving day five | Extra API fixture read back five amounts of 20.000 and one of 24.000, sum 124.000. Existing stale preview case requires 409. Supplemental A36–A41 and A37 cover post-lock masters. Check screen-by-screen section totals. |
| Completion | Quantity weighting, verified cutoff, no drilling ROP and BRINE setting without base charge | test_completion_quantity_weighting_and_verified_cutoff and test_completion_brine_setting_round_trips_without_a_base_rate cover calculation and zero rate. Verify WBM parity, bore count and first-page clipping visually. |
| Lifecycle | State transitions, forecast suppression and reopening by capability | test_forecast_states_follow_the_scope_ladder_and_recurring_basis, test_forward_moves_need_update_and_rollbacks_need_the_rollback_permission and test_completion_review_requires_explicit_tangible_acknowledgement cover separate rules. Combine late booking and backdated import/export across all roles. |

## G1 Evidence custody

Restricted local records below were generated in the private temporary directory /tmp/e8, separate from the checkout. They are ephemeral with no durable retention guarantee. Only sanitized results and SHA-256 fingerprints are committed. Hosted artifact deadlines above govern retrieval. No scanner approval, residual acceptance or Stage 9 authorization is implied.

| ID | Record | SHA-256 |
|---|---|---|
| A1 | base | 94a813549de99b78c194970bee289e8eaa6d2ac2eb881da2b68825ac57b2af01 |
| A1 | overlay | bf29db031b7f378483660c2bc1c81d9dfd411bcd88704bb2ca670d663d51f7a9 |
| A1 | run | d28a1f9cf3ce7a3ea44fea28f42a2826e5555b6e17bad6eb37c07f30b5459b46 |
| B1 | runjobs | 022e95c463730ce05fcb672b27f3bb55296985933c88a2c949363960f5b3a1a5 |
| B1 | backend.annotations | 9331ab51968843f6a4ab5611e7697f772316b15dc4d4da28dc9a2fa99f755f81 |
| B1 | ids | 78e14b0766453ecc5970c54a46f4e4a571ae7dbe5948dd297ae59eff175e0c23 |
| B1 | ops | bbfa0aeff05bd5007dd8246cb8025e04844591afccf9d1738ea6a0e76b40e77f |
| B1 | tests | 16944cceffea86e427dae10b11a007de52e364bb53ac2bfd018a63a14806bb14 |
| B1 | backend.xml | c1fb895d5c9680fa6dd01cea6b99742feea2f5e085b6fb693a04a49770cdf352 |
| B2 | version | 1906cb6b7aa7ebc212ff5a389e94050ede78918916ca74bc662f38222132e82c |
| B2 | migration2.xml | babf689a59ba1110efaa4ac895713eadfd0b80a10cdb10966e7ec244ab81bf39 |
| B2 | application2.xml | 87d1839f5f1d6aecfbff8732e753843b778e045fb2efb763b29aec01a7237ad2 |
| B3 | runartifacts | d99dcf38d8c1684f897ed39f2529d9f2fb9f42395a4ae4e8c2e55e4cde87d800 |
| B3 | bandit | 8568fe663586afd95060845810e6fa4e52ca0f1d4a1b6756405f3392d3cfc4b6 |
| B3 | all.json | f0295c7a431b235cb15c6fdecabf379b1487c270c0e5882c4b6fe8e5261d979a |
| B3 | audit.json | c6317294f417fbd97b274fafc753c0f4d0f6f1a1dbfe14a035ce84f55d89b231 |
| B3 | audit-dev.json | 571a7dbb735598030b5dd0b13904e6cedf9667033e7cdc0687f70faed5562d8d |
| B3 | audit-tools.json | e3f47a298486452338eabcda19dbbd9c04ab322fb2624876f0d5202fb990a83b |
| B3 | npm.json | 2db0bbe2de3ee624677bb59e1d12fa6728f14cc21a8afef30fde4e01b4c698cf |
| B3 | ci | 2e4f8df6d57f0278ed98e052fa7ae6d830cd41fab514d033ac39df25a6c9810c |
| B3 | security | 22f50f0edcff652ba8c0b0fadf020fe6193997fd0945a70db95efd2986d3739f |
| B3 | build | 686ff13fe1f2fda5c5cec766ed5b5a3347228aa7379d4ed553e67ec5ab2a0cfd |
| C1 | routes.json | c20cd8fe4e5175e72115acd523145fed3692e7a1f806d7f52672f25d10fdc75c |
| C1 | masklog3 | 83a3eea0b7961e4cf1ec09d42c1f1250626483badf3ebe81e5c1d5260ef833a3 |
| D1 | containers.annotations | df6f3dd20bf7c5d8d5e8dc7f5dffbbd60a52336716e457892b935a160cd0d53d |
| D1 | trivy-database.json | 2637388d58954668c26fc11f28205ac339ba5b58ae420cbf51715a5019f27d47 |
| D1 | trivy.tar.gz | 1816b632dfe529869c740c0913e36bd1629cb7688bd5634f4a858c1d57c88b75 |
| D1 | grype.tar.gz | eac3d7bfde660dcf286c32da3e470e1dd957fe5fe31bf4b32967587b35fb28fe |
| D1 | grype-retry | dba5d29362a010d376c6efea26f97529b43c52bf157a240689615285470b6d37 |
| E1 | docker.rc | 36d4506d900e3949a42ddc0b86419f15db2c600f25a178585976189f538cab00 |
| E1 | build-api | 6842d9d65d12cce523db5361c8ccd7a3b7e2944bcfff0f34da9f382e6eaf1771 |
| E1 | build-db | 92da6832fb2665e358e69b80081f19cf3e1b85d4592a2dea883a2194b573d994 |
| E1 | build-web | 7d8c234b99747aff9b44898908cf21d8b08bc6a81f69b2ae11b5a17c026bd153 |
| E1 | rebuild | 5f755fe07d813f95bdc61c8a91a7cee7fe4b87434c62deb605a7c3aeb46a7780 |
| E1 | rolecheck | 5d3dc18aca49adc2c8bc087a61e170d48b9eab58ca3451cd9789348acad370ee |
| E2 | restored | 4ba993e13327085af1afbabef5ebff72ceb2785c8d3a71afe05265ca2123938a |
| E2 | source.rows | 425ac305f8d5ac23732832fad010012499795491c9f4e433f169b4c83ecf014f |
| E2 | restore.rows | 425ac305f8d5ac23732832fad010012499795491c9f4e433f169b4c83ecf014f |
| E2 | restart.rows | 425ac305f8d5ac23732832fad010012499795491c9f4e433f169b4c83ecf014f |
| E2 | preflight | bc3b06af29c48f7c3891e9d64290116011b2cd9b56fef1ea6e14040652159401 |
| E2 | precisionlog | 1a66a2d635b971d7604410acf0450292e624ce381fdc8052bf98c5d4bd9deb6d |
| E2 | probe-log | d6a9250123e93ddb2292763dd25ac7ec26ddfb1029cf7eecf2a69ba8ed06a298 |
| F1 | extra | 17283c384bddd1951cabc88941f9f960da2321b683a3579e6e50d7c70dfb3cdc |
| G1 | CASES.csv | 9588c2256b4f322d4d853e6d33d342c8f23728c15cd15ad77583f07a09eda10a |
| G1 | FINDINGS.csv | b1d1bc71a6a0928648376b24c643958330c9364494e703c13d04b6aabe83ee85 |
| G1 | GATES.csv | ac7e87a399fd0095343ae888850b64aaf230fd1c441dbad73c03d10b80842df8 |
| G1 | IT-CHECKLIST.csv | 658e09c9cba38b1834ac250a9540a276ca661c47f8563e2b697f4ab7770304d9 |
