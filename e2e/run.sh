#!/usr/bin/env bash
# The browser check, start to finish: Redis, API, a test-only worker that stands in for Claude,
# and the web app. Stops what it started. Needs the local Supabase stack running, Google Chrome,
# and the frontend/.env.local from the README.
#
#     e2e/run.sh [screenshot-folder]
set -euo pipefail
cd "$(dirname "$0")/.."
shots="${1:-e2e/screenshots}"
logs="$(mktemp -d)"
mkdir -p "$shots"

for port in 3000 8000 6390; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null; then
    echo "Port $port is in use. Stop what is listening there and run this again." >&2
    exit 1
  fi
done

# Each service gets its own process group, so stopping it also stops its children.
set -m
pids=()
stop() {
  for pid in "${pids[@]:-}"; do
    [ -n "$pid" ] && kill -- -"$pid" 2>/dev/null || true
  done
  wait 2>/dev/null || true
}
trap stop EXIT

# A Redis of its own, so nothing already queued elsewhere is picked up by the stand-in worker.
export REDIS_URL=redis://127.0.0.1:6390/0 ANTHROPIC_API_KEY=stub
redis-server --bind 127.0.0.1 --port 6390 --save '' >"$logs/redis.log" 2>&1 &
pids+=($!)
(cd backend && exec uv run uvicorn app.main:app --port 8000) >"$logs/api.log" 2>&1 &
pids+=($!)
(cd backend && exec uv run python ../e2e/stub_worker.py) >"$logs/worker.log" 2>&1 &
pids+=($!)
(cd frontend && pnpm build >"$logs/build.log" 2>&1) || { cat "$logs/build.log"; exit 1; }
(cd frontend && exec pnpm start --port 3000) >"$logs/web.log" 2>&1 &
pids+=($!)

for url in http://127.0.0.1:8000/health/ready http://127.0.0.1:3000/login; do
  for _ in $(seq 60); do
    curl -sf -o /dev/null "$url" && break
    sleep 1
  done
  curl -sf -o /dev/null "$url" || { echo "$url did not answer. Logs: $logs" >&2; exit 1; }
done

uv run --no-project --with playwright python e2e/flow.py "$shots" || { echo "Logs: $logs" >&2; exit 1; }
rm -rf "$logs"
