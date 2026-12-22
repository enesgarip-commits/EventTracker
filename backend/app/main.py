"""FastAPI application entry point.

Run locally (from the backend/ folder):
    uvicorn app.main:app --reload
Then open http://127.0.0.1:8000/docs for the interactive OpenAPI docs (NFR-10).
"""

from fastapi import FastAPI

from app.database import Base, engine
from app.routers import auth, events, groups


def create_app() -> FastAPI:
    application = FastAPI(title="EventTracker API", version="0.1.0")
    application.include_router(auth.router)
    application.include_router(groups.router)
    application.include_router(events.router)

    @application.get("/health", tags=["meta"])
    def health() -> dict:
        return {"status": "ok"}

    return application


# Create tables on start-up (a migration tool can replace this later).
Base.metadata.create_all(bind=engine)
app = create_app()
