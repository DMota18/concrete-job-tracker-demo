"""Environment-based configuration. Nothing secret is hard-coded."""

from __future__ import annotations

import os

# Load a local .env file if present (never committed). No-op if python-dotenv
# isn't installed or there's no .env — real environment variables still win.
try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # noqa: BLE001
    pass


def _get(name: str, default: str | None = None) -> str | None:
    val = os.environ.get(name)
    return val if val not in (None, "") else default


class Config:
    # --- Database ---------------------------------------------------------
    # Either set DATABASE_URL, or the individual PG* vars below.
    DATABASE_URL = _get("DATABASE_URL")
    PGHOST = _get("PGHOST", "localhost")
    PGPORT = _get("PGPORT", "5432")
    PGDATABASE = _get("PGDATABASE", "ne_stamp_concrete")
    PGUSER = _get("PGUSER", "postgres")
    PGPASSWORD = _get("PGPASSWORD")

    # --- Data store (the app's own SQLite file) ---------------------------
    # Holds leads, quotes, jobs, job_specs. One file; back it up by copying it.
    # Export it to PostgreSQL any time from the dashboard.
    DATA_DB = _get("DATA_DB", "data.db")

    # --- Operations scheduling store (separate file) ----------------------
    # The crew's build calendar (incl. the formed date), kept separate from the
    # leads/quotes/jobs data above.
    SCHEDULE_DB = _get("SCHEDULE_DB", "schedule.db")

    # --- Automated backups -------------------------------------------------
    # Timestamped snapshots of the SQLite files land here. The app backs up on
    # startup (at most once a day), on demand from the dashboard, and from a
    # cron/systemd timer running `python -m backup`. KEEP snapshots per file.
    BACKUP_DIR = _get("BACKUP_DIR", "backups")
    BACKUP_KEEP = int(_get("BACKUP_KEEP") or "30")
    BACKUP_ON_STARTUP = _get("BACKUP_ON_STARTUP", "1") not in ("0", "false", "False")

    # --- Company details (letterhead on printed sheets) -------------------
    # Phone/email are shown on printouts only if you set them — never invented.
    COMPANY_NAME = _get("COMPANY_NAME", "New England Stamped Concrete Corp.")
    COMPANY_LOCATION = _get("COMPANY_LOCATION", "Central Massachusetts")
    COMPANY_PHONE = _get("COMPANY_PHONE")
    COMPANY_EMAIL = _get("COMPANY_EMAIL")

    # --- Demo instance -----------------------------------------------------
    # DEMO_MODE=1 marks a demo copy of the app (fictional seeded data, its own
    # login and data files): every page shows a "demo" banner so it can never
    # be mistaken for the real tracker. Never set this on the real instance.
    DEMO_MODE = _get("DEMO_MODE", "0") in ("1", "true", "True")

    # --- Geocoding (for the jobs map) -------------------------------------
    # Lead addresses are geocoded to lat/lng (best-effort) via OpenStreetMap
    # Nominatim — free, no API key. Nominatim's policy requires a descriptive
    # User-Agent and light use; both fit a small business.
    GEOCODE_ENABLED = _get("GEOCODE_ENABLED", "1") not in ("0", "false", "False")
    GEOCODER_USER_AGENT = _get(
        "GEOCODER_USER_AGENT", "concrete-tracker/1.0 (contact: set-your-email)"
    )

    # --- App login (one shared account) -----------------------------------
    # The whole app sits behind a single username/password. Set these on the
    # server. If APP_PASSWORD is unset it defaults to "admin" for local use —
    # you MUST set a real one before putting the app online.
    APP_USERNAME = _get("APP_USERNAME", "admin")
    # Preferred: APP_PASSWORD_HASH (from `python hash_password.py`), so no
    # plaintext password is ever stored. Falls back to APP_PASSWORD, which the
    # app hashes in memory at startup.
    APP_PASSWORD_HASH = _get("APP_PASSWORD_HASH")
    _app_pw = _get("APP_PASSWORD")
    APP_PASSWORD = _app_pw or "admin"
    USING_DEFAULT_PASSWORD = _app_pw is None and APP_PASSWORD_HASH is None
    # Signs the login session cookie. Set a long random value in production so
    # sessions survive restarts and can't be forged.
    SECRET_KEY = _get("APP_SECRET_KEY") or _get("SECRET_KEY") or "dev-insecure-change-me"
    # Storage for login rate-limiting. "memory://" suits a single instance; use
    # a redis:// URL when running multiple workers/servers.
    RATELIMIT_STORAGE_URI = _get("RATELIMIT_STORAGE_URI", "memory://")

    # Send the session cookie only over HTTPS. Correct for the deployed site
    # (served over TLS). Set SESSION_COOKIE_SECURE=0 for local http:// dev, or
    # the login cookie won't come back and you'll be stuck at the login page.
    SESSION_COOKIE_SECURE = _get("SESSION_COOKIE_SECURE", "1") not in ("0", "false", "False")

    # --- Webhook security -------------------------------------------------
    # If set, every /submit request must present this value in either the
    # X-Webhook-Secret header or a ?token= query param. Leave empty only for
    # local testing.
    WEBHOOK_SECRET = _get("WEBHOOK_SECRET")

    # --- Email notification (optional) -----------------------------------
    SMTP_HOST = _get("SMTP_HOST")
    SMTP_PORT = int(_get("SMTP_PORT") or "587")
    SMTP_USER = _get("SMTP_USER")
    SMTP_PASSWORD = _get("SMTP_PASSWORD")
    NOTIFY_FROM = _get("NOTIFY_FROM", _get("SMTP_USER"))
    NOTIFY_TO = _get("NOTIFY_TO")  # comma-separated ok

    @classmethod
    def dsn(cls) -> str:
        if cls.DATABASE_URL:
            return cls.DATABASE_URL
        parts = [
            f"host={cls.PGHOST}",
            f"port={cls.PGPORT}",
            f"dbname={cls.PGDATABASE}",
            f"user={cls.PGUSER}",
        ]
        if cls.PGPASSWORD:
            parts.append(f"password={cls.PGPASSWORD}")
        return " ".join(parts)

    @classmethod
    def email_enabled(cls) -> bool:
        return bool(cls.SMTP_HOST and cls.NOTIFY_TO)

    @classmethod
    def schedule_db_path(cls) -> str:
        return cls.SCHEDULE_DB or "schedule.db"

    @classmethod
    def data_db_path(cls) -> str:
        return cls.DATA_DB or "data.db"
