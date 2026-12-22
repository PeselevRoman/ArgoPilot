# Judgment log: P3

Decisions for the third assignment (`tasks/p3.md`). Decisions from P1 are in [`judgment-log.md`](judgment-log.md), and from P2 in [`judgment-log-p2.md`](judgment-log-p2.md). Where a P3 decision overrides an earlier one, the entry says so.

## CI runs as one matrix workflow, one job per service

- **Question:** How should CI cover all four services?
- **Suggested:** One workflow file with a matrix, one job per service. Labelled as personal judgment.
- **Decision:** One workflow file runs each service's tests as a matrix job. Each service's result is its own check on the pull request.
- **Why:** The setup is written once, a new service is one list entry, and each service can be a required check. Trade-off: the commands are also in `scripts/check.sh`, so the two must be kept in step.

## The photo feature is out of scope for P3

- **Question:** Does P3 include the photo feature (S3 tests, the bucket and region in the deploy)?
- **Suggested:** Not applicable; this is the learner's decision.
- **Decision:** The photo feature and its S3 tests are out of scope for P3. The deploy does not pass the bucket name, region, or the registry's S3 role.
- **Why:** The learner asked to ignore it. The P3 spec's bonus section and the S3 bullet under Deploy are removed for this reason.

## CI jobs are one per check, not one per service

- **Question:** The first entry says one job per service. What is each matrix job?
- **Suggested:** One job per check, with the names of the suites in `scripts/check.sh`. Labelled as personal judgment.
- **Decision:** Each matrix job runs one suite from `scripts/check.sh`: registry, weather, planner, frontend-tests, frontend-lint, frontend-types, frontend-build. This overrides the wording "one job per service" in the first entry above; the matrix approach itself stands.
- **Why:** A service has several checks (the frontend has four), and each check should show as its own result on the pull request. A drift test in `scripts/tests/test_ci_workflow.py` keeps the matrix and `check.sh` in step.

## The frontend and the scripts job use Node 22

- **Question:** Which Node version should CI use? The repo does not pin one.
- **Suggested:** Node 22, the current even-numbered LTS line when this was written. Labelled as personal judgment.
- **Decision:** CI uses Node 22 for the frontend jobs and the scripts job (`actions/setup-node`, version `'22'`).
- **Why:** It is a current LTS line, and the frontend's tests, lint, types and build all passed locally on Node 22.22. Next.js 16's minimum Node version was not checked. Trade-off: if the repo later pins a different Node version, the workflow must change with it.

## The registry's test job moves into the CI matrix

- **Question:** The registry already had a `test` job in `registry-service.yaml`. Keep it, or move it into the new matrix?
- **Suggested:** Move it, so the registry's tests run once per pull request. Labelled as personal judgment.
- **Decision:** The `test` job is removed from `.github/workflows/registry-service.yaml`. The registry's tests run as the `registry` matrix job in `ci.yaml`. The `audit` job stays where it is.
- **Why:** Keeping both would run the same tests twice on every pull request.

## The demo and scripts tests run in their own job

- **Question:** Should the demo stand-in tests and the scripts tests be matrix entries too?
- **Suggested:** A separate job, because they need Python and Node together. Labelled as personal judgment.
- **Decision:** One job named `scripts` runs `node --test scripts/demo/stubs.test.mjs` and `pytest scripts/tests` with the registry's environment. It is not a matrix entry.
- **Why:** The job needs both toolchains at once, which a matrix entry (one kind per entry) does not provide. It mirrors the `demo-stubs` and `scripts` suites of `scripts/check.sh`.

## The frontend type check generates Next's route types first

- **Question:** Does the frontend type check pass on a clean checkout, where `.next` does not exist?
- **Suggested:** No. The check runs `npx next typegen` before `tsc`, so the generated route types exist. `check.sh` runs the same command. Labelled as personal judgment.
- **Decision:** The `frontend-types` matrix entry runs `npx next typegen && npx tsc --noEmit`, and `scripts/check.sh` runs the same command.
- **Why:** `LayoutProps` and `PageProps` come from `.next`, which is not committed. A clean runner failed on them. Trade-off: the type check takes a little longer.
