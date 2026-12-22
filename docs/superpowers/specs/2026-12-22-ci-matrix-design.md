# CI as one matrix workflow: design

Date: 2026-12-22. Part of P3 (`tasks/p3.md`). Decisions go in `docs/judgment-log-p3.md`, not here.

## Intent

Every pull request to `main` runs every automated check of the project, and each check shows as its own result on the pull request. Today only the registry's tests run in CI, while `scripts/check.sh` runs seven suites locally.

## Goals

- Every suite that `scripts/check.sh` runs also runs in CI: registry, weather and planner tests; frontend tests, lint, types and build; the demo stand-in tests; the scripts tests.
- One result per check on the pull request, so a failure names the part that broke.
- Adding a service means adding one entry to a list.

## Non-goals

- No deploy and no push trigger. Those belong to the deploy part of P3.
- No coverage gate, no Playwright job, no audit gate. Those are later steps in P3.
- No change to `scripts/check.sh`. It stays the local tool.
- No path filters on the workflow. A skipped check can block a merge when branch protection requires it.

## Constraints

- Python 3.12, from the root `.python-version`.
- Node: no version is pinned in the repo. Node 22 is my call (personal judgment). Next.js 16 needs a Node version at or above its minimum, which the builder confirms at build time.
- Dependencies are locked: `uv sync --locked` for Python, `npm ci` for the frontend.
- The CI runner has no `.env` files (they are not committed), so every test must run without them. The builder confirms this for weather and planner, which have not been run this way yet.

## Approaches

1. **One workflow file per service.** Simple to read, but the setup is repeated in each file and drifts.
2. **One job running `scripts/check.sh`.** One place for the commands, but the suites run one after another, and the pull request shows one result.
3. **One workflow with a matrix, one job per check (chosen).** Setup is written once, each check runs in parallel and shows separately. Cost: the commands are written in the workflow and in `check.sh`, so they must be kept in step.

The user chose 3.

## Design

One new file, `.github/workflows/ci.yaml`, triggered on `pull_request` to `main`, as the existing registry file is.

**Matrix entries mirror the `check.sh` suites one to one.** Each entry has a name, a kind (`python` or `node`), a working directory, and a command:

| Entry | Kind | Directory | Command |
|---|---|---|---|
| registry | python | `services/registry-service` | `uv run pytest` |
| weather | python | `services/weather-service` | `uv run pytest` |
| planner | python | `services/planner-service` | `uv run pytest` |
| frontend-tests | node | `services/frontend` | `npm test` |
| frontend-lint | node | `services/frontend` | `npm run lint` |
| frontend-types | node | `services/frontend` | `npx tsc --noEmit` |
| frontend-build | node | `services/frontend` | `npm run build` |

Each job installs only what its kind needs: `astral-sh/setup-uv` with its cache enabled and `uv sync --locked` for Python; `actions/setup-node` with its npm cache and `npm ci` for Node. Steps for the other kind are skipped with `if:`.

**The demo and scripts suites are one separate job, not a matrix entry.** They need both toolchains. The job syncs the registry's environment, which `check.sh` also expects, then runs `node --test scripts/demo/stubs.test.mjs` and `pytest scripts/tests` with that environment.

**The registry's `test` job moves into the matrix.** `registry-service.yaml` keeps its `audit` job unchanged, so the registry's tests do not run twice.

**Permissions and timeouts.** `permissions: contents: read` on the workflow. A `timeout-minutes` on each job. Both are my call, cheap, and reduce risk.

**Action versions.** The new file uses the same major tags as the existing file (`checkout@v7`, `setup-uv@v7`). Pinning to commit SHAs is a later hardening step, because I cannot verify current SHAs from here.

## Left to the builder

- Exact `setup-node` and `setup-uv` input names for the chosen versions.
- Whether weather and planner tests pass on a clean runner without `.env` files.
- The exact name each matrix entry shows as on the pull request, for the branch protection step later.

## Verification

- The workflow file is valid YAML and GitHub accepts it on the pull request.
- Each matrix entry passes on the pull request, and a deliberately broken test in a throwaway commit fails only its own entry. The throwaway commit is then removed.
- `scripts/check.sh` still passes locally.
