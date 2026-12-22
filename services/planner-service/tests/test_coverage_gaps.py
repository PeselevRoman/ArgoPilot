"""Tests for the lines the plain suites never reach: the demo numbers script's entry points,
an unmapped HTTP status, and a coordinate too large for a float. No real network: the
upstreams are fakes, and the demo script writes only to a temporary file."""

import runpy
import sys

import pytest
from fastapi.testclient import TestClient

import demo_numbers
from tests.test_unhandled_errors import make_app
from upstream import UpstreamError, _coordinate


@pytest.fixture
def output_in_tmp(monkeypatch, tmp_path):
    # The real file is scripts/demo/plan_numbers.json. These tests must never rewrite it.
    target = tmp_path / "plan_numbers.json"
    monkeypatch.setattr(demo_numbers, "OUTPUT", target)
    return target


def test_main_writes_the_file_and_reports_it(output_in_tmp, capsys):
    assert demo_numbers.main([]) == 0

    assert output_in_tmp.read_text(encoding="utf-8") == demo_numbers.render(demo_numbers.build())
    assert "Wrote" in capsys.readouterr().out


def test_check_passes_when_the_file_is_current(output_in_tmp, capsys):
    demo_numbers.main([])
    capsys.readouterr()

    assert demo_numbers.main(["--check"]) == 0
    assert "up to date" in capsys.readouterr().out


def test_check_fails_when_the_file_is_out_of_date(output_in_tmp, capsys):
    output_in_tmp.write_text("{}\n", encoding="utf-8")

    assert demo_numbers.main(["--check"]) == 1
    assert "out of date" in capsys.readouterr().out


def test_check_fails_when_the_file_is_missing(output_in_tmp):
    assert not output_in_tmp.exists()

    assert demo_numbers.main(["--check"]) == 1


def test_running_the_script_with_check_exits_with_its_status(monkeypatch):
    # The committed file is current (test_demo_numbers checks that), so --check exits 0.
    monkeypatch.setattr(sys, "argv", ["demo_numbers.py", "--check"])

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(demo_numbers.__file__), run_name="__main__")

    assert exit_info.value.code == 0


def test_unmapped_http_status_keeps_fastapi_default_body():
    with TestClient(make_app()) as client:
        response = client.get("/http/418")

    # 418 is not a status the spec uses, so it is not wrapped as problem+json.
    assert response.status_code == 418
    assert response.json() == {"detail": "Specific"}
    assert response.headers["content-type"].startswith("application/json")


def test_coordinate_too_large_for_a_float_is_refused():
    huge = 10**400  # an int Python cannot turn into a float

    with pytest.raises(UpstreamError, match="too large"):
        _coordinate(huge, 180)
