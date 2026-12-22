# Dependency audit gate: design

Date: 2026-12-23. Part of P3 (`tasks/p3.md`, "Dependency audit"), on branch `p3-audit`. Decisions go in `docs/judgment-log-p3.md`, not here.

## Intent

A pull request fails its audit only when a locked dependency has a **critical** advisory. A `high` finding, or one the gate cannot grade, leaves the job green and is printed for review. A clean lockfile still proves the threshold, because the gate is tested with fixtures.

## Goals

- `npm audit --audit-level=critical` for the frontend, with its report checked.
- For each Python service (registry, weather, planner): `uv audit --locked --output-format json`, failing only on a critical advisory.
- Three fixture tests for the gate, as the spec lists: one critical finding exits non-zero, a worst finding of high exits 0, and the real lockfile report exits 0.
- The registry's current audit job (which fails on any advisory) is replaced by the gate.

## Non-goals

- No allowlist. The critical frontend finding is fixed by upgrading (decided by the learner).
- No change to the Python services' dependencies beyond what the gate needs.
- No coverage or Playwright work.

## Constraints

- Gate logic is stdlib-only Python, run with the registry's `.venv` (the same Python the scripts tests use).
- Severity rules, from the spec: an advisory is critical when its GHSA severity label is `CRITICAL`, or when its CVSS v3 base score is 9.0 or higher. With no score, look the id up (a person does this, the gate cannot). The gate prints advisories without a grade and passes (decided by the learner).
- Tests never use the network. The real lockfile test in CI is the only place `uv audit` reaches the advisory service.

## Approaches

1. **Gate in Python, one script for both tools (chosen).** One place for the threshold, one test suite.
2. **Shell with `jq`.** Simpler to start, but `jq` is not on the runners by default, and the CVSS arithmetic is awkward in shell.
3. **Two gates, one per tool.** Duplicates the threshold rules.

The learner chose 1 by answering the design questions.

## Design

- `scripts/audit_gate.py`: `python audit_gate.py npm <report.json>` and `python audit_gate.py uv <report.json>`. Prints each finding with its id, package and grade, then exits 1 if any finding is critical, else 0.
- The npm mode reads `vulnerabilities[*].severity` from `npm audit --json`. The `cross-spawn` critical finding is fixed first, so the frontend job passes on the real report.
- The uv mode reads the OSV-style findings from `uv audit --output-format json`. The severity comes from the advisory's `database_specific.severity` label. Without a label, it reads a CVSS v3 vector from `severity[].score` and computes the base score with a stdlib implementation tested against known vectors. Without either, it prints the finding as ungraded and does not fail.
- CI: one job per frontend and Python service, named `audit-<name>`, each running the real audit command, writing the report to a file, and running the gate on it. These jobs are not in `scripts/check.sh`, because they need the network. The matrix drift test skips names that start with `audit-`.
- The registry's `audit` job in `registry-service.yaml` is removed, replaced by the matrix job.

## Left to the builder

- The exact OSV field names in `uv audit`'s JSON. The registry has no advisories right now, so the first real finding confirms them. Fixtures are written to the OSV schema and this is recorded as a risk.
- The CVSS v3 formula, checked against published vectors.

## Verification

- `pytest` on the gate with fixtures: critical exits 1, high-only exits 0, clean exits 0, ungraded passes with a printed line.
- `npm audit --json` on the upgraded frontend shows no critical finding, and the frontend gate exits 0 on it.
- The real `uv audit` report for each Python service exits 0.
