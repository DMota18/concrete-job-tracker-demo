# Operations manual

The day-to-day reference for running Concrete Tracker. For the project
overview, architecture, and quick start, see the [README](../README.md).

## Contents

- [Running locally](#running-locally)
- [Deploying to a server](#deploying-to-a-server)
- [Wiring up the website form (Formspree)](#wiring-up-the-website-form-formspree)
- [How form fields map to the database](#how-form-fields-map-to-the-database)
- [The build board](#the-build-board)
- [Data model](#data-model)
- [Exports and backups](#exports-and-backups)
- [Security model](#security-model)

---

## Running locally

> **gunicorn is Linux-only** — it's for the server. Locally use Flask's built-in
> server (`python app.py`) on Windows, macOS, and Linux alike.

**Windows (PowerShell)** — one line at a time (PowerShell doesn't accept `&&`):

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1        # if blocked: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
pip install -r requirements-dev.txt
copy .env.example .env
python -m pytest -q               # test suite (no external services needed)
python app.py                     # http://127.0.0.1:8000
```

**macOS / Linux:**

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
python -m pytest -q
python app.py
```

With nothing configured the login defaults to **`admin` / `admin`** (with a
loud warning — set `APP_USERNAME`/`APP_PASSWORD` in `.env`). The app creates
its two data files on first run: `data.db` (leads/quotes/jobs/specs) and
`schedule.db` (the build calendar).

Want it to look alive immediately? `python seed_demo.py` fills it with
fictional demo data (it refuses to run if real data exists).

Simulate a website submission:

```bash
curl -X POST http://127.0.0.1:8000/submit -H 'Content-Type: application/json' \
  -d '{"First Name":"Ana","Last Name":"Reyes","Phone":"555-1000",
       "Project Type":"Driveway","Referral Source":"Google",
       "Project Address":"5 Elm St"}'
# -> {"id": 1, "status": "ok", "warnings": []}
```

### Rebuilding the map front-end

The React/TypeScript map island lives in `frontend/` and its built bundle is
committed to `static/dist/`, so the server never needs Node. After editing the
island:

```bash
cd frontend && npm install && npm run build   # emits static/dist/map.{js,css}
```

---

## Deploying to a server

**Full step-by-step for AWS Lightsail (instance, static IP, cloning the code,
HTTPS, snapshots): [DEPLOY-LIGHTSAIL.md](DEPLOY-LIGHTSAIL.md).** The short
version, on a fresh Ubuntu box (1 GB instance is plenty):

```bash
git clone https://github.com/DMota18/concrete-job-tracker-demo.git
cd concrete-job-tracker-demo
sudo bash deploy/setup.sh          # add --demo to seed fictional demo data
```

The script installs Python + nginx, creates the venv, asks you for the shared
login, generates `APP_SECRET_KEY` and `WEBHOOK_SECRET`, installs a systemd
service (`concrete-tracker`) and an nginx site, and starts everything. It's
idempotent and safe to re-run on a new server or after `requirements.txt`
changes. For routine code updates, just `git pull` and
`sudo systemctl restart concrete-tracker` (see
[Updating the app later](DEPLOY-LIGHTSAIL.md#updating-the-app-later)).

Afterwards:

- Open the security group for ports 80/443 (and 22 for SSH) only.
- **HTTPS:** point a domain at the server, then
  `sudo apt install -y certbot python3-certbot-nginx && sudo certbot --nginx -d your-domain.com`.
- **Logs:** `journalctl -u concrete-tracker -f`
- **Health check:** `curl http://your-server/health?db=1` → `{"db":"ok","status":"ok"}`

### Hosting cost reference

| Option | Cost | Notes |
| ------ | ---- | ----- |
| EC2 free tier (`t3.micro`) | $0 for 12 months, then ~$8/mo | If your account still has free tier |
| AWS Lightsail ($5 plan) | $5/mo flat | Simplest AWS option — recommended |
| Hetzner / DigitalOcean | ~$4–6/mo | Cheaper, separate account |

---

## Wiring up the website form (Formspree)

In your Formspree form: **Settings → Integrations → Webhooks** and set the URL to

```
https://your-domain.com/submit
```

Add a header `X-Webhook-Secret: <your WEBHOOK_SECRET>` (it's in the server's
`.env`) so only Formspree can post leads. If your plan can't send headers, use
`https://your-domain.com/submit?token=<secret>` instead.

> No Formspree? Point your website form's `action` straight at `/submit` — the
> endpoint accepts plain form-encoded posts too.

---

## How form fields map to the database

| Form field (any of these names)                          | Column        |
| -------------------------------------------------------- | ------------- |
| `First Name` + `Last Name`, or `Name`                    | `name`        |
| `Phone`, `Mobile`, `Tel`                                 | `phone`       |
| `Project Address`, `Address`, `Location`                 | `address`     |
| `Project Type`, `Service`, `Job Type`                    | `job_type`    |
| `Concrete Type`, `Finish`                                | `concrete_type` |
| `Referral Source`, `How did you hear about us`, `Source` | `source_id`\* |

\* Source text resolves to a `sources` id via `SOURCE_MAP` in `mappings.py`
(google=1 … placemat=9). Unrecognized sources are stored as `NULL` and logged —
never guessed. Unrecognized job types become `other`; `concrete_type` maps to
`stamped` / `plain` / `not specified`. Matching is case/spacing/punctuation-
insensitive, so form fields don't need renaming; extend the alias maps in
`mappings.py` for new wordings.

New leads with an address are geocoded (OpenStreetMap Nominatim, best-effort)
so they appear on the work map, whether they arrive from the website form or are
typed in. When the form sends city and ZIP as separate fields, they're added to
the lookup. A geocoding failure never blocks the save; editing a lead that has no
pin retries the lookup.

To pin older leads that were saved without a map location (website leads from
before December 2026 were never geocoded), run once from the app folder:

```bash
.venv/bin/python geocode_missing.py    # skips leads already pinned; safe to re-run
```

---

## The build board

`/schedule` is the crew's drag-to-schedule board: three lanes plus a week
calendar.

```
Ready to form  --drag card onto a day-->  (forms scheduled)
               --"Forms finished →"----->  Ready to pour
Ready to pour  --drag onto a day + time->  (pour scheduled; a popover asks the time)
               --"Poured →"------------->  Poured
Poured         --"Completed ✓"---------->  leaves the board
```

- **Ready to form fills itself:** creating a job (signed contract) on the
  analytics side auto-adds a card, deduped by `ref_job_id`. Cards can also be
  added manually.
- **Drag** cards onto calendar days; pour drops prompt for a time. The calendar
  shows 🔨 forming and 🧱 pour events; navigate weeks with prev/next.
- Lane buttons (**Forms finished / Poured / Completed**) are the crew confirming
  each step happened; **undo** links revert misclicks.

### How job dates map to pour / seal

The business doesn't track a "formed" date in its records — forming lives only
on the ops board:

| Real-world step | Analytics (`data.db`) | Scheduling (`schedule.db`) |
| --------------- | --------------------- | -------------------------- |
| Formed          | *(not tracked)*       | `form_day` + `formed_done` |
| Poured          | `jobs.start_date`     | `pour_day` + `pour_time`   |
| Sealed / done   | `jobs.completion_date`| `completed_date`           |

`jobs.month` auto-derives from the pour date (fallback: contract date). Sealing
detail (coats, primer, xylene) lives in `job_specs`.

---

## Data model

Two intentionally separate SQLite stores:

- **`data.db` — marketing/analytics:** the business record.
- **`schedule.db` — operations:** the crew's calendar. Nothing here is written
  back to the analytics store.

| Table       | Columns                                                                                     |
| ----------- | ------------------------------------------------------------------------------------------- |
| `leads`     | name, phone, address, job_type, concrete_type, addons, source_id, status, created_at, latitude, longitude |
| `quotes`    | lead_id, quote_amount, sent_date, accepted, accepted_date, notes                             |
| `jobs`      | lead_id, quote_id, contract_date, start_date, completion_date, final_revenue, month, notes   |
| `job_specs` | job_id, square_footage, water_in_pool, concrete_company, admixture_type, admixture_amount, sealer_coats, penetration_primer, xylene_used, notes |

Lead status flows `new → quote_sent → won` automatically as quotes are sent and
accepted (`lost` is set by hand). Schema changes ship as in-place migrations —
an existing data file upgrades itself on the next run.

---

## Exports and backups

- **Automated snapshots.** The app keeps timestamped copies of `data.db` and
  `schedule.db` in `backups/` (e.g. `data-20260828-023000.db`). Snapshots are
  taken three ways: on server startup (at most once a day), from the
  dashboard's **"Back up now"** button, and by a daily systemd timer that runs
  `python -m backup` (installed by `deploy/setup.sh`). Copies use SQLite's
  online backup API, so they're consistent even while the app is writing. The
  newest `BACKUP_KEEP` snapshots per file are kept (default 30 ≈ a month);
  older ones are pruned. Tune with `BACKUP_DIR`, `BACKUP_KEEP`, and
  `BACKUP_ON_STARTUP` in `.env`.
- **Restore = copy a snapshot back.** Stop the service, copy the chosen
  `backups/data-*.db` over `data.db` (and/or the schedule file), start again.
- **Off-machine copies still matter.** The snapshots live on the same disk as
  the originals, so `scp` the `backups/` folder off the server periodically for
  a real disaster-recovery copy.
- **CSV:** dashboard → `leads.csv` / `jobs.csv`.
- **PostgreSQL:** dashboard → **"to PostgreSQL (.sql)"** generates ready-to-run
  `INSERT` statements (ids preserved so foreign keys line up) matching
  `schema_reference.sql`. Create the tables from that file in pgAdmin's Query
  Tool, then run the export.

---

## Security model

- **One shared login** protects every page; sessions are signed cookies
  (`APP_SECRET_KEY`). Passwords are verified against a werkzeug hash — set
  `APP_PASSWORD_HASH` (generate with `python hash_password.py`) so no plaintext
  password is stored on the server.
- **CSRF tokens** on every form POST (Flask-WTF); the `/submit` webhook is
  exempt because it authenticates with `WEBHOOK_SECRET` instead.
- **Login rate-limiting** (10/min per IP) blunts brute-force attempts.
- **Hardened session cookie** — `HttpOnly`, `SameSite=Lax`, and `Secure`
  (HTTPS-only) in production. For local `http://` development, set
  `SESSION_COOKIE_SECURE=0` or the login cookie won't come back.
- **Security headers on every response** — a Content-Security-Policy (allowing
  the app's own scripts/styles and OpenStreetMap tiles), `X-Frame-Options: DENY`,
  `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`, and
  HSTS when served over HTTPS.
- All SQL is **parameterized** — no string-built queries.
- Secrets live in `.env` / the systemd unit, never in code; `.env` is
  gitignored and `chmod 600`.
- Email notification failures are logged and swallowed — a mail hiccup never
  loses a lead.
- Run behind **HTTPS** in production (certbot) since the login travels over the
  network.
