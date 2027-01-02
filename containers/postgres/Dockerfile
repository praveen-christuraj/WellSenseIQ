# Use the same PG binary, Alpine release, data layout and entrypoint as the base stack.
FROM postgres:18.6-alpine3.24@sha256:9ba53c7d41ea093baf5c1ba635ba5434c4f979880527d49bb7d9237d3193085b AS unprivileged

# Docker starts the server as postgres. The root-only privilege switch is unused.
RUN set -eu; \
    test "$PG_VERSION" = 18.6; \
    test "$(id -u postgres)" -ne 0; \
    rm /usr/local/bin/gosu; \
    test -x /usr/local/bin/docker-entrypoint.sh
USER postgres

FROM unprivileged AS release
USER root
ARG ALPINE_MIRROR=https://dl-cdn.alpinelinux.org/alpine
RUN --mount=type=secret,id=proxy_ca \
    set -eu; \
    if [ -f /run/secrets/proxy_ca ]; then export SSL_CERT_FILE=/run/secrets/proxy_ca; fi; \
    case "$ALPINE_MIRROR" in *[!a-zA-Z0-9./:_-]*) exit 1;; esac; \
    echo "$ALPINE_MIRROR" | grep -Eq '^https://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._-]+)*$'; \
    printf '%s/v3.24/main\n%s/v3.24/community\n' "$ALPINE_MIRROR" "$ALPINE_MIRROR" > /tmp/alpine-repos; \
    apk --repositories-file /tmp/alpine-repos upgrade --no-cache; \
    rm /tmp/alpine-repos; \
    for dependency in 'busybox>=1.37.0-r35' 'busybox-binsh>=1.37.0-r35' 'ssl_client>=1.37.0-r35' \
        'krb5-libs>=1.22.4-r0' 'libcrypto3>=3.5.10-r0' 'libssl3>=3.5.10-r0' \
        'libxml2>=2.13.9-r5' 'libxslt>=1.1.43-r4'; do \
        apk --no-network info -e "$dependency" >/dev/null || { echo "Missing security update $dependency" >&2; exit 1; }; \
    done; \
    test "$(postgres --version)" = 'postgres (PostgreSQL) 18.6'
USER postgres
