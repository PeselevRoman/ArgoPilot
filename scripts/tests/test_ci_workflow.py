"""Tests for .github/workflows/ci.yaml: its trigger, its permissions, and its matrix.

The matrix must name exactly the suites that scripts/check.sh runs, so a suite added or renamed
in one place cannot pass CI silently. The workflow is read with a small line-based reader, for
the fixed layout the workflow uses: each matrix entry is one line in flow style, for example
    - {name: registry, kind: python, dir: services/registry-service, run: uv run pytest}
PyYAML is not a dependency of the registry's environment, and this test must run in it.

Run from the repository root, with the registry's Python:
    services/registry-service/.venv/bin/python -m pytest scripts/tests/test_ci_workflow.py
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yaml"
CHECK_SH = ROOT / "scripts" / "check.sh"

# The suites that run in the matrix. demo-stubs and scripts run in the separate scripts job.
MATRIX_NAMES = [
    "registry",
    "weather",
    "planner",
    "frontend-tests",
    "frontend-lint",
    "frontend-types",
    "frontend-build",
]
SEPARATE_SUITES = {"demo-stubs", "scripts", "ui"}


def workflow_text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def matrix_entries() -> list[dict[str, str]]:
    """Return one dict per flow-style matrix entry line, e.g. {'name': 'registry', 'kind': ...}."""
    entries = []
    for line in workflow_text().splitlines():
        match = re.match(r"^\s*-\s*\{(.*)\}\s*$", line)
        if not match:
            continue
        entry = {}
        for pair in match.group(1).split(", "):
            key, _, value = pair.partition(": ")
            entry[key.strip()] = value.strip()
        entries.append(entry)
    return entries


def check_sh_suites() -> set[str]:
    # run_suite lines are indented inside the frontend-build `if`, so allow leading spaces.
    return set(re.findall(r"^\s*run_suite\s+(\S+)", CHECK_SH.read_text(encoding="utf-8"), re.MULTILINE))


def test_triggers_on_pull_request_to_main():
    text = workflow_text()
    assert re.search(r"^on:\n  pull_request:\n    branches: \[main\]\n", text, re.MULTILINE)


def test_permissions_are_read_only():
    assert re.search(r"^permissions:\n  contents: read\n", workflow_text(), re.MULTILINE)


def test_every_job_has_a_timeout():
    text = workflow_text()
    # Seven jobs: the matrix job, the scripts job, the ui job and four audit jobs, every one with a timeout.
    assert text.count("runs-on:") == text.count("timeout-minutes: 20") == 7


def test_matrix_names_are_the_check_sh_suites():
    names = [entry["name"] for entry in matrix_entries()]
    assert names == MATRIX_NAMES


def test_check_sh_suites_are_all_in_the_matrix_or_the_scripts_job():
    suites = check_sh_suites()
    assert suites - SEPARATE_SUITES == set(MATRIX_NAMES)
    assert SEPARATE_SUITES <= suites


def test_each_entry_has_a_valid_kind_a_directory_and_a_command():
    for entry in matrix_entries():
        assert entry["kind"] in {"python", "node"}, entry
        assert (ROOT / entry["dir"]).is_dir(), entry
        assert entry["run"], entry


def test_the_scripts_job_is_declared():
    assert re.search(r"^  scripts:\n", workflow_text(), re.MULTILINE)
