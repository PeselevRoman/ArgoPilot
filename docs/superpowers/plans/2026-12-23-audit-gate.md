# Dependency audit gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pull request fails its dependency audit only on a critical advisory, for the frontend and each Python service.

**Architecture:** One stdlib-only script, `scripts/audit_gate.py`, reads an `npm audit --json` or `uv audit --output-format json` report and exits 1 only on a critical finding. CI runs the real audit for each service in its own `audit-<name>` job, and the gate's tests use fixtures.

**Tech Stack:** Python 3.12 (stdlib only), pytest, npm audit, uv audit, GitHub Actions.

**Spec:** [docs/superpowers/specs/2026-12-23-audit-gate-design.md](../specs/2026-12-23-audit-gate-design.md)

## Global Constraints

- Critical: GHSA label `CRITICAL`, or CVSS v3 base score 9.0 or higher. No label and no vector: printed as ungraded, not a failure.
- `high` never fails a job.
- Tests never use the network.
- No allowlist. The `cross-spawn` critical finding is fixed by upgrading.
- Python 3.12, stdlib only in the gate.
- Do not read any `.env` file.

## Review Focus

- A report with a critical finding in one package and a high in another must still fail. Covered by Task 2 (mixed report test).
- A CVSS vector that is malformed must not crash the gate or pass silently as critical. Covered by Task 2 (malformed vector test: it is ungraded and printed).
- An npm report with no `vulnerabilities` key (no findings at all) must exit 0. Covered by Task 2 (clean npm report test).

---

### Task 1: Upgrade the critical `cross-spawn` finding

**Files:**
- Modify: `services/frontend/package-lock.json` (only the `cross-spawn` entries)

**Interfaces:**
- Consumes: the current lockfile.
- Produces: a lockfile where `npm audit --audit-level=critical` exits 0.

- [ ] **Step 1: Confirm the finding**

Run: `cd services/frontend && npm audit --audit-level=critical`
Expected: exit 1, listing `cross-spawn`.

- [ ] **Step 2: Upgrade only `cross-spawn`**

Run: `cd services/frontend && npm audit fix --package-lock-only` and read what it changes. If it changes packages other than `cross-spawn`, stop and ledger it, then use `npm install cross-spawn@<fixed-version> --save-dev --package-lock-only` with the version npm audit reports as the fix, and leave everything else alone.

- [ ] **Step 3: Verify**

Run: `cd services/frontend && npm audit --audit-level=critical && npm ci && npm test && npm run lint && npx next typegen && npx tsc --noEmit`
Expected: every command exits 0.

- [ ] **Step 4: Commit**

```bash
git add services/frontend/package-lock.json
git commit -m "Upgrade cross-spawn past its critical advisory"
```

### Task 2: The gate script and its fixture tests

**Files:**
- Create: `scripts/audit_gate.py`
- Test: `scripts/tests/test_audit_gate.py`
- Create: `scripts/tests/audit_fixtures/npm_critical.json`, `npm_high_only.json`, `npm_clean.json`, `uv_critical_label.json`, `uv_critical_vector.json`, `uv_high_only.json`, `uv_ungraded.json`, `uv_malformed_vector.json`, `uv_clean.json`

**Interfaces:**
- Consumes: nothing.
- Produces: `main(argv: list[str]) -> int`, where `argv` is `[mode, report_path]` and the return value is the exit code. Helpers: `grade_uv_advisory(advisory: dict) -> str` returning `"critical"`, `"high"`, `"other"` or `"ungraded"`, and `cvss3_base_score(vector: str) -> float` (raises `ValueError` on a malformed vector).

- [ ] **Step 1: Write the failing tests**

Tests call `main(["npm", path])` and `main(["uv", path])` on each fixture and assert the exit code: critical fixtures 1, high-only and clean and ungraded and malformed-vector fixtures 0. `cvss3_base_score` is asserted against three published vectors (for example the 9.8 vector `CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H`). The malformed-vector fixture's output must contain the advisory id and the word `ungraded`.

- [ ] **Step 2: Run tests to verify they fail**

Run: `services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_audit_gate.py`
Expected: FAIL, the script does not exist yet.

- [ ] **Step 3: Implement `scripts/audit_gate.py`**

Read the report as JSON. For `npm`, walk `vulnerabilities` and grade each entry by its `severity`. For `uv`, walk `vulnerabilities` and grade each by `grade_uv_advisory`, which checks `database_specific.severity`, then the `severity` array's CVSS v3 vector. Print one line per finding: id, package, grade. Return 1 if any finding is `critical`, else 0.

- [ ] **Step 4: Run tests to verify they pass**

Run: `services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_audit_gate.py`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/audit_gate.py scripts/tests/test_audit_gate.py scripts/tests/audit_fixtures
git commit -m "Add the audit gate with fixture tests"
```

### Task 3: CI jobs for the audits

**Files:**
- Modify: `.github/workflows/ci.yaml` (add `audit-*` jobs)
- Modify: `.github/workflows/registry-service.yaml` (remove the `audit` job; the file then has no jobs and is deleted)
- Modify: `scripts/tests/test_ci_workflow.py` (skip `audit-` names in the drift test)

**Interfaces:**
- Consumes: `scripts/audit_gate.py` (Task 2) and the upgraded lockfile (Task 1).
- Produces: jobs `audit-frontend`, `audit-registry`, `audit-weather`, `audit-planner`, each running the real audit and then the gate on its report.

- [ ] **Step 1: Update the drift test first**

Make the drift test ignore matrix names starting with `audit-`. Run it: expect PASS with no change to the matrix yet.

- [ ] **Step 2: Add the audit jobs**

In `ci.yaml`, one job per service, with `timeout-minutes: 20`. Python jobs run `uv sync --locked`, then `uv audit --locked --output-format json > report.json`, then `python scripts/audit_gate.py uv report.json`. The frontend job runs `npm ci`, then `npm audit --json > report.json || true`, then `python scripts/audit_gate.py npm report.json`. Python 3.12 is set up with `setup-uv`. The `|| true` on npm is needed because `npm audit` exits non-zero on any finding; the gate is what decides.

- [ ] **Step 3: Remove the registry's audit job**

Delete `.github/workflows/registry-service.yaml` (its only job is the audit, now in `ci.yaml`).

- [ ] **Step 4: Verify**

Run: `scripts/check.sh --no-build` and the workflow tests. Expected: all pass. Then open the pull request and read the audit checks on GitHub (they need the network, so they cannot run here).

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/ci.yaml scripts/tests/test_ci_workflow.py
git rm .github/workflows/registry-service.yaml
git commit -m "Run the dependency audits in CI through the gate"
```

## Self-review

- Spec coverage: frontend and three Python services (Task 3), the critical threshold (Task 2), the three fixture cases (Task 2), the registry audit replaced (Task 3), the cross-spawn upgrade (Task 1).
- Names: `main`, `grade_uv_advisory`, `cvss3_base_score` are used the same way in the tests and the script.
- Open choices for the builder: the exact OSV fields, recorded as a risk because the registry has no advisories yet.
