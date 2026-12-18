"""Turn a product photo or a barcode into item candidates. Shared by WhatsApp and the app.

WhatsApp sends a photo, so the server decodes the barcode. The app can scan the barcode live on the
phone and send only the number, or send a photo like WhatsApp does when there is no barcode.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from . import assistant, products
from .barcode import decode_barcodes
from .dates import parse_date

log = logging.getLogger(__name__)


@dataclass
class Candidate:
    name: str | None
    brand: str | None
    barcode: str | None
    category: str | None
    expiry: date | None
    found: bool  # False when a barcode was read but the product is unknown
    source: str  # barcode | photo


async def from_barcode(s: Session, code: str) -> Candidate:
    p = await products.lookup(code, s)
    return Candidate(name=p.name if p.found else None, brand=p.brand, barcode=code, category=p.category,
                     expiry=None, found=p.found, source="barcode")


async def scan_image(s: Session, data: bytes, mime: str, today: date, date_order: str) -> list[Candidate]:
    """Barcodes first; with none, ask the vision model what the product is. Empty list if nothing found."""
    try:
        codes = decode_barcodes(data)
    except Exception as e:  # corrupt or unsupported image
        log.warning("barcode decode error: %s", e)
        codes = []
    if codes:
        return [await from_barcode(s, c) for c in codes]

    vr = await assistant.identify_image(data, mime)
    if vr and vr.is_food and vr.name:
        exp = parse_date(vr.expiry_text, today, date_order) if vr.expiry_text else None
        return [Candidate(name=vr.name, brand=vr.brand or None, barcode=None,
                          category=None if vr.category == "other" else vr.category,
                          expiry=exp, found=True, source="photo")]
    return []
