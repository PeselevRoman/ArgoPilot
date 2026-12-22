"""Fail a dependency audit only on a critical advisory.

    python scripts/audit_gate.py npm  <report.json>   # output of: npm audit --json
    python scripts/audit_gate.py uv   <report.json>   # output of: uv audit --output-format json

Prints one line per finding (id, package, grade) and exits 1 if any finding is critical, else 0.
A finding is critical when its GHSA severity label is CRITICAL, or when its CVSS v3 base score is
9.0 or higher. A finding with neither a label nor a readable vector is printed as "ungraded" and
does not fail the gate: a person looks it up. Only critical fails; high never does.

Uses only the Python standard library, so it runs with any Python 3.12.
"""

import json
import math
import sys
from pathlib import Path

CRITICAL_SCORE = 9.0

# CVSS v3.x base-score weights, from the FIRST CVSS v3.1 specification, section 7.1.
_AV = {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}
_AC = {"L": 0.77, "H": 0.44}
_PR_UNCHANGED = {"N": 0.85, "L": 0.62, "H": 0.27}
_PR_CHANGED = {"N": 0.85, "L": 0.68, "H": 0.5}
_UI = {"N": 0.85, "R": 0.62}
_CIA = {"H": 0.56, "L": 0.22, "N": 0.0}


def cvss3_base_score(vector: str) -> float:
    """Return the CVSS v3.x base score for a vector such as CVSS:3.1/AV:N/AC:L/...

    Raises ValueError for anything that is not a complete, valid v3 vector.
    """
    parts = vector.split("/")
    if not parts or not parts[0].startswith("CVSS:3."):
        raise ValueError(f"not a CVSS v3 vector: {vector!r}")
    metrics = {}
    for item in parts[1:]:
        key, _, value = item.partition(":")
        if not value:
            raise ValueError(f"malformed metric {item!r} in {vector!r}")
        metrics[key] = value
    required = {"AV", "AC", "PR", "UI", "S", "C", "I", "A"}
    if set(metrics) != required:
        raise ValueError(f"missing or extra metrics in {vector!r}")

    try:
        changed = metrics["S"] == "C"
        if metrics["S"] not in ("U", "C"):
            raise KeyError("S")
        pr_table = _PR_CHANGED if changed else _PR_UNCHANGED
        av = _AV[metrics["AV"]]
        ac = _AC[metrics["AC"]]
        pr = pr_table[metrics["PR"]]
        ui = _UI[metrics["UI"]]
        c, i, a = (_CIA[metrics[k]] for k in ("C", "I", "A"))
    except KeyError as error:
        raise ValueError(f"bad metric value {error} in {vector!r}") from None

    iss = 1 - (1 - c) * (1 - i) * (1 - a)
    if changed:
        impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15
    else:
        impact = 6.42 * iss
    exploitability = 8.22 * av * ac * pr * ui
    if impact <= 0:
        return 0.0
    total = impact + exploitability if not changed else 1.08 * (impact + exploitability)
    return _roundup(min(total, 10.0))


def _roundup(value: float) -> float:
    """Smallest number, with one decimal, that is not less than value (CVSS v3.1 Roundup)."""
    as_int = round(value * 100000)
    if as_int % 10000 == 0:
        return as_int / 100000
    return (math.floor(as_int / 10000) + 1) / 10


def _grade_from_label(label: str) -> str | None:
    label = label.upper()
    if label == "CRITICAL":
        return "critical"
    if label in ("HIGH", "MODERATE", "MEDIUM", "LOW"):
        return "high" if label == "HIGH" else "other"
    return None


def grade_uv_advisory(advisory: dict) -> str:
    """Return "critical", "high", "other" or "ungraded" for one OSV-style uv advisory."""
    label = (advisory.get("database_specific") or {}).get("severity")
    if isinstance(label, str):
        graded = _grade_from_label(label)
        if graded is not None:
            return graded
    for entry in advisory.get("severity") or []:
        if entry.get("type") == "CVSS_V3" and isinstance(entry.get("score"), str):
            try:
                score = cvss3_base_score(entry["score"])
            except ValueError:
                return "ungraded"
            if score >= CRITICAL_SCORE:
                return "critical"
            return "high" if score >= 7.0 else "other"
    return "ungraded"


def _npm_findings(report: dict) -> list[tuple[str, str, str]]:
    findings = []
    for name, entry in (report.get("vulnerabilities") or {}).items():
        severity = str(entry.get("severity", "")).lower()
        grade = "critical" if severity == "critical" else ("high" if severity == "high" else "other")
        findings.append((name, name, grade))
    return findings


def _uv_findings(report: dict) -> list[tuple[str, str, str]]:
    findings = []
    for advisory in report.get("vulnerabilities") or []:
        package = (advisory.get("package") or {}).get("name", "?")
        findings.append((advisory.get("id", "?"), package, grade_uv_advisory(advisory)))
    return findings


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("npm", "uv"):
        print("usage: audit_gate.py {npm|uv} <report.json>", file=sys.stderr)
        return 2
    mode, path = argv
    report = json.loads(Path(path).read_text(encoding="utf-8"))
    findings = _npm_findings(report) if mode == "npm" else _uv_findings(report)

    failed = False
    for ident, package, grade in findings:
        print(f"{grade:9} {ident}  {package}")
        if grade == "ungraded":
            print(f"          ungraded: look up {ident} by hand; it does not fail the gate")
        if grade == "critical":
            failed = True
    if failed:
        print("critical advisory found: failing")
        return 1
    print(f"no critical advisory among {len(findings)} finding(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
