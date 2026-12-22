#!/usr/bin/env bash
# Deploy the AgroPilot stack on the EC2 instance, for one commit. The deploy workflow runs it over
# SSH, from the clone at /home/ubuntu/ArgoPilot, after that clone is checked out at the same commit:
#
#   bash deploy/remote.sh <commit-sha>
#
# Secrets come from the environment: POSTGRES_PASSWORD. This script never prints it.
#
# Set REMOTE_SH_SOURCE_ONLY=1 to load the functions without running the deploy (the tests do this).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HEALTH_TIMEOUT_SECONDS="${HEALTH_TIMEOUT_SECONDS:-60}"
PG_CONTAINER=agropilot-pg
# On the instance, Docker needs root. Tests replace this with a fake docker on PATH.
DOCKER_CMD="${DOCKER_CMD:-sudo docker}"

# Poll a health URL once a second, for HEALTH_TIMEOUT_SECONDS. On failure, print the unit's last
# 50 journal lines and return 1, which stops the script and turns the job red.
wait_for_health() {
  local name="$1" url="$2" waited=0
  until curl -fsS -o /dev/null "$url"; do
    if [ "$waited" -ge "$HEALTH_TIMEOUT_SECONDS" ]; then
      echo "$name did not answer at $url within ${HEALTH_TIMEOUT_SECONDS}s"
      journalctl -u "$name" -n 50 --no-pager || true
      return 1
    fi
    sleep 1
    waited=$((waited + 1))
  done
  echo "$name answers at $url"
}

# True (exit 0) when the registry database already has at least one table in its public schema.
# A failed docker exec counts as "no", so the seed is attempted and then fails loudly.
registry_has_tables() {
  local count
  count="$($DOCKER_CMD exec "$PG_CONTAINER" psql -U agropilot -d registry -tAc \
    "select count(*) from information_schema.tables where table_schema = 'public'")" || return 1
  [ "$count" -gt 0 ]
}

# Seed the registry only when its database is empty. seed.py itself refuses to run on a
# non-empty database, so this check keeps every run after the first from failing.
maybe_seed() {
  if registry_has_tables; then
    echo "registry tables exist: skipping the seed"
  else
    (cd "$ROOT/services/registry-service" && uv run python seed.py)
  fi
}

if [ "${REMOTE_SH_SOURCE_ONLY:-0}" = 1 ]; then
  return 0
fi

SHA="${1:?usage: remote.sh <commit-sha>}"
: "${POSTGRES_PASSWORD:?POSTGRES_PASSWORD must be set}"
export PATH="$HOME/.local/bin:$PATH"

# 1. Bootstrap: install each tool only when it is missing.
if ! command -v git >/dev/null || ! command -v docker >/dev/null || ! command -v curl >/dev/null \
  || ! command -v envsubst >/dev/null; then
  sudo apt-get update
  sudo apt-get install -y git docker.io curl ca-certificates gettext-base
fi
sudo systemctl enable --now docker
if ! command -v node >/dev/null || [ "$(node -v | cut -d. -f1)" != "v22" ]; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
  sudo apt-get install -y nodejs
fi
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi

# 2. The repository is already checked out at SHA by the workflow. Confirm, so a stale checkout
#    cannot deploy the wrong code.
git -C "$ROOT" fetch --all --prune
git -C "$ROOT" reset --hard "$SHA"
echo "deploying $(git -C "$ROOT" log -1 --oneline)"

# 3. PostgreSQL in Docker, with a named volume so the data survives a container restart.
names="$($DOCKER_CMD ps -a --format '{{.Names}}')"
if grep -qx "$PG_CONTAINER" <<<"$names"; then
  $DOCKER_CMD start "$PG_CONTAINER" >/dev/null
else
  $DOCKER_CMD volume create agropilot-pg >/dev/null
  $DOCKER_CMD run -d --name "$PG_CONTAINER" --restart unless-stopped \
    -p 127.0.0.1:5432:5432 -v agropilot-pg:/var/lib/postgresql/data \
    -e POSTGRES_USER=agropilot -e POSTGRES_DB=registry -e POSTGRES_PASSWORD="$POSTGRES_PASSWORD" \
    postgres:16 >/dev/null
fi
for _ in $(seq 1 60); do
  if $DOCKER_CMD exec "$PG_CONTAINER" pg_isready -U agropilot -d registry >/dev/null 2>&1; then
    break
  fi
  sleep 1
done

# 4. Write every .env from its template, from scratch, on every run.
for service in registry weather planner frontend; do
  case "$service" in
    frontend) dir=frontend ;;
    *) dir="$service-service" ;;
  esac
  (umask 077 && envsubst < "$ROOT/deploy/env/$service.env.tmpl" > "$ROOT/services/$dir/.env")
done

# 5. Dependencies, from the lockfiles only.
for dir in registry-service weather-service planner-service; do
  (cd "$ROOT/services/$dir" && uv sync --locked)
done
(cd "$ROOT/services/frontend" && npm ci && npm run build)

# 6. Registry data, only when the database is empty.
maybe_seed

# 7. Units: copy, reload, enable, and restart so the new code runs.
for unit in registry weather planner frontend; do
  sudo cp "$ROOT/deploy/systemd/$unit.service" /etc/systemd/system/
done
sudo systemctl daemon-reload
for unit in registry weather planner frontend; do
  sudo systemctl enable "$unit"
  sudo systemctl restart "$unit"
done

# 8. Health: each service must answer. The frontend has no health route, so its root must return 200.
wait_for_health registry http://127.0.0.1:8000/health
wait_for_health weather http://127.0.0.1:8001/health
wait_for_health planner http://127.0.0.1:8002/health
wait_for_health frontend http://127.0.0.1:3000/
echo "deployed $SHA"
