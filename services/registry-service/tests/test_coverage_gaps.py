"""Tests for the registry's lines that the other tests do not reach.

Each test asserts a result. The two race tests reproduce the narrow window where another request
takes a plot name between the check and the insert: the first name check is made to pass, so the
database's unique constraint is what refuses the write, and the second check must then report 409.
"""

import asyncio
import runpy
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql, sqlite
from starlette.exceptions import HTTPException as StarletteHTTPException

import db
import plots
import seed
import tables
from errors import http_exception_handler
from main import app
from seed import create_schema

client = TestClient(app)


def new_farm(name: str = "Race farm") -> str:
    response = client.post("/v1/farms", json={"name": name})
    assert response.status_code == 201
    return response.json()["id"]


def plot_body(farm_id: str, **overrides) -> dict:
    body = {
        "farm_id": farm_id,
        "name": "North block",
        "area_m2": 1000,
        "crop_id": "tomato",
        "planting_date": "2026-03-01",
        "soil_id": "loam",
        "row_spacing_m": 1.5,
        "emitter_spacing_m": 0.4,
        "emitter_id": "dripnet-pc-1.0",
        "lat": 31.25,
        "lon": 34.79,
    }
    body.update(overrides)
    return body


def first_check_passes_then_second_sees_the_name(monkeypatch) -> None:
    """Make the first name check report the name free, and every later check report it taken."""
    real = plots.name_taken
    calls = {"n": 0}

    def fake(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return False
        return real(*args, **kwargs)

    monkeypatch.setattr(plots, "name_taken", fake)


# ---- db.py: a SQLite path that is not rewritten -------------------------------------------------

def test_normalize_leaves_an_absolute_sqlite_path_unchanged():
    assert db._normalize("sqlite:////var/lib/agropilot/registry.db") == "sqlite:////var/lib/agropilot/registry.db"


def test_normalize_leaves_the_in_memory_sqlite_url_unchanged():
    assert db._normalize("sqlite:///:memory:") == "sqlite:///:memory:"


# ---- tables.py: the UUID column type with a NULL value ------------------------------------------

@pytest.mark.parametrize("dialect", [sqlite.dialect(), postgresql.dialect()])
def test_uuid_column_keeps_null_as_null(dialect):
    column_type = tables.UuidId()
    assert column_type.process_bind_param(None, dialect) is None
    assert column_type.process_result_value(None, dialect) is None


# ---- errors.py: an HTTP status the spec does not use -------------------------------------------

def test_unknown_http_status_gets_fastapi_default_response():
    request = None  # the default handler does not read the request for a plain detail
    exc = StarletteHTTPException(status_code=418, detail="teapot")
    response = asyncio.run(http_exception_handler(request, exc))
    assert response.status_code == 418
    assert response.body == b'{"detail":"teapot"}'
    assert response.media_type == "application/json"


# ---- plots.py: the unique-name race on create and update ---------------------------------------

def test_create_plot_reports_409_when_another_request_takes_the_name(test_db, monkeypatch):
    farm_id = new_farm()
    assert client.post("/v1/plots", json=plot_body(farm_id)).status_code == 201

    first_check_passes_then_second_sees_the_name(monkeypatch)
    response = client.post("/v1/plots", json=plot_body(farm_id))

    assert response.status_code == 409
    assert response.json()["detail"] == "Plot name already used on this farm"
    assert response.json()["code"] == "CONFLICT"


def test_update_plot_reports_409_when_another_request_takes_the_name(test_db, monkeypatch):
    farm_id = new_farm()
    first = client.post("/v1/plots", json=plot_body(farm_id, name="Taken name"))
    second = client.post("/v1/plots", json=plot_body(farm_id, name="Other name"))
    assert first.status_code == 201 and second.status_code == 201

    first_check_passes_then_second_sees_the_name(monkeypatch)
    response = client.patch(f"/v1/plots/{second.json()['id']}", json={"name": "Taken name"})

    assert response.status_code == 409
    assert response.json()["detail"] == "Plot name already used on this farm"
    # The rejected change was not written: the plot keeps its old name.
    assert client.get(f"/v1/plots/{second.json()['id']}").json()["name"] == "Other name"


def name_check_always_passes(monkeypatch) -> None:
    """The name check reports every name free, so the database's unique constraint decides."""
    monkeypatch.setattr(plots, "name_taken", lambda *args, **kwargs: False)


def reference_check_fails_after_the_first_call(monkeypatch, detail: str) -> None:
    """The first reference check passes (before the insert). The re-check after a failed insert
    finds the farm gone, as if another request had deleted it."""
    real = plots.check_references
    calls = {"n": 0}

    def fake(conn, body):
        calls["n"] += 1
        if calls["n"] == 1:
            return real(conn, body)
        raise HTTPException(status_code=422, detail=detail)

    monkeypatch.setattr(plots, "check_references", fake)


def test_create_plot_reports_422_when_the_farm_is_deleted_during_the_race(test_db, monkeypatch):
    farm_id = new_farm()
    assert client.post("/v1/plots", json=plot_body(farm_id)).status_code == 201

    name_check_always_passes(monkeypatch)
    reference_check_fails_after_the_first_call(monkeypatch, "Unknown farm")
    response = client.post("/v1/plots", json=plot_body(farm_id))

    assert response.status_code == 422
    assert response.json()["detail"] == "Unknown farm"


def test_update_plot_reports_422_when_the_farm_is_deleted_during_the_race(test_db, monkeypatch):
    farm_id = new_farm()
    first = client.post("/v1/plots", json=plot_body(farm_id, name="Taken name"))
    second = client.post("/v1/plots", json=plot_body(farm_id, name="Other name"))
    assert first.status_code == 201 and second.status_code == 201

    name_check_always_passes(monkeypatch)
    reference_check_fails_after_the_first_call(monkeypatch, "Unknown farm")
    response = client.patch(f"/v1/plots/{second.json()['id']}", json={"name": "Taken name"})

    assert response.status_code == 422
    assert response.json()["detail"] == "Unknown farm"


def test_create_plot_re_raises_a_database_error_it_cannot_explain(test_db, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    farm_id = new_farm()
    assert client.post("/v1/plots", json=plot_body(farm_id)).status_code == 201

    name_check_always_passes(monkeypatch)
    with pytest.raises(IntegrityError):
        client.post("/v1/plots", json=plot_body(farm_id))


def test_update_plot_re_raises_a_database_error_it_cannot_explain(test_db, monkeypatch):
    # The name check passes and the references are fine, yet the insert fails on the unique
    # constraint. Nothing explains the failure, so it is not hidden as a 409 or a 422.
    from sqlalchemy.exc import IntegrityError

    farm_id = new_farm()
    first = client.post("/v1/plots", json=plot_body(farm_id, name="Taken name"))
    second = client.post("/v1/plots", json=plot_body(farm_id, name="Other name"))
    assert first.status_code == 201 and second.status_code == 201

    name_check_always_passes(monkeypatch)
    with pytest.raises(IntegrityError):
        client.patch(f"/v1/plots/{second.json()['id']}", json={"name": "Taken name"})


# ---- seed.py: create_schema and the script's entry point ---------------------------------------

def test_create_schema_builds_all_tables_on_an_empty_database(empty_db):
    engine = db.get_engine()
    create_schema(engine)
    names = set(inspect(engine).get_table_names())
    assert set(tables.metadata.tables) <= names


def test_running_the_seed_script_loads_the_sample_data_and_exits_0(empty_db, capsys):
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_path(str(Path(seed.__file__)), run_name="__main__")
    assert exit_info.value.code == 0
    assert "Seeded" in capsys.readouterr().out
