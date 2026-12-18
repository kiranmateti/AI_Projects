"""JSON shapes of the mobile app API. FastAPI publishes them at /docs and /openapi.json, so the
Android and iOS apps can generate their API clients from the spec."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..core.db import Household, Item, User
from ..core.scanning import Candidate

Location = Literal["pantry", "fridge", "freezer"]


class OtpRequest(BaseModel):
    phone: str = Field(examples=["+15551234567"], description="Full number with country code")


class OtpVerify(BaseModel):
    phone: str
    code: str = Field(min_length=4, max_length=8)
    # Used only when this sign-in creates a new account. Send the device's settings.
    name: str | None = Field(default=None, max_length=120)
    timezone: str | None = Field(default=None, examples=["Asia/Kolkata"])
    date_order: Literal["MDY", "DMY"] | None = None


class RefreshIn(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: int
    phone: str | None
    name: str | None
    timezone: str
    date_order: str
    household_id: int
    digest_enabled: bool
    digest_hour: int
    digest_channel: str
    whatsapp_linked: bool

    @classmethod
    def of(cls, u: User) -> "UserOut":
        return cls(id=u.id, phone=u.phone, name=u.name, timezone=u.timezone, date_order=u.date_order,
                   household_id=u.household_id, digest_enabled=u.digest_enabled, digest_hour=u.digest_hour,
                   digest_channel=u.digest_channel, whatsapp_linked=u.identity("whatsapp") is not None)


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class UserPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    timezone: str | None = None
    date_order: Literal["MDY", "DMY"] | None = None
    digest_enabled: bool | None = None
    digest_hour: int | None = Field(default=None, ge=0, le=23)
    digest_channel: Literal["auto", "whatsapp", "push", "both"] | None = None


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    num: int = Field(description="Short number shown in chat, e.g. 'used 3' on WhatsApp")
    name: str
    brand: str | None
    barcode: str | None
    category: str | None
    location: str
    quantity: float
    expiry: date | None
    expiry_estimated: bool
    days_left: int | None = None
    status: str
    added_by_user_id: int | None
    added_via: str | None
    added_at: datetime
    updated_at: datetime | None
    closed_at: datetime | None

    @classmethod
    def of(cls, it: Item, today: date) -> "ItemOut":
        out = cls.model_validate(it)
        out.days_left = (it.expiry - today).days if it.expiry else None
        return out


class ItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    brand: str | None = Field(default=None, max_length=120)
    barcode: str | None = Field(default=None, max_length=32)
    category: str | None = Field(default=None, max_length=60)
    location: Location | None = None
    quantity: float = Field(default=1, gt=0)
    expiry: date | None = Field(default=None, description="Leave empty to get a shelf-life estimate")


class ItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    location: Location | None = None
    quantity: float | None = Field(default=None, gt=0)
    expiry: date | None = None


class ExpiringOut(BaseModel):
    expired: list[ItemOut]
    soon: list[ItemOut]


class StatsOut(BaseModel):
    month: str
    used: int
    wasted: int
    used_pct: int | None


class CandidateOut(BaseModel):
    name: str | None
    brand: str | None
    barcode: str | None
    category: str | None
    expiry: date | None
    found: bool
    source: Literal["barcode", "photo"]

    @classmethod
    def of(cls, c: Candidate) -> "CandidateOut":
        return cls(**c.__dict__)


class ScanOut(BaseModel):
    candidates: list[CandidateOut] = Field(description="Show these to the person, then POST /items to save")


class MemberOut(BaseModel):
    id: int
    name: str | None


class HouseholdOut(BaseModel):
    id: int
    invite_code: str
    members: list[MemberOut]

    @classmethod
    def of(cls, hh: Household, members: list[User]) -> "HouseholdOut":
        return cls(id=hh.id, invite_code=hh.invite_code, members=[MemberOut(id=m.id, name=m.name) for m in members])


class JoinIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ChatOut(BaseModel):
    reply: str


class DeviceIn(BaseModel):
    platform: Literal["android", "ios"]
    push_token: str = Field(min_length=10, max_length=512)
    app_version: str | None = Field(default=None, max_length=32)
