"""One-time catch-up: put map pins on leads that have an address but no
coordinates, e.g. website leads saved before the webhook geocoded them.

Run from the app folder (it reads the same .env as the app):

    .venv/bin/python geocode_missing.py

Safe to re-run: leads that already have a pin are skipped. Waits 1 second
between lookups, as OpenStreetMap's Nominatim usage policy asks.
"""

from __future__ import annotations

import time

import db
from app import _geo_address, _geo_query
from config import Config
from geocode import geocode


def run(pause: float = 1.0) -> tuple[int, int]:
    """Returns (pinned, checked)."""
    pending = db.leads_missing_location()
    pinned = 0
    for i, lead in enumerate(pending):
        if i:
            time.sleep(pause)
        query = _geo_query(_geo_address(lead))
        coords = geocode(query) if query else None
        if coords:
            db.set_lead_location(lead["id"], coords[0], coords[1])
            pinned += 1
    return pinned, len(pending)


if __name__ == "__main__":
    if not Config.GEOCODE_ENABLED:
        raise SystemExit("GEOCODE_ENABLED is off in .env; nothing to do.")
    pinned, checked = run()
    print(f"Pinned {pinned} of {checked} leads that had an address but no map location.")
