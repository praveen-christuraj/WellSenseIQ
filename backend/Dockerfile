FROM python:3.15.2-slim-bookworm@sha256:498829c717b1e59fc42f0e7865eafe4e04ca0f70a3769d4ae70ba218df54507c AS application

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
# Apply Debian security fixes while retaining the pinned Bookworm runtime.
RUN --mount=type=secret,id=proxy_ca,mode=0444 \
    set -eu; \
    if [ -f /run/secrets/proxy_ca ]; then \
        echo 'Acquire::https::CaInfo "/run/secrets/proxy_ca";' > /etc/apt/apt.conf.d/99build-ca; \
    fi; \
    sed -i 's|http://deb.debian.org|https://deb.debian.org|g' /etc/apt/sources.list.d/debian.sources; \
    apt-get update --error-on=any; \
    DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends; \
    rm -rf /var/lib/apt/lists/* /etc/apt/apt.conf.d/99build-ca; \
    groupadd --system app && useradd --system --gid app --home-dir /app --shell /usr/sbin/nologin app \
    && mkdir -p /app/backups && chown app:app /app/backups
COPY requirements.txt ./
# Optional corporate CA is mounted for this step only, never copied into layers.
RUN --mount=type=secret,id=proxy_ca \
    if [ -f /run/secrets/proxy_ca ]; then export PIP_CERT=/run/secrets/proxy_ca; fi; \
    pip install --require-hashes -r requirements.txt \
    && pip check \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python*/ensurepip

# Root-owned application code remains read-only to the runtime account.
USER app
# The context allowlist contains only the lock, application and Alembic files.
COPY --chmod=0755 . ./
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)"
# Hosted Docker deployments use the same reviewed migration/credential-removal
# wrapper as Render's former Python runtime. Compose overrides this entrypoint
# for its separate migration and already-migrated API services.
ENTRYPOINT ["/app/start-hosted.sh"]

# The hardened Compose profile always uses PostgreSQL for API and migrations.
# Refuse package removal if a future base adds another reverse dependency.
FROM application AS postgres-runtime
USER root
RUN set -eu; \
    dpkg --purge libsqlite3-0; \
    rm /usr/local/lib/python*/lib-dynload/_sqlite3.*.so; \
    python -c "import importlib.util, psycopg, zlib; assert importlib.util.find_spec('_sqlite3') is None"
USER app

# Preserve SQLite support for local and existing hosted builds.
FROM application AS default-runtime
