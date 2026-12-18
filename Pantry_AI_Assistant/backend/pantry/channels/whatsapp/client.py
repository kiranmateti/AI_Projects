"""Thin async client for the WhatsApp Cloud API plus webhook signature checks."""
from __future__ import annotations

import hashlib
import hmac
import logging
from typing import Any

import httpx

from ...config import get_settings

log = logging.getLogger(__name__)

MAX_TEXT = 4096  # WhatsApp text body limit


def verify_signature(raw_body: bytes, header: str | None, app_secret: str) -> bool:
    """Check Meta's X-Hub-Signature-256 header (HMAC-SHA256 of the raw body with the app secret)."""
    if not header or not header.startswith("sha256=") or not app_secret:
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header.removeprefix("sha256="))


class WhatsAppError(RuntimeError):
    pass


class WhatsAppClient:
    def __init__(self, token: str | None = None, http: httpx.AsyncClient | None = None):
        st = get_settings()
        self.token = token if token is not None else st.whatsapp_token
        self.base = f"{st.graph_api_base}/{st.graph_api_version}"
        self.http = http or httpx.AsyncClient(timeout=20)

    @property
    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}

    async def _post_message(self, phone_number_id: str, payload: dict[str, Any]) -> dict:
        body = {"messaging_product": "whatsapp", **payload}
        r = await self.http.post(f"{self.base}/{phone_number_id}/messages", json=body, headers=self._auth)
        if r.status_code >= 400:
            log.error("WhatsApp send failed %s: %s", r.status_code, r.text[:500])
            raise WhatsAppError(f"send failed: {r.status_code}")
        return r.json()

    async def send_text(self, phone_number_id: str, to: str, text: str, reply_to: str | None = None) -> dict:
        if len(text) > MAX_TEXT:
            text = text[: MAX_TEXT - 1] + "…"
        payload: dict[str, Any] = {
            "recipient_type": "individual", "to": to, "type": "text",
            "text": {"body": text, "preview_url": False},
        }
        if reply_to:
            payload["context"] = {"message_id": reply_to}
        return await self._post_message(phone_number_id, payload)

    async def send_template(self, phone_number_id: str, to: str, name: str, language: str,
                            body_params: list[str]) -> dict:
        payload = {
            "to": to, "type": "template",
            "template": {
                "name": name, "language": {"code": language},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": p} for p in body_params]}],
            },
        }
        return await self._post_message(phone_number_id, payload)

    async def send_login_code(self, phone_number_id: str, to: str, code: str, name: str, language: str) -> dict:
        """Send an app login code with an approved Authentication template (copy-code button)."""
        payload = {
            "to": to, "type": "template",
            "template": {
                "name": name, "language": {"code": language},
                "components": [
                    {"type": "body", "parameters": [{"type": "text", "text": code}]},
                    {"type": "button", "sub_type": "url", "index": "0", "parameters": [{"type": "text", "text": code}]},
                ],
            },
        }
        return await self._post_message(phone_number_id, payload)

    async def mark_read(self, phone_number_id: str, message_id: str) -> None:
        try:
            await self._post_message(phone_number_id, {"status": "read", "message_id": message_id})
        except WhatsAppError:
            pass  # read receipts are best effort

    async def download_media(self, media_id: str, max_bytes: int = 10 * 1024 * 1024) -> tuple[bytes, str]:
        """Resolve a media ID to its short-lived URL, then fetch the bytes (both calls need the token)."""
        r = await self.http.get(f"{self.base}/{media_id}", headers=self._auth)
        if r.status_code >= 400:
            raise WhatsAppError(f"media lookup failed: {r.status_code}")
        meta = r.json()
        if int(meta.get("file_size") or 0) > max_bytes:
            raise WhatsAppError("media too large")
        r = await self.http.get(meta["url"], headers=self._auth)
        if r.status_code >= 400:
            raise WhatsAppError(f"media download failed: {r.status_code}")
        return r.content, meta.get("mime_type", "image/jpeg")
