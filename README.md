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
cp .env.example .env             # then edit JWT_SECRET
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

## Running the Tests
```bash
cd backend
pytest --cov=app --cov-report=term-missing
```
