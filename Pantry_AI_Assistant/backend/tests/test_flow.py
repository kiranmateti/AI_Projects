import hashlib
import hmac
import json
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from pantry.channels.push import LogPushSender, PushNotifier
from pantry.channels.whatsapp.conversation import Inbound, process_batch
from pantry.channels.whatsapp.notifier import WhatsAppNotifier
from pantry.core import products
from pantry.core.db import Identity, Item, session_scope, utcnow
from pantry.core.digest import run_digest
from pantry.core.notify import NotificationRouter
from pantry.main import create_app

from .conftest import MILK, FakeWA, barcode_png



def txt(text, mid="m1", wa="15551234567", pn="PN_US"):
    return Inbound(id=mid, wa_id=wa, phone_number_id=pn, type="text", text=text)


async def run(wa, *msgs):
    return await process_batch(list(msgs), wa)


async def test_new_user_gets_welcome_once(no_ai):
    wa = FakeWA()
    pn, reply = await run(wa, txt("hi"))
    assert pn == "PN_US" and "Welcome" in reply and reply.count("Pantry Pal") == 1


async def test_scan_burst_gives_one_combined_reply(off_mock, no_ai):
    wa = FakeWA({"a": barcode_png(MILK), "b": barcode_png("5000159407236")})
    await run(wa, txt("hi"))
    msgs = [Inbound(id="i1", wa_id="15551234567", phone_number_id="PN_US", type="image", media_id="a"),
            Inbound(id="i2", wa_id="15551234567", phone_number_id="PN_US", type="image", media_id="b")]
    _, reply = await run(wa, *msgs)
    assert "Added:" in reply and "Whole Milk" in reply and "fridge" in reply
    assert "name 2" in reply  # unknown barcode prompts for a name
    _, reply = await run(wa, txt("name 2 Mango pickle"))
    assert "Mango pickle" in reply
    # the learned name is reused on the next scan of that barcode
    p = await products.lookup("5000159407236")
    assert p.found and p.name == "Mango pickle"


async def test_single_scan_then_date_reply_india_number(off_mock, no_ai):
    wa = FakeWA({"a": barcode_png(MILK)})
    await run(wa, txt("hi", pn="PN_IN", wa="919800000000"))
    _, reply = await run(wa, Inbound(id="i1", wa_id="919800000000", phone_number_id="PN_IN", type="image",
                                     media_id="a"))
    assert "Reply with the printed date (e.g. 20/12)" in reply
    _, reply = await run(wa, txt("25/12", wa="919800000000", pn="PN_IN"))
    assert "25 Dec" in reply
    with session_scope() as s:
        it = s.query(Item).one()
        assert it.expiry == date(2026, 12, 25) or it.expiry.month == 12 and it.expiry.day == 25
        assert not it.expiry_estimated


async def test_caption_sets_location_and_date(off_mock, no_ai):
    wa = FakeWA({"a": barcode_png(MILK)})
    await run(wa, txt("hi"))
    _, reply = await run(wa, Inbound(id="i1", wa_id="15551234567", phone_number_id="PN_US", type="image",
                                     media_id="a", text="freezer exp 2027-01-15"))
    assert "freezer" in reply and "est." not in reply


async def test_text_commands(no_ai):
    wa = FakeWA()
    await run(wa, txt("hi"))
    _, r = await run(wa, txt("add 2 eggs exp tomorrow fridge"))
    assert "#1 *eggs* x2" in r and "expires tomorrow" in r
    _, r = await run(wa, txt("add rice"))
    assert "#2 *rice*" in r and "pantry" in r
    _, r = await run(wa, txt("list"))
    assert "Fridge" in r and "Pantry" in r
    _, r = await run(wa, txt("expiring"))
    assert "eggs" in r and "rice" not in r
    _, r = await run(wa, txt("move 2 freezer"))
    assert "freezer" in r
    _, r = await run(wa, txt("used 1"))
    assert "Marked as used: eggs" in r
    _, r = await run(wa, txt("tossed 2, 9"))
    assert "tossed: rice" in r and "#9" in r
    _, r = await run(wa, txt("stats"))
    assert "1* used" in r and "1* tossed" in r
    _, r = await run(wa, txt("digest at 7am"))
    assert "7:00" in r
    _, r = await run(wa, txt("how should I store cilantro?"))
    assert r == "AI: try a frittata"


async def test_household_sharing(no_ai):
    wa = FakeWA()
    await run(wa, txt("hi"))
    await run(wa, txt("add yogurt fridge"))
    _, r = await run(wa, txt("invite"))
    code = r.split("join ")[1].split("*")[0]
    await run(wa, txt("hi", wa="15559990000"))
    _, r = await run(wa, txt(f"join {code}", wa="15559990000"))
    assert "joined" in r
    _, r = await run(wa, txt("list", wa="15559990000"))
    assert "yogurt" in r


def _wa_ident(s, wa_id="15551234567"):
    return s.query(Identity).filter_by(channel="whatsapp", external_id=wa_id).one()


def _ny_8am_today():
    today = datetime.now(ZoneInfo("America/New_York")).date()
    return datetime(today.year, today.month, today.day, 8, 1, tzinfo=ZoneInfo("America/New_York"))


async def test_digest_text_in_window_template_outside(no_ai):
    wa = FakeWA()
    router = NotificationRouter([WhatsAppNotifier(wa), PushNotifier(LogPushSender())])
    await run(wa, txt("hi"))
    await run(wa, txt("add milk exp tomorrow fridge"))
    now = _ny_8am_today()
    with session_scope() as s:
        _wa_ident(s).last_inbound_at = utcnow()
    assert await run_digest(router, now) == 1
    assert wa.sent[-1]["kind"] == "text" and "milk" in wa.sent[-1]["text"]
    assert await run_digest(router, now) == 0  # once a day
    with session_scope() as s:
        ident = _wa_ident(s)
        ident.last_inbound_at, ident.user.last_digest_on = utcnow() - timedelta(days=2), None
    assert await run_digest(router, now) == 1
    t = wa.sent[-1]
    assert t["kind"] == "template" and t["name"] == "pantry_expiry_digest" and t["from"] == "PN_US"


def _signed(body: dict):
    raw = json.dumps(body).encode()
    sig = "sha256=" + hmac.new(b"test-secret", raw, hashlib.sha256).hexdigest()
    return raw, {"X-Hub-Signature-256": sig, "Content-Type": "application/json"}


def _payload(mid, text, pnid="PN_IN", wa="919800000000"):
    return {"object": "whatsapp_business_account", "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"display_phone_number": "x", "phone_number_id": pnid},
        "contacts": [{"profile": {"name": "Asha"}, "wa_id": wa}],
        "messages": [{"from": wa, "id": mid, "timestamp": "1", "type": "text", "text": {"body": text}}]}}]}]}


def test_webhook_end_to_end(no_ai):
    wa = FakeWA()
    app = create_app(wa=wa, start_scheduler=False)
    with TestClient(app) as c:
        assert c.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me",
                                         "hub.challenge": "123"}).text == "123"
        assert c.get("/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "no",
                                         "hub.challenge": "1"}).status_code == 403
        raw, h = _signed(_payload("w1", "hi"))
        assert c.post("/webhook", content=raw, headers={**h, "X-Hub-Signature-256": "sha256=bad"}).status_code == 401
        assert c.post("/webhook", content=raw, headers=h).status_code == 200
        assert c.post("/webhook", content=raw, headers=h).status_code == 200  # retry is ignored
        raw2, h2 = _signed(_payload("w2", "add paneer fridge"))
        c.post("/webhook", content=raw2, headers=h2)
        time.sleep(0.4)
    texts = [m for m in wa.sent if m["kind"] == "text"]
    assert len(texts) == 1, texts  # both messages answered in one reply
    assert texts[0]["from"] == "PN_IN" and texts[0]["to"] == "919800000000"
    assert "Welcome" in texts[0]["text"] and "paneer" in texts[0]["text"]
    assert wa.read == ["w1", "w2"]
