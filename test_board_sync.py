"""Board actions (poured/completed) flow back to the analytics job record."""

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


def _signed_job(app_mod, c):
    """A lead with an accepted quote -> auto-created job + board card. Returns
    (lead_id, job_id, sched_id)."""
    lid = app_mod.db.insert_lead({"name": "Board Bob", "address": "9 Oak", "job_type": "driveway"})
    c.post(f"/leads/{lid}/quotes", data={"quote_amount": "9000", "accepted": "true"})
    jid = app_mod.db.jobs_for_lead(lid)[0]["id"]
    card = next(
        c for lane in app_mod.schedule_db.lanes().values() for c in lane if c["ref_job_id"] == jid
    )
    return lid, jid, card["id"]


def test_poured_sets_start_date(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    _lid, jid, sid = _signed_job(app_mod, c)
    app_mod.schedule_db.assign_day(sid, "pour", "2026-09-10", "08:00")

    c.post(f"/schedule/{sid}/advance", data={"to": "poured"})
    job = app_mod.db.get_job(jid)
    assert job["start_date"] == "2026-09-10"
    # The revenue seeded from the quote must NOT be wiped by the date sync.
    assert job["final_revenue"] == 9000.0


def test_completed_sets_completion_and_month(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    _lid, jid, sid = _signed_job(app_mod, c)
    app_mod.schedule_db.assign_day(sid, "pour", "2026-07-15", "09:00")
    c.post(f"/schedule/{sid}/advance", data={"to": "poured"})
    c.post(f"/schedule/{sid}/advance", data={"to": "completed"})

    job = app_mod.db.get_job(jid)
    assert job["completion_date"]  # set to today
    assert job["month"] == "July"  # derived from the pour date
    assert job["start_date"] == "2026-07-15"  # still there
    assert job["final_revenue"] == 9000.0  # still there


def test_revert_poured_clears_start_date(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    _lid, jid, sid = _signed_job(app_mod, c)
    app_mod.schedule_db.assign_day(sid, "pour", "2026-09-10", "08:00")
    c.post(f"/schedule/{sid}/advance", data={"to": "poured"})
    c.post(f"/schedule/{sid}/revert", data={"step": "poured"})

    job = app_mod.db.get_job(jid)
    assert job["start_date"] is None
    assert job["final_revenue"] == 9000.0  # untouched


def test_formed_does_not_touch_job(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    _lid, jid, sid = _signed_job(app_mod, c)
    c.post(f"/schedule/{sid}/advance", data={"to": "formed"})
    job = app_mod.db.get_job(jid)
    assert job["start_date"] is None  # formed is board-only
    assert job["completion_date"] is None
