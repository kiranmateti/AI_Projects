"""Mobile app sign-in: phone number + one-time code, then short access tokens and rotating refresh tokens.

The code goes out as a WhatsApp Authentication template, which every user of this product already has,
so no SMS provider is needed to start. A verified phone links the app to the same account and pantry
the person already uses on WhatsApp.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import timedelta
from typing import Protocol

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..core.db import LoginCode, RefreshToken, User, session_scope, utcnow
from ..core.users import InvalidPhone, get_or_create_by_phone, normalize_phone
from .schemas import OtpRequest, OtpVerify, RefreshIn, TokenOut, UserOut

log = logging.getLogger(__name__)
ALG = "HS256"
_dev_secret: str | None = None


def jwt_secret() -> str:
    global _dev_secret
    st = get_settings()
    if st.jwt_secret:
        return st.jwt_secret
    if _dev_secret is None:
        log.warning("JWT_SECRET is not set: using a random secret, app sessions end on restart")
        _dev_secret = secrets.token_urlsafe(48)
    return _dev_secret


def _hash(value: str) -> str:
    return hmac.new(jwt_secret().encode(), value.encode(), hashlib.sha256).hexdigest()


# ---------- code delivery ----------

class LoginCodeSender(Protocol):
    async def send(self, phone: str, code: str) -> bool: ...


class WhatsAppCodeSender:
    def __init__(self, wa):
        self.wa = wa

    async def send(self, phone: str, code: str) -> bool:
        st = get_settings()
        if st.otp_dev_log:
            log.warning("DEV login code for ...%s: %s", phone[-4:], code)
            return True
        if not st.otp_sender:
            log.error("no WhatsApp number configured to send login codes")
            return False
        try:
            await self.wa.send_login_code(st.otp_sender, phone.lstrip("+"), code, st.otp_whatsapp_template,
                                          st.otp_template_language)
            return True
        except Exception as e:
            log.error("login code to ...%s failed: %s", phone[-4:], e)
            return False


# ---------- tokens ----------

def issue_tokens(s: Session, user: User) -> TokenOut:
    st = get_settings()
    now = utcnow()
    access = jwt.encode({"sub": str(user.id), "iat": now, "exp": now + timedelta(minutes=st.access_token_minutes),
                         "typ": "access"}, jwt_secret(), algorithm=ALG)
    refresh = secrets.token_urlsafe(48)
    s.add(RefreshToken(user_id=user.id, token_hash=_hash(refresh),
                       expires_at=now + timedelta(days=st.refresh_token_days)))
    s.flush()
    return TokenOut(access_token=access, refresh_token=refresh, expires_in=st.access_token_minutes * 60,
                    user=UserOut.of(user))


_bearer = HTTPBearer(auto_error=False)


def current_user_id(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> int:
    if not creds:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    try:
        claims = jwt.decode(creds.credentials, jwt_secret(), algorithms=[ALG])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "token expired", headers={"WWW-Authenticate": "Bearer"})
    except jwt.InvalidTokenError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token", headers={"WWW-Authenticate": "Bearer"})
    if claims.get("typ") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid token")
    return int(claims["sub"])


def db():
    with session_scope() as s:
        yield s


def current_user(uid: int = Depends(current_user_id), s: Session = Depends(db)) -> User:
    user = s.scalar(select(User).where(User.id == uid).options(selectinload(User.identities)))
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "account not found")
    return user


# ---------- routes ----------

def router() -> APIRouter:
    r = APIRouter(prefix="/auth", tags=["auth"])

    def _phone(raw: str) -> str:
        try:
            return normalize_phone(raw)
        except InvalidPhone as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e))

    @r.post("/otp/request", status_code=status.HTTP_202_ACCEPTED,
            summary="Send a 6 digit login code to this number on WhatsApp")
    async def request_code(body: OtpRequest, request: Request, s: Session = Depends(db)):
        st = get_settings()
        phone = _phone(body.phone)
        now = utcnow()
        last = s.scalar(select(LoginCode).where(LoginCode.phone == phone).order_by(LoginCode.created_at.desc()))
        if last and (now - last.created_at).total_seconds() < st.otp_resend_seconds:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "wait a few seconds before asking again")
        recent = s.scalar(select(func.count()).select_from(LoginCode).where(
            LoginCode.phone == phone, LoginCode.created_at > now - timedelta(hours=1)))
        if recent >= st.otp_max_per_hour:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many codes, try again later")
        code = f"{secrets.randbelow(10**6):06d}"
        s.add(LoginCode(phone=phone, code_hash=_hash(f"{phone}:{code}"),
                        expires_at=now + timedelta(minutes=st.otp_ttl_minutes)))
        s.flush()
        if not await request.app.state.code_sender.send(phone, code):
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "couldn't send the code, try again")
        return {"sent": True, "expires_in": st.otp_ttl_minutes * 60}

    @r.post("/otp/verify", response_model=TokenOut, summary="Exchange the code for app tokens")
    def verify_code(body: OtpVerify, s: Session = Depends(db)):
        st = get_settings()
        phone = _phone(body.phone)
        now = utcnow()
        lc = s.scalar(select(LoginCode).where(LoginCode.phone == phone, LoginCode.used_at.is_(None))
                      .order_by(LoginCode.created_at.desc()))
        bad = HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong or expired code")
        if not lc or lc.expires_at < now or lc.attempts >= st.otp_max_attempts:
            raise bad
        lc.attempts += 1
        if not hmac.compare_digest(lc.code_hash, _hash(f"{phone}:{body.code.strip()}")):
            s.commit()  # keep the attempt count even though we raise
            raise bad
        lc.used_at = now
        user, _ = get_or_create_by_phone(s, phone, name=body.name, timezone=body.timezone,
                                         date_order=body.date_order)
        return issue_tokens(s, user)

    @r.post("/refresh", response_model=TokenOut, summary="Swap a refresh token for new tokens")
    def refresh(body: RefreshIn, s: Session = Depends(db)):
        rt = s.scalar(select(RefreshToken).where(RefreshToken.token_hash == _hash(body.refresh_token)))
        if not rt or rt.revoked_at or rt.expires_at < utcnow():
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign in again")
        rt.revoked_at = utcnow()  # rotate: each refresh token works once
        return issue_tokens(s, s.get(User, rt.user_id))

    @r.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="End this app session")
    def logout(body: RefreshIn, s: Session = Depends(db)):
        rt = s.scalar(select(RefreshToken).where(RefreshToken.token_hash == _hash(body.refresh_token)))
        if rt and not rt.revoked_at:
            rt.revoked_at = utcnow()

    return r
