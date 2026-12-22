"""Tests for scripts/audit_gate.py: the critical threshold for npm and uv audit reports.

Fixtures are in scripts/tests/audit_fixtures/. The uv fixtures follow the OSV advisory format
(`database_specific.severity` for the GHSA label, `severity[].score` for a CVSS v3 vector). The
registry had no uv advisory when this was written, so that format is confirmed by the first real
finding, not by these tests alone.

Run from the repository root, with the registry's Python:
    services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_audit_gate.py
"""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).resolve().parent / "audit_fixtures"

_spec = importlib.util.spec_from_file_location("audit_gate", ROOT / "scripts" / "audit_gate.py")
audit_gate = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(audit_gate)


def gate(mode: str, fixture: str) -> int:
    return audit_gate.main([mode, str(FIXTURES / fixture)])


# ---- npm ---------------------------------------------------------------------------------------

def test_npm_with_a_critical_finding_fails(capsys):
    assert gate("npm", "npm_critical.json") == 1
    assert "cross-spawn" in capsys.readouterr().out


def test_npm_whose_worst_finding_is_high_passes():
    assert gate("npm", "npm_high_only.json") == 0


def test_npm_with_no_findings_passes():
    assert gate("npm", "npm_clean.json") == 0


# ---- uv: grading -------------------------------------------------------------------------------

def test_uv_with_a_critical_label_fails():
    assert gate("uv", "uv_critical_label.json") == 1


def test_uv_with_a_critical_vector_and_no_label_fails():
    assert gate("uv", "uv_critical_vector.json") == 1


def test_uv_whose_worst_finding_is_high_passes():
    assert gate("uv", "uv_high_only.json") == 0


def test_uv_with_a_critical_among_highs_fails(capsys):
    assert gate("uv", "uv_mixed.json") == 1
    assert "GHSA-hhhh-hhhh-hhhh" in capsys.readouterr().out


def test_uv_with_no_grade_passes_and_prints_it(capsys):
    assert gate("uv", "uv_ungraded.json") == 0
    out = capsys.readouterr().out
    assert "GHSA-eeee-eeee-eeee" in out
    assert "ungraded" in out


def test_uv_with_a_malformed_vector_passes_and_prints_it(capsys):
    assert gate("uv", "uv_malformed_vector.json") == 0
    out = capsys.readouterr().out
    assert "GHSA-ffff-ffff-ffff" in out
    assert "ungraded" in out


def test_uv_with_no_findings_passes():
    assert gate("uv", "uv_clean.json") == 0


# ---- CVSS v3 base score ------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("vector", "expected"),
    [
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:L/I:N/A:N", 5.3),
        ("CVSS:3.1/AV:L/AC:L/PR:L/UI:N/S:U/C:N/I:N/A:H", 5.5),
        ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H", 10.0),
    ],
)
def test_cvss3_base_score_matches_published_vectors(vector, expected):
    assert audit_gate.cvss3_base_score(vector) == pytest.approx(expected)


@pytest.mark.parametrize("vector", ["CVSS:3.1/AV:X/AC:L", "not a vector", ""])
def test_cvss3_base_score_rejects_malformed_vectors(vector):
    with pytest.raises(ValueError):
        audit_gate.cvss3_base_score(vector)
