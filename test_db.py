"""Real storage tests against a throwaway SQLite file — proves the leads →
quotes → jobs → job_specs pipeline and the PostgreSQL export."""

import importlib

import pytest


@pytest.fixture()
def store(tmp_path, monkeypatch):
    from config import Config

    monkeypatch.setattr(Config, "DATA_DB", str(tmp_path / "data.db"))
    return importlib.import_module("db")


def test_full_pipeline_round_trip(store):
    lid = store.insert_lead(
        {
            "name": "Maria Delgado",
            "phone": "555-0142",
            "address": "18 Oak Ln",
            "job_type": "patio",
            "concrete_type": "stamped",
            "source_id": 2,
        }
    )
    lead = store.get_lead(lid)
    assert lead["name"] == "Maria Delgado"
    assert lead["source_name"] == "facebook"  # joined from sources
    assert lead["status"] == "new"
    assert lead["created_at"]  # defaulted to today

    qid = store.insert_quote(
        {
            "lead_id": lid,
            "quote_amount": 4500,
            "sent_date": "2026-08-20",
            "accepted": True,
            "accepted_date": "2026-08-21",
        }
    )
    store.set_lead_status(lid, "won")
    assert store.quotes_for_lead(lid)[0]["quote_amount"] == 4500

    jid = store.insert_job(
        {
            "lead_id": lid,
            "quote_id": qid,
            "final_revenue": 4500,
            "start_date": "2026-09-03",
            "month": "September",
        }
    )
    assert store.jobs_for_lead(lid)[0]["month"] == "September"

    store.insert_job_specs(
        {
            "job_id": jid,
            "square_footage": 900,
            "concrete_company": "Riverton",
            "sealer_coats": 2,
            "penetration_primer": True,
            "xylene_used": False,
        }
    )
    spec = store.specs_for_job(jid)[0]
    assert spec["square_footage"] == 900
    assert spec["penetration_primer"] == 1 and spec["xylene_used"] == 0


def test_pipeline_counts(store):
    store.insert_lead({"name": "A", "status": "new"})
    store.insert_lead({"name": "B", "status": "won"})
    c = store.pipeline_counts()
    assert c["new"] == 1 and c["won"] == 1 and c["jobs"] == 0


def test_blank_strings_become_null(store):
    lid = store.insert_lead({"name": "C", "phone": "", "address": ""})
    lead = store.get_lead(lid)
    assert lead["phone"] is None and lead["address"] is None


def test_postgres_export(store):
    lid = store.insert_lead({"name": "O'Hara", "job_type": "patio", "source_id": 1})
    store.insert_quote({"lead_id": lid, "quote_amount": 1000, "accepted": True})
    sql = store.dump_postgres_sql()
    assert "INSERT INTO leads" in sql
    assert "'O''Hara'" in sql  # quote escaped
    assert "TRUE" in sql  # boolean rendered for Postgres
    assert "setval(" in sql  # sequences reset


def test_isolation_no_psycopg2(store):
    import inspect

    assert "psycopg2" not in inspect.getsource(store)
