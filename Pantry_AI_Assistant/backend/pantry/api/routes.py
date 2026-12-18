"""REST API v1 for the Android and iOS apps. Every route works on the signed-in person's household."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..core import assistant, households, inventory, scanning
from ..core.db import Device, Item, ProductCache, User, utcnow
from ..core.inventory import Invalid, NotFound
from ..core.users import local_today, valid_timezone
from .auth import current_user, db
from .schemas import (
    CandidateOut, ChatIn, ChatOut, DeviceIn, ExpiringOut, HouseholdOut, ItemCreate, ItemOut, ItemPatch, JoinIn,
    ScanOut, StatsOut, UserOut, UserPatch,
)

VIA = "app"
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp", "image/heic", "image/heif")


def _item(s: Session, user: User, item_id: int) -> Item:
    try:
        return inventory.get_item(s, user, item_id=item_id)
    except NotFound:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "item not found")


def _bad(e: Exception) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))


def router() -> APIRouter:
    r = APIRouter()

    # ---------- me ----------

    @r.get("/me", response_model=UserOut, tags=["me"])
    def me(user: User = Depends(current_user)):
        return UserOut.of(user)

    @r.patch("/me", response_model=UserOut, tags=["me"])
    def update_me(body: UserPatch, user: User = Depends(current_user)):
        data = body.model_dump(exclude_unset=True, exclude_none=True)
        if "timezone" in data and not valid_timezone(data["timezone"]):
            raise _bad(ValueError("unknown time zone"))
        for k, v in data.items():
            setattr(user, k, v)
        return UserOut.of(user)

    # ---------- items ----------

    @r.get("/items", response_model=list[ItemOut], tags=["items"])
    def list_items(location: str | None = None, status_: str = Query("active", alias="status"),
                   user: User = Depends(current_user), s: Session = Depends(db)):
        today = local_today(user)
        try:
            return [ItemOut.of(i, today) for i in inventory.list_items(s, user, location, status_)]
        except Invalid as e:
            raise _bad(e)

    @r.post("/items", response_model=ItemOut, status_code=status.HTTP_201_CREATED, tags=["items"])
    def create_item(body: ItemCreate, user: User = Depends(current_user), s: Session = Depends(db)):
        today = local_today(user)
        try:
            it = inventory.add_item(s, user, today, body.name, brand=body.brand, barcode=body.barcode,
                                    category=body.category, location=body.location, quantity=body.quantity,
                                    expiry=body.expiry, via=VIA)
        except Invalid as e:
            raise _bad(e)
        if body.barcode and body.name:
            _learn_name(s, it)
        return ItemOut.of(it, today)

    @r.get("/items/expiring", response_model=ExpiringOut, tags=["items"])
    def expiring(days: int | None = Query(None, ge=0, le=60), user: User = Depends(current_user),
                 s: Session = Depends(db)):
        today = local_today(user)
        expired, soon = inventory.expiring(s, user, today, days)
        return ExpiringOut(expired=[ItemOut.of(i, today) for i in expired], soon=[ItemOut.of(i, today) for i in soon])

    @r.get("/items/{item_id}", response_model=ItemOut, tags=["items"])
    def get_item(item_id: int, user: User = Depends(current_user), s: Session = Depends(db)):
        return ItemOut.of(_item(s, user, item_id), local_today(user))

    @r.patch("/items/{item_id}", response_model=ItemOut, tags=["items"])
    def update_item(item_id: int, body: ItemPatch, user: User = Depends(current_user), s: Session = Depends(db)):
        it, today = _item(s, user, item_id), local_today(user)
        fields = body.model_fields_set
        try:
            if "name" in fields and body.name:
                inventory.rename_item(s, it, body.name)
            if "location" in fields and body.location:
                inventory.move_item(it, body.location, today)
            if "quantity" in fields and body.quantity:
                it.quantity = body.quantity
            if "expiry" in fields:
                if body.expiry:
                    inventory.set_expiry(it, body.expiry)
                else:
                    raise Invalid("expiry can't be cleared")
        except Invalid as e:
            raise _bad(e)
        it.updated_at = utcnow()
        return ItemOut.of(it, today)

    def _close(item_id: int, outcome: str, user: User, s: Session) -> ItemOut:
        it = _item(s, user, item_id)
        if not inventory.close_item(it, outcome):
            raise HTTPException(status.HTTP_409_CONFLICT, f"item is already {it.status}")
        return ItemOut.of(it, local_today(user))

    @r.post("/items/{item_id}/used", response_model=ItemOut, tags=["items"], summary="Mark as used up")
    def mark_used(item_id: int, user: User = Depends(current_user), s: Session = Depends(db)):
        return _close(item_id, "used", user, s)

    @r.post("/items/{item_id}/tossed", response_model=ItemOut, tags=["items"], summary="Mark as thrown away")
    def mark_tossed(item_id: int, user: User = Depends(current_user), s: Session = Depends(db)):
        return _close(item_id, "wasted", user, s)

    @r.post("/items/{item_id}/restore", response_model=ItemOut, tags=["items"], summary="Undo used or tossed")
    def restore(item_id: int, user: User = Depends(current_user), s: Session = Depends(db)):
        it = _item(s, user, item_id)
        inventory.reopen_item(it)
        return ItemOut.of(it, local_today(user))

    @r.get("/stats", response_model=StatsOut, tags=["items"], summary="Used vs tossed this month")
    def stats(user: User = Depends(current_user), s: Session = Depends(db)):
        today = local_today(user)
        st = inventory.month_stats(s, user, today)
        return StatsOut(month=today.strftime("%Y-%m"), used=st.used, wasted=st.wasted, used_pct=st.used_pct)

    # ---------- scanning ----------

    @r.get("/products/{barcode}", response_model=CandidateOut, tags=["scan"],
           summary="Look up a barcode the app scanned live with the camera")
    async def product(barcode: str, user: User = Depends(current_user), s: Session = Depends(db)):
        if not barcode.isdigit() or not 6 <= len(barcode) <= 14:
            raise _bad(ValueError("barcode must be 6 to 14 digits"))
        code = "0" + barcode if len(barcode) == 12 else barcode  # UPC-A to EAN-13, as the photo decoder does
        return CandidateOut.of(await scanning.from_barcode(s, code))

    @r.post("/scan", response_model=ScanOut, tags=["scan"],
            summary="Read barcodes or the product from a photo (no barcode, or the barcode is unreadable)")
    async def scan(image: UploadFile = File(...), user: User = Depends(current_user), s: Session = Depends(db)):
        mime = (image.content_type or "image/jpeg").lower()
        if mime not in IMAGE_TYPES:
            raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "send a JPEG, PNG, WebP or HEIC photo")
        data = await image.read(get_settings().max_upload_bytes + 1)
        if len(data) > get_settings().max_upload_bytes:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "photo is too large")
        cands = await scanning.scan_image(s, data, mime, local_today(user), user.date_order)
        return ScanOut(candidates=[CandidateOut.of(c) for c in cands])

    # ---------- household ----------

    @r.get("/household", response_model=HouseholdOut, tags=["household"])
    def household(user: User = Depends(current_user), s: Session = Depends(db)):
        return HouseholdOut.of(households.get_household(s, user), households.members(s, user))

    @r.post("/household/join", response_model=HouseholdOut, tags=["household"],
            summary="Join a family pantry with the invite code from WhatsApp or the app")
    def join(body: JoinIn, user: User = Depends(current_user), s: Session = Depends(db)):
        res = households.join(s, user, body.code)
        if res == households.JoinResult.bad_code:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "invite code not found")
        return HouseholdOut.of(households.get_household(s, user), households.members(s, user))

    # ---------- assistant ----------

    @r.post("/assistant/chat", response_model=ChatOut, tags=["assistant"],
            summary="Storage, food safety and cooking questions, answered with the household's pantry")
    async def chat(body: ChatIn, user: User = Depends(current_user), s: Session = Depends(db)):
        summary = inventory.pantry_summary(s, user, local_today(user))
        return ChatOut(reply=await assistant.answer(body.message, summary, channel="app"))

    # ---------- push devices ----------

    @r.post("/devices", status_code=status.HTTP_204_NO_CONTENT, tags=["devices"],
            summary="Register this install for push notifications")
    def register_device(body: DeviceIn, user: User = Depends(current_user), s: Session = Depends(db)):
        d = s.scalar(select(Device).where(Device.push_token == body.push_token))
        if d is None:
            d = Device(user_id=user.id, platform=body.platform, push_token=body.push_token)
            s.add(d)
        d.user_id, d.platform, d.app_version, d.last_seen_at = user.id, body.platform, body.app_version, utcnow()

    @r.delete("/devices/{push_token}", status_code=status.HTTP_204_NO_CONTENT, tags=["devices"])
    def remove_device(push_token: str, user: User = Depends(current_user), s: Session = Depends(db)):
        d = s.scalar(select(Device).where(Device.push_token == push_token, Device.user_id == user.id))
        if d:
            s.delete(d)

    return r


def _learn_name(s: Session, it: Item) -> None:
    """When the app saves a scanned barcode with a name the person typed, remember it for next time."""
    c = s.get(ProductCache, it.barcode)
    if c is None or not c.found:
        inventory.rename_item(s, it, it.name)
