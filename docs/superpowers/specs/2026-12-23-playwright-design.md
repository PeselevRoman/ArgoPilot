# Playwright UI test: design

Status: draft, awaiting approval. Branch: `p3-playwright`, from `main` after PR #7.

## Intent

The P3 assignment asks for one browser test of the grower's path: open `/`, open North block, and see today's recommendation ("Water for … minutes" or "No irrigation today"). It runs in CI in its own job, at the same time as the API jobs, and it must pass while the real weather provider (Open-Meteo) is unreachable.

The test proves the pieces work together: the frontend, registry, weather service and planner, each running as the code we ship. Upstreams are faked, not the network.

## Goals

- One Playwright test of the grower's path, in TypeScript, in `services/frontend/tests/e2e/`.
- The real registry, weather service and planner run in the job. The frontend runs as a production build (`next start`).
- Open-Meteo is replaced by a local fake that answers in Open-Meteo's format. No request leaves the job for the forecast.
- A separate CI job named `ui`. Read-only permissions, `timeout-minutes: 20`.
- The same stack script runs locally and in CI, so both use one set of steps.

## Non-goals

- Component tests, and tests of the other pages (plot detail beyond the North block's recommendation).
- More than one browser. Chromium only.
- AWS. No code calls AWS now (the photo feature was dropped), so there is nothing to block; the job simply does not start anything that would.

## Approaches

- **A. Real services, fake Open-Meteo (chosen).** Four processes plus a build. Slower, and setup can fail for reasons unrelated to the test. It exercises the shipped code.
- **B. Demo stand-ins (`scripts/demo/stubs.mjs`).** Fast, but the planner is replaced by fixed answers, so a planner bug would pass. Rejected.

Personal judgment: A. The cost is the job's run time, which I expect to be a few minutes including the Chromium download.

## Design

**Stack script: `scripts/ui.sh`.** Starts the stack in the background, waits until each service answers, runs `npx playwright test` in `services/frontend`, and stops everything on exit. Steps, in order:

1. Fake Open-Meteo: `node scripts/ui/fake-open-meteo.mjs` on port 8099. It answers any `/v1/forecast` request with a valid payload: 9 daily days starting from today's UTC date, offset 0, units `mm`, fixed values. It records each request to a log file.
2. Registry on 127.0.0.1:8000 with `DATABASE_URL=sqlite:///<tmp>/registry.db`, seeded by `uv run python seed.py`.
3. Weather on 127.0.0.1:8001 with `PROVIDER_BASE_URL=http://127.0.0.1:8099`.
4. Planner on 127.0.0.1:8002 with `REGISTRY_URL` and `WEATHER_URL` pointing at 8000 and 8001.
5. Frontend: `npm run build`, then `npm run start -- -p 3000`, with `REGISTRY_URL`, `WEATHER_URL`, `PLANNER_URL`, `REQUEST_TIMEOUT_MS=60000`.
6. Readiness: poll each `/health` (the frontend's `/`), up to 60 seconds, as `deploy/remote.sh` does.

The script writes all state to a temporary directory, so it never touches `registry.db` in the repo. Environment values are set on the command line, not in `.env` files.

**Test: `services/frontend/tests/e2e/north-block.spec.ts`.**
- `page.goto('/')`.
- `page.getByRole('link', { name: 'North block' }).click()`.
- `expect(page.getByRole('heading', { name: 'North block' })).toBeVisible()`.
- `expect(page.getByText(/^(Water for .+ minutes|No irrigation today)$/)).toBeVisible()`.

The test accepts either recommendation text. Which one appears depends on the planner's engine, and the test does not check the number (the irrigation numbers are the engine's, not the test's).

**Fake check.** After the test, the script checks that the fake's log has at least one forecast request. This shows the forecast came from the fake, so the test really went through the weather service.

**Playwright setup.** `@playwright/test` added as a dev dependency of the frontend. `playwright.config.ts` with `baseURL` from `http://127.0.0.1:3000`, Chromium only, `trace: 'on-first-retry'`. The `tests/e2e` folder is excluded from vitest (`vitest.config.ts`), because vitest's default pattern also matches `*.spec.ts`.

**CI job `ui`** in `.github/workflows/ci.yaml`: checkout, uv, Node 22 with npm cache, `uv sync --locked` in the registry and planner and weather, `npm ci` in the frontend, `npx playwright install --with-deps chromium`, then `bash scripts/ui.sh`. On failure it uploads `services/frontend/test-results/` (traces and screenshots).

**Local and check script.** `scripts/check.sh` gets a `ui` suite that runs `bash scripts/ui.sh`, so the drift test sees it. The matrix does not run it, so it goes into the separate-suites list in the drift test.

## Constraints

- The test uses the frontend's real text: "North block" as the link and heading, and the two recommendation strings from `recommendation-card.tsx`.
- Chromium downloads on each run unless cached. Caching is not in this design; add it later if the job is slow.
- Ports 3000, 8000, 8001, 8002 and 8099 must be free. The script checks them first, as `scripts/demo.sh` does.

## Left to the builder

- Exact fake forecast values, as long as the payload parses under `provider.py`.
- The exact `wait` helper, if a shared one is not reused from `deploy/remote.sh`.

## Calls I made (for you to check)

- The job name `ui` is new, so the learner must add it to the required checks for `main` after it merges. The drift test's job count changes from 6 to 7, and the test is updated with it.
- The stack lives in `scripts/ui.sh` so the CI job and `check.sh` cannot drift apart.
- Only the real code runs in the job, except the fake provider and the browser.
