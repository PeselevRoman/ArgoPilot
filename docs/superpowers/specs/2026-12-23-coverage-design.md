# API test coverage: design

Date: 2026-12-23. Part of P3 (`tasks/p3.md`, "API tests"), on branch `p3-coverage`. Decisions go in `docs/judgment-log-p3.md`, not here.

## Intent

Each of the three Python services (registry, weather, planner) is measured for **branch** coverage of its own code, and the test run fails if the number drops below the level the service has reached. The tests assert on results, not just on status codes, and they can run in parallel without sharing a database or a cache.

## Goals

- Branch coverage of each service's own code, close to 100%, with `fail_under` set to the number the service reaches.
- Any uncovered line is named in the pull request.
- The registry's PostgreSQL tests run in CI, so their code counts.
- An HTML coverage report is uploaded from every run, including failed runs.
- `pytest -n auto` runs the suites in parallel and they pass.

## Non-goals

- No coverage of test files, and no coverage of `scripts/` (the scripts have their own tests).
- No change to the registry's API or behaviour. Coverage tests describe current behaviour.
- No Playwright and no audit changes.

## Constraints

- Coverage counts the service's own code: `source = ["."]`, `omit = ["tests/*", ".venv/*"]`, `branch = true`.
- `pytest-cov` and `pytest-xdist` are dev dependencies of each service (learner's decision).
- The registry's CI job gets a PostgreSQL service container, with `TEST_DATABASE_URL` set to a database named `registry_test` (learner's decision).
- `demo_numbers.py` in the planner is tested, not excluded (learner's decision).
- Tests never use the network. Weather and planner tests use fakes for their upstreams (as they already do).

## Starting point (measured 2026-12-23)

Own code only, branch coverage, with PostgreSQL enabled for the registry:

| Service | Now | Missing lines and branches |
|---|---|---|
| registry | 97% | `db.py` 30→35; `errors.py` 42–44; `plots.py` 212, 267–268; `seed.py` 94–95, 138; `tables.py` 28, 35 |
| weather | about 98% | `errors.py` 41–43; `main.py` 40; `provider.py` 80; `forecast.py` 58→61, 65→69, 88→exit |
| planner | about 96% | `demo_numbers.py` 165–176, 180; `errors.py` 46–48; `upstream.py` 88–89 |

The weather and planner figures include the test files, so their real own-code figures are slightly lower. The first task measures them exactly.

## Approaches

1. **Per-service `pyproject.toml` coverage config, one number per service, enforced by `fail_under` in the test run (chosen).** Each service owns its threshold; the CI job fails when it drops.
2. **One shared coverage config at the repository root.** Fewer files, but the three services would share one threshold, and they are at different levels.
3. **Threshold in the CI workflow only.** Easy to change, but a local `pytest` would not enforce it.

Approach 1 is the one the learner's answers point to: each service owns its number.

## Design

- Each service's `pyproject.toml` gets `[tool.coverage.run]` (branch, source, omit) and `[tool.coverage.report]` (`fail_under`, `show_missing`, `skip_covered`).
- The `pytest` run in each service uses `--cov` through `addopts`, so a plain `uv run pytest` measures coverage.
- Tests for each missing line are written from the behaviour the code is meant to have, and each asserts a result.
- Parallel safety: each test gets its own database file (registry SQLite) or schema (registry PostgreSQL) and its own cache (weather, planner), using pytest fixtures with `tmp_path`. Shared module state is reset per test. The first task verifies this by running `pytest -n auto` and `pytest -p no:randomly`.
- CI: the existing `ci.yaml` test matrix entries run `uv run pytest --cov-report=html` and upload `htmlcov/` as an artifact with `if: always()`. The registry entry gets a `services: postgres` container and `TEST_DATABASE_URL`.

## Left to the builder

- The exact PostgreSQL image tag (the CI deploy used `postgres:16`; this uses the same).
- Whether each uncovered line is reachable through the public API or only through a unit test. A line reachable only through an internal function gets a unit test.

## Verification

- Each service's `pytest` prints the coverage table, with a `fail_under` equal to the number it reaches, and passes.
- `pytest -n auto` passes in each service.
- Any line still uncovered is listed by number in the pull request, with the reason.
- The CI matrix passes on the pull request, and the artifact contains `index.html`.
