import json

import anthropic
import httpx2

from pantry.core import assistant as ai


def _msg(text, stop="end_turn"):
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": text}], "stop_reason": stop, "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 5}}


def _install(reply):
    """Point the module's Claude client at a fake transport and record requests."""
    calls = []

    def handler(request):
        calls.append(request)
        return httpx2.Response(200, json=reply)

    ai._client = anthropic.AsyncAnthropic(api_key="test", max_retries=0,
                                          http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)))
    return calls


async def test_answer_sends_scoped_prompt_with_pantry():
    calls = _install(_msg("Wrap it in a damp towel."))
    out = await ai.answer("how to store cilantro", "- cilantro (fridge, 2d left)")
    assert out == "Wrap it in a damp towel."
    body = json.loads(calls[0].content)
    assert body["model"] == "claude-opus-5-5" and body["fallbacks"] == "default"
    assert "pantry and kitchen topics" in body["system"][0]["text"]
    assert "cilantro (fridge" in body["messages"][0]["content"]
    assert "server-side-fallback-2026-07-01" in calls[0].headers["anthropic-beta"]


async def test_answer_refusal_is_polite():
    _install(_msg("", "refusal"))
    assert "pantry and kitchen" in await ai.answer("something off topic", "")


async def test_identify_image_parses_json():
    data = {"is_food": True, "name": "Bananas", "brand": "", "category": "produce", "expiry_text": ""}
    calls = _install(_msg(json.dumps(data)))
    r = await ai.identify_image(b"\x89PNG...", "image/png")
    assert r.name == "Bananas" and r.category == "produce"
    body = json.loads(calls[0].content)
    assert body["output_config"]["format"]["type"] == "json_schema"


async def test_app_channel_uses_app_style():
    calls = _install(_msg("Use **spinach** first."))
    await ai.answer("what to cook", "- spinach", channel="app")
    system = json.loads(calls[0].content)["system"][0]["text"]
    assert "mobile app" in system and "pantry and kitchen topics" in system and "WhatsApp" not in system
