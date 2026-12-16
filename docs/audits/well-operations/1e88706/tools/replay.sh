#!/usr/bin/env bash
set -euo pipefail
D=$(realpath "$(dirname "$0")")
T=${WS_AUDIT_HOME:-/workspace/ws-audit}
R=$(mktemp -d "$T/replay.XXXXXXXX")
mkdir -p "$R/keploy/test-set-0/tests"
cp "$D/health.yaml" "$R/keploy/test-set-0/tests/test-1.yaml"
cd "$(git rev-parse --show-toplevel)/backend"
export HOME="$R" DATABASE_URL="sqlite:///$R/fixture.db" BOOTSTRAP_ADMIN_ON_STARTUP=false KEPLOY_DISABLE_TELEMETRY=true
test ! -f .env || { echo 'Use an isolated checkout without backend/.env'; exit 1; }
../.venv/bin/alembic upgrade head
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 18081 </dev/null >"$R/server.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
cd "$R"
for i in {1..60}; do
  kill -0 "$pid"
  if grep -q 'Uvicorn running' server.log; then break; fi
  sleep 1
done
grep -q 'Uvicorn running' server.log
echo "Reports in $R"
"$T/keploy" test --base-path http://127.0.0.1:18081 --mocking=false --delay 1
grep -Eq '^success: 1$' keploy/reports/test-run-0/test-set-0-report.yaml
