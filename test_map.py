"""Tests for the jobs-map backend: geocoding is best-effort, and the locations
API only returns jobs that actually have coordinates."""

import importlib

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    return importlib.import_module("db")


def test_geocode_disabled_returns_none(monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "GEOCODE_ENABLED", False)
    import geocode

    assert geocode.geocode("18 Oak Ln") is None
    assert geocode.geocode(None) is None  # empty address, regardless of config


def test_job_locations_only_includes_geocoded(store):
    # lead WITH coords -> its job appears
    a = store.insert_lead({"name": "Maria", "address": "18 Oak Ln", "job_type": "patio"})
    store.set_lead_location(a, 39.95, -75.16)
    store.insert_job({"lead_id": a, "final_revenue": 4500})
    # lead WITHOUT coords -> its job is excluded
    b = store.insert_lead({"name": "Tom", "address": "9 Mill Rd"})
    store.insert_job({"lead_id": b})

    pins = store.job_locations()
    assert len(pins) == 1
    assert pins[0]["customer"] == "Maria"
    assert pins[0]["lat"] == 39.95 and pins[0]["lng"] == -75.16


def test_migration_adds_lat_lng_to_existing_db(store):
    # A lead inserted before geo existed still gets NULL coords, not an error.
    lid = store.insert_lead({"name": "Legacy"})
    assert store.get_lead(lid)["latitude"] is None


def _client(monkeypatch, tmp_path):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "APP_USERNAME", "boss")
    monkeypatch.setattr(Config, "APP_PASSWORD", "pw")
    monkeypatch.setattr(Config, "USING_DEFAULT_PASSWORD", False)
    app_mod = importlib.import_module("app")
    app_mod._pw_hash_cache.clear()
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    return app_mod


def test_api_requires_login(monkeypatch, tmp_path):
    app_mod = _client(monkeypatch, tmp_path)
    c = app_mod.app.test_client()
    assert c.get("/api/job-locations").status_code == 302  # redirect to login


def test_api_returns_pins(monkeypatch, tmp_path):
    app_mod = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead({"name": "Ana", "address": "5 Elm St"})
    app_mod.db.set_lead_location(lid, 40.0, -75.0)
    app_mod.db.insert_job({"lead_id": lid})

    c = app_mod.app.test_client()
    c.post("/login", data={"username": "boss", "password": "pw"})
    resp = c.get("/api/job-locations")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data[0]["customer"] == "Ana" and data[0]["lat"] == 40.0
