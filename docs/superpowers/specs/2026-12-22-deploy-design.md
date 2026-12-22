# Deploy the stack from merges to main: design

Date: 2026-12-22. Part of P3 (`tasks/p3.md`), on branch `p3-deploy`. Decisions go in `docs/judgment-log-p3.md`, not here.

## Intent

A merge to `main` deploys every service to the EC2 instance `i-091cc7bde5caedbab` (t3.medium, us-east-1, Elastic IP `3.220.123.15`). The deploy runs from a clean or an already-deployed instance without manual steps on the instance, puts back an older commit by re-running its green deploy, and fails red if a service does not answer after restart.

## Goals

- One deploy workflow runs on `push` to `main`, and the same run works on a new instance and on one deployed 20 times.
- Each deploy checks out the run's own commit (`${{ github.sha }}`), so re-running an older green deploy restores it, while `main` on GitHub stays where it is.
- Services: `registry-service` (127.0.0.1:8000), `weather-service` (127.0.0.1:8001), `planner-service` (127.0.0.1:8002), `frontend` (0.0.0.0:3000), and PostgreSQL in Docker (127.0.0.1:5432).
- Each service's `.env` is written from scratch on every run, from GitHub secrets and fixed values. Nothing is appended.
- After each restart, the deploy polls the service's health route until it answers, and fails the job if it does not.

## Non-goals

- No photo feature (decided in the judgment log).
- No Docker for the Python or Node services. Only PostgreSQL runs in Docker, as P3 specifies.
- No HTTPS or domain name. The grower opens `http://3.220.123.15:3000`.
- No change to the CI workflow in this part.

## Constraints

- Ubuntu on EC2, user `ubuntu`, with passwordless `sudo`.
- The deploy connects over SSH from GitHub Actions with `appleboy/ssh-action`, the approach the tutorial uses. This was chosen by the learner.
- The repository is cloned on the instance at `/home/ubuntu/ArgoPilot`.
- Python 3.12 (root `.python-version`), Node 22, uv.
- Weather uses Open-Meteo without an API key (its `.env.example` leaves `PROVIDER_API_KEY` empty), so no key is a secret here.
- The frontend's service calls run on the server (`src/lib/*.ts`), not in the browser, so `127.0.0.1` URLs work.
- `t3.medium` has 4 GB of memory. `npm run build` may need swap; the design adds a 2 GB swap file on the instance if the build runs out of memory (builder confirms).
- The registry's `seed.py` creates the tables and loads sample data, and stops with a message if any table exists. It never drops data. On every run after the first, the deploy must not treat that stop as a failure.

## Approaches

The learner chose the first.

1. **SSH from GitHub Actions (chosen).** A deploy job opens SSH to the instance and runs one script there. Needs port 22 open to the runner, and the host and key as secrets.
2. **Self-hosted runner on the instance.** No open SSH port, but the runner needs upkeep and a compromised job runs on the server.

## Design

### Repository files (new)

- `.github/workflows/deploy.yaml`: trigger `push` to `main`, `workflow_dispatch` (so a re-run and a manual run both work), `permissions: contents: read`, one job `deploy` with `timeout-minutes: 30`, `concurrency: deploy-production` with `cancel-in-progress: false` so two deploys never overlap. The job runs `appleboy/ssh-action` with host and key from secrets, and passes `GITHUB_SHA` into the script as an argument.
- `deploy/remote.sh`: the script that runs on the instance. It is committed, so it is versioned with the commit being deployed. It does the steps below, in order, and uses `set -euo pipefail`.
- `deploy/systemd/*.service`: one unit file per service (`registry`, `weather`, `planner`, `frontend`), committed, copied to `/etc/systemd/system/` on every run.
- `deploy/env/*.env.tmpl`: one template per service, with fixed values and `${VAR}` placeholders. The script fills them from the environment and writes each `.env` with `umask 077`.

### Steps of `remote.sh`

1. **Bootstrap, only if missing.** Install apt packages `git`, `docker.io`, `curl`, `ca-certificates`; install Node 22 from NodeSource; install uv (`curl -LsSf https://astral.sh/uv/install.sh | sh`) into `/home/ubuntu/.local/bin`. Each step checks first whether it is already installed.
2. **Repository.** Clone `https://github.com/PeselevRoman/ArgoPilot.git` if the folder is missing. Then `git fetch --all --prune` and `git checkout --detach "$SHA"` and `git reset --hard "$SHA"`. The deploy never moves `main`.
3. **PostgreSQL.** `docker run` the official `postgres:16` image (exact tag confirmed by the builder), named volume `agropilot-pg`, `-p 127.0.0.1:5432:5432`, `POSTGRES_PASSWORD` from the secret, `POSTGRES_DB=registry`, `--restart unless-stopped`. If the container exists, start it instead.
4. **`.env` files.** Write all four `.env` files from their templates, from scratch, every run.
5. **Dependencies.** `uv sync --locked` in each Python service, `npm ci` and `npm run build` in `services/frontend`.
6. **Registry data.** Run `uv run python seed.py` only when the registry database has no tables. The script checks first (`psql` against the container, or the seed script's own check) and skips seeding when tables exist.
7. **Units.** Copy the unit files to `/etc/systemd/system/`, `systemctl daemon-reload`, `systemctl enable --now` each unit, then `systemctl restart` each one so the new code runs.
8. **Health.** Poll `http://127.0.0.1:8000/health`, `:8001/health`, `:8002/health`, and `http://127.0.0.1:3000/` (the frontend has no health route, so its root page must answer with 200) every second for up to 60 seconds. Any failure prints the unit's last 50 log lines with `journalctl -u <unit> -n 50` and exits non-zero, which makes the job red.

### Secrets (GitHub Actions secrets, created by the learner)

- `EC2_HOST`: `3.220.123.15`.
- `EC2_SSH_KEY`: the whole `.pem` file, including the `BEGIN` and `END` lines.
- `EC2_HOST_KEY`: the instance's SSH host key line, from `ssh-keyscan -t ed25519 3.220.123.15`. The job passes it to the action so the connection refuses a different host. This is a small extra over the tutorial, personal judgment.
- `POSTGRES_PASSWORD`: a password the learner chooses.

Fixed values, not secrets, are written in the workflow or the templates: `REQUEST_TIMEOUT_MS`, the service URLs, the timeouts, and the database name.

### Security group

- Port 3000: open to the internet (the grower).
- Port 22: open for the deploy. The GitHub runners come from changing address ranges, so the design opens 22 to any address and relies on the key and the pinned host key (personal judgment).
- Ports 8000 to 8002 and 5432: not open. They bind to `127.0.0.1` in the units and in the container.

## Left to the builder

- Exact PostgreSQL image tag and the Node 22 install method.
- Whether `psql` is needed for the seed check, or the seed script's own message is enough.
- Whether a 2 GB swap is needed for `npm run build`.

## Verification

- Local: `shellcheck deploy/remote.sh` passes; the unit files and templates are checked by a pytest file in `scripts/tests/` that reads them and asserts the bind addresses (`127.0.0.1` for the three Python services and the database).
- On the instance: the learner runs the deploy from a clean instance (a fresh one, or the current one after a reset) and the job goes green; `curl` each health route on the instance returns OK.
- Rollback: re-run an older green deploy, and `git -C /home/ubuntu/ArgoPilot log -1 --oneline` shows that commit while `main` is unchanged.
- The "show it once" demo: merge a deliberately broken change to `main`, confirm the job goes red, then re-run the last green deploy. This needs the learner's explicit go-ahead first.
