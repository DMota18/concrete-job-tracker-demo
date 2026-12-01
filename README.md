# Concrete Tracker

[![CI](https://github.com/DMota18/concrete-job-tracker-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/DMota18/concrete-job-tracker-demo/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/backend-Python%203.11%2B%20·%20Flask-3776AB?logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/map-React%2018%20·%20TypeScript-3178C6?logo=typescript&logoColor=white)
![Tests](https://img.shields.io/badge/tests-99%20passing-brightgreen)
![Coverage](https://img.shields.io/badge/coverage-~83%25-brightgreen)
![License](https://img.shields.io/badge/license-all%20rights%20reserved-lightgrey)

**The operating system for New England Stamped Concrete Corp.** — lead intake,
quoting, job tracking, a drag-and-drop crew schedule, and a live map of the
work area. Built for and used by a real contracting business, not a tutorial project.

**Live demo:** [demo.zeladoranalytics.com](https://demo.zeladoranalytics.com) (fictional data;
login available on request) · **Docs:** [Operations manual](docs/OPERATIONS.md)

![Dashboard](docs/screenshots/dashboard.png)

## The problem it solves

A stamped-concrete contractor runs on three streams of information: **leads**
coming in from the website and word of mouth, **quotes** turning into signed
jobs, and a **crew schedule** of what gets formed, poured, and sealed each
week. Before this app, that lived across a paper intake sheet, a spreadsheet,
and hand-written SQL INSERT statements.

Concrete Tracker replaces all of it with one login:

| | Feature | |
|---|---------|---|
| 📥 | **Automated lead intake** — the website form posts to a webhook; fields are fuzzy-matched and normalized (source → id, job type → allowed set), the lead is saved, then pinned on the work map from its street, city and ZIP. No typing, and a failed map lookup never loses a lead. | |
| 🧾 | **Pipeline in four steps** — lead → quote → job → job specs, with foreign keys and derived fields (month, status transitions) handled automatically. | |
| 🏗️ | **Drag-to-schedule build board** — cards flow *Ready to form → Ready to pour → Poured*, dragged onto a week calendar; pours get a time. A signed job appears on the board by itself. | |
| 🗺️ | **Work-area map** — a React/TypeScript + Leaflet island showing every job as a pin, colored by **build phase** (to-form / to-pour / to-complete / reseal), read live from the board and fed by a Flask JSON API. | |
| 📈 | **Marketing reports** — win rate and revenue by lead source, and a conversion funnel, so you can see which channels actually pay. | |
| 💾 | **Own your data** — one-click CSV export, a PostgreSQL export that emits ready-to-run `INSERT`s for pgAdmin, and **automated nightly SQLite backups** (on-box + a systemd timer). | |

| Build board | Work map |
|---|---|
| ![Schedule board](docs/screenshots/schedule.png) | ![Jobs map](docs/screenshots/map.png) |

> Map tiles stream from OpenStreetMap at runtime; the screenshot above was
> captured in an offline sandbox, so only the pins and legend are visible.

## Architecture

```mermaid
flowchart LR
    subgraph External
        WF[Website form / Formspree]
        OSM[OpenStreetMap\nNominatim + tiles]
    end

    subgraph Flask["Flask app (one shared login, CSRF, rate-limited)"]
        WH["/submit webhook\n(secret-authenticated)"]
        UI[Server-rendered admin UI\ndashboard · leads · quotes · jobs]
        BOARD[Schedule board\ndrag & drop + week calendar]
        API["/api/job-locations\nJSON"]
    end

    subgraph React["React island (TypeScript + Vite)"]
        MAP[Leaflet work map]
    end

    subgraph Storage["SQLite (two stores, file-based)"]
        DATA[(data.db\nleads · quotes · jobs · specs)]
        SCHED[(schedule.db\ncrew calendar)]
    end

    WF -->|POST| WH --> DATA
    WH -.->|geocode| OSM
    UI --> DATA
    UI -->|signed job auto-queued| SCHED
    BOARD --> SCHED
    API --> DATA
    MAP -->|fetch| API
    MAP -.->|tiles| OSM
```

Design decisions worth knowing (the "why" behind the shape):

- **SQLite on purpose.** A small crew, one server, modest data: SQLite serves
  this perfectly with zero ops burden — no DB server, no credentials to rot,
  backups are file copies. The data layer is isolated in `db.py` behind plain
  functions, so swapping in Postgres/SQLAlchemy later is a contained change,
  and a one-click export to PostgreSQL already exists for analytics in pgAdmin.
- **Two stores, not one.** Marketing/analytics (`data.db`) and crew operations
  (`schedule.db`) answer different questions and change at different speeds.
  The business deliberately does *not* record forming dates in its books —
  so that data lives only on the ops board. The separation encodes a real
  business rule, not a technical preference.
- **A React island, not an SPA.** Server-rendered pages are the right tool for
  form-heavy CRUD; the map is the one piece that earns client-side interactivity.
  The island builds with Vite to a committed bundle (`static/dist/`), so the
  server runs with **no Node at all**.
- **Migrations built in.** Schema changes are additive `ALTER TABLE`s applied on
  connect — an existing installation upgrades itself on the next run.

## Engineering practices

- **CI on every push** — ruff (lint + format), mypy, pytest, and a Node job
  that type-checks and builds the front-end (`.github/workflows/ci.yml`).
- **99 automated tests, ~83% coverage** (enforced in CI) across the
  field-mapping engine, webhook, login/CSRF security, both data stores, the
  scheduling state machine, the quote→job→board→map cascade, marketing reports,
  geocoding, and the map API — mocked where appropriate, real SQLite where it
  matters. Several are regression tests pinned to specific bugs.
- **Security:** hashed passwords (pbkdf2, `hash_password.py` for prod), CSRF
  tokens on every form, login rate-limiting, parameterized SQL throughout,
  HTTPS-only/HttpOnly/SameSite session cookies, a Content-Security-Policy and
  security headers on every response, and secrets only in the environment.
  Details in the [operations manual](docs/OPERATIONS.md#security-model).
- **Browser-checked:** key flows (login → dashboard → board → map, printing,
  drag-to-schedule) were checked in headless Chromium during development, and
  the screenshots in this README are captured from those runs. These checks are
  run by hand, not part of CI.

## Quick start

```bash
git clone https://github.com/DMota18/concrete-job-tracker-demo.git
cd concrete-job-tracker-demo
python3 -m venv .venv && . .venv/bin/activate     # Windows: see docs/OPERATIONS.md
pip install -r requirements.txt
python seed_demo.py     # optional: fictional demo data so it looks alive
python app.py           # → http://127.0.0.1:8000  (login: admin / admin)
```

No database server, no API keys, no Node — it just runs. Deploying to a real
server is one command: `sudo bash deploy/setup.sh`
([details](docs/OPERATIONS.md#deploying-to-a-server)).

## Project structure

```
app.py                 Flask app: auth, webhook, admin UI, board, map API
db.py                  analytics store (SQLite) + CSV/PostgreSQL exports
schedule_db.py         operations store: board lanes, calendar, state machine
mappings.py            form-field fuzzy matching + normalization maps
geocode.py             best-effort address → lat/lng (OpenStreetMap)
geocode_missing.py     one-time catch-up: pin older leads that have no map location
notify.py              optional new-lead email
config.py              env-based configuration (.env supported)
seed_demo.py           fictional demo dataset (guarded against real data)
hash_password.py       generate APP_PASSWORD_HASH for production
frontend/              React 18 + TypeScript + Vite map island (Leaflet)
static/dist/           built map bundle (committed — no Node on the server)
templates/             server-rendered UI
backup.py              automated SQLite snapshots (startup + systemd timer)
deploy/setup.sh        one-command Ubuntu deploy (systemd + nginx)
docs/                  operations manual + Lightsail deploy guide + screenshots
test_*.py              99 tests: mapping, auth, stores, board, map, reports…
```

## Design decisions

Short rationale for the choices a reviewer is likely to ask about:

- **Two SQLite stores, not one.** `data.db` is the analytics pipeline
  (leads → quotes → jobs); `schedule.db` is the operations board. They're kept
  separate because the board is a volatile, crew-facing work-in-progress view,
  while the analytics data is the durable record that exports to PostgreSQL. The
  app orchestrates the sync between them (accepting a quote creates a job and a
  board card; marking a card poured writes the pour date back to the job).
- **SQLite, not Postgres, for the app itself.** One contractor, one office —
  a database server would be operational overhead with no benefit. The app still
  speaks the client's PostgreSQL schema and exports to it on demand, so the
  analytics can live in Postgres without the app depending on a server.
- **Hybrid Flask + a React island.** The whole UI is server-rendered Flask
  except the one piece that genuinely needs rich client interactivity — the
  Leaflet map — which is a self-contained React/TS island built to a committed
  bundle. The server needs no Node; the client gets a real map.
- **One shared login.** A single office account is what the business actually
  wants; per-user accounts would add auth complexity no one asked for. It's a
  deliberate scope choice, documented, not an oversight.
- **Additive migrations on connect.** Schema changes are idempotent
  `ALTER TABLE`s applied when a connection opens, so an existing install upgrades
  itself with no migration tool to run — right-sized for a single-file database.

## Roadmap

- **Revenue by month** — the lead-source report exists; a monthly revenue view is next
- **Duplicate guards on manual entry** — the automatic quote → job → board flow
  never duplicates, but the older manual "add job" / "add to schedule" buttons
  don't check yet
- **Touch drag-and-drop** — tablet-friendly board scheduling
- **SQLAlchemy dual-database** — deliberately deferred; see the SQLite
  rationale above for why file-based storage is the right current fit

---

Built by [Dylan Mota](https://github.com/DMota18) for New England Stamped
Concrete Corp. — and in production use there.

© 2026 Dylan Mota. All rights reserved. This code is published for viewing as a
portfolio piece; it is not licensed for copying, modification or reuse.
