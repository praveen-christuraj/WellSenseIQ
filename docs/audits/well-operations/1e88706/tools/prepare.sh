#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
D=$(realpath "$(dirname "$0")")
T=${WS_AUDIT_HOME:-/workspace/ws-audit}
mkdir -p "$T"
python3 -m venv "$T/graph"
"$T/graph/bin/pip" install -r "$D/graphify.lock"
"$T/graph/bin/graphify" --version
curl -fsSL https://github.com/keploy/keploy/releases/download/v3.8.4/keploy_linux_amd64.tar.gz -o "$T/k.tar.gz"
(cd "$T" && echo '1633853990577a086092ffcf5406f33c97f171a2bd0aa7f2d8a6e4bdbe4503b3  k.tar.gz' | sha256sum -c - && tar xzf k.tar.gz keploy && HOME="$T" ./keploy --version)
