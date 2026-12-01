"""Money amounts entered as '$4,500' must not crash the lead page (regression)."""

import importlib

import pytest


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


@pytest.mark.parametrize("typed", ["4,500", "$4,500", "$4500.00", "4500 ", " 4,500.50"])
def test_quote_amount_with_punctuation_is_cleaned(monkeypatch, tmp_path, typed):
    app_mod, c = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead({"name": "Punct Lead"})
    r = c.post(f"/leads/{lid}/quotes", data={"quote_amount": typed, "accepted": "false"})
    assert r.status_code == 302
    # Stored as a real number, not the raw text.
    stored = app_mod.db.quotes_for_lead(lid)[0]["quote_amount"]
    assert isinstance(stored, float)
    # And the lead page renders (this is what used to 500).
    page = c.get(f"/leads/{lid}")
    assert page.status_code == 200


def test_legacy_text_amount_still_renders(monkeypatch, tmp_path):
    """A row already stored as text (from before the fix) must not 500 the page."""
    app_mod, c = _client(monkeypatch, tmp_path)
    lid = app_mod.db.insert_lead({"name": "Legacy Lead"})
    # Force a bad row straight into the DB, bypassing the route sanitizer.
    with app_mod.db._conn() as con:
        con.execute("INSERT INTO quotes (lead_id, quote_amount) VALUES (?, ?)", (lid, "4,500"))
    page = c.get(f"/leads/{lid}")
    assert page.status_code == 200
    assert b"4500.00" in page.data  # rendered via the safe money filter


def test_money_filter_never_raises(monkeypatch, tmp_path):
    app_mod, _ = _client(monkeypatch, tmp_path)
    f = app_mod.money_filter
    assert f("4,500") == "4500.00"
    assert f("$4,500.50") == "4500.50"
    assert f(4500) == "4500.00"
    assert f(None) == "0.00"
    assert f("garbage") == "0.00"
    assert f("") == "0.00"
