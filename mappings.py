"""Field, source, and job-type mapping for incoming form submissions.

This is the pure, database-free core of the service: given whatever JSON or
form payload Formspree sends, produce the exact columns your `leads` table
expects. Keeping it separate makes it easy to unit test without a database.
"""

from __future__ import annotations

import re
from typing import Any

# --- Allowed values (used by the admin-UI dropdowns and validation) ---------
JOB_TYPES = [
    "driveway",
    "patio",
    "walkway",
    "pool deck",
    "steps",
    "reseal",
    "retaining wall",
    "other",
]
CONCRETE_TYPES = ["stamped", "plain", "not specified"]
LEAD_STATUSES = ["new", "quote_sent", "won", "lost"]
WATER_IN_POOL = ["yes", "no", "not applicable"]
ADMIXTURE_TYPES = ["", "accelerator", "retarder"]  # "" -> NULL
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]


# --- Referral source text -> your sources.id --------------------------------
# Matches the source_id lookup in your schema. Unknown sources map to None
# (stored as NULL) rather than guessing.
SOURCE_MAP: dict[str, int] = {
    "google": 1,
    "facebook": 2,
    "website": 3,
    "word of mouth": 4,
    "contractor": 5,
    "repeat": 6,
    "yard sign": 7,
    "business card": 8,
    "placemat": 9,
}
SOURCES = [(v, k) for k, v in sorted(SOURCE_MAP.items(), key=lambda kv: kv[1])]

# Common ways a form value might phrase each source.
SOURCE_ALIASES: dict[str, str] = {
    "googlesearch": "google",
    "search": "google",
    "fb": "facebook",
    "instagram": "facebook",  # fold IG into facebook/meta unless you add an id
    "web": "website",
    "site": "website",
    "referral": "word of mouth",
    "friend": "word of mouth",
    "wordofmouth": "word of mouth",
    "returning": "repeat",
    "repeatcustomer": "repeat",
    "sign": "yard sign",
    "yardsign": "yard sign",
    "card": "business card",
    "businesscard": "business card",
}

# --- Job type normalization (constrained to JOB_TYPES; unknown -> 'other') ---
JOB_TYPE_MAP: dict[str, str] = {
    "driveway": "driveway",
    "patio": "patio",
    "walkway": "walkway",
    "walk": "walkway",
    "sidewalk": "walkway",
    "pooldeck": "pool deck",
    "pool": "pool deck",
    "steps": "steps",
    "stairs": "steps",
    "reseal": "reseal",
    "sealing": "reseal",
    "resealing": "reseal",
    "retainingwall": "retaining wall",
    "wall": "retaining wall",
    "other": "other",
}

# --- Concrete type normalization --------------------------------------------
CONCRETE_TYPE_MAP: dict[str, str] = {
    "stamped": "stamped",
    "stampedconcrete": "stamped",
    "decorative": "stamped",
    "plain": "plain",
    "standard": "plain",
    "broom": "plain",
    "notspecified": "not specified",
    "unknown": "not specified",
}

# --- Which incoming field names feed which canonical field ------------------
FIELD_ALIASES: dict[str, set[str]] = {
    "name": {"name", "fullname", "customername"},
    "first": {"first", "firstname", "fname", "givenname"},
    "last": {"last", "lastname", "lname", "surname", "familyname"},
    "phone": {"phone", "phonenumber", "telephone", "tel", "homephone"},
    "mobile": {"mobile", "cell", "cellphone", "mobilephone"},
    "email": {"email", "emailaddress", "mail"},
    "address": {
        "address",
        "projectaddress",
        "siteaddress",
        "streetaddress",
        "jobaddress",
        "location",
        "projectlocation",
    },
    "city": {"city", "town"},
    "zip": {"zip", "zipcode", "postalcode", "postcode"},
    "work_request": {
        "workrequest",
        "worktobedone",
        "scope",
        "description",
        "details",
        "projectdetails",
        "message",
        "comments",
    },
    "job_type": {
        "jobtype",
        "projecttype",
        "service",
        "servicetype",
        "project",
        "typeofproject",
        "worktype",
    },
    "concrete_type": {
        "concretetype",
        "finish",
        "concretefinish",
        "surfacetype",
        "stamped",
    },
    "source": {
        "source",
        "referralsource",
        "referral",
        "leadsource",
        "howdidyouhearaboutus",
        "hearaboutus",
        "howheard",
    },
}

# Formspree/meta keys we should ignore when scanning for real fields.
_IGNORE = {"_replyto", "_subject", "_format", "_gotcha", "gotcha"}


def _norm_key(key: str) -> str:
    """Lowercase and strip everything but letters/digits for tolerant matching."""
    return re.sub(r"[^a-z0-9]", "", str(key).lower())


def _norm_val(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val)).strip()


def _match_field(norm_key: str) -> str | None:
    for canonical, aliases in FIELD_ALIASES.items():
        if norm_key in aliases:
            return canonical
    return None


def map_source(text: str | None) -> tuple[int | None, str | None]:
    """Return (source_id, warning). warning is set when text was unrecognized."""
    if not text:
        return None, None
    key = _norm_val(text).lower()
    if key in SOURCE_MAP:
        return SOURCE_MAP[key], None
    collapsed = _norm_key(text)
    if collapsed in SOURCE_ALIASES:
        return SOURCE_MAP[SOURCE_ALIASES[collapsed]], None
    return None, f"unrecognized source '{text}' -> stored as NULL"


def map_job_type(text: str | None) -> tuple[str, str | None]:
    """Return (job_type, warning). Constrained to JOB_TYPES; unknown -> 'other'."""
    if not text:
        return "other", "no job type given -> 'other'"
    collapsed = _norm_key(text)
    if collapsed in JOB_TYPE_MAP:
        return JOB_TYPE_MAP[collapsed], None
    return "other", f"unmapped job type '{text}' -> 'other'"


def map_concrete_type(text: str | None) -> str:
    if not text:
        return "not specified"
    collapsed = _norm_key(text)
    return CONCRETE_TYPE_MAP.get(collapsed, "not specified")


def parse_lead(payload: dict[str, Any]) -> dict[str, Any]:
    """Turn a raw form/JSON payload into columns for the leads table.

    Returns a dict with keys: name, phone, address, job_type, concrete_type,
    source_id, plus `_warnings` (list) and `_source_raw` for logging.
    """
    fields: dict[str, str] = {}
    for raw_key, raw_val in payload.items():
        if raw_key in _IGNORE:
            continue
        canonical = _match_field(_norm_key(raw_key))
        if canonical and _norm_val(raw_val):
            fields.setdefault(canonical, _norm_val(raw_val))

    name = fields.get("name")
    if not name:
        name = " ".join(p for p in [fields.get("first"), fields.get("last")] if p) or None

    source_id, src_warn = map_source(fields.get("source"))
    job_type, job_warn = map_job_type(fields.get("job_type"))
    concrete_type = map_concrete_type(fields.get("concrete_type"))

    warnings = [w for w in (src_warn, job_warn) if w]
    if not name:
        warnings.append("no name found in submission")

    return {
        "name": name,
        "phone": fields.get("phone"),
        "mobile": fields.get("mobile"),
        "email": fields.get("email"),
        "address": fields.get("address"),
        "city": fields.get("city"),
        "zip": fields.get("zip"),
        "job_type": job_type,
        "concrete_type": concrete_type,
        "source_id": source_id,
        "work_request": fields.get("work_request"),
        "_source_raw": fields.get("source"),
        "_warnings": warnings,
    }
