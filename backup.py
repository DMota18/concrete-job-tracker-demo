"""Automated backups of the app's SQLite files.

The whole business lives in two SQLite files — ``data.db`` (leads, quotes,
jobs, job specs) and ``schedule.db`` (the build calendar). A stray delete or a
lost disk would take the company's records with it, so we keep timestamped
snapshots.

Snapshots use SQLite's online backup API (``Connection.backup``), which copies
a *consistent* image even while the app is mid-write — so it is safe to run
against the live files with the web app serving. Old snapshots are pruned so
the folder can't grow without bound.

Three ways it runs:
  * on app startup, at most once a day (see ``backup_if_stale``);
  * on demand from the dashboard's "Back up now" button;
  * from cron/systemd via ``python -m backup`` (see deploy/setup.sh's timer).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from config import Config


def backup_dir() -> Path:
    """Folder the snapshots live in (configurable via BACKUP_DIR)."""
    return Path(Config.BACKUP_DIR or "backups")


def _sources() -> list[tuple[str, str]]:
    """label -> live database path. The label prefixes the snapshot filename,
    e.g. ``data-20260828-091500.db``."""
    return [
        ("data", Config.data_db_path()),
        ("schedule", Config.schedule_db_path()),
    ]


def _sqlite_backup(src: Path, dst: Path) -> None:
    """Copy ``src`` to ``dst`` as a consistent snapshot, even under writes."""
    src_con = sqlite3.connect(str(src))
    try:
        dst_con = sqlite3.connect(str(dst))
        try:
            src_con.backup(dst_con)
        finally:
            dst_con.close()
    finally:
        src_con.close()


def _prune(label: str, keep: int) -> list[Path]:
    """Keep the newest ``keep`` snapshots for ``label``; delete the rest."""
    if keep <= 0:
        return []
    # Timestamped names sort chronologically, so a lexical sort is time order.
    snaps = sorted(backup_dir().glob(f"{label}-*.db"))
    old = snaps[:-keep]
    for f in old:
        f.unlink()
    return old


def backup_all() -> list[Path]:
    """Snapshot every existing database file. Returns the snapshots created."""
    dest = backup_dir()
    dest.mkdir(parents=True, exist_ok=True)
    keep = Config.BACKUP_KEEP
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    created: list[Path] = []
    for label, src in _sources():
        srcp = Path(src)
        if not srcp.exists():
            continue  # nothing written yet — skip, don't create an empty file
        dst = dest / f"{label}-{ts}.db"
        _sqlite_backup(srcp, dst)
        created.append(dst)
        _prune(label, keep)
    return created


def latest_backup_time() -> datetime | None:
    """Modification time of the most recent snapshot, or None if there are none."""
    dest = backup_dir()
    if not dest.exists():
        return None
    snaps = list(dest.glob("*.db"))
    if not snaps:
        return None
    return datetime.fromtimestamp(max(f.stat().st_mtime for f in snaps))


def backup_if_stale(max_age_hours: float = 20.0) -> list[Path]:
    """Back up only if the newest snapshot is older than ``max_age_hours`` (or
    there is none). This is the startup hook: it makes the first request of the
    day trigger a backup and no-ops the rest, so multiple gunicorn workers don't
    each write a redundant snapshot."""
    last = latest_backup_time()
    if last is not None:
        age_hours = (datetime.now() - last).total_seconds() / 3600.0
        if age_hours < max_age_hours:
            return []
    return backup_all()


if __name__ == "__main__":
    made = backup_all()
    if made:
        print(f"Backed up {len(made)} file(s):")
        for p in made:
            print(f"  {p}")
    else:
        print("No database files found to back up.")
