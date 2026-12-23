"""Load test for EventTracker (Assignment 4, section 4.3; issue #35).

Scenario: students sign up, join a group and keep checking their events, the
main thing the app is used for. One user in 20 is an organizer, who creates a
group with a weekly series and now and then changes an event.

The run passes, with exit code 0, if (SRS NFR-1):
  * the 95th percentile of all API requests is under 500 ms
  * the error rate is under 1 %
  * with 100 concurrent virtual users

How to run (from backend/), see also README "Running for a demo or load test":
  0. Set EMAIL_NOTIFIER=console and SMS_NOTIFIER=console in .env, so the run
     sends no real alerts. Delete eventtracker.db to start from an empty database.
  1. uvicorn app.main:app --port 8000
     One process, without --reload or --workers (issue #45 has the numbers).
  2. locust -f tests/performance/locustfile.py --host http://127.0.0.1:8000
     -> open http://localhost:8089, set 100 users, spawn rate 5, Start
  Headless with an HTML report and CSV files:
  locust -f tests/performance/locustfile.py --host http://127.0.0.1:8000 \
         --headless -u 100 -r 5 -t 80s --html perf_report.html --csv perf
"""

import random
import uuid
from datetime import UTC, datetime, timedelta

from locust import HttpUser, between, events, task

PASSWORD = "secret123"
USERS_PER_ORGANIZER = 20
MAX_P95_MS = 500
MAX_ERROR_RATE = 0.01

passcodes: list[str] = []  # of the groups created so far
started = 0


class Student(HttpUser):
    wait_time = between(0.5, 1.5)  # think time between clicks

    def on_start(self):
        global started
        self.organizer = started % USERS_PER_ORGANIZER == 0
        started += 1
        self.event_ids = []
        self.changes = 0

        # Every virtual user gets its own account.
        self.email = f"load-{uuid.uuid4().hex[:10]}@example.com"
        self.client.post(
            "/auth/signup",
            json={"name": "Load Test", "email": self.email, "password": PASSWORD},
            name="POST /auth/signup",
        )
        self.login()
        if self.organizer:
            self.create_group()
        elif passcodes:
            self.client.post(
                "/groups/join",
                json={"passcode": passcodes[-1]},
                headers=self.headers,
                name="POST /groups/join",
            )

    def login(self):
        response = self.client.post(
            "/auth/login",
            json={"email": self.email, "password": PASSWORD},
            name="POST /auth/login",
        )
        token = response.json().get("access_token", "")
        self.headers = {"Authorization": f"Bearer {token}"}

    def create_group(self):
        group = self.client.post(
            "/groups", json={"name": "Load Test"}, headers=self.headers, name="POST /groups"
        ).json()
        start = datetime.now(UTC) + timedelta(days=1)
        self.client.post(
            f"/groups/{group['id']}/events",
            json={
                "title": "Weekly lecture",
                "location": "Room 1",
                "start_at": start.isoformat(),
                "end_at": (start + timedelta(hours=1)).isoformat(),
                "repeat_weekly_until": (start + timedelta(weeks=10)).date().isoformat(),
            },
            headers=self.headers,
            name="POST /groups/{id}/events",
        )
        passcodes.append(group["passcode"])

    @task(20)
    def my_events(self):
        response = self.client.get(
            "/events",
            params={"period": random.choice(["week", "month"])},
            headers=self.headers,
            name="GET /events",
        )
        if response.ok:
            self.event_ids = [event["id"] for event in response.json()]

    @task(8)
    def open_event(self):
        if self.event_ids:
            self.client.get(
                f"/events/{random.choice(self.event_ids)}",
                headers=self.headers,
                name="GET /events/{id}",
            )

    @task(4)
    def my_groups(self):
        self.client.get("/groups", headers=self.headers, name="GET /groups")

    @task(4)
    def view_profile(self):
        self.client.get("/auth/me", headers=self.headers, name="GET /auth/me")

    @task(3)
    def change_event(self):
        if self.organizer and self.event_ids:
            self.changes += 1
            self.client.patch(
                f"/events/{random.choice(self.event_ids)}",
                json={"location": f"Room {self.changes + 1}"},
                headers=self.headers,
                name="PATCH /events/{id}",
            )

    @task(1)
    def log_in_again(self):
        self.login()


@events.quitting.add_listener
def check_criteria(environment, **_kwargs):
    total = environment.stats.total
    p95 = total.get_response_time_percentile(0.95) or 0
    passed = total.num_requests > 0 and p95 < MAX_P95_MS and total.fail_ratio < MAX_ERROR_RATE
    print(
        f"{'PASSED' if passed else 'FAILED'}: p95 {p95:.0f} ms (limit {MAX_P95_MS}), "
        f"errors {total.fail_ratio:.2%} (limit {MAX_ERROR_RATE:.0%}), "
        f"{total.num_requests} requests"
    )
    environment.process_exit_code = 0 if passed else 1
