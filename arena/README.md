# Aadukalam Sports Arena - booking app

Flask + SQLite. Run locally:

    pip install -r requirements.txt
    STAFF_PASSWORD=choose-one SECRET_KEY=long-random-text python app.py   # http://localhost:5000
    python -m pytest -q                                                   # 12 tests

Staff login: email `staff@aadukalam.in` (or STAFF_EMAIL), password from STAFF_PASSWORD.

## Price rules (pricing.py, the only place prices are calculated)
Off-peak 6 AM-6 PM, evening rate from 6 PM. Football 800/1200, Badminton 250/350, Cricket net 400/600 per hour.
Quote and booking use the same function, so the quoted total always equals the charged total.

## Deploy (Render, free tier)
1. Push this folder to GitHub. 2. Render > New Web Service > connect repo.
3. Build: `pip install -r requirements.txt`  Start: `gunicorn app:app`
4. Env vars: SECRET_KEY, STAFF_PASSWORD, DB_PATH=/var/data/arena.db (add a persistent disk mounted at /var/data;
   without a disk SQLite data is wiped on each restart).
