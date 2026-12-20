# Event Tracker - Event Update & Alert Web App

Event Tracker is a mobile-first web application designed to solve a common campus problem: missed event updates. When lectures are canceled or club meetings change locations at the last minute, students often miss the announcements buried in emails or busy group chats.

This application provides a single, reliable platform where organizers can create and modify events, and students can view a chronological list of their upcoming schedule. If an event's time or location changes, the system instantly notifies subscribed students via automated emails (with .ics calendar invites) and optional SMS alerts, ensuring no one wastes time commuting to a canceled event.

## Core Features
- **Role-Based Access:** Organizers can create groups and manage events; Members can join groups using passcodes or invite links.
- **Chronological Dashboard:** Users see their upcoming events filterable by time period and group, complete with clear status badges (On Time, Delayed, Moved, Canceled).
- **Instant Notifications:** Automated email notifications and .ics calendar updates sent within 60 seconds of any event modification.
- **Optional SMS Alerts:** Opt-in SMS notifications for urgent changes happening within the next 24 hours.

## Team Members
- Berkin Özcan
- Enes Garip
- Begüm Aynacı

## Project Structure
```
backend/     FastAPI + SQLAlchemy (Python 3.11+)
  app/         application code (models, security, services, routers)
  tests/       unit/ and integration/ tests (pytest)
frontend/    React 18 + Vite
docs/        D1–D4 documents and diagrams
```

## Running the Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"   # paste the output as JWT_SECRET in .env
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs to try the API.

## Running the Frontend
Requires Node.js 20+ and the backend running on port `8000` (Vite proxies `/api` to `http://127.0.0.1:8000`).
```bash
cd frontend
npm install
npm run dev
```
On Windows PowerShell with script execution restricted, use `npm.cmd` instead of `npm`.

## Demo Data
Fill the database with demo users, groups and events (run from `backend/`):
```bash
python -m app.seed            # adds demo data to an empty database
python -m app.seed --reset    # deletes ALL data first, then adds demo data
```
It prints the demo accounts (password `Demo1234`) and the group passcodes (`CHESS1`, `CS1010`). Event times are relative to today, so there are always upcoming events: one of each status (on time, delayed, moved, canceled), one that already ended, and a weekly lecture with 8 occurrences.

## Database Backups
Back up `eventtracker.db` once a day during testing (run from `backend/`):
```bash
python -m app.backup
```
This writes `backups/eventtracker-YYYY-MM-DD.db` and keeps the newest 7 copies. It is safe to run while the server is running. To run it every day automatically:
- **Windows** (Command Prompt, from `backend\`):
  `schtasks /create /tn "EventTracker backup" /sc daily /st 23:00 /tr "cmd /c cd /d %CD% && .venv\Scripts\python -m app.backup"`
- **macOS / Linux** (`crontab -e`, replace the path):
  `0 23 * * * cd /path/to/EventTracker/backend && .venv/bin/python -m app.backup`

To restore a backup, stop the server, copy the backup over `backend/eventtracker.db`, and start the server again.

## Running the Tests
```bash
cd backend
pytest --cov=app --cov-report=term-missing
ruff check .                     # lint; CI runs both on every PR
```

## Running for a demo or load test
Start the server as one process without `--reload`:
```bash
cd backend
uvicorn app.main:app --port 8000
```
- `--reload` watches the files and restarts the server on every change. Leave it out for a demo or a load test.
- `--reload` and `--workers` don't combine. Uvicorn ignores `--workers` when reloading is on.
- Don't add `--workers` while the app uses SQLite. bcrypt runs outside Python's GIL, so one process already hashes passwords on every CPU core. In the 50-user load test on Windows, `--workers 4` didn't make login faster, but it made the slowest sign-ups slower (p95 1300 ms instead of 320 to 330 ms). It also crashes some workers at start-up when the database is new, because each worker creates the tables at the same time. See issue #45.

Run the load test from a second terminal while the server is running:
```bash
cd backend
locust -f tests/performance/locustfile.py --host http://127.0.0.1:8000 \
       --headless -u 50 -r 5 -t 60s --html perf_report.html --csv perf
```
For numbers you can compare, start each run from an empty database. Stop the server, delete `backend/eventtracker.db`, then start it again.
