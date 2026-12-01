"""Pure mapping tests — no database required.  Run: pytest -q"""

from mappings import map_concrete_type, map_job_type, map_source, parse_lead


def test_source_exact_and_alias():
    assert map_source("Google")[0] == 1
    assert map_source("word of mouth")[0] == 4
    assert map_source("Yard Sign")[0] == 7
    assert map_source("yardsign")[0] == 7  # alias, collapsed
    assert map_source("TikTok")[0] is None  # unknown -> NULL
    assert map_source("")[0] is None


def test_job_type_mapping():
    assert map_job_type("Driveway")[0] == "driveway"
    assert map_job_type("pool deck")[0] == "pool deck"
    assert map_job_type("pooldeck")[0] == "pool deck"
    assert map_job_type("Retaining Wall")[0] == "retaining wall"
    # unknown types fall back to 'other' (leads.job_type is a constrained set)
    val, warn = map_job_type("Stamped Firepit")
    assert val == "other"
    assert warn is not None


def test_concrete_type_mapping():
    assert map_concrete_type("Stamped") == "stamped"
    assert map_concrete_type("plain") == "plain"
    assert map_concrete_type("") == "not specified"
    assert map_concrete_type("marble") == "not specified"


def test_parse_lead_first_last_and_fields():
    payload = {
        "First Name": "Maria",
        "Last Name": "Delgado",
        "Phone": "555-0142",
        "Project Address": "18 Oak Ln, Riverton NJ",
        "Project Type": "Patio",
        "Referral Source": "Facebook",
        "_replyto": "maria@example.com",  # meta, ignored
    }
    lead = parse_lead(payload)
    assert lead["name"] == "Maria Delgado"
    assert lead["phone"] == "555-0142"
    assert lead["address"].startswith("18 Oak Ln")
    assert lead["job_type"] == "patio"
    assert lead["source_id"] == 2
    assert lead["_warnings"] == []


def test_parse_lead_single_name_field_and_unknown_source():
    payload = {"name": "Tom Barnes", "phone": "555-0199", "source": "Nextdoor"}
    lead = parse_lead(payload)
    assert lead["name"] == "Tom Barnes"
    assert lead["source_id"] is None
    assert any("source" in w for w in lead["_warnings"])


def test_missing_name_is_warned():
    lead = parse_lead({"phone": "555"})
    assert lead["name"] is None
    assert any("name" in w for w in lead["_warnings"])
