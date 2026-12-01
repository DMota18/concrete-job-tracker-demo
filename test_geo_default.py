"""Addresses with no state geocode as Massachusetts; stored text is untouched."""

import importlib

import pytest


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("18 Oak Lane, Worcester", "18 Oak Lane, Worcester, MA"),  # no state -> MA
        ("18 Oak Lane Worcester", "18 Oak Lane Worcester, MA"),
        ("18 Oak Lane, Worcester, MA 01609", "18 Oak Lane, Worcester, MA 01609"),  # kept
        ("40 Elm St, Hartford, CT", "40 Elm St, Hartford, CT"),  # other state kept
        ("12 Hill Rd, Nashua, New Hampshire", "12 Hill Rd, Nashua, New Hampshire"),
        ("9 Shore Dr, Providence, Rhode Island", "9 Shore Dr, Providence, Rhode Island"),
        ("77 Main St, Springfield, Massachusetts", "77 Main St, Springfield, Massachusetts"),
        (None, None),
        ("", None),
    ],
)
def test_geo_query_assumes_massachusetts(typed, expected):
    app_mod = importlib.import_module("app")
    assert app_mod._geo_query(typed) == expected


def test_create_geocodes_with_ma_but_stores_address_as_typed(monkeypatch, tmp_path):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setattr(Config, "BACKUP_ON_STARTUP", False)
    monkeypatch.setattr(Config, "APP_USERNAME", "boss")
    monkeypatch.setattr(Config, "APP_PASSWORD", "pw")
    monkeypatch.setattr(Config, "USING_DEFAULT_PASSWORD", False)
    app_mod = importlib.import_module("app")
    app_mod._pw_hash_cache.clear()
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)

    queries: list[str] = []

    def fake_geocode(q):
        queries.append(q)
        return (42.26, -71.80)

    monkeypatch.setattr(app_mod, "geocode", fake_geocode)
    c = app_mod.app.test_client()
    c.post("/login", data={"username": "boss", "password": "pw"})
    c.post("/leads", data={"name": "Geo Gina", "address": "18 Oak Lane, Worcester"})

    assert queries == ["18 Oak Lane, Worcester, MA"]  # geocoder got the MA default
    lead = app_mod.db.list_leads()[0]
    assert lead["address"] == "18 Oak Lane, Worcester"  # stored exactly as typed
    assert lead["latitude"] == 42.26
