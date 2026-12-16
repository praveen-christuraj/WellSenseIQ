#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
T=${WS_AUDIT_HOME:-/workspace/ws-audit}
S=$(mktemp -d "$T/map.XXXXXXXX")
git archive HEAD backend frontend/src frontend/tests scripts .agent/tools .agent/memory/architecture.dot | tar -x -C "$S"
git rev-parse HEAD > "$S/revision"
echo "Graph directory $S"
(cd "$S" && HOME="$T" "$T/graph/bin/graphify" update .)
