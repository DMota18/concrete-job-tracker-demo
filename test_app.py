"""Route tests using Flask's test client. The database is mocked, so these
run anywhere and prove the wiring end to end."""

import importlib


def make_client(monkeypatch, captured):
    import db

    def fake_insert(lead):
        captured["lead"] = lead
        return 42

    monkeypatch.setattr(db, "insert_lead", fake_insert)
    import notify

    monkeypatch.setattr(notify, "send_new_lead_email", lambda lead, lead_id: None)
    app_mod = importlib.import_module("app")
    # app.py imported db.insert_lead by module, so patch there too:
    monkeypatch.setattr(app_mod.db, "insert_lead", db.insert_lead)
    monkeypatch.setattr(app_mod, "send_new_lead_email", notify.send_new_lead_email)
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    return app_mod.app.test_client()


def test_submit_json_ok(monkeypatch):
    captured = {}
    client = make_client(monkeypatch, captured)
    resp = client.post(
        "/submit",
        json={
            "First Name": "Ana",
            "Last Name": "Reyes",
            "Phone": "555-1000",
            "Project Type": "Driveway",
            "Referral Source": "Google",
            "Project Address": "5 Elm St",
        },
    )
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["status"] == "ok" and body["id"] == 42
    assert captured["lead"]["name"] == "Ana Reyes"
    assert captured["lead"]["source_id"] == 1
    assert captured["lead"]["job_type"] == "driveway"


def test_submit_form_encoded_ok(monkeypatch):
    captured = {}
    client = make_client(monkeypatch, captured)
    resp = client.post(
        "/submit",
        data={
            "name": "Bob Vale",
            "phone": "555-2000",
            "projectType": "pool deck",
            "source": "yard sign",
        },
    )
    assert resp.status_code == 201
    assert captured["lead"]["job_type"] == "pool deck"
    assert captured["lead"]["source_id"] == 7


def test_empty_submission_rejected(monkeypatch):
    client = make_client(monkeypatch, {})
    resp = client.post("/submit", json={})
    assert resp.status_code == 400


def test_secret_enforced(monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "WEBHOOK_SECRET", "s3cret")
    client = make_client(monkeypatch, {})
    # missing secret
    assert client.post("/submit", json={"name": "X"}).status_code == 401
    # correct secret via header
    ok = client.post("/submit", json={"name": "X"}, headers={"X-Webhook-Secret": "s3cret"})
    assert ok.status_code == 201


def test_health(monkeypatch):
    client = make_client(monkeypatch, {})
    assert client.get("/health").status_code == 200
