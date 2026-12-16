import os, re, sqlite3
from datetime import datetime, timedelta, timezone
from flask import Flask, g, jsonify, request, session
from werkzeug.security import generate_password_hash, check_password_hash
from pricing import (OPEN_HOUR, CLOSE_HOUR, MAX_HOURS_PER_BOOKING, make_quote, hour_label, hour_rate)

IST = timezone(timedelta(hours=5, minutes=30))
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
  phone TEXT NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'customer');
CREATE TABLE IF NOT EXISTS courts(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, sport TEXT NOT NULL,
  offpeak_price INTEGER NOT NULL, peak_price INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS bookings(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
  court_id INTEGER NOT NULL REFERENCES courts(id), date TEXT NOT NULL, hour INTEGER NOT NULL,
  price INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'confirmed', created_at TEXT NOT NULL);
-- the database itself refuses two active bookings for one court/date/hour
CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking
  ON bookings(court_id, date, hour) WHERE status = 'confirmed';
"""
COURTS = [("Football Turf 1", "Football", 800, 1200), ("Football Turf 2", "Football", 800, 1200),
          ("Badminton Court 1", "Badminton", 250, 350), ("Badminton Court 2", "Badminton", 250, 350),
          ("Cricket Net", "Cricket", 400, 600)]

class ApiError(Exception):
    def __init__(self, msg, code=400): self.msg, self.code = msg, code

def create_app(db_path=None, now=None):
    app = Flask(__name__, static_folder="static", static_url_path="")
    app.config.update(DB=db_path or os.environ.get("DB_PATH", "arena.db"),
                      NOW=now or (lambda: datetime.now(IST).replace(tzinfo=None)),
                      SECRET_KEY=os.environ.get("SECRET_KEY", "dev-only-change-me"),
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

    def db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DB"]); g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys=ON")
        return g.db

    @app.teardown_appcontext
    def close(_):
        d = g.pop("db", None)
        if d: d.close()

    with app.app_context():
        d = db(); d.executescript(SCHEMA)
        if not d.execute("SELECT 1 FROM courts").fetchone():
            d.executemany("INSERT INTO courts(name,sport,offpeak_price,peak_price) VALUES(?,?,?,?)", COURTS)
        staff = os.environ.get("STAFF_EMAIL", "staff@aadukalam.in")
        if not d.execute("SELECT 1 FROM users WHERE email=?", (staff,)).fetchone():
            d.execute("INSERT INTO users(name,email,phone,password_hash,role) VALUES(?,?,?,?, 'staff')",
                      ("Arena Staff", staff, "0000000000",
                       generate_password_hash(os.environ.get("STAFF_PASSWORD", "change-me-now"))))
        d.commit()

    @app.errorhandler(ApiError)
    def api_error(e): return jsonify(error=e.msg), e.code

    @app.errorhandler(404)
    def nf(_): return jsonify(error="Not found"), 404

    # ---------- helpers ----------
    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict): raise ApiError("Send a JSON body")
        return data

    def current_user(role=None):
        uid = session.get("uid")
        u = db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone() if uid else None
        if not u: raise ApiError("Please log in", 401)
        if role and u["role"] != role: raise ApiError("Staff only", 403)
        return u

    def parse_date(s):
        try: return datetime.strptime(str(s), "%Y-%m-%d").date()
        except ValueError: raise ApiError("Date must look like 2026-12-20")

    def get_court(cid):
        c = db().execute("SELECT * FROM courts WHERE id=?", (cid,)).fetchone() if isinstance(cid, int) else None
        if not c: raise ApiError("Court not found", 404)
        return c

    def is_past(d, h):
        n = app.config["NOW"]()
        return d < n.date() or (d == n.date() and h <= n.hour)

    def check_slots(court, date_s, hours):
        d = parse_date(date_s)
        if (not isinstance(hours, list) or not hours or
                not all(isinstance(h, int) and not isinstance(h, bool) for h in hours)):
            raise ApiError("Pick at least one hour")
        if len(set(hours)) != len(hours): raise ApiError("Same hour picked twice")
        if len(hours) > MAX_HOURS_PER_BOOKING:
            raise ApiError(f"You can book at most {MAX_HOURS_PER_BOOKING} hours at a time")
        for h in hours:
            if not OPEN_HOUR <= h < CLOSE_HOUR: raise ApiError("We are open 6 AM to 10 PM only")
            if is_past(d, h): raise ApiError("That time has already passed")
        return d

    def taken(court_id, date_s):
        rows = db().execute("SELECT hour FROM bookings WHERE court_id=? AND date=? AND status='confirmed'",
                            (court_id, date_s)).fetchall()
        return {r["hour"] for r in rows}

    def out(b):
        return {"id": b["id"], "court": b["court"], "date": b["date"], "hour": b["hour"],
                "label": hour_label(b["hour"]), "price": b["price"], "status": b["status"],
                **({"customer": b["customer"], "phone": b["phone"]} if "customer" in b.keys() else {})}

    # ---------- auth ----------
    @app.post("/api/register")
    def register():
        j = body(); name = str(j.get("name", "")).strip(); email = str(j.get("email", "")).strip().lower()
        phone = str(j.get("phone", "")).strip(); pw = str(j.get("password", ""))
        if not name: raise ApiError("Enter your name")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email): raise ApiError("Enter a valid email")
        if not re.fullmatch(r"\d{10}", phone): raise ApiError("Phone must be 10 digits")
        if len(pw) < 8: raise ApiError("Password needs at least 8 characters")
        try:
            cur = db().execute("INSERT INTO users(name,email,phone,password_hash) VALUES(?,?,?,?)",
                               (name, email, phone, generate_password_hash(pw)))
            db().commit()
        except sqlite3.IntegrityError:
            raise ApiError("That email is already registered", 409)
        session["uid"] = cur.lastrowid
        return jsonify(id=cur.lastrowid, name=name, role="customer"), 201

    @app.post("/api/login")
    def login():
        j = body()
        u = db().execute("SELECT * FROM users WHERE email=?", (str(j.get("email", "")).strip().lower(),)).fetchone()
        if not u or not check_password_hash(u["password_hash"], str(j.get("password", ""))):
            raise ApiError("Wrong email or password", 401)
        session.clear(); session["uid"] = u["id"]
        return jsonify(id=u["id"], name=u["name"], role=u["role"])

    @app.post("/api/logout")
    def logout(): session.clear(); return jsonify(ok=True)

    @app.get("/api/me")
    def me():
        u = current_user(); return jsonify(id=u["id"], name=u["name"], role=u["role"])

    # ---------- courts, availability, quote ----------
    @app.get("/api/courts")
    def courts():
        return jsonify([dict(c) for c in db().execute("SELECT * FROM courts ORDER BY id")])

    @app.get("/api/availability")
    def availability():
        court = get_court(request.args.get("court_id", type=int)); ds = request.args.get("date", "")
        d = parse_date(ds); t = taken(court["id"], ds)
        slots = [{"hour": h, "label": hour_label(h), "price": hour_rate(court, h),
                  "free": h not in t and not is_past(d, h)} for h in range(OPEN_HOUR, CLOSE_HOUR)]
        return jsonify(court=court["name"], date=ds, slots=slots)

    @app.post("/api/quote")
    def quote():
        j = body(); court = get_court(j.get("court_id"))
        check_slots(court, j.get("date"), j.get("hours"))
        free = taken(court["id"], j["date"])
        if any(h in free for h in j["hours"]): raise ApiError("One of those hours is already booked", 409)
        return jsonify(make_quote(court, j["hours"]))

    # ---------- bookings ----------
    @app.post("/api/bookings")
    def book():
        u = current_user(); j = body(); court = get_court(j.get("court_id"))
        check_slots(court, j.get("date"), j.get("hours"))
        q = make_quote(court, j["hours"]); now = app.config["NOW"]().isoformat(timespec="seconds")
        try:
            with db():   # one transaction: all hours or none
                for l in q["lines"]:
                    db().execute("INSERT INTO bookings(user_id,court_id,date,hour,price,created_at) VALUES(?,?,?,?,?,?)",
                                 (u["id"], court["id"], j["date"], l["hour"], l["price"], now))
        except sqlite3.IntegrityError:
            raise ApiError("Someone just booked one of those hours. Pick another slot.", 409)
        return jsonify(quote=q, message="Booking confirmed"), 201

    BASE = ("SELECT b.*, c.name AS court FROM bookings b JOIN courts c ON c.id=b.court_id ")

    @app.get("/api/bookings")
    def my_bookings():
        u = current_user()
        rows = db().execute(BASE + "WHERE b.user_id=? ORDER BY b.date DESC, b.hour", (u["id"],)).fetchall()
        return jsonify([out(r) for r in rows])

    @app.delete("/api/bookings/<int:bid>")
    def cancel(bid):
        u = current_user()
        b = db().execute("SELECT * FROM bookings WHERE id=? AND user_id=?", (bid, u["id"])).fetchone()
        if not b: raise ApiError("Booking not found", 404)
        if b["status"] != "confirmed": raise ApiError("Already cancelled", 409)
        if is_past(parse_date(b["date"]), b["hour"]): raise ApiError("Past bookings cannot be cancelled")
        db().execute("UPDATE bookings SET status='cancelled' WHERE id=?", (bid,)); db().commit()
        return jsonify(ok=True)

    @app.get("/api/staff/bookings")
    def staff_bookings():
        current_user("staff"); ds = request.args.get("date", ""); parse_date(ds)
        rows = db().execute("SELECT b.*, c.name AS court, u.name AS customer, u.phone AS phone FROM bookings b "
                            "JOIN courts c ON c.id=b.court_id JOIN users u ON u.id=b.user_id "
                            "WHERE b.date=? AND b.status='confirmed' ORDER BY c.id, b.hour", (ds,)).fetchall()
        return jsonify([out(r) for r in rows])

    @app.get("/api/health")
    def health(): return jsonify(status="ok")

    @app.get("/")
    def home(): return app.send_static_file("index.html")

    return app

app = create_app() if os.environ.get("RUN_MAIN_APP", "1") == "1" else None
if __name__ == "__main__":
    app.run(debug=False, port=int(os.environ.get("PORT", 5000)))
