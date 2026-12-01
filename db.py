"""Data store for leads / quotes / jobs / job_specs.

This is the app's OWN database: a single SQLite file (Config.data_db_path(),
default data.db). It is real SQL — same tables and queries as Postgres — just
kept as a file so there is no server to install or password to manage. Back it
up by copying the file. Export it to PostgreSQL any time via dump_postgres_sql().

Public functions keep the same names/signatures the rest of the app already
calls, so switching the storage underneath changed nothing in the UI.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from contextlib import contextmanager
from datetime import date
from typing import Any

from config import Config

# ---- schema (created on first use) -----------------------------------------
_SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id   INTEGER PRIMARY KEY,
    name TEXT UNIQUE NOT NULL
);

CREATE TABLE IF NOT EXISTS leads (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT,
    phone         TEXT,
    mobile        TEXT,
    email         TEXT,
    address       TEXT,
    city          TEXT,
    zip           TEXT,
    job_type      TEXT,
    concrete_type TEXT,
    addons        TEXT,
    source_id     INTEGER REFERENCES sources(id),
    status        TEXT DEFAULT 'new',
    created_at    TEXT DEFAULT (date('now')),
    latitude      REAL,
    longitude     REAL,
    work_request  TEXT,
    notes         TEXT
);

CREATE TABLE IF NOT EXISTS quotes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id       INTEGER NOT NULL REFERENCES leads(id),
    quote_amount  REAL,
    sent_date     TEXT,
    accepted      INTEGER,
    accepted_date TEXT,
    notes         TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id         INTEGER NOT NULL REFERENCES leads(id),
    quote_id        INTEGER REFERENCES quotes(id),
    contract_date   TEXT,
    start_date      TEXT,
    completion_date TEXT,
    final_revenue   REAL,
    month           TEXT,
    notes           TEXT
);

CREATE TABLE IF NOT EXISTS job_specs (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id             INTEGER NOT NULL REFERENCES jobs(id),
    square_footage     REAL,
    water_in_pool      TEXT,
    concrete_company   TEXT,
    admixture_type     TEXT,
    admixture_amount   TEXT,
    sealer_coats       INTEGER,
    penetration_primer INTEGER,
    xylene_used        INTEGER,
    notes              TEXT
);
"""

_SOURCES = [
    (1, "google"),
    (2, "facebook"),
    (3, "website"),
    (4, "word of mouth"),
    (5, "contractor"),
    (6, "repeat"),
    (7, "yard sign"),
    (8, "business card"),
    (9, "placemat"),
]


# Columns added after the original release — ensured on every connect so an
# existing data.db upgrades itself in place.
_LEAD_MIGRATIONS = {
    "latitude": "REAL",
    "longitude": "REAL",
    "notes": "TEXT",
    "mobile": "TEXT",
    "email": "TEXT",
    "city": "TEXT",
    "zip": "TEXT",
    "work_request": "TEXT",
}


@contextmanager
def _conn():
    con = sqlite3.connect(Config.data_db_path())
    con.row_factory = sqlite3.Row
    try:
        con.executescript(_SCHEMA)
        con.executemany("INSERT OR IGNORE INTO sources (id, name) VALUES (?, ?)", _SOURCES)
        _migrate_leads(con)
        yield con
        con.commit()
    finally:
        con.close()


def _migrate_leads(con) -> None:
    have = {r["name"] for r in con.execute("PRAGMA table_info(leads)")}
    for name, decl in _LEAD_MIGRATIONS.items():
        if name not in have:
            con.execute(f"ALTER TABLE leads ADD COLUMN {name} {decl}")


def _clean(v: Any) -> Any:
    if isinstance(v, str) and v.strip() == "":
        return None
    return v


def _rows(cur) -> list[dict]:
    return [dict(r) for r in cur.fetchall()]


def _insert(table: str, cols: Iterable[str], data: dict[str, Any]) -> int:
    cols = list(cols)
    sql = f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})"
    params = [_clean(data.get(c)) for c in cols]
    with _conn() as con:
        cur = con.execute(sql, params)
        return cur.lastrowid


# ---- STEP 1: leads ---------------------------------------------------------
LEAD_COLS = [
    "name",
    "phone",
    "mobile",
    "email",
    "address",
    "city",
    "zip",
    "job_type",
    "concrete_type",
    "addons",
    "source_id",
    "status",
    "created_at",
    "work_request",
    "notes",
]


def insert_lead(lead: dict[str, Any]) -> int:
    data = dict(lead)
    data.setdefault("addons", None)
    data.setdefault("status", "new")
    if not data.get("created_at"):
        data["created_at"] = date.today().isoformat()
    return _insert("leads", LEAD_COLS, data)


# ---- STEP 2: quotes --------------------------------------------------------
QUOTE_COLS = ["lead_id", "quote_amount", "sent_date", "accepted", "accepted_date", "notes"]


def insert_quote(quote: dict[str, Any]) -> int:
    return _insert("quotes", QUOTE_COLS, quote)


# ---- STEP 3: jobs ----------------------------------------------------------
JOB_COLS = [
    "lead_id",
    "quote_id",
    "contract_date",
    "start_date",
    "completion_date",
    "final_revenue",
    "month",
    "notes",
]


def insert_job(job: dict[str, Any]) -> int:
    return _insert("jobs", JOB_COLS, job)


# ---- STEP 4: job_specs -----------------------------------------------------
SPEC_COLS = [
    "job_id",
    "square_footage",
    "water_in_pool",
    "concrete_company",
    "admixture_type",
    "admixture_amount",
    "sealer_coats",
    "penetration_primer",
    "xylene_used",
    "notes",
]


def insert_job_specs(spec: dict[str, Any]) -> int:
    return _insert("job_specs", SPEC_COLS, spec)


# ---- Queries for the admin UI ---------------------------------------------
def list_leads(limit: int = 200) -> list[dict]:
    with _conn() as con:
        return _rows(
            con.execute(
                """
            SELECT l.*, s.name AS source_name
              FROM leads l LEFT JOIN sources s ON s.id = l.source_id
             ORDER BY l.id DESC LIMIT ?
            """,
                (limit,),
            )
        )


def get_lead(lead_id: int) -> dict | None:
    with _conn() as con:
        r = con.execute(
            """
            SELECT l.*, s.name AS source_name
              FROM leads l LEFT JOIN sources s ON s.id = l.source_id
             WHERE l.id = ?
            """,
            (lead_id,),
        ).fetchone()
    return dict(r) if r else None


def quotes_for_lead(lead_id: int) -> list[dict]:
    with _conn() as con:
        return _rows(
            con.execute("SELECT * FROM quotes WHERE lead_id = ? ORDER BY id DESC", (lead_id,))
        )


def jobs_for_lead(lead_id: int) -> list[dict]:
    with _conn() as con:
        return _rows(
            con.execute("SELECT * FROM jobs WHERE lead_id = ? ORDER BY id DESC", (lead_id,))
        )


def specs_for_job(job_id: int) -> list[dict]:
    with _conn() as con:
        return _rows(
            con.execute("SELECT * FROM job_specs WHERE job_id = ? ORDER BY id DESC", (job_id,))
        )


def set_lead_status(lead_id: int, status: str) -> None:
    with _conn() as con:
        con.execute("UPDATE leads SET status = ? WHERE id = ?", (status, lead_id))


def set_lead_location(lead_id: int, lat: float, lng: float) -> None:
    with _conn() as con:
        con.execute(
            "UPDATE leads SET latitude = ?, longitude = ? WHERE id = ?", (lat, lng, lead_id)
        )


def leads_missing_location() -> list[dict]:
    """Leads with an address but no map coordinates yet (see geocode_missing.py)."""
    with _conn() as con:
        return _rows(
            con.execute(
                """
                SELECT id, address, city, zip FROM leads
                 WHERE (latitude IS NULL OR longitude IS NULL)
                   AND address IS NOT NULL AND TRIM(address) <> ''
                 ORDER BY id
                """
            )
        )


def job_locations() -> list[dict]:
    """Every job that has coordinates (via its lead's geocoded address), for
    the map. One pin per job."""
    with _conn() as con:
        return _rows(
            con.execute(
                """
                SELECT j.id AS job_id, l.name AS customer,
                       l.address, l.job_type, l.status,
                       l.latitude AS lat, l.longitude AS lng,
                       j.final_revenue, j.start_date AS pour_date
                  FROM jobs j JOIN leads l ON l.id = j.lead_id
                 WHERE l.latitude IS NOT NULL AND l.longitude IS NOT NULL
                 ORDER BY j.id DESC
                """
            )
        )


def pipeline_counts() -> dict[str, int]:
    with _conn() as con:
        by_status = {
            r["status"]: r["n"]
            for r in con.execute("SELECT status, COUNT(*) AS n FROM leads GROUP BY status")
        }
        jobs = con.execute("SELECT COUNT(*) AS n FROM jobs").fetchone()["n"]
    return {
        "new": by_status.get("new", 0),
        "quote_sent": by_status.get("quote_sent", 0),
        "won": by_status.get("won", 0),
        "lost": by_status.get("lost", 0),
        "jobs": jobs,
    }


def source_performance() -> list[dict]:
    """Marketing view: for each lead source, how many leads it brought, how many
    were won, the win rate, and the revenue booked. Ordered by revenue desc so
    the channels that actually pay come first."""
    with _conn() as con:
        rows = _rows(
            con.execute(
                """
                SELECT s.id AS source_id, s.name AS source,
                       COUNT(DISTINCT l.id) AS leads,
                       COUNT(DISTINCT CASE WHEN l.status = 'won' THEN l.id END) AS won,
                       COALESCE(SUM(j.final_revenue), 0) AS revenue
                  FROM sources s
                  LEFT JOIN leads l ON l.source_id = s.id
                  LEFT JOIN jobs  j ON j.lead_id = l.id
                 GROUP BY s.id, s.name
                """
            )
        )
    for r in rows:
        r["win_rate"] = round(100 * r["won"] / r["leads"], 1) if r["leads"] else 0.0
    # Channels that produced revenue first, then by lead volume; empty ones last.
    rows.sort(key=lambda r: (-r["revenue"], -r["leads"], r["source"]))
    return rows


def marketing_summary() -> dict:
    """Top-line funnel numbers for the marketing report."""
    counts = pipeline_counts()
    decided = counts["won"] + counts["lost"]
    total_leads = counts["new"] + counts["quote_sent"] + counts["won"] + counts["lost"]
    with _conn() as con:
        revenue = con.execute("SELECT COALESCE(SUM(final_revenue), 0) AS r FROM jobs").fetchone()[
            "r"
        ]
    return {
        "total_leads": total_leads,
        "quoted": counts["quote_sent"] + counts["won"] + counts["lost"],
        "won": counts["won"],
        "lost": counts["lost"],
        "win_rate": round(100 * counts["won"] / decided, 1) if decided else 0.0,
        "revenue": revenue,
    }


def reseal_candidates(months: int = 24) -> list[dict]:
    """Customers whose most-recent sealed job is at least `months` old — a ready
    call list for reseal follow-ups. Keyed on the customer's LATEST seal, so a
    repeat customer who was resealed recently won't resurface early. Oldest
    (most overdue) first."""
    modifier = f"-{int(months)} months"
    with _conn() as con:
        rows = _rows(
            con.execute(
                """
                SELECT l.id AS lead_id, l.name AS customer, l.phone, l.email,
                       l.address, l.city, l.zip, MAX(j.completion_date) AS last_seal
                  FROM jobs j JOIN leads l ON l.id = j.lead_id
                 WHERE j.completion_date IS NOT NULL AND j.completion_date <> ''
                 GROUP BY l.id
                HAVING MAX(j.completion_date) <= date('now', ?)
                 ORDER BY last_seal ASC
                """,
                (modifier,),
            )
        )
    today = date.today()
    for r in rows:
        try:
            sealed = date.fromisoformat(r["last_seal"])
            r["months_since"] = (today.year - sealed.year) * 12 + (today.month - sealed.month)
        except (ValueError, TypeError):
            r["months_since"] = None
    return rows


def export_rows(kind: str) -> list[dict]:
    """Rows for CSV export. `kind` is 'leads' or 'jobs'."""
    sql = {
        "leads": """
            SELECT l.id, l.name, l.phone, l.mobile, l.email,
                   l.address, l.city, l.zip, l.job_type, l.concrete_type,
                   s.name AS source, l.status, l.created_at, l.work_request
              FROM leads l LEFT JOIN sources s ON s.id = l.source_id
             ORDER BY l.id
        """,
        "jobs": """
            SELECT j.id, l.name AS customer, l.job_type, j.contract_date,
                   j.start_date AS pour_date, j.completion_date AS seal_date,
                   j.final_revenue, j.month
              FROM jobs j JOIN leads l ON l.id = j.lead_id
             ORDER BY j.id
        """,
    }.get(kind)
    if not sql:
        raise ValueError(kind)
    with _conn() as con:
        return _rows(con.execute(sql))


# ---- Export to PostgreSQL (paste into pgAdmin) -----------------------------
_EXPORT_TABLES = ["leads", "quotes", "jobs", "job_specs"]
_PG_BOOL_COLS = {
    "quotes": {"accepted"},
    "job_specs": {"penetration_primer", "xylene_used"},
}


def _pg_literal(table: str, col: str, val: Any) -> str:
    if val is None:
        return "NULL"
    if col in _PG_BOOL_COLS.get(table, set()):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (int, float)):
        return str(val)
    return "'" + str(val).replace("'", "''") + "'"


def dump_postgres_sql() -> str:
    """Emit INSERT statements (ids preserved so foreign keys line up) that
    recreate the data in a PostgreSQL database whose tables already match
    schema_reference.sql. Paste into pgAdmin's Query Tool and run."""
    out = [
        "-- Concrete Tracker -> PostgreSQL export.",
        "-- Assumes the tables in schema_reference.sql already exist.",
        "-- Paste into pgAdmin's Query Tool and Run.",
        "",
    ]
    with _conn() as con:
        for table in _EXPORT_TABLES:
            rows = _rows(con.execute(f"SELECT * FROM {table} ORDER BY id"))
            if not rows:
                continue
            cols = list(rows[0].keys())
            out.append(f"-- {table} ({len(rows)} rows)")
            for r in rows:
                vals = ", ".join(_pg_literal(table, c, r[c]) for c in cols)
                out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({vals});")
            out.append("")
    # keep Postgres' auto-increment ahead of the ids we just inserted
    for table in _EXPORT_TABLES:
        out.append(
            f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
            f"(SELECT COALESCE(MAX(id), 1) FROM {table}));"
        )
    return "\n".join(out) + "\n"


# ---- Search ----------------------------------------------------------------
def search_leads(query: str, limit: int = 200) -> list[dict]:
    like = f"%{query.strip()}%"
    with _conn() as con:
        return _rows(
            con.execute(
                """
                SELECT l.*, s.name AS source_name
                  FROM leads l LEFT JOIN sources s ON s.id = l.source_id
                 WHERE l.name LIKE ? OR l.phone LIKE ? OR l.mobile LIKE ?
                    OR l.email LIKE ? OR l.address LIKE ? OR l.city LIKE ?
                    OR l.zip LIKE ? OR l.job_type LIKE ? OR l.concrete_type LIKE ?
                 ORDER BY l.id DESC LIMIT ?
                """,
                (like, like, like, like, like, like, like, like, like, limit),
            )
        )


# ---- Updates ---------------------------------------------------------------
def _update(table: str, cols: Iterable[str], row_id: int, data: dict[str, Any]) -> None:
    cols = list(cols)
    sets = ", ".join(f"{c} = ?" for c in cols)
    params = [_clean(data.get(c)) for c in cols] + [row_id]
    with _conn() as con:
        con.execute(f"UPDATE {table} SET {sets} WHERE id = ?", params)


def update_lead(lead_id: int, data: dict[str, Any]) -> None:
    # mobile/city/zip are deliberately NOT editable: the forms stopped
    # collecting them (2026-09-08 — phone and a single typed-out address are
    # enough), and leaving them out here means editing an older lead never
    # wipes values it already has. The columns stay for legacy rows and for
    # webhook submissions that still send them.
    editable = [
        "name",
        "phone",
        "email",
        "address",
        "job_type",
        "concrete_type",
        "source_id",
        "status",
        "created_at",
        "work_request",
        "notes",
    ]
    _update("leads", editable, lead_id, data)


def update_quote(quote_id: int, data: dict[str, Any]) -> None:
    _update("quotes", QUOTE_COLS[1:], quote_id, data)  # skip lead_id


def update_job(job_id: int, data: dict[str, Any]) -> None:
    _update("jobs", JOB_COLS[1:], job_id, data)  # skip lead_id


def update_job_specs(spec_id: int, data: dict[str, Any]) -> None:
    _update("job_specs", SPEC_COLS[1:], spec_id, data)  # skip job_id


# ---- Deletes (parent deletes cascade to children) --------------------------
def delete_lead(lead_id: int) -> list[int]:
    """Delete a lead and everything under it. Returns the deleted job ids so the
    caller can also remove their cards from the separate scheduling store."""
    with _conn() as con:
        job_ids = [
            r["id"] for r in con.execute("SELECT id FROM jobs WHERE lead_id = ?", (lead_id,))
        ]
        if job_ids:
            marks = ",".join("?" * len(job_ids))
            con.execute(f"DELETE FROM job_specs WHERE job_id IN ({marks})", job_ids)
        con.execute("DELETE FROM jobs WHERE lead_id = ?", (lead_id,))
        con.execute("DELETE FROM quotes WHERE lead_id = ?", (lead_id,))
        con.execute("DELETE FROM leads WHERE id = ?", (lead_id,))
    return job_ids


def delete_quote(quote_id: int) -> None:
    with _conn() as con:
        con.execute("UPDATE jobs SET quote_id = NULL WHERE quote_id = ?", (quote_id,))
        con.execute("DELETE FROM quotes WHERE id = ?", (quote_id,))


def delete_job(job_id: int) -> None:
    with _conn() as con:
        con.execute("DELETE FROM job_specs WHERE job_id = ?", (job_id,))
        con.execute("DELETE FROM jobs WHERE id = ?", (job_id,))


def delete_job_specs(spec_id: int) -> None:
    with _conn() as con:
        con.execute("DELETE FROM job_specs WHERE id = ?", (spec_id,))


def get_quote(quote_id: int) -> dict | None:
    with _conn() as con:
        r = con.execute("SELECT * FROM quotes WHERE id = ?", (quote_id,)).fetchone()
    return dict(r) if r else None


def get_job(job_id: int) -> dict | None:
    with _conn() as con:
        r = con.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return dict(r) if r else None


def job_for_quote(quote_id: int) -> dict | None:
    """The job created from a given quote, if one exists (used to avoid
    creating a duplicate job when a quote is accepted)."""
    with _conn() as con:
        r = con.execute("SELECT * FROM jobs WHERE quote_id = ?", (quote_id,)).fetchone()
    return dict(r) if r else None


def ping() -> bool:
    with _conn() as con:
        con.execute("SELECT 1").fetchone()
    return True
