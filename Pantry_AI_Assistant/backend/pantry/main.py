"""App entry point: one backend, several front ends.

- /webhook          WhatsApp Cloud API webhook (the chat front end)
- /api/v1/...       REST API for the Android and iOS apps (docs at /docs)
- hourly scheduler  daily expiry digests, sent by WhatsApp or app push per person
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api import auth, routes
from .channels.push import LogPushSender, PushNotifier, PushSender
from .channels.whatsapp.client import WhatsAppClient
from .channels.whatsapp.notifier import WhatsAppNotifier
from .channels.whatsapp.webhook import WhatsAppChannel
from .config import get_settings
from .core.db import init_db
from .core.digest import run_digest
from .core.notify import NotificationRouter

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("pantry")


def create_app(wa: WhatsAppClient | None = None, push: PushSender | None = None, code_sender=None,
               start_scheduler: bool = True) -> FastAPI:
    st = get_settings()
    wa = wa or WhatsAppClient()
    whatsapp = WhatsAppChannel(wa, st.batch_window_seconds)
    notifications = NotificationRouter([WhatsAppNotifier(wa), PushNotifier(push or LogPushSender())])

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db()
        sched = None
        if start_scheduler:
            sched = AsyncIOScheduler()
            sched.add_job(run_digest, "cron", minute=1, args=[notifications], id="digest",
                          max_instances=1, coalesce=True)
            sched.start()
        yield
        await whatsapp.batcher.drain()
        if sched:
            sched.shutdown(wait=False)

    app = FastAPI(title="Pantry Pal API", version="1.0", lifespan=lifespan,
                  description="Backend for the Pantry Pal WhatsApp bot and mobile apps.")
    app.state.whatsapp = whatsapp
    app.state.notifications = notifications
    app.state.code_sender = code_sender or auth.WhatsAppCodeSender(wa)
    if st.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=st.cors_origins, allow_methods=["*"],
                           allow_headers=["Authorization", "Content-Type"])

    @app.get("/health", tags=["ops"])
    async def health():
        return {"ok": True}

    app.include_router(whatsapp.router())
    v1 = APIRouter(prefix="/api/v1")
    v1.include_router(auth.router())
    v1.include_router(routes.router())
    app.include_router(v1)
    return app


app = create_app()
