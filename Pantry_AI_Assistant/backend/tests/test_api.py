"""Mobile app REST API, and that it shares accounts and pantries with WhatsApp."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from pantry.channels.push import LogPushSender, PushNotifier
from pantry.channels.whatsapp.notifier import WhatsAppNotifier
from pantry.core.db import User, session_scope
from pantry.core.digest import run_digest
from pantry.core.notify import NotificationRouter
from pantry.main import create_app

from .conftest import MILK, FakeWA, barcode_png
from .test_flow import _ny_8am_today, run, txt


@pytest.fixture
def wa():
    return FakeWA()


@pytest.fixture
def push():
    return LogPushSender()


@pytest.fixture
def client(wa, push):
    app = create_app(wa=wa, push=push, start_scheduler=False)
    with TestClient(app) as c:
        yield c


def login(c, wa, phone="+15551234567", **extra):
    assert c.post("/api/v1/auth/otp/request", json={"phone": phone}).status_code == 202
    code = [m for m in wa.sent if m["kind"] == "login_code"][-1]["code"]
    r = c.post("/api/v1/auth/otp/verify", json={"phone": phone, "code": code, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def auth(tokens):
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_requires_token(client):
    assert client.get("/api/v1/items").status_code == 401
    assert client.get("/api/v1/items", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_login_code_sent_on_whatsapp_and_checked(client, wa):
    r = client.post("/api/v1/auth/otp/request", json={"phone": "+91 98000 00000"})
    assert r.status_code == 202
    sent = wa.sent[-1]
    assert sent["kind"] == "login_code" and sent["to"] == "919800000000" and sent["from"] == "PN_US"
    # resend is throttled
    assert client.post("/api/v1/auth/otp/request", json={"phone": "+919800000000"}).status_code == 429
    # wrong code fails, and attempts are limited
    for _ in range(5):
        assert client.post("/api/v1/auth/otp/verify",
                           json={"phone": "+919800000000", "code": "000000" if sent["code"] != "000000"
                                 else "111111"}).status_code == 401
    assert client.post("/api/v1/auth/otp/verify",
                       json={"phone": "+919800000000", "code": sent["code"]}).status_code == 401
    assert client.post("/api/v1/auth/otp/request", json={"phone": "123"}).status_code == 422


def test_new_app_user_settings_and_refresh(client, wa):
    t = login(client, wa, timezone="Asia/Kolkata", date_order="DMY", name="Asha")
    assert t["user"]["timezone"] == "Asia/Kolkata" and t["user"]["date_order"] == "DMY"
    assert t["user"]["whatsapp_linked"] is False
    r = client.patch("/api/v1/me", headers=auth(t), json={"digest_hour": 7, "digest_channel": "push"})
    assert r.json()["digest_hour"] == 7 and r.json()["digest_channel"] == "push"
    assert client.patch("/api/v1/me", headers=auth(t), json={"timezone": "Mars/Base"}).status_code == 422
    t2 = client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).json()
    assert client.get("/api/v1/me", headers=auth(t2)).status_code == 200
    # refresh tokens rotate: the old one no longer works
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401
    assert client.post("/api/v1/auth/logout", json={"refresh_token": t2["refresh_token"]}).status_code == 204
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": t2["refresh_token"]}).status_code == 401


async def test_app_and_whatsapp_share_one_account(client, wa, no_ai):
    # The person already uses WhatsApp and has an item there
    await run(wa, txt("hi"))
    await run(wa, txt("add yogurt fridge"))
    t = login(client, wa, phone="+15551234567")
    assert t["user"]["whatsapp_linked"] is True
    items = client.get("/api/v1/items", headers=auth(t)).json()
    assert [i["name"] for i in items] == ["yogurt"]
    # An item added in the app shows up in WhatsApp
    r = client.post("/api/v1/items", headers=auth(t), json={"name": "Paneer", "location": "fridge",
                                                            "expiry": str(date.today() + timedelta(days=9))})
    assert r.status_code == 201 and r.json()["num"] == 2 and r.json()["added_via"] == "app"
    _, reply = await run(wa, txt("list"))
    assert "Paneer" in reply and "yogurt" in reply
    # and a WhatsApp action is visible in the app
    await run(wa, txt("used 1"))
    active = client.get("/api/v1/items", headers=auth(t)).json()
    assert [i["name"] for i in active] == ["Paneer"]
    used = client.get("/api/v1/items", params={"status": "used"}, headers=auth(t)).json()
    assert [i["name"] for i in used] == ["yogurt"]


def test_item_lifecycle(client, wa):
    t = login(client, wa, timezone="UTC")
    h = auth(t)
    soon = str(date.today() + timedelta(days=1))
    milk = client.post("/api/v1/items", headers=h, json={"name": "Milk", "expiry": soon, "location": "fridge"}).json()
    rice = client.post("/api/v1/items", headers=h, json={"name": "Rice", "category": "dry"}).json()
    assert rice["expiry_estimated"] is True and rice["location"] == "pantry"
    assert milk["days_left"] == 1 and milk["expiry_estimated"] is False
    assert client.post("/api/v1/items", headers=h, json={"name": "x", "location": "garage"}).status_code == 422

    exp = client.get("/api/v1/items/expiring", headers=h).json()
    assert [i["name"] for i in exp["soon"]] == ["Milk"] and exp["expired"] == []

    r = client.patch(f"/api/v1/items/{rice['id']}", headers=h, json={"location": "freezer", "quantity": 2})
    assert r.json()["location"] == "freezer" and r.json()["quantity"] == 2
    assert client.post(f"/api/v1/items/{milk['id']}/used", headers=h).json()["status"] == "used"
    assert client.post(f"/api/v1/items/{milk['id']}/used", headers=h).status_code == 409
    assert client.post(f"/api/v1/items/{rice['id']}/tossed", headers=h).json()["status"] == "wasted"
    assert client.post(f"/api/v1/items/{rice['id']}/restore", headers=h).json()["status"] == "active"
    st = client.get("/api/v1/stats", headers=h).json()
    assert st["used"] == 1 and st["wasted"] == 0 and st["used_pct"] == 100


def test_households_are_isolated_and_joinable(client, wa):
    a = login(client, wa, phone="+15550000001")
    b = login(client, wa, phone="+15550000002")
    it = client.post("/api/v1/items", headers=auth(a), json={"name": "Eggs"}).json()
    assert client.get(f"/api/v1/items/{it['id']}", headers=auth(b)).status_code == 404
    assert client.post(f"/api/v1/items/{it['id']}/used", headers=auth(b)).status_code == 404
    code = client.get("/api/v1/household", headers=auth(a)).json()["invite_code"]
    assert client.post("/api/v1/household/join", headers=auth(b), json={"code": "ZZZZZZ"}).status_code == 404
    hh = client.post("/api/v1/household/join", headers=auth(b), json={"code": code.lower()}).json()
    assert len(hh["members"]) == 2
    assert [i["name"] for i in client.get("/api/v1/items", headers=auth(b)).json()] == ["Eggs"]


def test_barcode_lookup_and_photo_scan(client, wa, off_mock):
    h = auth(login(client, wa))
    r = client.get(f"/api/v1/products/{MILK}", headers=h).json()
    assert r["found"] and r["name"] == "Whole Milk" and r["category"] == "dairy"
    unknown = client.get("/api/v1/products/5000159407236", headers=h).json()
    assert unknown["found"] is False
    # The app saves an unknown product with a name the person typed; the catalog learns it
    client.post("/api/v1/items", headers=h, json={"name": "Mango pickle", "barcode": "5000159407236"})
    assert client.get("/api/v1/products/5000159407236", headers=h).json()["name"] == "Mango pickle"

    r = client.post("/api/v1/scan", headers=h, files={"image": ("p.png", barcode_png(MILK), "image/png")})
    assert r.status_code == 200
    assert r.json()["candidates"][0]["barcode"] == MILK and r.json()["candidates"][0]["source"] == "barcode"
    assert client.post("/api/v1/scan", headers=h,
                       files={"image": ("p.txt", b"hello", "text/plain")}).status_code == 415


def test_assistant_uses_app_channel(client, wa, no_ai, monkeypatch):
    from pantry.core import assistant
    seen = {}

    async def fake(q, summary, history=None, channel="whatsapp"):
        seen.update(q=q, channel=channel, summary=summary)
        return "Make a frittata."

    monkeypatch.setattr(assistant, "answer", fake)
    h = auth(login(client, wa))
    client.post("/api/v1/items", headers=h, json={"name": "Spinach", "category": "produce"})
    r = client.post("/api/v1/assistant/chat", headers=h, json={"message": "what can I cook?"})
    assert r.json()["reply"] == "Make a frittata."
    assert seen["channel"] == "app" and "Spinach" in seen["summary"]


async def test_digest_goes_to_app_push_when_installed(client, wa, push, no_ai):
    router = NotificationRouter([WhatsAppNotifier(wa), PushNotifier(push)])
    await run(wa, txt("hi"))  # WhatsApp user ...
    await run(wa, txt("add milk exp tomorrow fridge"))
    h = auth(login(client, wa, phone="+15551234567"))  # ... who also installs the app
    assert client.post("/api/v1/devices", headers=h,
                       json={"platform": "android", "push_token": "fcm-token-123456"}).status_code == 204
    wa.sent.clear()
    assert await run_digest(router, _ny_8am_today()) == 1
    assert len(push.sent) == 1 and "milk" in push.sent[0][2].body
    assert not [m for m in wa.sent if m["kind"] in ("text", "template")]  # auto: app only, no double alert

    # "both" sends on both channels
    client.patch("/api/v1/me", headers=h, json={"digest_channel": "both"})
    with session_scope() as s:
        s.query(User).one().last_digest_on = None
    assert await run_digest(router, _ny_8am_today()) == 1
    assert len(push.sent) == 2 and [m for m in wa.sent if m["kind"] in ("text", "template")]

    # removing the device falls back to WhatsApp
    client.delete("/api/v1/devices/fcm-token-123456", headers=h)
    client.patch("/api/v1/me", headers=h, json={"digest_channel": "auto"})
    with session_scope() as s:
        s.query(User).one().last_digest_on = None
    wa.sent.clear()
    assert await run_digest(router, _ny_8am_today()) == 1
    assert len(push.sent) == 2 and [m for m in wa.sent if m["kind"] in ("text", "template")]


def test_openapi_lists_app_routes(client):
    paths = client.get("/openapi.json").json()["paths"]
    for p in ("/api/v1/auth/otp/request", "/api/v1/items", "/api/v1/scan", "/api/v1/devices"):
        assert p in paths
    assert "/webhook" not in paths
