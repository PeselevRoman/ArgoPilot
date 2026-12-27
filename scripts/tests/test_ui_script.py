"""Tests for scripts/ui.sh: its checks (--check), its port refusal and its fake-was-used check.

The full stack is not started here: the UI test runs it in CI. The tests use free local ports and
call the functions directly, with UI_SOURCE_ONLY=1, as the deploy tests do with remote.sh.

Run from the repository root, with the registry's Python:
    services/registry-service/.venv/bin/python -m pytest scripts/tests/test_ui_script.py
"""

import os
import socket
import subprocess
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT / "scripts" / "ui.sh"


def run_ui(args: list[str], **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(UI), *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        env={**os.environ, **env},
        timeout=60,
    )


def source_call(function: str, *args: str) -> subprocess.CompletedProcess:
    # UI_SOURCE_ONLY=1 makes ui.sh define its functions and return, without starting anything.
    return subprocess.run(
        ["bash", "-c", f'UI_SOURCE_ONLY=1; . "{UI}"; "$@"', "_", function, *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )


@contextmanager
def listening_socket():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen()
    try:
        yield server.getsockname()[1]
    finally:
        server.close()


def free_port() -> int:
    with listening_socket() as port:
        return port


def test_check_passes_when_the_ports_are_free_and_the_tools_exist():
    result = run_ui(["--check"], UI_PORTS=str(free_port()))

    assert result.returncode == 0, result.stdout + result.stderr


def test_check_refuses_a_port_in_use_and_names_it():
    with listening_socket() as port:
        result = run_ui(["--check"], UI_PORTS=str(port))

    assert result.returncode == 1
    assert f"Port {port} is already in use" in result.stdout


def test_check_fake_was_used_is_false_for_an_empty_log(tmp_path):
    log = tmp_path / "requests.log"
    log.write_text("")

    assert source_call("check_fake_was_used", str(log)).returncode == 1


def test_check_fake_was_used_is_false_when_the_log_is_missing(tmp_path):
    assert source_call("check_fake_was_used", str(tmp_path / "absent.log")).returncode == 1


def test_check_fake_was_used_is_true_when_a_request_is_logged(tmp_path):
    log = tmp_path / "requests.log"
    log.write_text("GET /v1/forecast?latitude=31.2\n")

    assert source_call("check_fake_was_used", str(log)).returncode == 0


# The services read their settings from the environment first, then from a .env file. CI has no
# .env files, so ui.sh must pass every setting the services require. A setting missing here fails
# the job at startup, which a local run hides, because the developer's .env supplies it.
OPTIONAL_SETTINGS = {"PROVIDER_API_KEY"}  # empty by default, so a service starts without it


def setting_names(service: str) -> set[str]:
    example = ROOT / "services" / service / ".env.example"
    names = set()
    for line in example.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            names.add(line.split("=", 1)[0].strip())
    return names


def test_ui_script_passes_every_required_setting_of_weather_and_planner():
    script = UI.read_text(encoding="utf-8")
    for service in ("weather-service", "planner-service"):
        for name in sorted(setting_names(service) - OPTIONAL_SETTINGS):
            assert f"{name}=" in script, f"{service} needs {name}, and ui.sh does not pass it"
