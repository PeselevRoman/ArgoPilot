"""Structure tests for the deploy files: the systemd units, the environment templates,
deploy/remote.sh and .github/workflows/deploy.yaml.

These read the real files. They do not run the deploy: that needs the EC2 instance.

Run from the repository root, with the registry's Python:
    services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_deploy_files.py
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"
SYSTEMD = DEPLOY / "systemd"
ENV_TEMPLATES = DEPLOY / "env"
REMOTE_SH = DEPLOY / "remote.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "deploy.yaml"

# unit name -> the service folder it runs
UNITS = {"registry": "registry-service", "weather": "weather-service", "planner": "planner-service", "frontend": "frontend"}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def keys_of(text: str) -> set[str]:
    """The names on the KEY=value lines of an env file or template."""
    return set(re.findall(r"^([A-Z_][A-Z0-9_]*)=", text, re.MULTILINE))


def exec_start(unit_text: str) -> str:
    match = re.search(r"^ExecStart=(.*)$", unit_text, re.MULTILINE)
    assert match, "unit has no ExecStart line"
    return match.group(1)


# ---- systemd units ----------------------------------------------------------------------------

def test_there_are_exactly_four_units():
    assert {p.name for p in SYSTEMD.iterdir()} == {f"{name}.service" for name in UNITS}


def test_python_services_listen_on_localhost_only_at_their_ports():
    ports = {"registry": 8000, "weather": 8001, "planner": 8002}
    for name, port in ports.items():
        line = exec_start(read(SYSTEMD / f"{name}.service"))
        assert "--host 127.0.0.1" in line, name
        assert f"--port {port}" in line, name


def test_frontend_listens_on_all_addresses_at_port_3000():
    line = exec_start(read(SYSTEMD / "frontend.service"))
    assert "npm run start" in line
    assert "-p 3000" in line
    assert "-H 0.0.0.0" in line
    assert "127.0.0.1" not in line


def test_each_unit_runs_from_its_service_folder_as_ubuntu():
    for name, folder in UNITS.items():
        text = read(SYSTEMD / f"{name}.service")
        assert f"WorkingDirectory=/home/ubuntu/ArgoPilot/services/{folder}" in text, name
        assert "User=ubuntu" in text, name
        assert re.search(rf"^EnvironmentFile=/home/ubuntu/ArgoPilot/services/{folder}/\.env$", text, re.MULTILINE), name
        assert "Restart=on-failure" in text, name


# ---- environment templates --------------------------------------------------------------------

def test_there_is_one_template_per_service():
    assert {p.name for p in ENV_TEMPLATES.iterdir()} == {f"{name}.env.tmpl" for name in UNITS}


def test_template_keys_match_each_services_env_example():
    for name, folder in UNITS.items():
        example = keys_of(read(ROOT / "services" / folder / ".env.example"))
        template = keys_of(read(ENV_TEMPLATES / f"{name}.env.tmpl"))
        assert template == example, name


def test_only_the_registry_template_uses_the_database_password():
    assert "${POSTGRES_PASSWORD}" in read(ENV_TEMPLATES / "registry.env.tmpl")
    for name in ("weather", "planner", "frontend"):
        assert "POSTGRES_PASSWORD" not in read(ENV_TEMPLATES / f"{name}.env.tmpl"), name


# ---- deploy/remote.sh -------------------------------------------------------------------------

def test_remote_sh_has_a_bash_shebang_and_strict_mode():
    text = read(REMOTE_SH)
    assert text.startswith("#!/usr/bin/env bash")
    assert "set -euo pipefail" in text


def test_remote_sh_moves_the_repository_to_the_passed_commit():
    assert 'reset --hard "$SHA"' in read(REMOTE_SH)


def test_remote_sh_never_prints_the_password():
    for line in read(REMOTE_SH).splitlines():
        if "POSTGRES_PASSWORD" in line:
            assert not re.search(r"\b(echo|printf)\b", line), line
    assert "set -x" not in read(REMOTE_SH)


# ---- .github/workflows/deploy.yaml ------------------------------------------------------------

def test_workflow_triggers_on_main_and_manually():
    text = read(WORKFLOW)
    assert re.search(r"^on:\n  push:\n    branches: \[main\]\n  workflow_dispatch:", text, re.MULTILINE)


def test_workflow_limits_permissions_timeout_and_concurrency():
    text = read(WORKFLOW)
    assert re.search(r"^permissions:\n  contents: read\n", text, re.MULTILINE)
    assert "timeout-minutes: 30" in text
    assert "group: deploy-production" in text
    assert "cancel-in-progress: false" in text


def test_workflow_passes_the_run_commit_to_the_script():
    assert "github.sha" in read(WORKFLOW)
