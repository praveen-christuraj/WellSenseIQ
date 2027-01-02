FROM node:26.15.1-alpine3.24@sha256:dd6f241b9c59c6b93629e3b597f4581a834bce342b9834a68cd6cb264abe113f AS build
WORKDIR /app
RUN mkdir -p /app && chown node:node /app
USER node
COPY --chown=node:node package.json package-lock.json .npmrc ./
# Build tools are needed only in this discarded build stage. Install as the
# unprivileged build user; explicitly rebuild esbuild after lifecycle scripts are disabled.
RUN --mount=type=secret,id=proxy_ca,uid=1000,gid=1000,mode=0400 \
    if [ -f /run/secrets/proxy_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/proxy_ca; fi; \
    npm ci --ignore-scripts && npm rebuild esbuild
COPY --chown=node:node --chmod=0755 . ./
RUN npm run build

FROM nginx:1.31-alpine3.24@sha256:25a0ee122bb000ec1286aa01f6dd34c8e01fb1a2c730e723398c513093cdc2c8 AS patched
# High port and writable temporary files allow a non-root, read-only runtime.
ARG ALPINE_MIRROR=https://dl-cdn.alpinelinux.org/alpine
RUN --mount=type=secret,id=proxy_ca \
    set -eu; \
    if [ -f /run/secrets/proxy_ca ]; then export SSL_CERT_FILE=/run/secrets/proxy_ca; fi; \
    case "$ALPINE_MIRROR" in *[!a-zA-Z0-9./:_-]*) exit 1;; esac; \
    echo "$ALPINE_MIRROR" | grep -Eq '^https://[A-Za-z0-9.-]+(:[0-9]+)?(/[A-Za-z0-9._-]+)*$'; \
    printf '%s/v3.24/main\n%s/v3.24/community\n' "$ALPINE_MIRROR" "$ALPINE_MIRROR" > /tmp/alpine-repos; \
    apk --repositories-file /tmp/alpine-repos upgrade --no-cache; \
    rm /tmp/alpine-repos; \
    for dependency in 'busybox>=1.37.0-r35' 'busybox-binsh>=1.37.0-r35' 'ssl_client>=1.37.0-r35'; do \
        apk --no-network info -e "$dependency" >/dev/null || { echo "Missing security update $dependency" >&2; exit 1; }; \
    done; \
    sed -i '/^user[[:space:]]/d; s@^pid[[:space:]].*;@pid /tmp/nginx.pid;@' /etc/nginx/nginx.conf

FROM patched AS runtime
COPY --chmod=0644 proxy_params_wcp.conf /etc/nginx/proxy_params_wcp.conf
COPY --chmod=0644 nginx.conf /etc/nginx/conf.d/default.conf
# The API upstream is a separate include so the load-balanced stack can replace
# just the server list (see docker-compose.scale.yml). The default declares one
# replica; naming a second here would stop nginx from starting in the default
# stack, because upstream names are resolved at startup.
COPY --chmod=0644 wcp-upstream.conf /etc/nginx/wcp-upstream.conf
# Exact public hostnames are deployment configuration, not a wildcard. The
# localhost defaults preserve container/CI health probes. These steps must run as
# root and before USER nginx: sed -i writes a temp file next to the target.
ARG NGINX_SERVER_NAMES="localhost 127.0.0.1"
# NGINX_HTTPS_ENABLED decides whether this origin declares itself HTTPS-only.
# Leave it false for a plain-HTTP deployment (the Compose default); set it true
# only when a TLS proxy terminates in front of this container.
ARG NGINX_HTTPS_ENABLED="false"
RUN set -eu; \
    sed -i "s|__NGINX_SERVER_NAMES__|${NGINX_SERVER_NAMES}|g" /etc/nginx/conf.d/default.conf; \
    if [ "${NGINX_HTTPS_ENABLED}" = "true" ]; then \
        sed -i 's|__CSP_UPGRADE__|; upgrade-insecure-requests|g' /etc/nginx/conf.d/default.conf; \
    else \
        sed -i 's|__CSP_UPGRADE__||g' /etc/nginx/conf.d/default.conf; \
        sed -i '/Strict-Transport-Security/d' /etc/nginx/conf.d/default.conf; \
    fi; \
    if grep -q '__NGINX_SERVER_NAMES__\|__CSP_UPGRADE__' /etc/nginx/conf.d/default.conf; then \
        echo 'ERROR: nginx.conf placeholders were not substituted' >&2; exit 1; \
    fi; \
    if [ "${NGINX_HTTPS_ENABLED}" != "true" ] && \
       grep -v '^[[:space:]]*#' /etc/nginx/conf.d/default.conf \
         | grep -qi 'upgrade-insecure-requests\|Strict-Transport-Security'; then \
        echo 'ERROR: TLS-only headers present in a plain-HTTP build' >&2; exit 1; \
    fi
USER nginx
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
# Probe loopback directly even when Docker injects an outbound HTTP proxy.
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD wget -Y off -q -O /dev/null http://127.0.0.1:8080/ || exit 1
ENTRYPOINT ["nginx"]
CMD ["-g", "daemon off;"]
