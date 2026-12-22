"""Tests for deploy/remote.sh: the health check, the registry table check, and the seed skip.

The script is loaded with REMOTE_SH_SOURCE_ONLY=1, which defines its functions and stops before
the deploy. Nothing here reaches a real instance, a real Docker, or the network: docker and uv are
fake programs on PATH, and the health check talks to a local HTTP server.

Run from the repository root, with the registry's Python:
    services/registry-service/.venv/bin/python -m pytest -q scripts/tests/test_remote_sh.py
"""

import http.server
import os
import socket
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
REMOTE_SH = ROOT / "deploy" / "remote.sh"


def run_functions(code: str, path_dir: Path | None = None, env_extra: dict[str, str] | None = None, timeout: int = 30):
    """Source remote.sh in source-only mode, then run `code` in the same bash."""
    env = {**os.environ, "REMOTE_SH_SOURCE_ONLY": "1", "DOCKER_CMD": "docker", **(env_extra or {})}
    if path_dir is not None:
        env["PATH"] = f"{path_dir}{os.pathsep}{env['PATH']}"
    script = f'source "{REMOTE_SH}"\n{code}\n'
    return subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, timeout=timeout)


def fake_program(directory: Path, name: str, body: str) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    program = directory / name
    program.write_text(f"#!/usr/bin/env bash\n{body}\n", encoding="utf-8")
    program.chmod(0o755)


class _Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the http.server name
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def log_message(self, *args):  # keep test output quiet
        pass


@pytest.fixture
def healthy_server():
    server = http.server.HTTPServer(("127.0.0.1", 0), _Health)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/health"
    server.shutdown()
    server.server_close()


def closed_port_url() -> str:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return f"http://127.0.0.1:{port}/health"


# ---- wait_for_health --------------------------------------------------------------------------

def test_wait_for_health_succeeds_when_the_url_answers_200(healthy_server):
    result = run_functions(f'wait_for_health registry "{healthy_server}"', env_extra={"HEALTH_TIMEOUT_SECONDS": "3"})
    assert result.returncode == 0, result.stdout + result.stderr


def test_wait_for_health_fails_and_names_the_unit_when_nothing_answers():
    result = run_functions(
        f'wait_for_health registry "{closed_port_url()}"',
        env_extra={"HEALTH_TIMEOUT_SECONDS": "3"},
    )
    assert result.returncode != 0
    assert "registry did not answer" in result.stdout + result.stderr


# ---- registry_has_tables ----------------------------------------------------------------------

def test_registry_has_tables_is_true_when_the_database_reports_tables(tmp_path):
    fake_program(tmp_path / "bin", "docker", 'echo 3')
    result = run_functions("registry_has_tables", path_dir=tmp_path / "bin")
    assert result.returncode == 0, result.stdout + result.stderr


def test_registry_has_tables_is_false_when_the_database_is_empty(tmp_path):
    fake_program(tmp_path / "bin", "docker", 'echo 0')
    result = run_functions("registry_has_tables", path_dir=tmp_path / "bin")
    assert result.returncode == 1, result.stdout + result.stderr


# ---- maybe_seed -------------------------------------------------------------------------------

def test_maybe_seed_skips_the_seed_when_tables_exist(tmp_path):
    marker = tmp_path / "uv-called"
    fake_program(tmp_path / "bin", "docker", 'echo 3')
    fake_program(tmp_path / "bin", "uv", f'touch "{marker}"')
    result = run_functions("maybe_seed", path_dir=tmp_path / "bin")
    assert result.returncode == 0, result.stdout + result.stderr
    assert not marker.exists()


def test_maybe_seed_runs_the_seed_when_the_database_is_empty(tmp_path):
    marker = tmp_path / "uv-called"
    fake_program(tmp_path / "bin", "docker", 'echo 0')
    fake_program(tmp_path / "bin", "uv", f'echo "$@" > "{marker}"')
    result = run_functions("maybe_seed", path_dir=tmp_path / "bin")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "seed.py" in marker.read_text()
