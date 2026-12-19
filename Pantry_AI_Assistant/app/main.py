"""FastAPI app: the webhook endpoint and health checks."""

from fastapi import FastAPI
from sqlalchemy import text

from app.channels.whatsapp.webhook import router as whatsapp_router
from app.db.session import get_engine
from app.logging_setup import configure_logging
from app.queue import get_redis

configure_logging()
app = FastAPI(title="Pantry AI Assistant", version="0.1.0")
app.include_router(whatsapp_router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/health/ready")
def ready() -> dict:
    """Checks that the database and Redis can be reached."""
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))
    get_redis().ping()
    return {"status": "ready"}
