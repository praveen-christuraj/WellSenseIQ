# Stage 3 container verification

The application baseline was `d1ce2b7`. No Compose service, port, database image, volume or application dependency changed in this stage. Hold release until the final web image has been built and scanned and IT has reviewed the open findings.

## API

The pinned Python 3.15.2 Bookworm build applied 18 Debian upgrades through signed repositories over HTTPS. The build checks the hashed Python requirements and their dependencies before removing pip and its bundled installer from the runtime. Rebuild the image for package changes. Use a clean build to refresh the OS package layer when the base digest has not changed.

The final local Linux amd64 image had zero high or critical findings with a listed fix in Trivy 0.69.3. The previous audit image had 24, including the pypdf finding addressed in Stage 2. The full scan still reported 20 high and two critical package findings without a listed fix. The CI setting that excludes unfixed findings is unchanged.

| Critical advisory | Installed Debian package | Review status |
|---|---|---|
| CVE-2025-7458 | libsqlite3-0 3.40.1-2+deb12u2 | Scanner marks it affected. The Python runtime includes SQLite. PostgreSQL deployment alone does not establish non-applicability. Track Debian updates and assess any SQLite use before release. |
| CVE-2023-45853 | zlib1g 1:1.2.13.dfsg-1+deb12u1 | Scanner reports will_not_fix. The finding concerns MiniZip. The separate libminizip1 package was absent. Confirm the applicable component with IT before disposition. |

## Web

The refreshed Nginx 1.31 Alpine 3.24 digest reduced the previous 19 high package findings to nine in busybox, busybox-binsh and ssl_client before package upgrades. The committed build requires a successful Alpine package upgrade. The local build network returned HTTP 403 for the signed repository indexes. No TLS or package signature verification was disabled.

The diagnostic build omitted only that upgrade for compatibility testing. Its nine findings are not a scan of the release image. No diagnostic override was committed.

The isolated Compose rehearsal used the final API and diagnostic web image with the repository initialization script mounted at its Git executable mode. PostgreSQL 18.6 reached e28a3bf7219d. API UID 999 and web UID 101 were preserved. Nginx configuration passed, and both /api/health and / returned HTTP 200. The disposable stack was removed.

## Remaining verification

On a build runner with access to the official Debian and Alpine repositories, run the following from the repository root. Use the existing BuildKit proxy_ca secret if required by the build environment.

```sh
set -eu
docker build --pull --no-cache -t wellcostiq-api:stage3 backend
docker build --pull --no-cache -t wellcostiq-web:stage3 frontend
for image in wellcostiq-api:stage3 wellcostiq-web:stage3; do
    docker image inspect --format '{{.Id}}' "$image"
    trivy image --scanners vuln --severity HIGH,CRITICAL "$image"
    trivy image --scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 "$image"
done
```

Archive both full reports with image IDs and the scanner database timestamp. Repeat the non-root, read-only startup, migration, Nginx and health checks with those exact images and disposable PostgreSQL 18.6 storage. Do not deploy a diagnostic build.
