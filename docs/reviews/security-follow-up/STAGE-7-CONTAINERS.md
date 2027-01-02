# Stage 7 container security remediation

**Hold VM rollout.** This change builds on [Stage 6F](STAGE-6F.md) at `7f764052`. The base Compose file still selects the official PostgreSQL image. The hardened database requires the additional `docker-compose.security.yml` file. The web build checks apply to all new builds. Existing containers, database files, ports and Android are unchanged.

## What changed

- The new database image starts from the same pinned PostgreSQL 18.6 Alpine 3.24 digest. It removes the root-only gosu helper from the runtime filesystem and runs the upstream entrypoint as postgres from startup. The overlay drops all capabilities and clears the five bootstrap capabilities in the base file. It preserves the existing volume and init script. The image cannot repair root-owned directories at startup.
- Both final runtimes require signed Alpine 3.24 package upgrades. They reject BusyBox, busybox-binsh or ssl_client below 1.37.0-r35. The database also requires krb5-libs 1.22.4-r0, libcrypto3 and libssl3 3.5.10-r0, libxml2 2.13.9-r5 and libxslt 1.1.43-r4 or newer. These minimums cover the [earlier Alpine findings](STAGE-6F-IMAGE-FINDINGS.csv). New advisories still require fresh scans.
- The security workflow builds API, web and database without cache. The migration service uses the same API tag. CI records image identifiers and full Trivy vulnerability inventories including unfixed findings in the container-identifiers artifact for 14 days. Fixable HIGH or CRITICAL findings block startup. Runtime checks include database identity, version, absence of gosu and zero effective capabilities. CI starts local images with pulls and builds disabled.

## Measured evidence

Trivy 0.69.3, Linux amd64, 2027-01-02 UTC. Counts represent package/advisory matches. The downloaded database was updated December 31 at 07:08 UTC and had passed its January 1 refresh time. These comparisons use the same advisory snapshot and cannot clear a release.

| Image | High | Critical | Interpretation |
| --- | ---: | ---: | --- |
| Original PostgreSQL 18.6 | 70 | 1 | Reproduced the baseline |
| Intermediate database without gosu | 41 | 0 | 29 high and one critical match removed, including CVE-2025-68121. All 41 remaining matches have Alpine fixes |
| Existing Stage 6F API | 20 | 2 | Rechecked unchanged image. No fixes listed in this snapshot |
| Stage 6F diagnostic web | 9 | 0 | Historical comparison only |
| Final database and web | Unknown | Unknown | Both package upgrade steps failed on HTTP 403 for main and community, including retries |

The intermediate image ID was `sha256:4c619afe537c8139d30d9712ab9b59834c9f6b778ad6bac3c52dce7d837dc7fc`. Never deploy intermediate or diagnostic images.

- A disposable fresh volume initialized successfully with UID/GID 70, zero effective capabilities and non-superuser application and migration roles. The probe rejected the older BusyBox package. The migration container ran out of local disk during creation. Local Alembic then connected as the migration role over a temporary loopback-only mapping, upgraded the disposable database and read back head `b74d2c1e905f` after restart. The test stack was taken down. This does not verify an existing VM volume or the final migration container.
- Compose 2.40.3 rendered identical service ports, networks, volumes, health checks and environment values with and without the security overlay. CI YAML and shell syntax were checked locally. Hosted workflow execution remains pending.
- Backend security selection passed 101 tests on SQLite. Frontend security checks passed for export/import, retries and sessions. The frontend production build passed with Vite warnings about browser externalization of node:fs/promises and large chunks.

## Release checks and rollback

1. Use a clean isolated runner with BuildKit, Compose supporting `!reset` and enough disk. Supply disposable credentials via a restricted environment file outside the checkout. Use the default official Alpine CDN or set the repository variable `ALPINE_MIRROR` to an IT-approved HTTPS Alpine root without credentials or a trailing slash. The build appends the version and repository paths. Preserve TLS and APK signature verification. If indexes remain inaccessible, stop.
2. Run the security workflow on the release commit. For a manual staging build with an isolated project and a unique APP_IMAGE_TAG in the environment file, use the following command.

   ```sh
   docker compose -p stage7-review --env-file "$STAGING_ENV" \
     -f docker-compose.yml -f docker-compose.security.yml \
     build --pull --no-cache api web db
   ```

3. Verify the advisory database is current, review the complete reports for all three images and retain the exact approved image IDs or registry digests. Recheck Debian applicability and obtain IT disposition for the API findings, especially CVE-2025-7458 and CVE-2023-45853. A passing fixable-only gate alone is insufficient.
4. Rehearse startup, migrations, restart, HTTP and HTTPS checks with the exact scanned images on an isolated sanitized restore. Follow [Stage 6D](STAGE-6D-DAILY-COST.md). Verify the postgres account can traverse and write its data directories and read and execute the initialization script. Stop on ownership mismatches. Do not recursively change ownership or create a replacement volume on the VM.
5. Before an approved rollout, verify recoverable backups and record the existing project name, volume identity, Compose files and known-good image IDs. Preserve that project and volume when adding the overlay. Confirm the expected database and history before allowing writes. If startup fails, stop the candidate, revert to the previous Compose selection and known-good images with the same volume. If schema compatibility is uncertain, keep writes paused and follow the rehearsed restore procedure. Never delete volumes during rollback.
