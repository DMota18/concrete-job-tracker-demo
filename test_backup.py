"""Automated-backup coverage."""

import importlib
import sqlite3

import pytest


@pytest.fixture()
def env(tmp_path, monkeypatch):
    """Point every store + the backup folder at a throwaway temp dir."""
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setattr(Config, "BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(Config, "BACKUP_KEEP", 30)
    db = importlib.import_module("db")
    schedule_db = importlib.import_module("schedule_db")
    backup = importlib.import_module("backup")
    return db, schedule_db, backup, tmp_path


def test_backup_all_snapshots_both_files(env):
    db, schedule_db, backup, tmp_path = env
    db.insert_lead({"name": "Snapshot Me"})
    schedule_db.add_scheduled_job({"customer": "Snapshot Me"})

    made = backup.backup_all()
    assert len(made) == 2
    names = sorted(p.name.split("-")[0] for p in made)
    assert names == ["data", "schedule"]

    # The snapshot is a real, readable copy — not an empty file.
    data_snap = next(p for p in made if p.name.startswith("data-"))
    con = sqlite3.connect(str(data_snap))
    rows = con.execute("SELECT name FROM leads").fetchall()
    con.close()
    assert rows == [("Snapshot Me",)]


def test_backup_skips_missing_files(env):
    db, schedule_db, backup, tmp_path = env
    db.insert_lead({"name": "Only Data"})  # schedule.db never created

    made = backup.backup_all()
    assert len(made) == 1
    assert made[0].name.startswith("data-")


def test_prune_keeps_only_newest(env):
    db, schedule_db, backup, tmp_path = env
    dest = backup.backup_dir()
    dest.mkdir(parents=True, exist_ok=True)
    # Fabricate five dated snapshots; keep the two newest.
    for day in range(1, 6):
        (dest / f"data-2026010{day}-000000.db").write_bytes(b"x")
    removed = backup._prune("data", keep=2)
    assert len(removed) == 3
    left = sorted(p.name for p in dest.glob("data-*.db"))
    assert left == ["data-20260104-000000.db", "data-20260105-000000.db"]


def test_backup_if_stale_is_a_daily_guard(env):
    db, schedule_db, backup, tmp_path = env
    db.insert_lead({"name": "X"})

    first = backup.backup_if_stale()
    assert first  # nothing there yet -> it backs up
    second = backup.backup_if_stale()
    assert second == []  # fresh snapshot exists -> no-op
    # A zero-hour threshold forces a fresh snapshot regardless of age.
    assert backup.backup_if_stale(max_age_hours=0)


def test_backup_now_route(monkeypatch, tmp_path):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setattr(Config, "BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.setattr(Config, "BACKUP_ON_STARTUP", False)
    monkeypatch.setattr(Config, "APP_USERNAME", "boss")
    monkeypatch.setattr(Config, "APP_PASSWORD", "pw")
    monkeypatch.setattr(Config, "USING_DEFAULT_PASSWORD", False)
    app_mod = importlib.import_module("app")
    app_mod._pw_hash_cache.clear()
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    app_mod.db.insert_lead({"name": "Backup From Route"})
    c = app_mod.app.test_client()
    c.post("/login", data={"username": "boss", "password": "pw"})

    r = c.post("/backup")
    assert r.status_code == 302
    snaps = list(app_mod.backup.backup_dir().glob("data-*.db"))
    assert len(snaps) == 1
