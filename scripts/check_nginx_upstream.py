#!/usr/bin/env python3
"""Check the nginx API upstream wiring without needing an nginx binary.

The load-balanced deployment is a *file swap*, so the two things that can go
wrong are silent:

1. the vhost starts naming ``api:8000`` directly again, which quietly undoes the
   upstream and therefore the scaling;
2. the single-replica upstream starts naming ``api-replica``, which stops nginx
   from starting in the default stack (upstream names are resolved at startup).

This script asserts both, plus brace balance in every file it reads, and that the
scale variant differs from the default **only** in its server list. It is run by
``make nginx-check`` and takes no arguments. Exit status 0 means the wiring is
sound; any message on stderr means it is not.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"

VHOST = FRONTEND / "nginx.conf"
UPSTREAM = FRONTEND / "wcp-upstream.conf"
UPSTREAM_SCALE = FRONTEND / "wcp-upstream.scale.conf"
DOCKERFILE = FRONTEND / "Dockerfile"
COMPOSE_SCALE = ROOT / "docker-compose.scale.yml"

failures: list[str] = []


def fail(message: str) -> None:
    failures.append(message)


def strip_comments(text: str) -> str:
    """Remove whole-line ``#`` comments; nginx has no inline comments to worry about here."""
    return "\n".join(line for line in text.splitlines() if not line.strip().startswith("#"))


def check_braces(name: str, text: str) -> None:
    depth = 0
    for char in text:
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth < 0:
                fail(f"{name}: closing brace without an opening brace")
                return
    if depth != 0:
        fail(f"{name}: {depth} unclosed brace(s)")


def main() -> int:
    for path in (VHOST, UPSTREAM, UPSTREAM_SCALE):
        if not path.exists():
            fail(f"missing file: {path.relative_to(ROOT)}")
    if failures:
        return report()

    vhost = strip_comments(VHOST.read_text(encoding="utf-8"))
    upstream = strip_comments(UPSTREAM.read_text(encoding="utf-8"))
    scale = strip_comments(UPSTREAM_SCALE.read_text(encoding="utf-8"))

    for name, text in ((VHOST.name, vhost), (UPSTREAM.name, upstream), (UPSTREAM_SCALE.name, scale)):
        check_braces(name, text)

    # 1. The vhost includes the upstream exactly once, and declares none itself.
    include = "include /etc/nginx/wcp-upstream.conf;"
    if vhost.count(include) != 1:
        fail(f"{VHOST.name}: expected exactly one `{include}`, found {vhost.count(include)}")
    if re.search(r"^\s*upstream\s+", vhost, re.M):
        fail(f"{VHOST.name}: an `upstream` block belongs in {UPSTREAM.name}, not the vhost")

    # 2. Every proxy_pass goes through the named upstream.
    targets = re.findall(r"proxy_pass\s+([^;]+);", vhost)
    if not targets:
        fail(f"{VHOST.name}: no proxy_pass found")
    for target in targets:
        if "wellsenseiq_api" not in target:
            fail(f"{VHOST.name}: proxy_pass {target!r} bypasses the upstream")
    if any(re.fullmatch(r"https?://api:8000/?", t.strip()) for t in targets):
        fail(f"{VHOST.name}: a direct `api:8000` proxy_pass survives")

    # 3. The default upstream names only the service that always exists.
    if "api:8000" not in upstream:
        fail(f"{UPSTREAM.name}: does not name api:8000")
    if "api-replica" in upstream:
        fail(f"{UPSTREAM.name}: names api-replica — nginx will refuse to start in the default stack")
    if "least_conn" not in upstream:
        fail(f"{UPSTREAM.name}: missing least_conn")

    # 4. The scale upstream names both replicas.
    servers = re.findall(r"server\s+([^\s;]+:\d+)[^;]*;", scale)
    if servers != ["api:8000", "api-replica:8000"]:
        fail(f"{UPSTREAM_SCALE.name}: expected [api:8000, api-replica:8000], found {servers}")
    if "least_conn" not in scale:
        fail(f"{UPSTREAM_SCALE.name}: missing least_conn")

    # 5. The two upstream files differ only in server list and keepalive size.
    def directives(text: str) -> list[str]:
        return [line.strip() for line in text.splitlines() if line.strip() and "server " not in line]

    if directives(upstream) != directives(scale):
        fail(
            f"{UPSTREAM.name} and {UPSTREAM_SCALE.name} differ outside the server list: "
            f"{directives(upstream)} != {directives(scale)}"
        )

    # 6. The image bakes the include; Compose mounts the scale variant over it.
    if DOCKERFILE.exists():
        if "wcp-upstream.conf /etc/nginx/wcp-upstream.conf" not in DOCKERFILE.read_text(encoding="utf-8"):
            fail("frontend/Dockerfile does not bake wcp-upstream.conf")
    else:
        fail("missing frontend/Dockerfile")

    if COMPOSE_SCALE.exists():
        compose = COMPOSE_SCALE.read_text(encoding="utf-8")
        if "./frontend/wcp-upstream.scale.conf:/etc/nginx/wcp-upstream.conf:ro" not in compose:
            fail("docker-compose.scale.yml does not mount the scale upstream")
        if "migrate" not in compose:
            fail("docker-compose.scale.yml: the replica must wait for the migrate service")
        if re.search(r"api-replica:[\s\S]*?entrypoint:\s*\[[^\]]*alembic", compose):
            fail("docker-compose.scale.yml: api-replica must not run migrations")
    else:
        fail("missing docker-compose.scale.yml")

    return report()


def report() -> int:
    if failures:
        print("nginx upstream check FAILED:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    print("nginx upstream check passed: vhost -> upstream -> 1 default / 2 scale replicas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
