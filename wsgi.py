"""Entry point for gunicorn: `gunicorn -w 2 -b 127.0.0.1:8000 wsgi:app`."""

from app import app, run_startup_backup

# Snapshot the databases when a worker boots (guarded to once a day).
run_startup_backup()

__all__ = ["app"]
