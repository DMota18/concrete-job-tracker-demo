"""Login-gate tests. No database needed — protected pages redirect before any
DB call, and the webhook stays open to Formspree."""

import importlib


def _client(monkeypatch, username="admin", password="secret"):
    from config import Config

    monkeypatch.setattr(Config, "APP_USERNAME", username)
    monkeypatch.setattr(Config, "APP_PASSWORD", password)
    monkeypatch.setattr(Config, "USING_DEFAULT_PASSWORD", False)
    app_mod = importlib.import_module("app")
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    return app_mod.app.test_client()


def test_protected_page_redirects_to_login(monkeypatch):
    c = _client(monkeypatch)
    r = c.get("/schedule")
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


def test_login_success_then_access(monkeypatch):
    c = _client(monkeypatch)
    r = c.post("/login", data={"username": "admin", "password": "secret"})
    assert r.status_code == 302 and "/login" not in r.headers["Location"]
    # now the schedule board loads (SQLite only, no Postgres)
    assert c.get("/schedule").status_code == 200


def test_login_failure(monkeypatch):
    c = _client(monkeypatch)
    r = c.post("/login", data={"username": "admin", "password": "wrong"})
    assert r.status_code == 401


def test_password_is_verified_by_hash(monkeypatch):
    # _password_ok compares against a werkzeug hash, not plaintext.
    import app
    from config import Config

    monkeypatch.setattr(Config, "APP_PASSWORD_HASH", None)
    monkeypatch.setattr(Config, "APP_PASSWORD", "correcthorse")
    app._pw_hash_cache.clear()
    assert app._password_ok("correcthorse") is True
    assert app._password_ok("nope") is False


def test_csrf_enforced_when_enabled(monkeypatch):
    # With CSRF on, a form POST with no token is rejected (400).
    c = _client(monkeypatch)
    c.application.config["WTF_CSRF_ENABLED"] = True
    r = c.post("/login", data={"username": "admin", "password": "secret"})
    assert r.status_code == 400


def test_webhook_open_without_login(monkeypatch):
    # /submit must not require the app login (Formspree has no session); it is
    # gated by WEBHOOK_SECRET instead. With no secret set, an empty post is a
    # 400 (not a 302 login redirect) — proving it bypassed the login gate.
    from config import Config

    monkeypatch.setattr(Config, "WEBHOOK_SECRET", None)
    c = _client(monkeypatch)
    r = c.post("/submit", json={})
    assert r.status_code == 400


def test_health_open_without_login(monkeypatch):
    c = _client(monkeypatch)
    assert c.get("/health").status_code == 200
