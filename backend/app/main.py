"""FastAPI application entry point.

Run locally (from the backend/ folder):
    uvicorn app.main:app --reload
Then open http://127.0.0.1:8000/docs for the interactive OpenAPI docs (NFR-10).
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.routers import auth, events, groups
from app.services.alert_composer import AlertComposer
from app.services.ics_builder import IcsBuilder
from app.services.notification_worker import NotificationWorker
from app.services.notifiers import make_notifiers


@asynccontextmanager
async def deliver_alerts(_application: FastAPI) -> AsyncIterator[None]:
    """Run the NotificationWorker while the server is up (SDD AD-3)."""
    # Uvicorn configures only its own loggers. Without this, INFO messages of
    # the app, such as the alerts of the ConsoleNotifier, are never shown.
    logging.basicConfig(format="%(levelname)s:     %(name)s - %(message)s")
    logging.getLogger("app").setLevel(logging.INFO)

    settings = get_settings()
    worker = NotificationWorker(
        SessionLocal,
        make_notifiers(settings),
        AlertComposer(IcsBuilder(settings.mail_from), settings.app_url),
    )
    worker.start()
    try:
        yield
    finally:
        worker.stop()


def create_app(lifespan=None) -> FastAPI:
    """Without a lifespan (as in the tests) the app sends no alerts."""
    application = FastAPI(title="EventTracker API", version="0.1.0", lifespan=lifespan)
    application.include_router(auth.router)
    application.include_router(groups.router)
    application.include_router(events.router)

    @application.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    return application


# Create tables on start-up (a migration tool can replace this later).
Base.metadata.create_all(bind=engine)
app = create_app(lifespan=deliver_alerts)
