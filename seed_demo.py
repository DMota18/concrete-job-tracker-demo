"""Seed the app with realistic DEMO data (fictional customers).

Usage:
    python seed_demo.py            # refuses to run if data already exists
    python seed_demo.py --force    # wipe and reseed the data files

Every screen gets something to show: leads at every pipeline stage with
contact details and work requests (so printed intake sheets look real),
quotes, jobs in every board lane, map pins in every phase colour (including a
reseal), lead sources spread out for the marketing report, and past customers
whose last seal is 2-3 years old for "Reseals due". All dates are relative to
today, so the demo never goes stale. Names are invented, phone numbers use the
fictional 555 range and emails use example.com.

Intended for demos and screenshots — never run it against your real data files.
"""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from typing import Any

import db
import schedule_db
from config import Config

MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]  # fmt: skip

# Source ids: 1 google · 2 facebook · 3 website · 4 word of mouth · 5 contractor
#             6 repeat · 7 yard sign · 8 business card · 9 placemat

# Each customer: lead fields, then optional quote / job / board.
#   quote: (amount, sent_offset_days, accepted True/False/None)
#   job:   (contract_off, pour_off, seal_off or None, sq_ft)
#   board: "form" | "pour" | "poured" | "done"  (lane the card ends up in)
CUSTOMERS: list[dict[str, Any]] = [
    # ---- Active jobs on the board (one per map colour) ---------------------
    {
        "name": "Rob Feld",
        "phone": "(508) 555-0450",
        "email": "rob.feld@example.com",
        "address": "230 Main St, Holden",
        "lat": 42.3518,
        "lng": -71.8634,
        "job_type": "walkway",
        "concrete_type": "stamped",
        "source_id": 4,
        "status": "won",
        "work_request": "Front walkway from driveway to porch, about 4 ft x 45 ft. "
        "Ashlar slate in charcoal to match the existing steps.",
        "notes": "Referred by the Delgados. Gate code 4417.",
        "quote": (4200, -14, True),
        "job": (-10, 9, None, 180),
        "board": "form",
        "form_off": 2,
    },
    {
        "name": "Luis Moreno",
        "phone": "(508) 555-0187",
        "email": "luis.moreno@example.com",
        "address": "14 Pine Hill Rd, Leicester",
        "lat": 42.2459,
        "lng": -71.9087,
        "job_type": "driveway",
        "concrete_type": "stamped",
        "source_id": 3,
        "status": "won",
        "work_request": "Tear out cracked asphalt driveway (approx. 24 x 60) and "
        "replace with stamped concrete, cobblestone border.",
        "notes": "Wants it done before the first frost.",
        "quote": (16500, -9, True),
        "job": (-5, 15, None, 1440),
        "board": "form",
    },
    {
        "name": "Pat Doyle",
        "phone": "(508) 555-0820",
        "email": "pat.doyle@example.com",
        "address": "301 Pleasant St, Worcester",
        "lat": 42.2626,
        "lng": -71.8023,
        "job_type": "reseal",
        "concrete_type": "stamped",
        "source_id": 6,
        "status": "won",
        "work_request": "Reseal stamped patio we poured in 2023, ~600 sq ft. "
        "Sealer has gone dull near the grill area.",
        "notes": "Repeat customer.",
        "quote": (1150, -7, True),
        "job": (-4, 6, None, 600),
        "board": "form",
        "form_off": 4,
    },
    {
        "name": "Angela Wu",
        "phone": "(508) 555-0311",
        "email": "angela.wu@example.com",
        "address": "42 Chestnut St, Westborough",
        "lat": 42.2695,
        "lng": -71.6162,
        "job_type": "pool deck",
        "concrete_type": "stamped",
        "source_id": 1,
        "status": "won",
        "work_request": "Pool deck surround, about 1,150 sq ft. Light sandstone "
        "colour, seamless texture, slip-resistant sealer.",
        "notes": "Pool company drains the pool the week before the pour.",
        "quote": (15400, -21, True),
        "job": (-16, 3, None, 1150),
        "board": "pour",
    },
    {
        "name": "Tom Barnes",
        "phone": "(508) 555-0199",
        "email": "tom.barnes@example.com",
        "address": "9 Mill Rd, Millbury",
        "lat": 42.1920,
        "lng": -71.7745,
        "job_type": "driveway",
        "concrete_type": "stamped",
        "source_id": 7,
        "status": "won",
        "work_request": "Two-car driveway, roughly 900 sq ft, European fan pattern.",
        "notes": "Saw our yard sign on Elm St.",
        "quote": (11800, -30, True),
        "job": (-24, -6, None, 900),
        "board": "poured",
    },
    {
        "name": "Maria Delgado",
        "phone": "(508) 555-0142",
        "email": "maria.delgado@example.com",
        "address": "18 Oak Ln, Shrewsbury",
        "lat": 42.2959,
        "lng": -71.7126,
        "job_type": "patio",
        "concrete_type": "stamped",
        "source_id": 2,
        "status": "won",
        "work_request": "Back patio off the slider, about 20 x 21. Ashlar slate, weathered gray.",
        "notes": "Very happy, asked for yard sign.",
        "quote": (6800, -40, True),
        "job": (-33, -20, -12, 420),
        "board": "done",
    },
    # ---- Past customers now due for a reseal (2-3 years since sealing) -----
    {
        "name": "Janet Kowalski",
        "phone": "(508) 555-0266",
        "email": "janet.k@example.com",
        "address": "7 Asnebumskit Rd, Paxton",
        "lat": 42.3112,
        "lng": -71.9273,
        "job_type": "patio",
        "concrete_type": "stamped",
        "source_id": 4,
        "status": "won",
        "work_request": "Stamped patio with seat wall, ~500 sq ft.",
        "quote": (8900, -1180, True),
        "job": (-1170, -1150, -1140, 500),
        "board": "done",
    },
    {
        "name": "Mike O'Brien",
        "phone": "(508) 555-0384",
        "email": "mike.obrien@example.com",
        "address": "55 Main St, Spencer",
        "lat": 42.2440,
        "lng": -71.9923,
        "job_type": "driveway",
        "concrete_type": "stamped",
        "source_id": 8,
        "status": "won",
        "work_request": "Driveway apron and walkway, ~750 sq ft.",
        "quote": (9600, -960, True),
        "job": (-950, -940, -930, 750),
        "board": "done",
    },
    {
        "name": "Hannah Lee",
        "phone": "(508) 555-0577",
        "email": "hannah.lee@example.com",
        "address": "3 Boston Rd, Sutton",
        "lat": 42.1501,
        "lng": -71.7629,
        "job_type": "pool deck",
        "concrete_type": "stamped",
        "source_id": 9,
        "status": "won",
        "work_request": "Pool deck, ~1,000 sq ft, random stone pattern.",
        "quote": (13200, -820, True),
        "job": (-810, -800, -790, 1000),
        "board": "done",
    },
    # ---- Pipeline: leads and quotes not yet won -----------------------------
    {
        "name": "Dana Ortiz",
        "phone": "(508) 555-0522",
        "email": "dana.ortiz@example.com",
        "address": "77 Lakeview Dr, Grafton",
        "lat": 42.2071,
        "lng": -71.6856,
        "job_type": "patio",
        "concrete_type": "stamped",
        "source_id": 1,
        "status": "quote_sent",
        "work_request": "Patio and fire-pit pad, about 350 sq ft total.",
        "notes": "Comparing with one other contractor.",
        "quote": (7900, -6, None),
    },
    {
        "name": "Sam Rivera",
        "phone": "(508) 555-0633",
        "email": "sam.rivera@example.com",
        "address": "12 Birch Ave, Auburn",
        "lat": 42.1945,
        "lng": -71.8357,
        "job_type": "steps",
        "concrete_type": "plain",
        "source_id": 3,
        "status": "quote_sent",
        "work_request": "Replace crumbling front steps (4 risers) with new poured steps.",
        "quote": (3100, -3, None),
    },
    {
        "name": "Kelly Nguyen",
        "phone": "(508) 555-0714",
        "email": "kelly.nguyen@example.com",
        "address": "5 Salem Ct, Marlborough",
        "lat": 42.3459,
        "lng": -71.5523,
        "job_type": "driveway",
        "concrete_type": "stamped",
        "source_id": 5,
        "status": "new",
        "work_request": "New-construction driveway, builder wants a price by Friday.",
        "notes": "Contractor lead from Ridge Homes.",
    },
    {
        "name": "Chris Patel",
        "phone": "(508) 555-0948",
        "email": "chris.patel@example.com",
        "address": "19 Church St, Northborough",
        "lat": 42.3195,
        "lng": -71.6412,
        "job_type": "patio",
        "concrete_type": "stamped",
        "source_id": 1,
        "status": "new",
        "work_request": "Wants ideas for a patio and walkway combo. Has photos.",
    },
    {
        "name": "Gina Rossi",
        "phone": "(508) 555-0935",
        "email": "gina.rossi@example.com",
        "address": "88 Cooper Rd, Framingham",
        "lat": 42.2793,
        "lng": -71.4162,
        "job_type": "pool deck",
        "concrete_type": "stamped",
        "source_id": 2,
        "status": "lost",
        "work_request": "Pool deck, ~1,200 sq ft.",
        "notes": "Went with a cheaper pavers quote.",
        "quote": (14800, -50, False),
    },
    {
        "name": "Erin Walsh",
        "phone": "(508) 555-0471",
        "email": "erin.walsh@example.com",
        "address": "40 West Main St, Upton",
        "lat": 42.1745,
        "lng": -71.6023,
        "job_type": "walkway",
        "concrete_type": "plain",
        "source_id": 7,
        "status": "lost",
        "work_request": "Side walkway to the backyard gate.",
        "quote": (2600, -45, False),
    },
]


def _day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def _month(offset: int) -> str:
    return MONTHS[(date.today() + timedelta(days=offset)).month - 1]


def seed() -> None:
    leads = quotes = jobs = 0
    for c in CUSTOMERS:
        lead_id = db.insert_lead(
            {
                k: c.get(k)
                for k in (
                    "name",
                    "phone",
                    "email",
                    "address",
                    "job_type",
                    "concrete_type",
                    "source_id",
                    "status",
                    "work_request",
                    "notes",
                )
            }  # fmt: skip
        )
        db.set_lead_location(lead_id, c["lat"], c["lng"])
        leads += 1

        if "quote" not in c:
            continue
        amount, sent_off, accepted = c["quote"]
        quote_id = db.insert_quote(
            {
                "lead_id": lead_id,
                "quote_amount": amount,
                "sent_date": _day(sent_off),
                "accepted": accepted,
                "accepted_date": _day(sent_off + 3) if accepted else None,
                "notes": c.get("work_request"),
            }
        )
        quotes += 1

        if "job" not in c:
            continue
        contract_off, pour_off, seal_off, sq_ft = c["job"]
        # Pour/seal dates exist on the job only once they've happened, exactly
        # as the board's write-back would leave them.
        poured = c["board"] in ("poured", "done")
        job_id = db.insert_job(
            {
                "lead_id": lead_id,
                "quote_id": quote_id,
                "contract_date": _day(contract_off),
                "start_date": _day(pour_off) if poured else None,
                "completion_date": _day(seal_off) if seal_off is not None else None,
                "final_revenue": amount,
                "month": _month(seal_off if seal_off is not None else contract_off),
            }
        )
        jobs += 1
        db.insert_job_specs(
            {
                "job_id": job_id,
                "square_footage": sq_ft,
                "water_in_pool": "yes" if c["job_type"] == "pool deck" else "not applicable",
                "concrete_company": "Bay State Ready Mix",
                "sealer_coats": 2,
                "penetration_primer": True,
                "xylene_used": False,
            }
        )

        # ---- Board card, walked to its lane like the crew would ------------
        sid = schedule_db.add_scheduled_job(
            {
                "customer": c["name"],
                "address": c["address"],
                "job_type": c["job_type"],
                "square_footage": str(sq_ft),
                "ref_job_id": job_id,
            }
        )
        lane = c["board"]
        if "form_off" in c:
            schedule_db.assign_day(sid, "form", _day(c["form_off"]))
        if lane in ("pour", "poured", "done"):
            schedule_db.assign_day(sid, "form", _day(pour_off - 3))
            schedule_db.advance(sid, "formed")
            schedule_db.assign_day(sid, "pour", _day(pour_off), "08:00")
        if lane in ("poured", "done"):
            schedule_db.advance(sid, "poured")
        if lane == "done":
            schedule_db.advance(sid, "completed", _day(seal_off))

    print(f"Seeded {leads} leads, {quotes} quotes, {jobs} jobs.")
    print(f"Data files: {Config.data_db_path()}  /  {Config.schedule_db_path()}")


def main() -> None:
    force = "--force" in sys.argv
    existing = db.pipeline_counts()
    total = sum(existing.values())
    if total and not force:
        raise SystemExit(
            f"Refusing to seed: {total} records already exist. "
            "Run with --force to wipe the data files and reseed (demo only!)."
        )
    if force:
        for path in (Config.data_db_path(), Config.schedule_db_path()):
            if os.path.exists(path):
                os.remove(path)
    seed()


if __name__ == "__main__":
    main()
