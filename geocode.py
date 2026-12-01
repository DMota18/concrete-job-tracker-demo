"""Best-effort address -> (lat, lng) geocoding for the jobs map.

Uses OpenStreetMap's Nominatim (free, no API key). Never raises: a failure or
timeout simply returns None, so a geocoding hiccup can't block saving a lead.
"""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request

from config import Config

log = logging.getLogger("concrete-intake.geocode")

_ENDPOINT = "https://nominatim.openstreetmap.org/search"


def geocode(address: str | None) -> tuple[float, float] | None:
    if not address or not Config.GEOCODE_ENABLED:
        return None
    query = urllib.parse.urlencode({"q": address, "format": "json", "limit": 1})
    req = urllib.request.Request(  # noqa: S310 - fixed https host, not user-controlled
        f"{_ENDPOINT}?{query}",
        headers={"User-Agent": Config.GEOCODER_USER_AGENT or "concrete-tracker/1.0"},
    )
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:  # noqa: S310
            data = json.load(resp)
        if data:
            return float(data[0]["lat"]), float(data[0]["lon"])
    except Exception:  # noqa: BLE001 - geocoding is best-effort, never fatal
        log.warning("geocoding failed for %r", address, exc_info=True)
    return None
