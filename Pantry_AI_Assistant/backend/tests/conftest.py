import io
import os

import httpx
import pytest
import respx
import zxingcpp
from PIL import Image

os.environ.setdefault("WHATSAPP_APP_SECRET", "test-secret")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "verify-me")
os.environ.setdefault("WHATSAPP_TOKEN", "test-token")
os.environ.setdefault("PHONE_NUMBERS", '{"PN_US": {"label": "US", "timezone": "America/New_York", "date_order": "MDY"},'
                      ' "PN_IN": {"label": "IN", "timezone": "Asia/Kolkata", "date_order": "DMY", "template_language": "en"}}')
os.environ.setdefault("BATCH_WINDOW_SECONDS", "0.05")
os.environ.setdefault("AI_ENABLED", "true")
os.environ.setdefault("ANTHROPIC_API_KEY", "test")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-that-is-long-enough-for-hs256")

from pantry.core import db  # noqa: E402
from pantry.config import get_settings  # noqa: E402
from pantry.core import assistant as ai  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    get_settings.cache_clear()
    url = f"sqlite:///{tmp_path}/test.db"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    db.init_db(url)
    yield


class FakeWA:
    def __init__(self, media: dict[str, bytes] | None = None):
        self.media = media or {}
        self.sent: list[dict] = []
        self.read: list[str] = []

    async def send_text(self, pnid, to, text, reply_to=None):
        self.sent.append({"kind": "text", "from": pnid, "to": to, "text": text})
        return {}

    async def send_template(self, pnid, to, name, language, body_params):
        self.sent.append({"kind": "template", "from": pnid, "to": to, "name": name, "lang": language,
                          "params": body_params})
        return {}

    async def send_login_code(self, pnid, to, code, name, language):
        self.sent.append({"kind": "login_code", "from": pnid, "to": to, "code": code, "name": name})
        return {}

    async def mark_read(self, pnid, mid):
        self.read.append(mid)

    async def download_media(self, media_id, max_bytes=0):
        return self.media[media_id], "image/png"


@pytest.fixture
def fake_wa():
    return FakeWA()


def barcode_png(code: str, fmt=zxingcpp.BarcodeFormat.EAN13) -> bytes:
    bc = zxingcpp.create_barcode(code, fmt)
    mv = memoryview(zxingcpp.write_barcode_to_image(bc, scale=4))
    img = Image.frombytes("L", (mv.shape[1], mv.shape[0]), mv.tobytes())
    canvas = Image.new("RGB", (img.width + 200, img.height + 200), "white")
    canvas.paste(img, (100, 100))
    buf = io.BytesIO()
    canvas.save(buf, "PNG")
    return buf.getvalue()


MILK = "4006381333931"


@pytest.fixture
def off_mock():
    with respx.mock(assert_all_called=False) as r:
        r.get(f"https://world.openfoodfacts.org/api/v2/product/{MILK}.json").mock(return_value=httpx.Response(
            200, json={"status": 1, "product": {"product_name": "Whole Milk", "brands": "Happy Cow",
                                                "categories_tags": ["en:dairies", "en:milks"]}}))
        r.get(url__regex=r".*/api/v2/product/\d+\.json").mock(return_value=httpx.Response(
            404, json={"status": 0}))
        yield r


@pytest.fixture
def no_ai(monkeypatch):
    calls = []

    async def fake_answer(q, summary, history=None, channel="whatsapp"):
        calls.append((q, summary))
        return "AI: try a frittata"

    async def fake_identify(data, mime):
        return None

    monkeypatch.setattr(ai, "answer", fake_answer)
    monkeypatch.setattr(ai, "identify_image", fake_identify)
    return calls
