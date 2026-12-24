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
```

## Setup from a fresh clone
You need **Python 3.11+**, **Node.js 20+** and **Git**. Check with `python --version` (`python3` on macOS/Linux), `node --version` and `git --version`.

### 1. Backend (terminal 1)
```bash
git clone https://github.com/enesgarip-commits/EventTracker.git
cd EventTracker/backend
python -m venv .venv
```
Activate the virtual environment. Do this again in every new terminal:
- **Windows PowerShell:** `.venv\Scripts\Activate.ps1`. If it says running scripts is disabled, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then try again.
- **Windows Command Prompt:** `.venv\Scripts\activate.bat`
- **macOS / Linux:** `source .venv/bin/activate`

Then install, configure and start:
```bash
pip install -r requirements.txt
cp .env.example .env                  # Command Prompt: copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
Open `backend/.env` and replace `change-me-to-a-long-random-string` with the printed value. The server refuses to start with the placeholder. Then:
```bash
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000/docs to try the API.

### 2. Frontend (terminal 2)
```bash
cd EventTracker/frontend
npm install
npm run dev
```
Open http://localhost:5173. Vite forwards every `/api` request to the backend on port 8000, so the backend must be running. On Windows PowerShell with script execution restricted, use `npm.cmd` instead of `npm`.

### 3. Open it from a phone on the same Wi-Fi
`npm run dev` also prints a **Network** address, such as `http://192.168.1.15:5173`. Open that address on a phone connected to the same Wi-Fi as the laptop.
- The phone only talks to Vite on port 5173. Vite passes `/api` on to the backend on the same laptop, so the backend stays on `127.0.0.1` and needs no `--host 0.0.0.0` and no CORS settings.
- **Windows:** the first time, Windows Defender Firewall asks whether Node.js may communicate on networks. Allow **Private networks**. If you clicked Cancel, allow Node.js under *Windows Security → Firewall & network protection → Allow an app through firewall*.
- **macOS:** allow incoming connections for `node` if asked.
- The network must be marked Private (Windows) and must not isolate clients. Campus and guest Wi-Fi often block devices from reaching each other; a phone hotspot works instead.
- **A shorter address:** `npm run dev -- --port 80 --strictPort` makes the app open at `http://<computer name>.local`, without a port. Most devices find the name on their own. If one does not, use the Network address. On Linux, port 80 usually needs extra rights.
- Invite links use the address the organizer opened the app with, so share them from the Network address, not from `localhost`.

## Turn on real emails
By default alerts are only written to the server log. To send real emails through [Brevo](https://www.brevo.com):
1. Create a free Brevo account. The free plan sends at most 300 emails a day, and every member counts as one email per change.
2. Under **Senders, Domains & Dedicated IPs**, add the address alerts come from and verify it with the code Brevo sends you. An address on your own authenticated domain works best. Brevo replaces free addresses such as `@gmail.com` with one of its own, so the mail may land in spam.
3. Under **Settings → SMTP & API → API keys**, create an **API key**. It starts with `xkeysib-`. The SMTP key on the same page does not work here.
4. Set these in `backend/.env` and restart the server:
   ```
   EMAIL_NOTIFIER=brevo
   BREVO_API_KEY=xkeysib-...
   MAIL_FROM=the-verified-sender@example.com
   APP_URL=http://192.168.1.15:5173
   ```
   `APP_URL` must be the Network address from step 3 of the setup. A link to `localhost` does not open on a phone.

The server refuses to start if the key or the sender is missing. If Brevo answers 401 although the key is right, check **Security → Authorized IPs** in Brevo.

Never commit the key. `backend/.env` is ignored by git, so keep it only there. If it leaks, delete it in Brevo and create a new one.

## Turn on real SMS
By default SMS alerts are only written to the server log. To send real ones, the app uses an **Android phone with a SIM card** and the free open-source app [SMS Gateway for Android](https://github.com/capcom6/android-sms-gateway). An iPhone can receive the alerts but cannot send them for the app.
1. Install the app on the Android phone from its [releases page](https://github.com/capcom6/android-sms-gateway/releases), and allow it to send SMS.
2. Connect the phone to the same Wi-Fi as the laptop that runs the server.
3. In the app, turn on **Local Server** and tap **Start Service**. The app now shows the phone's local address, a username and a password.
4. Set these in `backend/.env` and restart the server:
   ```
   SMS_NOTIFIER=android
   SMS_GATEWAY_URL=http://192.168.1.30:8080
   SMS_GATEWAY_USERNAME=sms
   SMS_GATEWAY_PASSWORD=...
   APP_URL=http://192.168.1.15:5173
   ```
5. In EventTracker, turn on **SMS alerts** on your account page. Then change an event that starts within 24 hours.

The phone's own plan pays for the SMS, and a long text counts as two or three. Use this for a demo or a small group: Android asks for permission on the phone when an app sends many SMS in a short time. The phone's address can change when it reconnects to the Wi-Fi, so check it before a demo.

We do not use Twilio, although our design documents name it. Since 18 November 2026, [SMS to Turkish numbers](https://www.twilio.com/en-us/guidelines/tr/sms) needs a registered sender name there, and a [trial account](https://www.twilio.com/docs/usage/trials) cannot send its own texts.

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

### End-to-end tests
These open a real browser and use the app like a user would: sign up, join a group, create, change and cancel events. Install the backend first, as in the setup above. Then, from `frontend/`:
```bash
npm install
npx playwright install chromium       # only the first time
npm run test:e2e
```
Every test runs in a phone-sized and a desktop window. The tests start their own servers with a new, empty database, so your own data is safe and no real emails are sent. GitHub runs them on every pull request.

## Running for a demo or load test
Start the server as one process without `--reload`:
```bash
cd backend
uvicorn app.main:app --port 8000
```
- `--reload` watches the files and restarts the server on every change. Leave it out for a demo or a load test.
- `--reload` and `--workers` don't combine. Uvicorn ignores `--workers` when reloading is on.
- Don't add `--workers` while the app uses SQLite. bcrypt runs outside Python's GIL, so one process already hashes passwords on every CPU core. In the 50-user load test on Windows, `--workers 4` didn't make login faster, but it made the slowest sign-ups slower (p95 1300 ms instead of 320 to 330 ms). It also crashes some workers at start-up when the database is new, because each worker creates the tables at the same time. See issue #45.
- Run only one server per database. Each server sends the queued alerts, so with two servers members get every alert twice.

Run the load test from a second terminal while the server is running:
```bash
cd backend
locust -f tests/performance/locustfile.py --host http://127.0.0.1:8000 \
       --headless -u 100 -r 5 -t 80s --html perf_report.html --csv perf
```
The last line says PASSED or FAILED against NFR-1: 95% of requests under 500 ms and fewer than 1% errors, with 100 users.

Set `EMAIL_NOTIFIER=console` and `SMS_NOTIFIER=console` in `backend/.env` first. Otherwise the test sends real alerts.

For numbers you can compare, start each run from an empty database. Stop the server, delete `backend/eventtracker.db`, then start it again.
