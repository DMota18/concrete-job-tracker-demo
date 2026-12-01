"""New intake fields from the paper form: mobile, email, city, zip, work_request."""

import importlib

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    return importlib.import_module("db")


def test_lead_roundtrips_new_fields(store):
    lid = store.insert_lead(
        {
            "name": "Full Form Fran",
            "phone": "555-0100",
            "mobile": "555-0199",
            "email": "fran@example.com",
            "address": "12 Elm St",
            "city": "Worcester",
            "zip": "01609",
            "work_request": "Stamped patio, ashlar slate, charcoal",
        }
    )
    lead = store.get_lead(lid)
    assert lead["mobile"] == "555-0199"
    assert lead["email"] == "fran@example.com"
    assert lead["city"] == "Worcester"
    assert lead["zip"] == "01609"
    assert "ashlar" in lead["work_request"]


def test_update_preserves_legacy_city_zip_mobile(store):
    # mobile/city/zip stopped being collected on the forms (2026-09-08), but a
    # lead that already has them must keep them through an edit.
    lid = store.insert_lead(
        {"name": "Edit Ed", "city": "Auburn", "zip": "01501", "mobile": "555-2"}
    )
    store.update_lead(lid, {"name": "Edit Ed", "email": "ed@x.com"})
    lead = store.get_lead(lid)
    assert lead["email"] == "ed@x.com"  # edited field took
    assert lead["city"] == "Auburn"  # legacy values untouched
    assert lead["zip"] == "01501"
    assert lead["mobile"] == "555-2"
    # Search still spans email, city, and zip.
    assert [r["id"] for r in store.search_leads("ed@x.com")] == [lid]
    assert [r["id"] for r in store.search_leads("01501")] == [lid]
    assert [r["id"] for r in store.search_leads("Auburn")] == [lid]


def test_webhook_parses_new_fields():
    mappings = importlib.import_module("mappings")
    parsed = mappings.parse_lead(
        {
            "Name": "Web Wendy",
            "Mobile": "555-0000",
            "Email": "wendy@example.com",
            "City": "Shrewsbury",
            "Zip": "01545",
            "Message": "Pool deck resurface",
        }
    )
    assert parsed["mobile"] == "555-0000"
    assert parsed["email"] == "wendy@example.com"
    assert parsed["city"] == "Shrewsbury"
    assert parsed["zip"] == "01545"
    assert parsed["work_request"] == "Pool deck resurface"


def test_lead_create_route_saves_new_fields(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setattr(Config, "BACKUP_ON_STARTUP", False)
    monkeypatch.setattr(Config, "GEOCODE_ENABLED", False)
    monkeypatch.setattr(Config, "APP_USERNAME", "boss")
    monkeypatch.setattr(Config, "APP_PASSWORD", "pw")
    monkeypatch.setattr(Config, "USING_DEFAULT_PASSWORD", False)
    app_mod = importlib.import_module("app")
    app_mod._pw_hash_cache.clear()
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    c = app_mod.app.test_client()
    c.post("/login", data={"username": "boss", "password": "pw"})
    r = c.post(
        "/leads",
        data={
            "name": "Route Rae",
            "phone": "555-1",
            "email": "rae@x.com",
            "address": "5 Main St, Millbury",
            "work_request": "New driveway",
            # no longer collected by the form; the route must ignore them
            "mobile": "555-9",
            "city": "Nowhere",
            "zip": "00000",
        },
    )
    assert r.status_code == 302
    lead = app_mod.db.list_leads()[0]
    assert lead["phone"] == "555-1"
    assert lead["email"] == "rae@x.com"
    assert lead["address"] == "5 Main St, Millbury"
    assert lead["work_request"] == "New driveway"
    assert lead["mobile"] is None  # dropped from the form
    assert lead["city"] is None
    assert lead["zip"] is None
