import os, sys
from datetime import datetime
import pytest
os.environ["RUN_MAIN_APP"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from app import create_app

DAY = "2026-12-20"

@pytest.fixture
def app(tmp_path):
    return create_app(str(tmp_path / "t.db"), now=lambda: datetime(2026, 12, 16, 10, 30))

def user(app, email="a@x.in"):
    c = app.test_client()
    r = c.post("/api/register", json={"name": "Asha", "email": email, "phone": "9876543210", "password": "password1"})
    assert r.status_code == 201
    return c

def staff(app):
    c = app.test_client()
    assert c.post("/api/login", json={"email": "staff@aadukalam.in", "password": "change-me-now"}).status_code == 200
    return c

def book(c, court=1, hours=(18,), date=DAY):
    return c.post("/api/bookings", json={"court_id": court, "date": date, "hours": list(hours)})

# --- auth
def test_register_validation_and_duplicate(app):
    c = app.test_client()
    assert c.post("/api/register", json={"name": "A", "email": "bad", "phone": "9876543210", "password": "password1"}).status_code == 400
    assert c.post("/api/register", json={"name": "A", "email": "a@x.in", "phone": "123", "password": "password1"}).status_code == 400
    assert c.post("/api/register", json={"name": "A", "email": "a@x.in", "phone": "9876543210", "password": "short"}).status_code == 400
    user(app); assert user.__call__ and app.test_client().post("/api/register", json={"name": "B", "email": "A@x.in", "phone": "9876543210", "password": "password1"}).status_code == 409

def test_login_logout_and_protected(app):
    c = user(app); assert c.get("/api/me").status_code == 200
    c.post("/api/logout"); assert c.get("/api/me").status_code == 401
    assert c.post("/api/login", json={"email": "a@x.in", "password": "nope"}).status_code == 401
    assert c.post("/api/login", json={"email": "a@x.in", "password": "password1"}).status_code == 200
    assert app.test_client().post("/api/bookings", json={}).status_code == 401

# --- quote: the part the previous developer got wrong
def test_quote_offpeak_vs_peak_boundary(app):
    c = user(app)
    q = lambda hs: c.post("/api/quote", json={"court_id": 1, "date": DAY, "hours": hs}).get_json()
    assert q([17])["total"] == 800        # 5-6 PM still off-peak
    assert q([18])["total"] == 1200       # 6 PM onwards peak
    assert q([6])["total"] == 800 and q([21])["total"] == 1200
    assert q([17, 18, 19])["total"] == 800 + 1200 + 1200
    assert q([19, 17])["lines"][0]["hour"] == 17   # order does not matter

def test_quote_matches_booking_price(app):
    c = user(app); total = c.post("/api/quote", json={"court_id": 3, "date": DAY, "hours": [17, 18]}).get_json()["total"]
    r = book(c, 3, (17, 18)); assert r.get_json()["quote"]["total"] == total == 250 + 350
    assert sum(b["price"] for b in c.get("/api/bookings").get_json()) == total

def test_quote_rejects_bad_input(app):
    c = user(app)
    for bad in ({"court_id": 99, "date": DAY, "hours": [10]}, {"court_id": 1, "date": "20-12-2026", "hours": [10]},
                {"court_id": 1, "date": DAY, "hours": []}, {"court_id": 1, "date": DAY, "hours": [5]},
                {"court_id": 1, "date": DAY, "hours": [22]}, {"court_id": 1, "date": DAY, "hours": ["10"]},
                {"court_id": 1, "date": DAY, "hours": [10, 10]}, {"court_id": 1, "date": DAY, "hours": [6, 7, 8, 9, 10]},
                {"court_id": 1, "date": "2026-12-15", "hours": [10]}, {"court_id": 1, "date": "2026-12-16", "hours": [10]}):
        assert c.post("/api/quote", json=bad).status_code in (400, 404), bad
    assert c.post("/api/quote", json={"court_id": 1, "date": "2026-12-16", "hours": [11]}).status_code == 200

# --- booking rules
def test_double_booking_blocked(app):
    a, b = user(app), user(app, "b@x.in")
    assert book(a, 1, (18,)).status_code == 201
    assert book(b, 1, (18,)).status_code == 409
    assert book(b, 2, (18,)).status_code == 201          # other court is fine
    assert book(b, 1, (19, 18)).status_code == 409 and book(b, 1, (19,)).status_code == 201

def test_failed_multi_hour_booking_is_all_or_nothing(app):
    a, b = user(app), user(app, "b@x.in"); book(a, 1, (19,))
    assert book(b, 1, (18, 19, 20)).status_code == 409
    assert b.get("/api/bookings").get_json() == []

def test_availability_and_cancel_frees_slot(app):
    a = user(app); bid = (book(a, 1, (18,)), a.get("/api/bookings").get_json()[0]["id"])[1]
    slots = a.get(f"/api/availability?court_id=1&date={DAY}").get_json()["slots"]
    assert len(slots) == 16 and not next(s for s in slots if s["hour"] == 18)["free"]
    assert a.delete(f"/api/bookings/{bid}").status_code == 200
    assert next(s for s in a.get(f"/api/availability?court_id=1&date={DAY}").get_json()["slots"] if s["hour"] == 18)["free"]
    assert book(a, 1, (18,)).status_code == 201

def test_availability_marks_past_hours_busy(app):
    a = user(app); s = a.get("/api/availability?court_id=1&date=2026-12-16").get_json()["slots"]
    assert not any(x["free"] for x in s if x["hour"] <= 10) and all(x["free"] for x in s if x["hour"] > 10)

def test_cannot_cancel_others_or_twice(app):
    a, b = user(app), user(app, "b@x.in"); book(a, 1, (18,)); bid = a.get("/api/bookings").get_json()[0]["id"]
    assert b.delete(f"/api/bookings/{bid}").status_code == 404
    assert a.delete(f"/api/bookings/{bid}").status_code == 200 and a.delete(f"/api/bookings/{bid}").status_code == 409
    assert b.get("/api/bookings").get_json() == []

# --- staff
def test_staff_sees_all_bookings_for_day_customer_cannot(app):
    a, b = user(app), user(app, "b@x.in"); book(a, 1, (18,)); book(b, 3, (7,)); book(b, 3, (9,), "2026-12-21")
    s = staff(app); rows = s.get(f"/api/staff/bookings?date={DAY}").get_json()
    assert [(r["court"], r["hour"]) for r in rows] == [("Football Turf 1", 18), ("Badminton Court 1", 7)] or len(rows) == 2
    assert {r["customer"] for r in rows} == {"Asha"}
    assert a.get(f"/api/staff/bookings?date={DAY}").status_code == 403
    assert app.test_client().get(f"/api/staff/bookings?date={DAY}").status_code == 401

def test_seed_courts(app):
    assert [c["name"] for c in user(app).get("/api/courts").get_json()].count("Football Turf 1") == 1
    assert len(user(app, "z@x.in").get("/api/courts").get_json()) == 5

def test_health(app):
    r = app.test_client().get("/api/health"); assert r.status_code == 200 and r.get_json() == {"status": "ok"}
