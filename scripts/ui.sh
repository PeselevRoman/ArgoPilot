#!/usr/bin/env bash
# Run the UI test against the whole stack: a fake Open-Meteo, the registry (seeded into a temporary
# SQLite file), the weather service, the planner and the frontend, then Playwright, then stop.
# CI's "ui" job and scripts/check.sh both run this file.
#
#   scripts/ui.sh              build the frontend, start everything, run the test, stop
#   scripts/ui.sh --no-build   skip the frontend build (the test runs the build output already there)
#   scripts/ui.sh --check      only check the tools and that the ports are free, then exit
#
# Ports: fake Open-Meteo 8099, registry 8000, weather 8001, planner 8002, frontend 3000.
# UI_PORTS overrides the list of ports that must be free (the tests use it).
# Logs of each process: scripts/.logs/ui/<name>.log

set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Set before lib.sh, so the stack's logs stay apart from dev.sh's and check.sh's.
LOG_DIR="$ROOT/scripts/.logs/ui"
# shellcheck source=scripts/lib.sh
. "$ROOT/scripts/lib.sh"

check_prerequisites() {
  local problems=0 tool
  for tool in node uv; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      echo "Missing: $tool."
      problems=1
    fi
  done
  if [ ! -d "$ROOT/services/frontend/node_modules" ]; then
    echo "Missing: services/frontend/node_modules. Run: (cd services/frontend && npm ci)"
    problems=1
  fi
  return "$problems"
}

check_ports() {
  local problems=0 port
  for port in $PORTS; do
    if port_in_use "$port"; then
      echo "Port $port is already in use. Stop what runs there, then try again."
      problems=1
    fi
  done
  return "$problems"
}

# True when the log has at least one request. The weather service must have asked the fake for a
# forecast: otherwise the page cannot have shown a forecast that came from this stack.
check_fake_was_used() {
  [ -s "$1" ]
}

# Wait up to $2 seconds for something to listen on port $1. A TCP check sends no request, so the
# fake's request log is not changed by waiting for it.
wait_for_port() {
  local port="$1" seconds="$2" deadline
  deadline=$((SECONDS + seconds))
  while [ "$SECONDS" -lt "$deadline" ]; do
    if port_in_use "$port"; then
      return 0
    fi
    sleep 0.5
  done
  return 1
}

# Everything below runs only when the script is run, not when a test sources it for its functions.
# The guard comes before the option parsing, so a test that sources the file with arguments is safe.
if [ "${UI_SOURCE_ONLY:-0}" = 1 ]; then
  return 0
fi

PORTS="${UI_PORTS:-8000 8001 8002 8099 3000}"
FAKE_PORT=8099
BUILD=1
CHECK_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --no-build) BUILD=0 ;;
    --check) CHECK_ONLY=1 ;;
    *) echo "Unknown option: $arg (use --no-build or --check)"; exit 2 ;;
  esac
done

check_prerequisites || exit 1
check_ports || exit 1
if [ "$CHECK_ONLY" = 1 ]; then
  echo "Ready: the tools are present and the ports $PORTS are free."
  exit 0
fi

WORK="$(mktemp -d)"
trap 'stop_all; exit 130' INT TERM
trap 'stop_all; rm -rf "$WORK"' EXIT

DB_URL="sqlite:///$WORK/registry.db"
FORECAST_LOG="$WORK/forecast-requests.log"

if [ "$BUILD" = 1 ]; then
  (cd "$ROOT/services/frontend" && npm run build) || { echo "The frontend build failed."; exit 1; }
fi

(cd "$ROOT/services/registry-service" && DATABASE_URL="$DB_URL" uv run python seed.py) \
  || { echo "Seeding the registry failed."; exit 1; }

start fake-open-meteo . node scripts/ui/fake-open-meteo.mjs "$FAKE_PORT" "$FORECAST_LOG"
start registry services/registry-service env DATABASE_URL="$DB_URL" \
  uv run uvicorn main:app --host 127.0.0.1 --port 8000
# Every setting the services need, with the values from their .env.example files. CI has
# no .env files, so nothing may come from one (environment values win over a .env file anyway).
start weather services/weather-service env PROVIDER_BASE_URL="http://127.0.0.1:$FAKE_PORT" \
  PROVIDER_TIMEOUT_SECONDS=5 PROVIDER_RETRIES=2 PROVIDER_RETRY_DELAY_SECONDS=0.5 \
  FRESHNESS_HOURS=3 MAX_STALE_HOURS=24 RETRY_AFTER_SECONDS=60 \
  uv run uvicorn main:app --host 127.0.0.1 --port 8001
start planner services/planner-service env REGISTRY_URL=http://127.0.0.1:8000 \
  WEATHER_URL=http://127.0.0.1:8001 REGISTRY_TIMEOUT_SECONDS=5 WEATHER_TIMEOUT_SECONDS=45 \
  uv run uvicorn main:app --host 127.0.0.1 --port 8002
start frontend services/frontend env REGISTRY_URL=http://127.0.0.1:8000 \
  WEATHER_URL=http://127.0.0.1:8001 PLANNER_URL=http://127.0.0.1:8002 REQUEST_TIMEOUT_MS=60000 \
  npm run start -- -p 3000

if ! wait_for_port "$FAKE_PORT" 60; then
  echo "The fake Open-Meteo did not start. Last lines of $LOG_DIR/fake-open-meteo.log:"
  tail -n 8 "$LOG_DIR/fake-open-meteo.log" | sed 's/^/    /'
  exit 1
fi
wait_or_stop registry http://127.0.0.1:8000/health 60
wait_or_stop weather http://127.0.0.1:8001/health 60
wait_or_stop planner http://127.0.0.1:8002/health 60
wait_or_stop frontend http://127.0.0.1:3000/ 120

status=0
(cd "$ROOT/services/frontend" && npx playwright test) || status=1
if ! check_fake_was_used "$FORECAST_LOG"; then
  echo "The weather service never asked the fake Open-Meteo for a forecast."
  status=1
fi
exit "$status"
