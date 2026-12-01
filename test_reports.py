"""Marketing reports: win rate and revenue by lead source."""

import importlib

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    return importlib.import_module("db")


def _won_lead_with_revenue(store, source_id, revenue):
    lid = store.insert_lead({"name": "W", "source_id": source_id, "status": "won"})
    qid = store.insert_quote({"lead_id": lid, "quote_amount": revenue, "accepted": True})
    store.insert_job({"lead_id": lid, "quote_id": qid, "final_revenue": revenue})
    return lid


def test_source_performance_win_rate_and_revenue(store):
    # Source 1 (google): 2 leads, 1 won for $5000 -> 50% win rate.
    _won_lead_with_revenue(store, 1, 5000)
    store.insert_lead({"name": "L", "source_id": 1, "status": "lost"})
    # Source 4 (word of mouth): 1 lead won for $9000 -> 100%.
    _won_lead_with_revenue(store, 4, 9000)

    perf = {r["source_id"]: r for r in store.source_performance()}
    assert perf[1]["leads"] == 2
    assert perf[1]["won"] == 1
    assert perf[1]["win_rate"] == 50.0
    assert perf[1]["revenue"] == 5000
    assert perf[4]["win_rate"] == 100.0
    # Ordered by revenue desc: word of mouth ($9000) before google ($5000).
    ordered = [r["source_id"] for r in store.source_performance() if r["revenue"] > 0]
    assert ordered[:2] == [4, 1]


def test_marketing_summary_counts_and_win_rate(store):
    _won_lead_with_revenue(store, 1, 1000)
    store.insert_lead({"name": "lost", "source_id": 1, "status": "lost"})
    store.insert_lead({"name": "pending", "source_id": 2, "status": "quote_sent"})

    s = store.marketing_summary()
    assert s["total_leads"] == 3
    assert s["won"] == 1
    assert s["lost"] == 1
    assert s["win_rate"] == 50.0  # 1 won / (1 won + 1 lost); pending not counted
    assert s["revenue"] == 1000


def test_reports_route_renders(tmp_path, monkeypatch):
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
    app_mod.db.insert_lead({"name": "Src", "source_id": 1, "status": "won"})
    c = app_mod.app.test_client()
    c.post("/login", data={"username": "boss", "password": "pw"})
    r = c.get("/reports")
    assert r.status_code == 200
    assert b"By lead source" in r.data
