"""Database models and session helpers (SQLite locally, Postgres in production)."""
from __future__ import annotations

import secrets
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Iterator, Optional

from sqlalchemy import (
    Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

from ..config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Household(Base):
    __tablename__ = "households"
    id: Mapped[int] = mapped_column(primary_key=True)
    invite_code: Mapped[str] = mapped_column(String(12), unique=True, default=lambda: secrets.token_hex(3).upper())
    next_item_num: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    members: Mapped[list["User"]] = relationship(back_populates="household")
    items: Mapped[list["Item"]] = relationship(back_populates="household")


class User(Base):
    """A person, whatever front end they use. Channels attach to a user through Identity rows."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    # E.164, e.g. "+15551234567". Links a WhatsApp account and an app login to the same person.
    phone: Mapped[Optional[str]] = mapped_column(String(20), unique=True)
    name: Mapped[Optional[str]] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(64))
    date_order: Mapped[str] = mapped_column(String(3), default="MDY")
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    digest_enabled: Mapped[bool] = mapped_column(default=True)
    digest_hour: Mapped[int] = mapped_column(Integer, default=8)
    # auto (app push if the person has the app, else WhatsApp) | whatsapp | push | both
    digest_channel: Mapped[str] = mapped_column(String(10), default="auto")
    last_digest_on: Mapped[Optional[date]] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    household: Mapped[Household] = relationship(back_populates="members")
    identities: Mapped[list["Identity"]] = relationship(back_populates="user")
    devices: Mapped[list["Device"]] = relationship(back_populates="user")

    def identity(self, channel: str) -> Optional["Identity"]:
        return next((i for i in self.identities if i.channel == channel), None)


class Identity(Base):
    """How a user is reached on one messaging channel, plus that channel's own state.

    WhatsApp: external_id is the wa_id, channel_account is the business phone number ID that the person
    talks to. Telegram, SMS or others can be added later as new channel values.
    """
    __tablename__ = "identities"
    __table_args__ = (UniqueConstraint("channel", "external_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    channel: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(64))
    channel_account: Mapped[Optional[str]] = mapped_column(String(64))
    display_name: Mapped[Optional[str]] = mapped_column(String(120))
    last_inbound_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    # Chat state: item waiting for a date reply right after a single scan.
    pending_item_id: Mapped[Optional[int]] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    user: Mapped[User] = relationship(back_populates="identities")


class Device(Base):
    """A mobile app install that can receive push notifications (FCM for Android, APNs for iOS)."""
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    platform: Mapped[str] = mapped_column(String(10))  # android | ios
    push_token: Mapped[str] = mapped_column(String(512), unique=True)
    app_version: Mapped[Optional[str]] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    user: Mapped[User] = relationship(back_populates="devices")


class Item(Base):
    __tablename__ = "items"
    __table_args__ = (UniqueConstraint("household_id", "num"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id"), index=True)
    num: Mapped[int] = mapped_column(Integer)  # short number people type in chat, e.g. "used 3"
    name: Mapped[str] = mapped_column(String(200))
    brand: Mapped[Optional[str]] = mapped_column(String(120))
    barcode: Mapped[Optional[str]] = mapped_column(String(32), index=True)
    category: Mapped[Optional[str]] = mapped_column(String(60))
    location: Mapped[str] = mapped_column(String(10), default="pantry")  # pantry | fridge | freezer
    quantity: Mapped[float] = mapped_column(Float, default=1)
    expiry: Mapped[Optional[date]] = mapped_column(Date)
    expiry_estimated: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(10), default="active", index=True)  # active | used | wasted
    added_by_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    added_via: Mapped[Optional[str]] = mapped_column(String(20))  # whatsapp | app | ...
    added_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    household: Mapped[Household] = relationship(back_populates="items")


class ProductCache(Base):
    __tablename__ = "product_cache"
    barcode: Mapped[str] = mapped_column(String(32), primary_key=True)
    found: Mapped[bool] = mapped_column(default=False)
    name: Mapped[Optional[str]] = mapped_column(String(200))
    brand: Mapped[Optional[str]] = mapped_column(String(120))
    category: Mapped[Optional[str]] = mapped_column(String(60))
    raw_categories: Mapped[Optional[str]] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProcessedMessage(Base):
    """Webhook idempotency: Meta retries deliveries, so each message ID is handled once."""
    __tablename__ = "processed_messages"
    message_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class LoginCode(Base):
    """One-time login code for the mobile app. Only a hash of the code is stored."""
    __tablename__ = "login_codes"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RefreshToken(Base):
    """Long-lived app session. Rotated on every refresh; only a hash is stored."""
    __tablename__ = "refresh_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


_engine = None
_SessionLocal: sessionmaker | None = None


def init_db(url: str | None = None) -> None:
    global _engine, _SessionLocal
    url = url or get_settings().database_url
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    _engine = create_engine(url, **kwargs)
    _SessionLocal = sessionmaker(_engine, expire_on_commit=False)
    Base.metadata.create_all(_engine)


@contextmanager
def session_scope() -> Iterator[Session]:
    if _SessionLocal is None:
        init_db()
    s = _SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def mark_processed(s: Session, message_id: str) -> bool:
    """Return True if this message is new, False if it was already handled."""
    if s.get(ProcessedMessage, message_id):
        return False
    s.add(ProcessedMessage(message_id=message_id))
    s.flush()
    return True


def active_items(s: Session, household_id: int, location: str | None = None) -> list[Item]:
    q = select(Item).where(Item.household_id == household_id, Item.status == "active")
    if location:
        q = q.where(Item.location == location)
    items = list(s.scalars(q))
    items.sort(key=lambda i: (i.expiry is None, i.expiry or date.max, i.num))
    return items
