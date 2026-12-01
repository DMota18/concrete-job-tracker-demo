"""Accepting a quote auto-creates a job and puts it on the build board."""

import importlib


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


def test_accepting_quote_on_create_makes_job_and_board_card(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead({"name": "Signed Sam", "address": "1 Elm St", "job_type": "patio"})
    c.post(f"/leads/{lid}/quotes", data={"quote_amount": "4,500", "accepted": "true"})

    jobs = app_mod.db.jobs_for_lead(lid)
    assert len(jobs) == 1
    assert jobs[0]["final_revenue"] == 4500.0  # revenue pre-filled from the quote
    assert app_mod.schedule_db.exists_for_job(jobs[0]["id"]) is True  # on the board
    assert app_mod.db.get_lead(lid)["status"] == "won"


def test_pending_quote_makes_no_job(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead({"name": "Pending Pat"})
    c.post(f"/leads/{lid}/quotes", data={"quote_amount": "3000", "accepted": "false"})
    assert app_mod.db.jobs_for_lead(lid) == []


def test_accepting_quote_via_edit_promotes_once(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead({"name": "Later Larry"})
    qid = app_mod.db.insert_quote({"lead_id": lid, "quote_amount": 2000, "accepted": False})

    # Accept it via the edit route.
    c.post(f"/quotes/{qid}/edit", data={"quote_amount": "2000", "accepted": "true", "lead_id": lid})
    jobs = app_mod.db.jobs_for_lead(lid)
    assert len(jobs) == 1

    # Editing the accepted quote again must NOT create a second job.
    c.post(f"/quotes/{qid}/edit", data={"quote_amount": "2200", "accepted": "true", "lead_id": lid})
    assert len(app_mod.db.jobs_for_lead(lid)) == 1
    assert app_mod.schedule_db.exists_for_job(jobs[0]["id"]) is True
