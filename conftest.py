"""Shared test setup.

The login route is rate-limited (10/min) in production. Across a full test run
many clients log in, which trips that limit and makes later logins 302 back to
the login page. `RATELIMIT_ENABLED` in app.config isn't honored reliably here,
so disable the limiter directly for tests. Production behavior is unchanged.
"""

import pytest


@pytest.fixture(autouse=True)
def _test_app_config(monkeypatch):
    import app
    from config import Config

    # Never call the real OpenStreetMap geocoder from tests (slow, and against
    # its usage policy). Tests that exercise geocoding swap in a fake.
    monkeypatch.setattr(Config, "GEOCODE_ENABLED", False)

    app.limiter.enabled = False
    # The test client uses http://, so a Secure session cookie would never come
    # back and every logged-in request would 302 to the login page.
    app.app.config["SESSION_COOKIE_SECURE"] = False
    yield
