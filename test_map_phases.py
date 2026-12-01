"""The map API tags each pin with a build phase (reseal overrides)."""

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


def _job_with_location(app_mod, name, job_type="driveway"):
    lid = app_mod.db.insert_lead({"name": name, "job_type": job_type})
    app_mod.db.set_lead_location(lid, 42.26, -71.80)
    jid = app_mod.db.insert_job({"lead_id": lid})
    app_mod.schedule_db.add_scheduled_job(
        {"customer": name, "job_type": job_type, "ref_job_id": jid}
    )
    sid = next(
        c for lane in app_mod.schedule_db.lanes().values() for c in lane if c["ref_job_id"] == jid
    )["id"]
    return lid, jid, sid


def _phase_by_customer(client):
    data = client.get("/api/job-locations").get_json()
    return {p["customer"]: p["phase"] for p in data}


def test_phases_track_the_board(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    _job_with_location(app_mod, "Form Fred")  # stays ready_to_form
    _l2, _j2, s2 = _job_with_location(app_mod, "Pour Paula")
    _l3, _j3, s3 = _job_with_location(app_mod, "Done-pour Dan")

    app_mod.schedule_db.advance(s2, "formed")  # -> ready_to_pour
    app_mod.schedule_db.advance(s3, "formed")
    app_mod.schedule_db.advance(s3, "poured")  # -> poured

    phases = _phase_by_customer(c)
    assert phases["Form Fred"] == "ready_to_form"
    assert phases["Pour Paula"] == "ready_to_pour"
    assert phases["Done-pour Dan"] == "poured"


def test_reseal_overrides_phase(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    _l, _j, s = _job_with_location(app_mod, "Reseal Rita", job_type="reseal")
    app_mod.schedule_db.advance(s, "formed")  # even mid-board...
    phases = _phase_by_customer(c)
    assert phases["Reseal Rita"] == "reseal"  # ...it's still brown/reseal


def test_completed_job_leaves_the_map(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    _l, _j, s = _job_with_location(app_mod, "Gone Gary")
    app_mod.schedule_db.advance(s, "formed")
    app_mod.schedule_db.advance(s, "poured")
    app_mod.schedule_db.advance(s, "completed")
    assert "Gone Gary" not in _phase_by_customer(c)
