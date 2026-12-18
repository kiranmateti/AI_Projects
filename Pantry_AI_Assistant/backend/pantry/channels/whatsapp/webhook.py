"""WhatsApp Cloud API webhook: verification handshake, signature check, dedupe, and batched replies."""
from __future__ import annotations

import json
import logging

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from ...config import get_settings
from ...core.db import mark_processed, session_scope
from .batcher import Batcher
from .client import WhatsAppClient, WhatsAppError, verify_signature
from .conversation import Inbound, process_batch

log = logging.getLogger(__name__)


def parse_webhook(payload: dict) -> list[Inbound]:
    """Extract user messages from a Cloud API webhook payload. Status updates are ignored."""
    out: list[Inbound] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value") or {}
            pnid = (value.get("metadata") or {}).get("phone_number_id")
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts", [])}
            for m in value.get("messages", []):
                kind, sender = m.get("type"), m.get("from")
                if not (pnid and sender and m.get("id")):
                    continue
                msg = Inbound(id=m["id"], wa_id=sender, phone_number_id=pnid, type="other", name=names.get(sender))
                if kind == "text":
                    msg.type, msg.text = "text", (m.get("text") or {}).get("body", "")
                elif kind == "image":
                    img = m.get("image") or {}
                    msg.type, msg.media_id = "image", img.get("id")
                    msg.mime, msg.text = img.get("mime_type", "image/jpeg"), img.get("caption", "")
                elif kind == "button":
                    msg.type, msg.text = "text", (m.get("button") or {}).get("text", "")
                elif kind == "interactive":
                    i = m.get("interactive") or {}
                    reply = i.get("button_reply") or i.get("list_reply") or {}
                    msg.type, msg.text = "text", reply.get("title", "")
                out.append(msg)
    return out


class WhatsAppChannel:
    """Owns the WhatsApp client and reply batcher for the app's lifetime."""

    def __init__(self, wa: WhatsAppClient, batch_window: float):
        self.wa = wa
        self.batcher = Batcher(self._flush, batch_window)

    async def _flush(self, msgs: list[Inbound]) -> None:
        result = await process_batch(msgs, self.wa)
        if result and result[1]:
            pnid, text = result
            try:
                await self.wa.send_text(pnid, msgs[-1].wa_id, text)
            except WhatsAppError:
                log.error("reply to ...%s failed", msgs[-1].wa_id[-4:])

    def router(self) -> APIRouter:
        st = get_settings()
        r = APIRouter(tags=["whatsapp"], include_in_schema=False)

        @r.get("/webhook", response_class=PlainTextResponse)
        async def verify(mode: str = Query(alias="hub.mode", default=""),
                         token: str = Query(alias="hub.verify_token", default=""),
                         challenge: str = Query(alias="hub.challenge", default="")):
            if mode == "subscribe" and st.whatsapp_verify_token and token == st.whatsapp_verify_token:
                return challenge
            raise HTTPException(status_code=403, detail="verification failed")

        @r.post("/webhook")
        async def receive(request: Request):
            raw = await request.body()
            if not st.skip_signature_check and not verify_signature(
                    raw, request.headers.get("X-Hub-Signature-256"), st.whatsapp_app_secret):
                raise HTTPException(status_code=401, detail="bad signature")
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="bad json")
            for msg in parse_webhook(payload):
                with session_scope() as s:
                    if not mark_processed(s, f"wa:{msg.id}"):
                        continue  # Meta retried a delivery we already handled
                await self.wa.mark_read(msg.phone_number_id, msg.id)
                self.batcher.add(msg)
            # Always answer fast; Meta retries anything slower or non-2xx.
            return {"ok": True}

        return r
