"""The demo instance shows a banner on every page; the real one never does."""

import importlib


def _page(monkeypatch, tmp_path, demo: bool) -> str:
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setattr(Config, "BACKUP_ON_STARTUP", False)
    monkeypatch.setattr(Config, "DEMO_MODE", demo)
    app_mod = importlib.import_module("app")
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
    return app_mod.app.test_client().get("/login").get_data(as_text=True)


def test_banner_shown_in_demo_mode(monkeypatch, tmp_path):
    assert "all customers, jobs and numbers here are fictional" in _page(
        monkeypatch, tmp_path, demo=True
    )


def test_no_banner_on_real_instance(monkeypatch, tmp_path):
    assert "fictional" not in _page(monkeypatch, tmp_path, demo=False)
