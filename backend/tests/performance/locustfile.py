"""Load test for EventTracker (Assignment 4, section 4.3).

Scenario: students open the app, log in once, then repeatedly load their
profile (GET /auth/me) - the read-heavy call every page makes. Login is
also measured because bcrypt makes it the slowest endpoint on purpose.

Success criteria (from SRS NFR-1 / NFR-2):
  * 95th percentile response time < 500 ms
  * error rate < 1 %
  * with 50 concurrent virtual users

How to run (from backend/), see also README "Running for a demo or load test":
  0. Delete eventtracker.db so the run starts from an empty database.
  1. uvicorn app.main:app --port 8000
     One process, without --reload or --workers (issue #45 has the numbers).
  2. locust -f tests/performance/locustfile.py --host http://127.0.0.1:8000
     -> open http://localhost:8089, set 50 users, spawn rate 5, Start
  Headless with an HTML report and CSV files:
  locust -f tests/performance/locustfile.py --host http://127.0.0.1:8000 \
         --headless -u 50 -r 5 -t 60s --html perf_report.html --csv perf
"""

import uuid

from locust import HttpUser, between, task

PASSWORD = "secret123"


class Student(HttpUser):
    wait_time = between(0.5, 1.5)  # think time between clicks

    def on_start(self):
        # Every virtual user gets its own account.
        self.email = f"load-{uuid.uuid4().hex[:10]}@uni.edu"
        self.client.post(
            "/auth/signup",
            json={"name": "Load Test", "email": self.email, "password": PASSWORD},
            name="POST /auth/signup",
        )
        self.login()

    def login(self):
        response = self.client.post(
            "/auth/login",
            json={"email": self.email, "password": PASSWORD},
            name="POST /auth/login",
        )
        token = response.json().get("access_token", "")
        self.headers = {"Authorization": f"Bearer {token}"}

    @task(10)
    def view_profile(self):
        self.client.get("/auth/me", headers=self.headers, name="GET /auth/me")

    @task(1)
    def log_in_again(self):
        self.login()

    # When the events module exists, add the main read-heavy flow here:
    # @task(10)
    # def my_events(self):
    #     self.client.get("/events/mine?range=1w", headers=self.headers)
