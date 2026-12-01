"""Website (webhook) leads get a map pin, like hand-entered ones (regression:
they used to be saved without coordinates, so they never appeared on the map)."""

import importlib

import pytest


@pytest.fixture
def env(monkeypatch, tmp_path):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    monkeypatch.setattr(Config, "BACKUP_ON_STARTUP", False)
    monkeypatch.setattr(Config, "WEBHOOK_SECRET", None)
    monkeypatch.setattr(Config, "APP_USERNAME", "boss")
    monkeypatch.setattr(Config, "APP_PASSWORD", "pw")
    monkeypatch.setattr(Config, "USING_DEFAULT_PASSWORD", False)
    app_mod = importlib.import_module("app")
    app_mod._pw_hash_cache.clear()
    app_mod.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False, RATELIMIT_ENABLED=False)
    monkeypatch.setattr(app_mod, "send_new_lead_email", lambda lead, lead_id: None)

    queries: list[str] = []
    result = {"coords": (42.26, -71.80)}

    def fake_geocode(q):
        queries.append(q)
        return result["coords"]

    monkeypatch.setattr(app_mod, "geocode", fake_geocode)
    return app_mod, app_mod.app.test_client(), queries, result


def test_website_lead_gets_a_map_pin(env):
    app_mod, c, queries, _ = env
    r = c.post(
        "/submit",
        json={
            "First Name": "Web",
            "Last Name": "Wendy",
            "Project Address": "18 Oak Lane, Worcester",
        },
    )
    assert r.status_code == 201
    assert queries == ["18 Oak Lane, Worcester, MA"]  # same MA default as manual entry
    lead = app_mod.db.get_lead(r.get_json()["id"])
    assert (lead["latitude"], lead["longitude"]) == (42.26, -71.80)


def test_separate_city_and_zip_fields_are_used_for_the_pin(env):
    app_mod, c, queries, _ = env
    r = c.post(
        "/submit",
        json={"name": "Split Sam", "address": "5 Main St", "city": "Millbury", "zip": "01527"},
    )
    assert r.status_code == 201
    assert queries == ["5 Main St, Millbury, 01527, MA"]
    assert app_mod.db.get_lead(r.get_json()["id"])["address"] == "5 Main St"  # stored as sent


def test_city_already_in_the_address_is_not_repeated(env):
    _, c, queries, _ = env
    c.post(
        "/submit", json={"name": "Dup Dana", "address": "5 Main St, Millbury", "city": "Millbury"}
    )
    assert queries == ["5 Main St, Millbury, MA"]


def test_lead_still_saves_when_the_address_cannot_be_found(env):
    app_mod, c, _, result = env
    result["coords"] = None
    r = c.post("/submit", json={"name": "Nowhere Ned", "address": "zzz"})
    assert r.status_code == 201
    assert app_mod.db.get_lead(r.get_json()["id"])["latitude"] is None


def test_a_pin_failure_never_turns_a_saved_lead_into_an_error(env, monkeypatch):
    """An error reply would make the form service retry and duplicate the lead."""
    app_mod, c, _, _ = env

    def broken(*_a):
        raise RuntimeError("disk full")

    monkeypatch.setattr(app_mod.db, "set_lead_location", broken)
    r = c.post("/submit", json={"name": "Retry Rita", "address": "1 Elm St"})
    assert r.status_code == 201
    assert len(app_mod.db.list_leads()) == 1


def test_no_address_means_no_lookup(env):
    _, c, queries, _ = env
    assert c.post("/submit", json={"name": "Phone Only Paul"}).status_code == 201
    assert queries == []


def test_editing_an_unpinned_lead_pins_it_even_if_the_address_is_unchanged(env):
    app_mod, c, queries, _ = env
    lid = app_mod.db.insert_lead({"name": "Old Olive", "address": "9 Pine Rd", "city": "Auburn"})
    c.post("/login", data={"username": "boss", "password": "pw"})
    c.post(f"/leads/{lid}/edit", data={"name": "Old Olive", "address": "9 Pine Rd"})
    assert queries == ["9 Pine Rd, Auburn, MA"]  # saved city kept for the lookup
    assert app_mod.db.get_lead(lid)["latitude"] == 42.26


def test_catch_up_script_pins_only_leads_that_need_it(env, monkeypatch):
    app_mod, _, _, _ = env
    import geocode_missing

    looked_up: list[str] = []
    monkeypatch.setattr(geocode_missing, "geocode", lambda q: looked_up.append(q) or (42.1, -71.9))
    db = app_mod.db
    needs = db.insert_lead({"name": "Needs Pin", "address": "3 Oak St", "city": "Oxford"})
    has = db.insert_lead({"name": "Has Pin", "address": "4 Oak St"})
    db.set_lead_location(has, 42.0, -71.0)
    db.insert_lead({"name": "No Address"})

    assert geocode_missing.run(pause=0) == (1, 1)
    assert looked_up == ["3 Oak St, Oxford, MA"]
    assert db.get_lead(needs)["latitude"] == 42.1
    assert db.get_lead(has)["latitude"] == 42.0  # untouched
    assert geocode_missing.run(pause=0) == (0, 0)  # safe to re-run
