"""WhatsApp webhook: verify handshake, check signature, de-duplicate, queue, return 200 fast."""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from redis import Redis
from rq import Queue, Retry

from app.channels.whatsapp.parser import parse_webhook
from app.channels.whatsapp.signature import is_valid_signature
from app.config import Settings, get_settings
from app.queue import DEDUPE_TTL_SECONDS, get_queue, get_redis

log = logging.getLogger(__name__)
router = APIRouter()


@router.get("/webhooks/whatsapp", response_class=PlainTextResponse)
def verify(
    mode: str = Query("", alias="hub.mode"),
    token: str = Query("", alias="hub.verify_token"),
    challenge: str = Query("", alias="hub.challenge"),
    settings: Settings = Depends(get_settings),
) -> str:
    if mode == "subscribe" and settings.whatsapp_verify_token and token == settings.whatsapp_verify_token:
        return challenge
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhooks/whatsapp")
async def receive(
    request: Request,
    settings: Settings = Depends(get_settings),
    redis: Redis = Depends(get_redis),
    queue: Queue = Depends(get_queue),
) -> dict:
    body = await request.body()
    if not is_valid_signature(settings.whatsapp_app_secret, body, request.headers.get("X-Hub-Signature-256")):
        log.warning("Rejected webhook call with a bad or missing signature")
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    queued = 0
    for message in parse_webhook(payload):
        # Meta retries deliveries; handle each message id once.
        if not redis.set(f"dedupe:{message.dedupe_key}", 1, nx=True, ex=DEDUPE_TTL_SECONDS):
            continue
        queue.enqueue(
            "app.worker.tasks.process_inbound",
            message.to_dict(),
            retry=Retry(max=3, interval=[10, 30, 60]),
        )
        queued += 1
    log.info("Webhook accepted, %d message(s) queued", queued)
    return {"status": "ok"}
