"""Flask app: automated lead intake (webhook) + an internal admin UI that
fills your four-table pipeline (leads -> quotes -> jobs -> job_specs) with
dropdowns instead of hand-written SQL.

Run locally:   python app.py   (http://127.0.0.1:8000; allows login over plain http)
Run in prod:   gunicorn -w 2 -b 127.0.0.1:8000 wsgi:app
"""

from __future__ import annotations

import csv
import hmac
import io
import logging
import re
from datetime import date, datetime
from pathlib import Path

from flask import (
    Flask,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf import CSRFProtect
from werkzeug.security import check_password_hash, generate_password_hash

import backup
import db
import mappings
import schedule_db
from config import Config
from geocode import geocode
from mappings import parse_lead
from notify import send_new_lead_email

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("concrete-intake")

app = Flask(__name__)
app.secret_key = Config.SECRET_KEY

# Session-cookie hardening: HTTPS-only (in production), not readable by JS, and
# not sent on cross-site requests.
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=Config.SESSION_COOKIE_SECURE,
)


@app.after_request
def _security_headers(resp):
    """Baseline security headers on every response. The CSP allows the inline
    scripts/styles the templates use and the OpenStreetMap tiles the map needs;
    tightening it to per-request nonces is future work."""
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    # strict-origin-when-cross-origin (not same-origin): OpenStreetMap's tile
    # servers require requests to identify the referring site and 403 anonymous
    # traffic — origin-only cross-site referrers keep the map working without
    # leaking paths.
    resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    resp.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    resp.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "img-src 'self' data: https://tile.openstreetmap.org https://*.tile.openstreetmap.org; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'",
    )
    if Config.SESSION_COOKIE_SECURE:
        resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp


@app.context_processor
def _branding() -> dict:
    """Company branding. Drop the logo at static/img/logo.png and every page
    (header, favicon, login) picks it up — no code change needed."""
    logo = Path(app.static_folder or "static") / "img" / "logo.png"
    return {
        "has_logo": logo.exists(),
        "demo_mode": Config.DEMO_MODE,
        "company": {
            "name": Config.COMPANY_NAME,
            "location": Config.COMPANY_LOCATION,
            "phone": Config.COMPANY_PHONE,
            "email": Config.COMPANY_EMAIL,
        },
    }


# CSRF protection on every form POST (the webhook is exempted below).
csrf = CSRFProtect(app)
# Rate limiter — used to slow down login brute-forcing. In-memory storage is
# fine for a single-instance deployment; set RATELIMIT_STORAGE_URI to redis://…
# if you ever run multiple workers/servers.
limiter = Limiter(
    get_remote_address,
    app=app,
    default_limits=[],
    storage_uri=Config.RATELIMIT_STORAGE_URI,
)

# Passwords are always verified against a hash (werkzeug pbkdf2), never a
# plaintext comparison. Production sets APP_PASSWORD_HASH; otherwise APP_PASSWORD
# is hashed in memory (cached per value) at first use.
_pw_hash_cache: dict[str, str] = {}


def _password_ok(candidate: str) -> bool:
    if Config.APP_PASSWORD_HASH:
        return check_password_hash(Config.APP_PASSWORD_HASH, candidate)
    stored = _pw_hash_cache.get(Config.APP_PASSWORD)
    if stored is None:
        stored = generate_password_hash(Config.APP_PASSWORD)
        _pw_hash_cache[Config.APP_PASSWORD] = stored
    return check_password_hash(stored, candidate)


if Config.USING_DEFAULT_PASSWORD:
    log.warning(
        "APP_PASSWORD is not set — login is admin/admin. "
        "Set APP_USERNAME and APP_PASSWORD before putting this online."
    )


def run_startup_backup() -> None:
    """Snapshot the SQLite files when the server boots, at most once a day.

    Called from the server entry points (wsgi.py, and `python app.py`), never
    at import — so importing the app (e.g. in tests) has no side effects. The
    daily guard means multiple gunicorn workers don't each write a redundant
    copy, and a machine that's only used occasionally still gets backed up the
    first time it's opened each day. A backup failure never stops the app."""
    if not Config.BACKUP_ON_STARTUP:
        return
    try:
        made = backup.backup_if_stale()
        if made:
            log.info("Startup backup wrote %d snapshot(s) to %s/", len(made), backup.backup_dir())
    except Exception:  # noqa: BLE001
        log.warning("Startup backup failed (continuing without it)", exc_info=True)


# ============================== Login gate ==================================
# The whole app requires a single shared login, EXCEPT: the login pages, the
# health check, and the /submit webhook (which authenticates via its own
# WEBHOOK_SECRET so Formspree can post without a session).
_PUBLIC_ENDPOINTS = {"login", "login_post", "logout", "health", "submit", "static"}


@app.before_request
def _require_login():
    if request.endpoint in _PUBLIC_ENDPOINTS or request.endpoint is None:
        return
    if not session.get("user"):
        return redirect(url_for("login", next=request.path))


@app.get("/login")
def login():
    return render_template("login.html", default_pw=Config.USING_DEFAULT_PASSWORD)


@app.post("/login")
@limiter.limit("10 per minute")
def login_post():
    u = request.form.get("username", "")
    p = request.form.get("password", "")
    ok = hmac.compare_digest(u, Config.APP_USERNAME) and _password_ok(p)
    if ok:
        session["user"] = u
        dest = request.args.get("next")
        return redirect(dest if dest and dest.startswith("/") else url_for("index"))
    flash("Incorrect username or password.")
    return render_template("login.html", default_pw=Config.USING_DEFAULT_PASSWORD), 401


@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ============================ Webhook (automated) ===========================
def _authorized(req) -> bool:
    if not Config.WEBHOOK_SECRET:
        return True
    presented = req.headers.get("X-Webhook-Secret") or req.args.get("token") or ""
    return hmac.compare_digest(presented, Config.WEBHOOK_SECRET)


def _payload(req) -> dict:
    data = req.get_json(silent=True)
    if isinstance(data, dict):
        inner = data.get("data")
        return inner if isinstance(inner, dict) else data
    return req.form.to_dict()


@app.get("/health")
def health():
    body = {"status": "ok"}
    if request.args.get("db") == "1":
        try:
            db.ping()
            body["db"] = "ok"
        except Exception as e:  # noqa: BLE001
            body["db"] = f"error: {e}"
            return jsonify(body), 503
    return jsonify(body)


@app.post("/submit")
@csrf.exempt  # external webhook: authenticated by WEBHOOK_SECRET, not a session
def submit():
    if not _authorized(request):
        return jsonify({"status": "unauthorized"}), 401
    payload = _payload(request)
    if not payload:
        return jsonify({"status": "error", "message": "empty submission"}), 400

    lead = parse_lead(payload)
    if lead["_warnings"]:
        log.warning("submission warnings: %s", "; ".join(lead["_warnings"]))
    try:
        lead_id = db.insert_lead(lead)
    except Exception as e:  # noqa: BLE001
        log.exception("failed to insert lead")
        return jsonify({"status": "error", "message": str(e)}), 500

    log.info("inserted lead #%s (%s)", lead_id, lead.get("name"))
    _geocode_lead(lead_id, lead)
    send_new_lead_email(lead, lead_id)
    return jsonify({"status": "ok", "id": lead_id, "warnings": lead["_warnings"]}), 201


# ================================ Admin UI ==================================
def _enums():
    return {
        "job_types": mappings.JOB_TYPES,
        "concrete_types": mappings.CONCRETE_TYPES,
        "statuses": mappings.LEAD_STATUSES,
        "water_in_pool": mappings.WATER_IN_POOL,
        "admixtures": mappings.ADMIXTURE_TYPES,
        "months": mappings.MONTHS,
        "sources": mappings.SOURCES,  # [(id, name)]
    }


def _f(name, default=None):
    v = request.form.get(name, default)
    return v if (v is None or v != "") else None


def _bool(name):
    return request.form.get(name) == "true"


def _clean_amount(value):
    """Coerce a money-ish value to a float. People type '$4,500' or '4,500.00';
    SQLite's REAL column silently stores those as TEXT, which then crashes the
    '%.2f' formatting on the page. Strip the punctuation and store a real number
    (or None if there's nothing usable), so amounts stay numeric everywhere."""
    if value is None:
        return None
    cleaned = str(value).replace("$", "").replace(",", "").strip()
    if cleaned == "":
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _money(name):
    """Read a money field from the form and return it as a clean float/None."""
    return _clean_amount(_f(name))


@app.template_filter("money")
def money_filter(value) -> str:
    """Format any amount for display without ever crashing — including legacy
    rows already stored as text like '4,500'. Falls back to 0.00."""
    amount = _clean_amount(value)
    return f"{amount:.2f}" if amount is not None else "0.00"


@app.get("/")
def index():
    q = (request.args.get("q") or "").strip()
    try:
        counts = db.pipeline_counts()
        leads = db.search_leads(q) if q else db.list_leads(limit=50)
    except Exception as e:  # noqa: BLE001
        return render_template("setup.html", message=str(e)), 503
    return render_template(
        "index.html", counts=counts, leads=leads, q=q, last_backup=backup.latest_backup_time()
    )


@app.post("/backup")
def backup_now():
    """Manual 'Back up now' from the dashboard — a snapshot before risky edits."""
    try:
        made = backup.backup_all()
    except Exception as e:  # noqa: BLE001
        flash(f"Backup failed: {e}")
        return redirect(url_for("index"))
    if made:
        flash(f"Backed up {len(made)} database file(s) to {backup.backup_dir()}/.")
    else:
        flash("Nothing to back up yet — no database files exist.")
    return redirect(url_for("index"))


@app.get("/reports")
def reports():
    """Marketing view: where leads come from, what converts, what pays."""
    try:
        summary = db.marketing_summary()
        sources = db.source_performance()
    except Exception as e:  # noqa: BLE001
        return render_template("setup.html", message=str(e)), 503
    top_revenue = max((s["revenue"] for s in sources), default=0) or 1
    return render_template(
        "reports.html", summary=summary, sources=sources, top_revenue=top_revenue
    )


@app.get("/export/<kind>.csv")
def export_csv(kind: str):
    try:
        rows = db.export_rows(kind)
    except ValueError:
        abort(404)
    buf = io.StringIO()
    if rows:
        writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={kind}.csv"},
    )


@app.get("/export/postgres.sql")
def export_postgres_sql():
    body = db.dump_postgres_sql()
    return Response(
        body,
        mimetype="application/sql",
        headers={"Content-Disposition": "attachment; filename=concrete_export.sql"},
    )


# ============================== Jobs map ====================================
@app.get("/map")
def jobs_map():
    return render_template("map.html")


def _pin_phase(job_type: str | None, board_stage: str | None) -> str:
    """Colour bucket for a map pin. Reseals are their own category; otherwise
    the pin follows the build stage. (Leads/quotes have no job, so they're never
    on the map; completed jobs are filtered out before this is called.)"""
    if (job_type or "").strip().lower() == "reseal":
        return "reseal"
    if board_stage == "ready_to_pour":  # formed, waiting to pour
        return "ready_to_pour"
    if board_stage == "poured":  # poured, waiting to complete
        return "poured"
    return "ready_to_form"  # accepted/signed, not formed yet (or no board card)


@app.get("/api/job-locations")
def api_job_locations():
    """Pins consumed by the React map island, each tagged with a build phase
    so the map can colour by where the job is (reseals get their own colour)."""
    stages = schedule_db.job_stages()  # {job_id: board stage}
    pins = []
    for p in db.job_locations():
        stage = stages.get(p["job_id"])
        if stage == "completed":
            continue  # finished work leaves the map, as it leaves the board
        p["phase"] = _pin_phase(p.get("job_type"), stage)
        pins.append(p)
    return jsonify(pins)


@app.get("/leads/new")
def lead_new():
    return render_template("lead_new.html", today=date.today().isoformat(), **_enums())


# Two-letter tokens (typed in caps) and full names that count as "a state was
# specified" in a typed-out address.
_STATE_ABBRS = {
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
    "DC",
}
_STATE_NAMES = {
    "alabama",
    "alaska",
    "arizona",
    "arkansas",
    "california",
    "colorado",
    "connecticut",
    "delaware",
    "florida",
    "georgia",
    "hawaii",
    "idaho",
    "illinois",
    "indiana",
    "iowa",
    "kansas",
    "kentucky",
    "louisiana",
    "maine",
    "maryland",
    "massachusetts",
    "michigan",
    "minnesota",
    "mississippi",
    "missouri",
    "montana",
    "nebraska",
    "nevada",
    "ohio",
    "oklahoma",
    "oregon",
    "pennsylvania",
    "tennessee",
    "texas",
    "utah",
    "vermont",
    "virginia",
    "washington",
    "wisconsin",
    "wyoming",
}  # (two-word states are caught by their distinctive second word: york, hampshire, …)
_STATE_NAMES |= {"york", "hampshire", "jersey", "mexico", "carolina", "dakota", "island"}


def _geo_query(address) -> str | None:
    """The string sent to the geocoder. The address is stored exactly as typed;
    for geocoding, if no state is mentioned we assume Massachusetts — the
    business is Central-MA, and the default turns '18 Oak Lane Worcester' into
    a correct pin instead of a coin flip."""
    if not address:
        return None
    tokens = re.findall(r"[A-Za-z]+", address)
    has_state = any(t in _STATE_ABBRS for t in tokens) or any(
        t.lower() in _STATE_NAMES for t in tokens
    )
    return address if has_state else f"{address}, MA"


def _geo_address(lead: dict) -> str | None:
    """Street line plus city and ZIP when they were sent as separate fields
    (the website form does) and aren't already part of the typed address."""
    address = (lead.get("address") or "").strip()
    if not address:
        return None
    parts = [address]
    for extra in (lead.get("city"), lead.get("zip")):
        extra = str(extra).strip() if extra else ""
        if extra and extra.lower() not in address.lower():
            parts.append(extra)
    return ", ".join(parts)


def _geocode_lead(lead_id: int, lead: dict) -> None:
    """Pin a lead on the jobs map. Best-effort: a failed lookup leaves it
    unpinned and is logged, but never turns a saved lead into an error (for
    the webhook, an error reply would make the form service retry and
    duplicate the lead). MA assumed when the address names no state."""
    query = _geo_query(_geo_address(lead))
    if not query:
        return
    try:
        coords = geocode(query)
        if coords:
            db.set_lead_location(lead_id, coords[0], coords[1])
    except Exception:  # noqa: BLE001 - the map pin must never block a saved lead
        log.exception("could not save map location for lead %s", lead_id)


@app.post("/leads")
def lead_create():
    lead = {
        "name": _f("name"),
        "phone": _f("phone"),
        "email": _f("email"),
        "address": _f("address"),
        "job_type": _f("job_type") or "other",
        "concrete_type": _f("concrete_type") or "not specified",
        "source_id": _f("source_id"),
        "status": _f("status") or "new",
        "created_at": _f("created_at") or date.today().isoformat(),
        "work_request": _f("work_request"),
        "notes": _f("notes"),
    }
    lead_id = db.insert_lead(lead)
    _geocode_lead(lead_id, lead)
    flash(f"Lead #{lead_id} saved.")
    return redirect(url_for("lead_detail", lead_id=lead_id))


# ---- Reseal quick-intake ---------------------------------------------------
@app.get("/reseal")
def reseal_new():
    # Optionally pre-fill from a past customer (the "Reseals due" call list),
    # so a follow-up reseal is one click. A resurfaced customer defaults to the
    # "repeat" source.
    prefill = {}
    from_id = request.args.get("from")
    if from_id and from_id.isdigit():
        old = db.get_lead(int(from_id))
        if old:
            prefill = {
                "name": old.get("name"),
                "phone": old.get("phone"),
                "address": old.get("address"),
                "source_id": 6,  # repeat
            }
    return render_template(
        "reseal.html", today=date.today().isoformat(), prefill=prefill, **_enums()
    )


@app.get("/reseals-due")
def reseals_due():
    """Call list: customers whose most-recent seal is due for a reseal."""
    try:
        months = int(request.args.get("months", 24))
    except (TypeError, ValueError):
        months = 24
    months = max(6, min(months, 60))
    candidates = db.reseal_candidates(months)
    return render_template("reseal_due.html", candidates=candidates, months=months)


@app.post("/reseal")
def reseal_create():
    # A reseal is a lead pre-typed as "reseal". Square footage and the existing
    # finish matter for quoting up front, so we capture them into notes (the
    # leads table has no dedicated column for them).
    sqft = _f("square_footage")
    existing = _f("existing_finish")
    note_bits = []
    if sqft:
        note_bits.append(f"~{sqft} sq ft")
    if existing:
        note_bits.append(f"existing: {existing}")
    if _f("notes"):
        note_bits.append(_f("notes"))
    lead = {
        "name": _f("name"),
        "phone": _f("phone"),
        "address": _f("address"),
        "job_type": "reseal",
        "concrete_type": _f("concrete_type") or "not specified",
        "source_id": _f("source_id"),
        "status": "new",
        "created_at": date.today().isoformat(),
        "notes": " · ".join(note_bits) or None,
    }
    lead_id = db.insert_lead(lead)
    _geocode_lead(lead_id, lead)
    flash(f"Reseal lead #{lead_id} saved.")
    return redirect(url_for("lead_detail", lead_id=lead_id))


# ---- Lead edit / delete ----------------------------------------------------
@app.get("/leads/<int:lead_id>/edit")
def lead_edit(lead_id: int):
    lead = db.get_lead(lead_id)
    if not lead:
        abort(404)
    return render_template("lead_edit.html", lead=lead, **_enums())


@app.get("/leads/<int:lead_id>/print")
def lead_print(lead_id: int):
    """A print-ready customer intake sheet for one lead (browser Print / PDF)."""
    lead = db.get_lead(lead_id)
    if not lead:
        abort(404)
    # One "number" field, one "address" line — combine what we store.
    number = " · ".join(p for p in (lead.get("phone"), lead.get("mobile")) if p)
    address = ", ".join(p for p in (lead.get("address"), lead.get("city"), lead.get("zip")) if p)
    return render_template("print_intake.html", lead=lead, number=number, address=address)


@app.post("/leads/<int:lead_id>/edit")
def lead_update(lead_id: int):
    before = db.get_lead(lead_id)
    if not before:
        abort(404)
    data = {
        "name": _f("name"),
        "phone": _f("phone"),
        "email": _f("email"),
        "address": _f("address"),
        "job_type": _f("job_type") or "other",
        "concrete_type": _f("concrete_type") or "not specified",
        "source_id": _f("source_id"),
        "status": _f("status") or "new",
        "created_at": _f("created_at") or before["created_at"],
        "work_request": _f("work_request"),
        "notes": _f("notes"),
    }
    db.update_lead(lead_id, data)
    # Re-pin if the address changed, or if this lead never got a pin (city/ZIP
    # aren't editable, so the saved ones are kept for the lookup).
    if data["address"] != before.get("address") or before.get("latitude") is None:
        _geocode_lead(lead_id, {**before, **data})
    flash(f"Lead #{lead_id} updated.")
    return redirect(url_for("lead_detail", lead_id=lead_id))


@app.post("/leads/<int:lead_id>/delete")
def lead_delete(lead_id: int):
    job_ids = db.delete_lead(lead_id)
    for jid in job_ids:
        schedule_db.delete_by_ref_job(jid)
    flash(f"Lead #{lead_id} and its quotes/jobs were deleted.")
    return redirect(url_for("index"))


# ---- Quote / job / spec edit + delete --------------------------------------
def _back(lead_id_field: str = "lead_id"):
    lead_id = request.form.get(lead_id_field)
    if lead_id and lead_id.isdigit():
        return redirect(url_for("lead_detail", lead_id=int(lead_id)))
    return redirect(url_for("index"))


@app.post("/quotes/<int:quote_id>/edit")
def quote_update(quote_id: int):
    accepted = _bool("accepted")
    db.update_quote(
        quote_id,
        {
            "quote_amount": _money("quote_amount"),
            "sent_date": _f("sent_date"),
            "accepted": accepted,
            "accepted_date": (_f("accepted_date") or date.today().isoformat())
            if accepted
            else None,
            "notes": _f("notes"),
        },
    )
    msg = f"Quote #{quote_id} updated."
    if accepted:
        existing = db.get_quote(quote_id)
        if existing:
            db.set_lead_status(existing["lead_id"], "won")
            jid = _promote_accepted_quote(existing["lead_id"], quote_id)
            if jid:
                msg += f" Job #{jid} added to Ready to form."
    flash(msg)
    return _back()


@app.post("/quotes/<int:quote_id>/delete")
def quote_delete(quote_id: int):
    db.delete_quote(quote_id)
    flash(f"Quote #{quote_id} deleted.")
    return _back()


@app.post("/jobs/<int:job_id>/edit")
def job_update(job_id: int):
    start = _f("start_date")
    db.update_job(
        job_id,
        {
            "quote_id": _f("quote_id"),
            "contract_date": _f("contract_date"),
            "start_date": start,
            "completion_date": _f("completion_date"),
            "final_revenue": _money("final_revenue"),
            "month": _f("month") or _month_from(start or _f("contract_date")),
            "notes": _f("notes"),
        },
    )
    flash(f"Job #{job_id} updated.")
    return _back()


@app.post("/jobs/<int:job_id>/delete")
def job_delete(job_id: int):
    db.delete_job(job_id)
    schedule_db.delete_by_ref_job(job_id)
    flash(f"Job #{job_id} deleted (and removed from the board).")
    return _back()


@app.post("/specs/<int:spec_id>/delete")
def spec_delete(spec_id: int):
    db.delete_job_specs(spec_id)
    flash(f"Job specs #{spec_id} deleted.")
    return _back()


@app.get("/leads/<int:lead_id>")
def lead_detail(lead_id: int):
    lead = db.get_lead(lead_id)
    if not lead:
        abort(404)
    quotes = db.quotes_for_lead(lead_id)
    jobs = db.jobs_for_lead(lead_id)
    specs = {j["id"]: db.specs_for_job(j["id"]) for j in jobs}
    return render_template(
        "lead_detail.html",
        lead=lead,
        quotes=quotes,
        jobs=jobs,
        specs=specs,
        today=date.today().isoformat(),
        **_enums(),
    )


def _add_job_to_board(jid: int, lead: dict | None) -> None:
    """A signed job appears in the ops board's "Ready to form" lane (a separate
    SQLite store; deduped by ref_job_id). A board error never blocks the save."""
    try:
        if not schedule_db.exists_for_job(jid):
            schedule_db.add_scheduled_job(
                {
                    "customer": lead.get("name") if lead else None,
                    "address": lead.get("address") if lead else None,
                    "job_type": lead.get("job_type") if lead else None,
                    "ref_job_id": jid,
                }
            )
    except Exception:  # noqa: BLE001 - scheduling must never block the job save
        log.exception("could not auto-add job %s to schedule", jid)


def _promote_accepted_quote(lead_id: int, quote_id: int) -> int | None:
    """Accepting a quote is signing the work: create the job once (revenue
    pre-filled from the quote, dates left for the office) and drop it on the
    build board. Returns the new job id, or None if a job already existed."""
    if db.job_for_quote(quote_id):
        return None  # already turned into a job — don't duplicate
    quote = db.get_quote(quote_id) or {}
    contract = quote.get("accepted_date") or date.today().isoformat()
    jid = db.insert_job(
        {
            "lead_id": lead_id,
            "quote_id": quote_id,
            "contract_date": contract,
            "final_revenue": quote.get("quote_amount"),
            "month": _month_from(contract),
        }
    )
    _add_job_to_board(jid, db.get_lead(lead_id))
    return jid


@app.post("/leads/<int:lead_id>/quotes")
def quote_create(lead_id: int):
    accepted = _bool("accepted")
    quote = {
        "lead_id": lead_id,
        "quote_amount": _money("quote_amount"),
        "sent_date": _f("sent_date") or date.today().isoformat(),
        "accepted": accepted,
        "accepted_date": (_f("accepted_date") or date.today().isoformat()) if accepted else None,
        "notes": _f("notes"),
    }
    qid = db.insert_quote(quote)
    db.set_lead_status(lead_id, "won" if accepted else "quote_sent")
    msg = f"Quote #{qid} saved."
    if accepted:
        jid = _promote_accepted_quote(lead_id, qid)
        msg += f" Lead won — Job #{jid} added to Ready to form." if jid else " Lead won."
    flash(msg)
    return redirect(url_for("lead_detail", lead_id=lead_id))


@app.post("/leads/<int:lead_id>/jobs")
def job_create(lead_id: int):
    start = _f("start_date")
    job = {
        "lead_id": lead_id,
        "quote_id": _f("quote_id"),
        "contract_date": _f("contract_date"),
        "start_date": start,
        "completion_date": _f("completion_date"),
        "final_revenue": _money("final_revenue"),
        "month": _f("month") or _month_from(start or _f("contract_date")),
        "notes": _f("notes"),
    }
    jid = db.insert_job(job)
    db.set_lead_status(lead_id, "won")
    _add_job_to_board(jid, db.get_lead(lead_id))
    flash(f"Job #{jid} saved (added to Ready to form).")
    return redirect(url_for("lead_detail", lead_id=lead_id))


@app.post("/jobs/<int:job_id>/specs")
def spec_create(job_id: int):
    spec = {
        "job_id": job_id,
        "square_footage": _f("square_footage"),
        "water_in_pool": _f("water_in_pool"),
        "concrete_company": _f("concrete_company"),
        "admixture_type": _f("admixture_type"),
        "admixture_amount": _f("admixture_amount"),
        "sealer_coats": _f("sealer_coats"),
        "penetration_primer": _bool("penetration_primer"),
        "xylene_used": _bool("xylene_used"),
        "notes": _f("notes"),
    }
    sid = db.insert_job_specs(spec)
    lead_id = request.form.get("lead_id")
    flash(f"Job specs #{sid} saved.")
    if lead_id:
        return redirect(url_for("lead_detail", lead_id=int(lead_id)))
    return redirect(url_for("index"))


# ===================== Operations scheduling (separate) =====================
# A drag-to-schedule build board backed by its own SQLite store — never touches
# the analytics Postgres.
@app.get("/schedule")
def schedule_board():
    try:
        start = schedule_db.week_start(request.args.get("start"))
        days = schedule_db.week_days(start)
        ctx = {
            "lanes": schedule_db.lanes(),
            "counts": schedule_db.board_counts(),
            "days": days,
            "events": schedule_db.calendar_events(days),
            "start": start,
            "prev_week": schedule_db.shift_week(start, -1),
            "next_week": schedule_db.shift_week(start, 1),
            "this_week": schedule_db.week_start(None),
            "today": schedule_db.today(),
            "lane_label": schedule_db.LANE_LABEL,
        }
    except Exception as e:  # noqa: BLE001
        return render_template("setup.html", message=str(e)), 503
    return render_template("schedule.html", **ctx)


@app.post("/schedule")
def schedule_create():
    sid = schedule_db.add_scheduled_job(
        {
            "customer": _f("customer"),
            "address": _f("address"),
            "job_type": _f("job_type"),
            "square_footage": _f("square_footage"),
            "ref_job_id": _f("ref_job_id"),
            "notes": _f("notes"),
        }
    )
    flash(f"Added #{sid} to Ready to form.")
    return redirect(url_for("schedule_board", start=request.form.get("start")))


@app.post("/schedule/<int:sched_id>/assign")
def schedule_assign(sched_id: int):
    """Drag-drop endpoint: set the scheduled form or pour day. Returns JSON."""
    which = request.form.get("which")
    day = request.form.get("date")
    time = request.form.get("time")
    if which not in ("form", "pour") or not day:
        return jsonify({"ok": False, "error": "which and date required"}), 400
    schedule_db.assign_day(sched_id, which, day, time)
    return jsonify({"ok": True})


def _apply_job_dates(ref_job_id, **changes) -> None:
    """Merge date changes onto the linked analytics job. We read the whole row
    and write it back (update_job nulls any column it isn't given), so only the
    named fields change and nothing else is wiped."""
    if not ref_job_id:
        return
    job = db.get_job(int(ref_job_id))
    if not job:
        return  # ad-hoc board card with no linked job — nothing to sync
    job.update(changes)
    db.update_job(int(ref_job_id), job)


def _sync_job_from_board(sched_id: int, to: str) -> None:
    """Board actions flow to the job record: poured -> start_date,
    completed -> completion_date + month. 'formed' stays board-only (per the
    rule that the formed date never enters the analytics SQL)."""
    card = schedule_db.get_scheduled(sched_id)
    if not card:
        return
    ref = card.get("ref_job_id")
    if to == "poured":
        _apply_job_dates(ref, start_date=card.get("pour_day") or date.today().isoformat())
    elif to == "completed":
        seal = card.get("completed_date") or date.today().isoformat()
        job = db.get_job(int(ref)) if ref else None
        month = _month_from((job or {}).get("start_date") or seal)
        _apply_job_dates(ref, completion_date=seal, month=month)


def _unsync_job_from_board(sched_id: int, step: str) -> None:
    """Reverting a board step clears the field it filled in on the job."""
    card = schedule_db.get_scheduled(sched_id)
    ref = card.get("ref_job_id") if card else None
    if step == "poured":
        _apply_job_dates(ref, start_date=None, month=None)
    elif step == "completed":
        _apply_job_dates(ref, completion_date=None)


@app.post("/schedule/<int:sched_id>/advance")
def schedule_advance(sched_id: int):
    to = request.form.get("to", "")
    try:
        schedule_db.advance(sched_id, to)
    except ValueError:
        abort(400)
    _sync_job_from_board(sched_id, to)
    flash(f"#{sched_id}: marked {to}.")
    return redirect(url_for("schedule_board", start=request.form.get("start")))


@app.post("/schedule/<int:sched_id>/revert")
def schedule_revert(sched_id: int):
    step = request.form.get("step", "")
    try:
        schedule_db.revert(sched_id, step)
    except ValueError:
        abort(400)
    _unsync_job_from_board(sched_id, step)
    return redirect(url_for("schedule_board", start=request.form.get("start")))


def _month_from(d: str | None) -> str | None:
    if not d:
        return None
    try:
        return mappings.MONTHS[datetime.fromisoformat(d).month - 1]
    except (ValueError, IndexError):
        return None


if __name__ == "__main__":
    # Local dev runs over http://, so don't require a Secure (HTTPS-only)
    # session cookie here — otherwise you'd never stay logged in. Production
    # (gunicorn via wsgi.py) keeps the secure default.
    app.config["SESSION_COOKIE_SECURE"] = False
    run_startup_backup()
    # 127.0.0.1, not 0.0.0.0: the debug server (and its interactive debugger)
    # must only be reachable from this machine, never from the local network.
    app.run(host="127.0.0.1", port=8000, debug=True)
