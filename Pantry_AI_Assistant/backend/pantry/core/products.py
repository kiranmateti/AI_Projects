"""Product lookup by barcode through Open Food Facts, cached in the database."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from .db import ProductCache, session_scope, utcnow

log = logging.getLogger(__name__)
CACHE_TTL = timedelta(days=30)
MISS_TTL = timedelta(days=2)


@dataclass
class Product:
    barcode: str
    name: str | None
    brand: str | None
    category: str | None
    found: bool


# Order matters: first match wins. Values map to shelf_life categories.
_CATEGORY_KEYWORDS = [
    ("frozen", "frozen"), ("ice-cream", "frozen"),
    ("milk", "dairy"), ("yogurt", "dairy"), ("yoghurt", "dairy"), ("cheese", "cheese"), ("butter", "dairy"),
    ("cream", "dairy"), ("egg", "eggs"),
    ("meat", "meat"), ("poultry", "meat"), ("chicken", "meat"), ("fish", "seafood"), ("seafood", "seafood"),
    ("bread", "bread"), ("bakery", "bread"),
    ("fruit", "produce"), ("vegetable", "produce"), ("salad", "produce"),
    ("juice", "juice"), ("beverage", "beverage"), ("drink", "beverage"),
    ("sauce", "condiment"), ("condiment", "condiment"), ("spread", "condiment"),
    ("canned", "canned"), ("tinned", "canned"),
    ("cereal", "dry"), ("pasta", "dry"), ("rice", "dry"), ("flour", "dry"), ("snack", "snack"),
    ("biscuit", "snack"), ("cookie", "snack"), ("chips", "snack"), ("spice", "spice"),
]


def classify(categories_text: str) -> str | None:
    text = categories_text.lower()
    for needle, cat in _CATEGORY_KEYWORDS:
        if needle in text:
            return cat
    return None


async def _fetch_off(barcode: str, http: httpx.AsyncClient) -> Product:
    st = get_settings()
    url = f"{st.openfoodfacts_base}/api/v2/product/{barcode}.json"
    params = {"fields": "product_name,product_name_en,brands,categories_tags,categories"}
    r = await http.get(url, params=params, headers={"User-Agent": st.user_agent}, timeout=10)
    if r.status_code == 404:
        return Product(barcode, None, None, None, False)
    r.raise_for_status()
    data = r.json()
    p = data.get("product") or {}
    if data.get("status") != 1 or not p:
        return Product(barcode, None, None, None, False)
    name = (p.get("product_name_en") or p.get("product_name") or "").strip() or None
    brand = (p.get("brands") or "").split(",")[0].strip() or None
    cats = " ".join(p.get("categories_tags") or []) + " " + (p.get("categories") or "") + " " + (name or "")
    return Product(barcode, name, brand, classify(cats), bool(name))


async def lookup(barcode: str, s: Session | None = None, http: httpx.AsyncClient | None = None) -> Product:
    """Look up a barcode. Pass the caller's session so SQLite isn't locked by a second writer."""
    if s is None:
        with session_scope() as own:
            return await lookup(barcode, own, http)
    c = s.get(ProductCache, barcode)
    if c and utcnow() - c.fetched_at < (CACHE_TTL if c.found else MISS_TTL):
        return Product(barcode, c.name, c.brand, c.category, c.found)
    own = http is None
    http = http or httpx.AsyncClient()
    try:
        product = await _fetch_off(barcode, http)
    except httpx.HTTPError as e:
        log.warning("Open Food Facts lookup failed for %s: %s", barcode, e)
        return Product(barcode, None, None, None, False)
    finally:
        if own:
            await http.aclose()
    c = c or ProductCache(barcode=barcode)
    c.found, c.name, c.brand, c.category, c.fetched_at = product.found, product.name, product.brand, product.category, utcnow()
    s.merge(c)
    s.flush()
    return product
