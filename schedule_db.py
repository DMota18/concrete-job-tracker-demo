"""Operations SCHEDULING store — a drag-to-schedule build board, deliberately
separate from the marketing/analytics Postgres (ne_stamp_concrete).

Its own SQLite database. Nothing here is ever written back to Postgres. A job
flows through four lanes:

    ready_to_form  --assign form day-->  (still ready_to_form until forms done)
                   --forms finished--->  ready_to_pour
    ready_to_pour  --assign pour day/time-->  (still ready_to_pour until poured)
                   --poured----------->  poured
    poured         --completed-------->  done (leaves the board)

`form_day` / `pour_day` are the *scheduled* dates you set by dragging a card
onto a calendar day. `formed_done` / `poured_done` / `completed_date` are the
crew confirming each step actually happened.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any

from config import Config

LANES = ["ready_to_form", "ready_to_pour", "poured"]
LANE_LABEL = {
    "ready_to_form": "Ready to form",
    "ready_to_pour": "Ready to pour",
    "poured": "Poured",
    "completed": "Completed",
}

# Desired columns (name -> SQL type/default). _migrate adds any that are missing
# so an older schedule.db upgrades in place.
_COLUMNS = {
    "customer": "TEXT",
    "address": "TEXT",
    "job_type": "TEXT",
    "square_footage": "TEXT",
    "ref_job_id": "INTEGER",
    "form_day": "TEXT",
    "formed_done": "INTEGER DEFAULT 0",
    "pour_day": "TEXT",
    "pour_time": "TEXT",
    "poured_done": "INTEGER DEFAULT 0",
    "completed_date": "TEXT",
    "notes": "TEXT",
    "created_at": "TEXT DEFAULT (date('now'))",
}


@contextmanager
def _conn():
    con = sqlite3.connect(Config.schedule_db_path())
    con.row_factory = sqlite3.Row
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS scheduled_jobs (id INTEGER PRIMARY KEY AUTOINCREMENT)"
        )
        _migrate(con)
        yield con
        con.commit()
    finally:
        con.close()


def _migrate(con) -> None:
    have = {r["name"] for r in con.execute("PRAGMA table_info(scheduled_jobs)")}
    for name, decl in _COLUMNS.items():
        if name not in have:
            con.execute(f"ALTER TABLE scheduled_jobs ADD COLUMN {name} {decl}")


def _clean(v: Any) -> Any:
    if isinstance(v, str) and v.strip() == "":
        return None
    return v


def stage(row: dict[str, Any]) -> str:
    if row.get("completed_date"):
        return "completed"
    if row.get("poured_done"):
        return "poured"
    if row.get("formed_done"):
        return "ready_to_pour"
    return "ready_to_form"


def _decorate(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["stage"] = stage(d)
    return d


# ---- writes ----------------------------------------------------------------
def add_scheduled_job(data: dict[str, Any]) -> int:
    cols = ["customer", "address", "job_type", "square_footage", "ref_job_id", "notes"]
    params = [_clean(data.get(c)) for c in cols]
    with _conn() as con:
        cur = con.execute(
            f"INSERT INTO scheduled_jobs ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            params,
        )
        return cur.lastrowid


def delete_by_ref_job(ref_job_id: int) -> None:
    """Remove any board card tied to a deleted analytics job."""
    with _conn() as con:
        con.execute("DELETE FROM scheduled_jobs WHERE ref_job_id = ?", (ref_job_id,))


def exists_for_job(ref_job_id: int) -> bool:
    with _conn() as con:
        r = con.execute(
            "SELECT 1 FROM scheduled_jobs WHERE ref_job_id = ? LIMIT 1", (ref_job_id,)
        ).fetchone()
    return r is not None


def assign_day(job_id: int, which: str, day: str, time: str | None = None) -> None:
    """Drag-drop target: set the scheduled form or pour day (pour takes a time)."""
    with _conn() as con:
        if which == "form":
            con.execute(
                "UPDATE scheduled_jobs SET form_day = ? WHERE id = ?", (_clean(day), job_id)
            )
        elif which == "pour":
            con.execute(
                "UPDATE scheduled_jobs SET pour_day = ?, pour_time = ? WHERE id = ?",
                (_clean(day), _clean(time), job_id),
            )
        else:
            raise ValueError(f"unknown which: {which}")


def advance(job_id: int, to: str, when: str | None = None) -> None:
    """Confirm a step happened, moving the card to the next lane."""
    when = when or date.today().isoformat()
    with _conn() as con:
        if to == "formed":
            con.execute("UPDATE scheduled_jobs SET formed_done = 1 WHERE id = ?", (job_id,))
        elif to == "poured":
            con.execute("UPDATE scheduled_jobs SET poured_done = 1 WHERE id = ?", (job_id,))
        elif to == "completed":
            con.execute("UPDATE scheduled_jobs SET completed_date = ? WHERE id = ?", (when, job_id))
        else:
            raise ValueError(f"unknown target: {to}")


def revert(job_id: int, step: str) -> None:
    """Undo a step (in case someone advanced by mistake)."""
    col = {
        "formed": "formed_done = 0",
        "poured": "poured_done = 0",
        "completed": "completed_date = NULL",
    }.get(step)
    if not col:
        raise ValueError(step)
    with _conn() as con:
        con.execute(f"UPDATE scheduled_jobs SET {col} WHERE id = ?", (job_id,))


# ---- reads -----------------------------------------------------------------
def get_scheduled(job_id: int) -> dict | None:
    with _conn() as con:
        r = con.execute("SELECT * FROM scheduled_jobs WHERE id = ?", (job_id,)).fetchone()
    return _decorate(r) if r else None


def lanes(include_completed: bool = False) -> dict[str, list[dict]]:
    with _conn() as con:
        rows = [_decorate(r) for r in con.execute("SELECT * FROM scheduled_jobs")]
    out: dict[str, list[dict]] = {ln: [] for ln in LANES}
    if include_completed:
        out["completed"] = []
    for r in rows:
        if r["stage"] == "completed" and not include_completed:
            continue
        out.setdefault(r["stage"], []).append(r)
    # order cards: those with a scheduled day first (soonest), then unscheduled
    for items in out.values():
        items.sort(key=lambda r: (r.get("pour_day") or r.get("form_day") or "9999-12-31", r["id"]))
    return out


def job_stages() -> dict[int, str]:
    """Map each linked analytics job id to its current board stage, so the map
    can colour a pin by where the build actually is. Latest card wins if a job
    somehow has more than one."""
    out: dict[int, str] = {}
    with _conn() as con:
        rows = [_decorate(r) for r in con.execute("SELECT * FROM scheduled_jobs ORDER BY id")]
    for r in rows:
        ref = r.get("ref_job_id")
        if ref is not None:
            out[int(ref)] = r["stage"]
    return out


def board_counts() -> dict[str, int]:
    ln = lanes(include_completed=True)
    return {k: len(v) for k, v in ln.items()}


def calendar_events(days: list[str]) -> dict[str, dict[str, list[dict]]]:
    """Map each YYYY-MM-DD in `days` to its form/pour events (non-completed)."""
    with _conn() as con:
        rows = [
            _decorate(r)
            for r in con.execute("SELECT * FROM scheduled_jobs WHERE completed_date IS NULL")
        ]
    grid: dict[str, dict[str, list[dict]]] = {d: {"form": [], "pour": []} for d in days}
    for r in rows:
        if r.get("form_day") in grid and not r.get("formed_done"):
            grid[r["form_day"]]["form"].append(r)
        if r.get("pour_day") in grid:
            grid[r["pour_day"]]["pour"].append(r)
    for d in grid:
        grid[d]["pour"].sort(key=lambda r: r.get("pour_time") or "99:99")
    return grid


# ---- date helpers ----------------------------------------------------------
def week_start(anchor: str | None = None) -> str:
    d = date.fromisoformat(anchor) if anchor else date.today()
    monday = d - timedelta(days=d.weekday())
    return monday.isoformat()


def week_days(start: str) -> list[str]:
    d0 = date.fromisoformat(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(7)]


def shift_week(start: str, weeks: int) -> str:
    return (date.fromisoformat(start) + timedelta(weeks=weeks)).isoformat()


def today() -> str:
    return date.today().isoformat()
