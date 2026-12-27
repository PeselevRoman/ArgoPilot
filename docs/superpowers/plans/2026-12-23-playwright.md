# Playwright UI Test Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One Playwright test of the grower's path (open `/`, open North block, see today's recommendation) that runs in a separate CI job against the real registry, weather service and planner, with Open-Meteo replaced by a local fake.

**Architecture:** `scripts/ui.sh` starts a fake Open-Meteo, the registry (seeded into a temporary SQLite file), the weather service, the planner and the frontend production build, runs `npx playwright test`, and stops everything. The same script runs in CI (job `ui`) and in `scripts/check.sh`. The stack helpers (`start`, `wait_or_stop`, `port_in_use`) come from `scripts/lib.sh`.

**Tech Stack:** Playwright Test (TypeScript, Chromium only), Node 22 (`node:test` for the fake), bash, uv, FastAPI services (unchanged), GitHub Actions.

**Spec:** docs/superpowers/specs/2026-12-23-playwright-design.md

## Global Constraints

- Test strings, copied from the spec and `src/components/recommendation-card.tsx`: link and heading name `North block`; recommendation pattern `/^(Water for .+ minutes|No irrigation today)$/`.
- Ports: frontend 3000, registry 8000, weather 8001, planner 8002, fake Open-Meteo 8099.
- `REQUEST_TIMEOUT_MS=60000` for the frontend.
- CI job name `ui`, `timeout-minutes: 20`, workflow permissions stay `contents: read`.
- No real network to Open-Meteo or AWS. The weather service's `PROVIDER_BASE_URL` is the fake.
- Settings are passed on the command line, not in `.env` files. Nothing is written into the repository except `services/frontend/package.json`, its lockfile and the new files listed below.

## Corrections to the spec

- **No vitest change.** The spec asked to exclude `tests/e2e` from vitest. `vitest.config.ts` already includes only `tests/**/*.test.{ts,tsx}`, so `*.spec.ts` is never picked up. Task 3 leaves that file alone.
- **`ui.sh --no-build`.** `scripts/check.sh --no-build` must skip the frontend build, and `ui.sh` runs `npm run build` itself. So `ui.sh` takes `--no-build` and `check.sh` passes it through. This is recorded here as a ruling; it is not a judgment-log entry.

## Review Focus

1. The planner gets no forecast (fake down or returns nothing usable) → the North block shows an error, not a recommendation, and the test fails. Pinned by Task 3, Step 6 (negative check, run by hand).
2. A port is already in use (a leftover stack, or another app) → `ui.sh --check` exits 1 and names the port. Pinned by Task 2 tests.
3. The planner never asks the weather service (so no forecast came from the fake) → `ui.sh` fails after the test even when the page looks right. Pinned by Task 2 test `check_fake_was_used`.
4. The fake's first forecast day differs from today's UTC date → the planner would see a gap or a stale day. Pinned by Task 1 test.
5. The seed's plot is renamed → the test fails on its exact heading assertion. Pinned by Task 3 test (the heading check itself).

## Files

- Create: `scripts/ui/fake-open-meteo.mjs` (the fake), `scripts/ui/fake-open-meteo.test.mjs`
- Create: `scripts/ui.sh` (the stack), `scripts/tests/test_ui_script.py`
- Create: `services/frontend/playwright.config.ts`, `services/frontend/tests/e2e/north-block.spec.ts`
- Modify: `services/frontend/package.json` and `package-lock.json` (via npm), `services/frontend/.gitignore` if it lacks `test-results/` and `playwright-report/`
- Modify: `scripts/check.sh` (add the `ui` suite), `scripts/tests/test_ci_workflow.py` (separate suite and job count), `scripts/tests/test_scripts.py` (add `ui.sh` to the syntax and executable tests)
- Modify: `.github/workflows/ci.yaml` (new job `ui`)

---

### Task 1: The fake Open-Meteo

**Files:**
- Create: `scripts/ui/fake-open-meteo.mjs`
- Test: `scripts/ui/fake-open-meteo.test.mjs`

**Interfaces:**
- Produces: `buildForecast(today: Date) -> object` (the Open-Meteo JSON body, pure); `createServer(logFile: string) -> http.Server` (answers `GET /v1/forecast` with `buildForecast(new Date())`, appends one line `METHOD URL` to `logFile` per request, answers 404 otherwise). Run as `node scripts/ui/fake-open-meteo.mjs <port> <logFile>`; the main block runs only when the file is the entry point (same check as `scripts/demo/stubs.mjs`).
- Consumes: nothing from other tasks.

The payload shape is the one in `services/weather-service/tests/fakes.py` (`valid_payload`): keys `utc_offset_seconds` (0), `daily_units` with `time: "iso8601"`, `et0_fao_evapotranspiration: "mm"`, `precipitation_sum: "mm"`, and `daily` with `time` (9 ISO dates), `et0_fao_evapotranspiration` (9 × 4.0), `precipitation_sum` (9 × 0.0). The first date is today's UTC date. Check `provider.py` for the exact request path it calls; the fake answers that path.

- [ ] **Step 1: Write the failing test** (`scripts/ui/fake-open-meteo.test.mjs`)

```js
import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { buildForecast, createServer } from "./fake-open-meteo.mjs";

test("the forecast has nine consecutive days from today's UTC date, in mm", () => {
  const body = buildForecast(new Date("2026-12-23T10:00:00Z"));
  assert.equal(body.utc_offset_seconds, 0);
  assert.equal(body.daily_units.precipitation_sum, "mm");
  assert.equal(body.daily.time.length, 9);
  assert.equal(body.daily.time[0], "2026-12-23");
  assert.equal(body.daily.time[8], "2026-12-31");
  assert.equal(body.daily.et0_fao_evapotranspiration.length, 9);
  assert.equal(body.daily.precipitation_sum.length, 9);
});

test("the server answers the forecast path, logs the request and 404s other paths", async () => {
  const dir = mkdtempSync(join(tmpdir(), "fake-"));
  const log = join(dir, "requests.log");
  const server = createServer(log);
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  try {
    const ok = await fetch(`http://127.0.0.1:${port}/v1/forecast?latitude=31.2`);
    assert.equal(ok.status, 200);
    assert.equal((await ok.json()).daily.time.length, 9);
    const missing = await fetch(`http://127.0.0.1:${port}/nope`);
    assert.equal(missing.status, 404);
    assert.match(readFileSync(log, "utf8"), /^GET \/v1\/forecast\?latitude=31\.2$/m);
  } finally {
    server.close();
  }
});
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd /home/Roman/ArgoPilot && node --test scripts/ui/fake-open-meteo.test.mjs`
Expected: FAIL, module `./fake-open-meteo.mjs` not found.

- [ ] **Step 3: Implement `buildForecast` and `createServer` in `scripts/ui/fake-open-meteo.mjs`**

Use `node:http`, `node:fs` (`appendFileSync`) and the entry-point check from `scripts/demo/stubs.mjs`. Dates: `toISOString().slice(0, 10)` plus whole days, in UTC.

- [ ] **Step 4: Run it to verify it passes**

Run: `node --test scripts/ui/fake-open-meteo.test.mjs`
Expected: PASS, 2 tests.

- [ ] **Step 5: Commit**

```bash
git add scripts/ui/fake-open-meteo.mjs scripts/ui/fake-open-meteo.test.mjs
git commit -m "Add the fake Open-Meteo for the UI test

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

---

### Task 2: The stack script `scripts/ui.sh`

**Files:**
- Create: `scripts/ui.sh`
- Test: `scripts/tests/test_ui_script.py`
- Modify: `scripts/tests/test_scripts.py` (add `ui.sh` to the two parametrised lists: syntax and executable)

**Interfaces:**
- Consumes: `scripts/ui/fake-open-meteo.mjs` (Task 1).
- Produces: `scripts/ui.sh` with options `--check` (only check ports and tools, exit), `--no-build` (skip `npm run build`). Test hooks: `UI_PORTS` (default `8000 8001 8002 8099 3000`) and `UI_SOURCE_ONLY=1` (define functions, do nothing else), like `REMOTE_SH_SOURCE_ONLY` in `deploy/remote.sh`. Functions: `check_ports`, `check_prerequisites`, `check_fake_was_used LOGFILE` (returns 1 when the file is empty or missing).

Behaviour, in order (mirror `scripts/demo.sh` for flags and `scripts/dev.sh` for the start commands; read both first):

1. `ROOT` as in `check.sh`; `. "$ROOT/scripts/lib.sh"`; `LOG_DIR="$ROOT/scripts/.logs"`; `WORK="$(mktemp -d)"`; `trap` that calls `stop_all` and removes `WORK`.
2. `check_prerequisites`: `node`, `uv`, `services/frontend/node_modules` present. Print each missing item, return 1 if any.
3. `check_ports`: for each port in `UI_PORTS`, if `port_in_use` → print `Port $p is already in use`, return 1.
4. `--check` exits 0 after both checks pass.
5. Unless `--no-build`: `(cd services/frontend && npm run build)`.
6. Seed: `(cd services/registry-service && DATABASE_URL="sqlite:///$WORK/registry.db" uv run python seed.py)`.
7. Start, in this order, with `start NAME DIR COMMAND`: the fake (`node scripts/ui/fake-open-meteo.mjs 8099 "$WORK/forecast-requests.log"`); the registry (`env DATABASE_URL=... uv run uvicorn main:app --host 127.0.0.1 --port 8000`, copying the command `dev.sh` uses); the weather service on 8001 with `PROVIDER_BASE_URL=http://127.0.0.1:8099`; the planner on 8002 with `REGISTRY_URL=http://127.0.0.1:8000 WEATHER_URL=http://127.0.0.1:8001`; the frontend `npm run start -- -p 3000` with `REGISTRY_URL`, `WEATHER_URL`, `PLANNER_URL`, `REQUEST_TIMEOUT_MS=60000`. Use `env VAR=value ...` before the command because `start` runs its arguments directly.
8. `wait_or_stop NAME URL 60` for each service's health URL (`/health` for the three services, `/` for the frontend, `http://127.0.0.1:8099/v1/forecast` for the fake).
9. `(cd services/frontend && npx playwright test)`; keep its exit code in `status`.
10. `check_fake_was_used "$WORK/forecast-requests.log" || status=1`, with a message that the weather service never asked the fake.
11. `exit $status`.

- [ ] **Step 1: Write the failing tests** (`scripts/tests/test_ui_script.py`)

Write these tests, using `subprocess.run` with `UI_SOURCE_ONLY=1` where a function is called and `UI_PORTS` for port tests:

```python
def test_check_passes_when_ports_are_free_and_tools_exist():
    # UI_PORTS is set to one ephemeral port nothing listens on.
    result = run_ui(["--check"], UI_PORTS=str(free_port()))
    assert result.returncode == 0, result.stdout + result.stderr

def test_check_refuses_a_port_in_use_and_names_it():
    with listening_socket() as port:
        result = run_ui(["--check"], UI_PORTS=str(port))
    assert result.returncode == 1
    assert f"Port {port} is already in use" in result.stdout

def test_check_fake_was_used_is_false_for_an_empty_log(tmp_path):
    log = tmp_path / "requests.log"
    log.write_text("")
    assert source_call("check_fake_was_used", str(log)).returncode == 1

def test_check_fake_was_used_is_true_when_a_request_is_logged(tmp_path):
    log = tmp_path / "requests.log"
    log.write_text("GET /v1/forecast?latitude=31.2\n")
    assert source_call("check_fake_was_used", str(log)).returncode == 0
```

Define `run_ui(args, **env)` (runs `bash scripts/ui.sh` from the repo root, with the given environment), `source_call(fn, *args)` (runs `bash -c 'UI_SOURCE_ONLY=1; . scripts/ui.sh; "$@"' _ fn args`), `free_port()` and `listening_socket()` (context manager that binds `127.0.0.1` port 0 and yields the port).

Add the two `test_scripts.py` lines and check they are red: the file `scripts/ui.sh` does not exist yet.

- [ ] **Step 2: Run them to verify they fail**

Run: `services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_ui_script.py`
Expected: FAIL, `scripts/ui.sh` does not exist.

- [ ] **Step 3: Implement `scripts/ui.sh` as described above**

Keep the function names exactly: `check_prerequisites`, `check_ports`, `check_fake_was_used`. Guard the main body with `[ "${UI_SOURCE_ONLY:-0}" = 1 ] && return 0` style, as `remote.sh` does, so the tests can source the functions. Make the file executable (`chmod +x`).

- [ ] **Step 4: Run them to verify they pass**

Run: `services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_ui_script.py scripts/tests/test_scripts.py`
Expected: PASS. `ui.sh --check` must also pass by hand: `bash scripts/ui.sh --check` (exit 0).

- [ ] **Step 5: Commit**

```bash
git add scripts/ui.sh scripts/tests/test_ui_script.py scripts/tests/test_scripts.py
git commit -m "Add the stack script for the UI test

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

---

### Task 3: The Playwright test

**Files:**
- Create: `services/frontend/playwright.config.ts`, `services/frontend/tests/e2e/north-block.spec.ts`
- Modify: `services/frontend/package.json`, `services/frontend/package-lock.json`, `services/frontend/.gitignore` (only if needed)

**Interfaces:**
- Consumes: the running stack from Task 2 (`http://127.0.0.1:3000`).
- Produces: the test `the grower sees today's recommendation for North block`.

- [ ] **Step 1: Install Playwright and check the lockfile**

Run: `cd services/frontend && npm install -D @playwright/test && npx playwright install chromium`
Then: `git diff --stat -- package-lock.json`. Unrelated optional packages can appear from an npm install (the audit work saw this). Note the count in the commit message; do not remove them by hand.

- [ ] **Step 2: Write the config** (`services/frontend/playwright.config.ts`)

```ts
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "tests/e2e",
  outputDir: "test-results",
  reporter: [["list"]],
  use: { baseURL: "http://127.0.0.1:3000", trace: "on-first-retry" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
```

- [ ] **Step 3: Write the failing test** (`services/frontend/tests/e2e/north-block.spec.ts`)

```ts
import { expect, test } from "@playwright/test";

test("the grower sees today's recommendation for North block", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "North block" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "North block" })).toBeVisible();
  await expect(page.getByText(/^(Water for .+ minutes|No irrigation today)$/)).toBeVisible();
});
```

- [ ] **Step 4: Run it against the stack**

Run: `bash scripts/ui.sh`. The script starts the stack and runs the test itself, so there is no separate manual start.
Expected: PASS, 1 test.

- [ ] **Step 5: Lint and types**

Run: `cd services/frontend && npm run lint && npx next typegen && npx tsc --noEmit`
Expected: no output from lint, `tsc` exits 0. If lint flags the e2e folder, fix the file, not the rule.

- [ ] **Step 6: Negative check (the test must fail without a forecast)**

With the stack up (run `bash scripts/ui.sh` and stop it after its wait, or start the parts by hand), stop the fake Open-Meteo process and run `npx playwright test` in `services/frontend`.
Expected: FAIL. The North block page shows an error notice, so the recommendation check times out. Record the output in the commit message. Then re-run `bash scripts/ui.sh` to confirm PASS again.

- [ ] **Step 7: Commit**

```bash
git add services/frontend/playwright.config.ts services/frontend/tests/e2e services/frontend/package.json services/frontend/package-lock.json
git commit -m "Add the Playwright test of the grower's path

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Wire the suite into check.sh and the drift tests

**Files:**
- Modify: `scripts/check.sh`, `scripts/tests/test_ci_workflow.py`

**Interfaces:**
- Consumes: `scripts/ui.sh` with `--no-build` (Task 2).
- Produces: a `ui` suite in `check.sh`; `ui` in the drift test's separate suites.

- [ ] **Step 1: Write the failing test change**

In `scripts/tests/test_ci_workflow.py`: change `SEPARATE_SUITES = {"demo-stubs", "scripts"}` to `{"demo-stubs", "scripts", "ui"}`, and in `test_every_job_has_a_timeout` change the expected count from 6 to 7 and its comment to "Seven jobs: the matrix job, the scripts job, the ui job and four audit jobs".

Run: `services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_ci_workflow.py`
Expected: FAIL on the count (the ci.yaml has no `ui` job yet) and on the suite check (no `ui` in `check.sh`).

- [ ] **Step 2: Add the suite to `scripts/check.sh`**

After the `frontend-build` `if` block and before the `demo-stubs` line, add:

```bash
# The UI test runs the whole stack (scripts/ui.sh). It builds the frontend itself, unless --no-build.
if [ "${1:-}" != "--no-build" ]; then
  run_suite ui "$ROOT" bash scripts/ui.sh
else
  run_suite ui "$ROOT" bash scripts/ui.sh --no-build
fi
```

- [ ] **Step 3: Run the drift tests to verify they pass for the script side**

Run: `services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_ci_workflow.py`
Expected: the suite-list test passes. The count test still fails until Task 5 adds the job.

- [ ] **Step 4: Commit**

```bash
git add scripts/check.sh scripts/tests/test_ci_workflow.py
git commit -m "Run the UI test from check.sh

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

---

### Task 5: The CI job `ui`

**Files:**
- Modify: `.github/workflows/ci.yaml`

**Interfaces:**
- Consumes: `scripts/ui.sh` (Task 2); the drift test (Task 4).

- [ ] **Step 1: Add the job**

Insert before the `  scripts:` job, with this content:

```yaml
  ui:
    name: ui
    runs-on: ubuntu-latest
    timeout-minutes: 20

    steps:
      - uses: actions/checkout@v7

      - name: Install uv
        uses: astral-sh/setup-uv@v7
        with:
          enable-cache: true

      - name: Install Node
        uses: actions/setup-node@v4
        with:
          node-version: '22'
          cache: npm
          cache-dependency-path: services/frontend/package-lock.json

      - name: Install dependencies
        run: |
          (cd services/registry-service && uv sync --locked)
          (cd services/weather-service && uv sync --locked)
          (cd services/planner-service && uv sync --locked)
          (cd services/frontend && npm ci)

      - name: Install Chromium
        run: cd services/frontend && npx playwright install --with-deps chromium

      - name: Run the UI test
        run: bash scripts/ui.sh

      - name: Upload Playwright results
        if: failure()
        uses: actions/upload-artifact@v4
        with:
          name: playwright-results
          path: services/frontend/test-results/
          if-no-files-found: ignore
```

- [ ] **Step 2: Verify**

Run: `services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_ci_workflow.py` → PASS (7 jobs, `ui` in separate suites). Then validate the YAML: `uv run --no-project --python 3.12 --with pyyaml python -c "import yaml; d=yaml.safe_load(open('.github/workflows/ci.yaml')); print(list(d['jobs']))"` → the list includes `ui`.

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/ci.yaml
git commit -m "Add the ui job to CI

Co-Authored-By: Claude Haiku 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Final check

- [ ] **Step 1: Run the whole check**

Run: `bash scripts/check.sh --no-build`
Expected: every line PASS, including `ui`. Then `bash scripts/check.sh` (with the build) should also pass, if time allows.

- [ ] **Step 2: Confirm the repository state**

Run: `git status --short` — only the pre-existing `.github/workflows/ArgoPilot.code-workspace` may remain untracked. Confirm `git ls-files services/frontend | grep -E "test-results|playwright-report"` is empty (no generated output committed).

- [ ] **Step 3: Remove the plan's workspace**

Delete `.superpowers/sdd/2026-12-23-playwright/` if it exists. Rulings from this plan (the two corrections above, and any decided during execution) go into the final message.

---

## Self-Review notes

- Spec coverage: the test (Task 3), the fake (Task 1), the stack script (Task 2), the `ui` job (Task 5), `check.sh` and the drift test (Task 4). All spec sections map to a task.
- Names checked: `buildForecast`, `createServer`, `check_prerequisites`, `check_ports`, `check_fake_was_used`, `UI_PORTS`, `UI_SOURCE_ONLY` are used the same way in every task.
- Not covered by a test in this plan: the real CI run (checked after the PR is pushed), and the local Chromium install on WSL (Task 3 Step 1 shows whether it works).
