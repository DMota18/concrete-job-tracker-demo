"""Reseal resurfacing: customers whose last seal is overdue for a reseal."""

import importlib
from datetime import date, timedelta

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    return importlib.import_module("db")


def _sealed_job(store, name, months_ago):
    lid = store.insert_lead({"name": name, "phone": f"555-{months_ago}"})
    seal = (date.today() - timedelta(days=months_ago * 30 + 5)).isoformat()
    store.insert_job({"lead_id": lid, "completion_date": seal})
    return lid


def test_only_overdue_customers_listed(store):
    old = _sealed_job(store, "Overdue Olive", 30)  # 30 months -> due at 24
    _sealed_job(store, "Recent Rita", 6)  # 6 months -> not due
    _sealed_job(store, "Edge Eddie", 12)  # 12 months -> not due at 24

    due = store.reseal_candidates(24)
    ids = [r["lead_id"] for r in due]
    assert ids == [old]  # only the 30-month customer
    assert due[0]["months_since"] >= 24


def test_repeat_customer_uses_latest_seal(store):
    # Same customer sealed 40 months ago AND 8 months ago -> NOT due (latest wins).
    lid = store.insert_lead({"name": "Repeat Ray"})
    for months in (40, 8):
        seal = (date.today() - timedelta(days=months * 30)).isoformat()
        store.insert_job({"lead_id": lid, "completion_date": seal})
    assert store.reseal_candidates(24) == []


def test_unsealed_jobs_ignored(store):
    lid = store.insert_lead({"name": "In Progress Ivan"})
    store.insert_job({"lead_id": lid, "completion_date": None})  # not sealed yet
    assert store.reseal_candidates(24) == []


def test_threshold_widens_the_list(store):
    _sealed_job(store, "Twenty Tom", 20)
    assert store.reseal_candidates(24) == []  # 20 < 24
    assert [r["customer"] for r in store.reseal_candidates(18)] == ["Twenty Tom"]  # 20 >= 18


def test_reseals_due_route_and_prefill(monkeypatch, tmp_path):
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
    lid = _sealed_job(app_mod.db, "Due Dana", 30)
    c = app_mod.app.test_client()
    c.post("/login", data={"username": "boss", "password": "pw"})

    page = c.get("/reseals-due").get_data(as_text=True)
    assert "Due Dana" in page
    assert f"?from={lid}" in page  # Start-reseal link carries the customer

    # The prefill carries name/phone and defaults source to repeat (6).
    form = c.get(f"/reseal?from={lid}").get_data(as_text=True)
    assert 'value="Due Dana"' in form
    assert '<option value="6" selected>' in form
