"""Edit / delete / search / reseal coverage."""

import importlib

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    return importlib.import_module("db")


def test_update_lead(store):
    lid = store.insert_lead({"name": "Old Name", "job_type": "patio", "status": "new"})
    store.update_lead(lid, {"name": "New Name", "job_type": "driveway", "status": "won"})
    lead = store.get_lead(lid)
    assert lead["name"] == "New Name"
    assert lead["job_type"] == "driveway"
    assert lead["status"] == "won"


def test_delete_lead_cascades(store):
    lid = store.insert_lead({"name": "Gone"})
    qid = store.insert_quote({"lead_id": lid, "quote_amount": 100})
    jid = store.insert_job({"lead_id": lid, "quote_id": qid})
    store.insert_job_specs({"job_id": jid, "square_footage": 500})

    returned = store.delete_lead(lid)
    assert returned == [jid]  # job ids handed back for schedule cleanup
    assert store.get_lead(lid) is None
    assert store.quotes_for_lead(lid) == []
    assert store.jobs_for_lead(lid) == []
    assert store.specs_for_job(jid) == []


def test_search_leads(store):
    store.insert_lead({"name": "Maria Delgado", "phone": "555-0142", "address": "18 Oak Ln"})
    store.insert_lead({"name": "Tom Barnes", "phone": "555-0199", "address": "9 Mill Rd"})
    assert [r["name"] for r in store.search_leads("maria")] == ["Maria Delgado"]
    assert [r["name"] for r in store.search_leads("Oak")] == ["Maria Delgado"]
    assert [r["name"] for r in store.search_leads("0199")] == ["Tom Barnes"]
    assert store.search_leads("nobody") == []


def test_update_and_delete_quote_job_spec(store):
    lid = store.insert_lead({"name": "X"})
    qid = store.insert_quote({"lead_id": lid, "quote_amount": 100, "accepted": False})
    store.update_quote(qid, {"quote_amount": 250, "accepted": True})
    assert store.quotes_for_lead(lid)[0]["quote_amount"] == 250
    assert store.quotes_for_lead(lid)[0]["accepted"] == 1

    jid = store.insert_job({"lead_id": lid, "quote_id": qid, "final_revenue": 100})
    store.update_job(jid, {"final_revenue": 999, "month": "May"})
    assert store.jobs_for_lead(lid)[0]["final_revenue"] == 999

    sid = store.insert_job_specs({"job_id": jid, "square_footage": 1})
    store.delete_job_specs(sid)
    assert store.specs_for_job(jid) == []

    store.delete_quote(qid)
    assert store.quotes_for_lead(lid) == []
    # job's quote_id was nulled, job itself remains
    assert store.get_job(jid)["quote_id"] is None

    store.delete_job(jid)
    assert store.get_job(jid) is None


# ---- Route-level ----------------------------------------------------------
def _client(monkeypatch, tmp_path):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setattr(Config, "BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(Config, "BACKUP_ON_STARTUP", False)
    monkeypatch.setattr(Config, "APP_USERNAME", "boss")
    monkeypatch.setattr(Config, "APP_PASSWORD", "pw")
    monkeypatch.setattr(Config, "USING_DEFAULT_PASSWORD", False)
    monkeypatch.setattr(Config, "GEOCODE_ENABLED", False)
    app_mod = importlib.import_module("app")
    app_mod._pw_hash_cache.clear()
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    c = app_mod.app.test_client()
    c.post("/login", data={"username": "boss", "password": "pw"})
    return app_mod, c


def test_reseal_route_creates_reseal_lead(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    r = c.post(
        "/reseal",
        data={"name": "Repeat Cust", "square_footage": "800", "existing_finish": "stamped"},
    )
    assert r.status_code == 302
    lead = app_mod.db.list_leads()[0]
    assert lead["job_type"] == "reseal"
    assert "800" in (lead["notes"] or "")
    assert "stamped" in (lead["notes"] or "")


def test_delete_lead_route_removes_schedule_card(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead({"name": "ToDelete"})
    jid = app_mod.db.insert_job({"lead_id": lid})
    app_mod.schedule_db.add_scheduled_job({"customer": "ToDelete", "ref_job_id": jid})
    assert app_mod.schedule_db.exists_for_job(jid) is True

    r = c.post(f"/leads/{lid}/delete")
    assert r.status_code == 302
    assert app_mod.db.get_lead(lid) is None
    assert app_mod.schedule_db.exists_for_job(jid) is False  # card cleaned up
