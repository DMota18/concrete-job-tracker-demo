"""Printable customer intake sheet."""

import importlib


def _client(monkeypatch, tmp_path):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setattr(Config, "BACKUP_ON_STARTUP", False)
    monkeypatch.setattr(Config, "APP_USERNAME", "boss")
    monkeypatch.setattr(Config, "APP_PASSWORD", "pw")
    monkeypatch.setattr(Config, "USING_DEFAULT_PASSWORD", False)
    monkeypatch.setattr(Config, "COMPANY_PHONE", None)
    monkeypatch.setattr(Config, "COMPANY_EMAIL", None)
    app_mod = importlib.import_module("app")
    app_mod._pw_hash_cache.clear()
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    c = app_mod.app.test_client()
    c.post("/login", data={"username": "boss", "password": "pw"})
    return app_mod, c


def test_print_intake_renders_with_lead_data(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead(
        {
            "name": "Maria Delgado",
            "phone": "555-0142",
            "mobile": "555-7781",
            "email": "maria@example.com",
            "address": "18 Oak Ln",
            "city": "Worcester",
            "zip": "01609",
            "job_type": "patio",
            "concrete_type": "stamped",
            "source_id": 1,  # google
            "work_request": "Stamped patio, ashlar slate",
            "notes": "call after 5pm",
        }
    )
    html = c.get(f"/leads/{lid}/print").get_data(as_text=True)
    assert "Customer Intake" in html
    assert "Maria Delgado" in html
    # phone + mobile fold into one number field
    assert "555-0142 · 555-7781" in html
    # address parts join into one line
    assert "18 Oak Ln, Worcester, 01609" in html
    assert "Stamped patio, ashlar slate" in html  # work request
    assert "google" in html  # source at the top
    assert "call after 5pm" in html  # office notes


def test_print_missing_lead_404(monkeypatch, tmp_path):
    app_mod, c = _client(monkeypatch, tmp_path)
    assert c.get("/leads/999/print").status_code == 404


def test_company_phone_shown_only_when_set(monkeypatch, tmp_path):
    from config import Config

    app_mod, c = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead({"name": "Sup"})
    assert "(508)" not in c.get(f"/leads/{lid}/print").get_data(as_text=True)
    monkeypatch.setattr(Config, "COMPANY_PHONE", "(508) 555-0140")
    assert "(508) 555-0140" in c.get(f"/leads/{lid}/print").get_data(as_text=True)
