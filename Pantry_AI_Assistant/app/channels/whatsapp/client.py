"""Minimal WhatsApp Cloud API client."""

import httpx

from app.config import get_settings


def send_text(phone_number_id: str, to: str, body: str) -> dict:
    settings = get_settings()
    url = f"https://graph.facebook.com/{settings.whatsapp_graph_version}/{phone_number_id}/messages"
    response = httpx.post(
        url,
        headers={"Authorization": f"Bearer {settings.whatsapp_access_token}"},
        json={
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to,
            "type": "text",
            "text": {"body": body, "preview_url": True},
        },
        timeout=15,
    )
    response.raise_for_status()
    return response.json()
