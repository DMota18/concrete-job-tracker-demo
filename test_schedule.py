"""Scheduling board tests. Uses a throwaway SQLite file, fully independent of
Postgres — proves the ops board (lanes, drag-assign, advance) works on its own."""

import importlib

import pytest


@pytest.fixture()
def sched(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "SCHEDULE_DB", str(tmp_path / "schedule.db"))
    return importlib.import_module("schedule_db")


def test_lane_progression(sched):
    jid = sched.add_scheduled_job({"customer": "Maria", "job_type": "patio"})
    assert sched.get_scheduled(jid)["stage"] == "ready_to_form"

    # drag onto a form day — still ready_to_form until forms are finished
    sched.assign_day(jid, "form", "2026-09-01")
    row = sched.get_scheduled(jid)
    assert row["form_day"] == "2026-09-01"
    assert row["stage"] == "ready_to_form"

    sched.advance(jid, "formed")
    assert sched.get_scheduled(jid)["stage"] == "ready_to_pour"

    # drag onto a pour day + time
    sched.assign_day(jid, "pour", "2026-09-03", "09:30")
    row = sched.get_scheduled(jid)
    assert row["pour_day"] == "2026-09-03" and row["pour_time"] == "09:30"
    assert row["stage"] == "ready_to_pour"

    sched.advance(jid, "poured")
    assert sched.get_scheduled(jid)["stage"] == "poured"

    sched.advance(jid, "completed")
    assert sched.get_scheduled(jid)["stage"] == "completed"


def test_completed_leaves_the_board(sched):
    jid = sched.add_scheduled_job({"customer": "Tom"})
    sched.advance(jid, "formed")
    sched.advance(jid, "poured")
    sched.advance(jid, "completed")
    lanes = sched.lanes()  # default: no completed
    assert all(jid not in [c["id"] for c in v] for v in lanes.values())
    assert sched.board_counts()["completed"] == 1


def test_revert(sched):
    jid = sched.add_scheduled_job({"customer": "Ann"})
    sched.advance(jid, "formed")
    assert sched.get_scheduled(jid)["stage"] == "ready_to_pour"
    sched.revert(jid, "formed")
    assert sched.get_scheduled(jid)["stage"] == "ready_to_form"


def test_square_footage_round_trips(sched):
    jid = sched.add_scheduled_job({"customer": "Rey", "job_type": "patio", "square_footage": "900"})
    row = sched.get_scheduled(jid)
    assert row["job_type"] == "patio"
    assert row["square_footage"] == "900"


def test_dedupe_by_ref_job(sched):
    assert sched.exists_for_job(55) is False
    sched.add_scheduled_job({"customer": "X", "ref_job_id": 55})
    assert sched.exists_for_job(55) is True


def test_calendar_events(sched):
    a = sched.add_scheduled_job({"customer": "A"})
    sched.assign_day(a, "form", "2026-09-01")
    b = sched.add_scheduled_job({"customer": "B"})
    sched.advance(b, "formed")
    sched.assign_day(b, "pour", "2026-09-02", "10:00")

    days = ["2026-09-01", "2026-09-02", "2026-09-03"]
    grid = sched.calendar_events(days)
    assert [c["customer"] for c in grid["2026-09-01"]["form"]] == ["A"]
    assert [c["customer"] for c in grid["2026-09-02"]["pour"]] == ["B"]
    assert grid["2026-09-03"]["form"] == [] and grid["2026-09-03"]["pour"] == []


def test_week_helpers(sched):
    # 2026-09-02 is a Wednesday -> week starts Monday 2026-08-31
    assert sched.week_start("2026-09-02") == "2026-08-31"
    days = sched.week_days("2026-08-31")
    assert days[0] == "2026-08-31" and days[-1] == "2026-09-06" and len(days) == 7
    assert sched.shift_week("2026-08-31", 1) == "2026-09-07"


def test_isolation_from_postgres(sched):
    import inspect

    src = inspect.getsource(sched)
    assert "psycopg2" not in src and "import db" not in src
