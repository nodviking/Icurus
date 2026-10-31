"""Sign-in, sign-up, verification, reset and Google (ICU-VIS-001 §16, D-7; screens AU-01, AU-02)."""

import time
from collections import defaultdict
from urllib.parse import quote, urlencode

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from sqlalchemy import select

from icurus.api.deps import COOKIE, CurrentUser, Db, OptionalUser, raw_session
from icurus.api.schemas import EmailIn, HandoffIn, LoginIn, ResetConfirmIn, SignupIn, UserOut
from icurus.core import mail
from icurus.core.audit import audit
from icurus.core.config import settings
from icurus.core.errors import ApiError
from icurus.core.ids import digest
from icurus.core.security import check_password, create_session, hash_password, issue_token, revoke_sessions, use_token
from icurus.db.models import Session, User

router = APIRouter(prefix="/auth", tags=["auth"])

GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO = "https://openidconnect.googleapis.com/v1/userinfo"

# AU-01.c: after repeated failures, wait 10 minutes. In-process until Redis rate limits land (M4).
_failures: dict[str, list[float]] = defaultdict(list)
MAX_FAILURES, WINDOW = 8, 600


def _safe_next(next: str | None) -> str:
    return next if next and next.startswith("/") and not next.startswith("//") else "/home"


def _set_cookie(resp: Response, raw: str) -> None:
    resp.set_cookie(COOKIE, raw, max_age=settings().session_days * 86400, httponly=True, samesite="lax", secure=settings().cookie_secure, path="/")


async def _start_session(db: Db, request: Request, resp: Response, user: User, client: str) -> dict:
    raw = await create_session(db, user, client, request.headers.get("user-agent"))
    await db.commit()
    if client == "desktop":
        # the desktop app keeps the token in the OS keychain and sends it as a bearer token
        return {"user": UserOut.of(user).model_dump(), "token": raw}
    _set_cookie(resp, raw)
    return UserOut.of(user).model_dump()


async def _send_verify(db: Db, user: User) -> None:
    raw = await issue_token(db, user, "verify", 60 * 24)
    await mail.send(user.email, "Verify your email for ICURUS", f"Open this link to finish creating your ICURUS account:\n\n{settings().api_public}/auth/verify?token={raw}\n\nThe link works once and expires in 24 hours.")


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser):
    return UserOut.of(user)


@router.post("/signup")
async def signup(body: SignupIn, request: Request, response: Response, db: Db):
    email = body.email.lower()
    if await db.scalar(select(User).where(User.email == email)):
        raise ApiError(409, "email_taken", "An account with this email exists. Sign in instead.")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    db.add(user)
    await db.flush()
    audit(db, "account.created", actor=user.id, method="email")
    await _send_verify(db, user)
    return await _start_session(db, request, response, user, body.client)


@router.post("/login")
async def login(body: LoginIn, request: Request, response: Response, db: Db):
    key = f"{body.email.lower()}|{request.client.host if request.client else ''}"
    now = time.time()
    _failures[key] = [t for t in _failures[key] if now - t < WINDOW]
    if len(_failures[key]) >= MAX_FAILURES:
        raise ApiError(429, "too_many_attempts", "Too many attempts. Try again in 10 minutes, or reset your password.")
    user = await db.scalar(select(User).where(User.email == body.email.lower(), User.deleted_at.is_(None)))
    if not check_password(user, body.password):
        _failures[key].append(now)
        raise ApiError(401, "bad_credentials", "That password does not match this email.")
    _failures.pop(key, None)
    return await _start_session(db, request, response, user, body.client)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, db: Db):
    raw = raw_session(request)
    if raw and (s := await db.get(Session, digest(raw))):
        await db.delete(s)
        await db.commit()
    response.delete_cookie(COOKIE, path="/")


@router.post("/verify/resend", status_code=204)
async def resend_verify(user: CurrentUser, db: Db):
    if not user.email_verified:
        await _send_verify(db, user)
        await db.commit()


@router.get("/verify")
async def verify(token: str, db: Db):
    t = await use_token(db, token, "verify")
    if not t:
        return RedirectResponse(f"{settings().web_origin}/signup/verify?expired=1", 303)
    user = await db.get(User, t.user_id)
    user.email_verified = True
    audit(db, "account.verified", actor=user.id)
    await db.commit()
    return RedirectResponse(f"{settings().web_origin}/signup/welcome", 303)


@router.post("/magic-link", status_code=204)
async def magic_link(body: EmailIn, db: Db):
    """Same response whether or not the email has an account (AU-01.c)."""
    user = await db.scalar(select(User).where(User.email == body.email.lower(), User.deleted_at.is_(None)))
    if user:
        raw = await issue_token(db, user, "magic", 30, _safe_next(body.next))
        await db.commit()
        await mail.send(user.email, "Your ICURUS sign-in link", f"Open this link to sign in:\n\n{settings().api_public}/auth/magic?token={raw}\n\nThe link works once and expires in 30 minutes.")


@router.get("/magic")
async def magic(token: str, request: Request, db: Db):
    t = await use_token(db, token, "magic")
    if not t:
        return RedirectResponse(f"{settings().web_origin}/login?expired=1", 303)
    user = await db.get(User, t.user_id)
    user.email_verified = True  # the link proves the address
    raw = await create_session(db, user, "web", request.headers.get("user-agent"))
    await db.commit()
    resp = RedirectResponse(f"{settings().web_origin}{_safe_next(t.next)}", 303)
    _set_cookie(resp, raw)
    return resp


@router.post("/reset", status_code=204)
async def reset(body: EmailIn, db: Db):
    user = await db.scalar(select(User).where(User.email == body.email.lower(), User.deleted_at.is_(None)))
    if user:
        raw = await issue_token(db, user, "reset", 30)
        await db.commit()
        await mail.send(user.email, "Reset your ICURUS password", f"Open this link to choose a new password:\n\n{settings().web_origin}/reset/{raw}\n\nThe link works once and expires in 30 minutes. If you did not ask for it, ignore this email.")


@router.post("/reset/confirm")
async def reset_confirm(body: ResetConfirmIn, request: Request, response: Response, db: Db):
    t = await use_token(db, body.token, "reset")
    if not t:
        raise ApiError(400, "token_expired", "This link has expired.")
    user = await db.get(User, t.user_id)
    user.password_hash = hash_password(body.password)
    user.email_verified = True
    if body.sign_out_others:
        await revoke_sessions(db, user.id)
    audit(db, "account.password_reset", actor=user.id, signed_out_others=body.sign_out_others)
    return await _start_session(db, request, response, user, body.client)


# ---------- Google ----------


def _signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings().secret_key, salt="google-oauth")


def _google_redirect() -> str:
    s = settings()
    if not s.google_client_id:
        raise ApiError(503, "google_unconfigured", "Google sign-in is not set up on this server. Use email for now.")
    return f"{s.api_public}/auth/google/callback"


@router.get("/google/start")
async def google_start(next: str | None = None, client: str = "web"):
    redirect = _google_redirect()
    state = _signer().dumps({"next": _safe_next(next), "client": client})
    q = {"client_id": settings().google_client_id, "redirect_uri": redirect, "response_type": "code", "scope": "openid email profile", "state": state, "prompt": "select_account"}
    return RedirectResponse(f"{GOOGLE_AUTH}?{urlencode(q)}", 303)


@router.get("/google/callback")
async def google_callback(code: str, state: str, request: Request, db: Db):
    try:
        st = _signer().loads(state, max_age=600)
    except BadSignature:
        raise ApiError(400, "bad_state", "The sign-in took too long. Try again.") from None
    redirect = _google_redirect()
    async with httpx.AsyncClient(timeout=10) as http:
        tok = await http.post(GOOGLE_TOKEN, data={"code": code, "client_id": settings().google_client_id, "client_secret": settings().google_client_secret, "redirect_uri": redirect, "grant_type": "authorization_code"})
        if tok.status_code != 200:
            raise ApiError(400, "google_failed", "Google sign-in did not complete. Try again.")
        info = (await http.get(GOOGLE_USERINFO, headers={"Authorization": f"Bearer {tok.json()['access_token']}"})).json()
    if not info.get("email_verified"):
        raise ApiError(400, "google_unverified", "Your Google email is not verified.")
    email = info["email"].lower()
    user = await db.scalar(select(User).where(User.google_sub == info["sub"])) or await db.scalar(select(User).where(User.email == email))
    new = user is None
    if new:
        user = User(email=email, name=info.get("name") or email.split("@")[0], google_sub=info["sub"], email_verified=True, avatar_url=info.get("picture"))
        db.add(user)
        await db.flush()
        audit(db, "account.created", actor=user.id, method="google")
    else:
        user.google_sub, user.email_verified = info["sub"], True
    # Google sign-up skips verification and goes to the welcome page (AU-02.a)
    next = "/signup/welcome" if new and st["next"] == "/home" else st["next"]
    if st["client"] == "desktop":
        raw = await issue_token(db, user, "handoff", 5, next)
        await db.commit()
        return RedirectResponse(f"icurus://auth/callback?token={quote(raw)}", 303)
    raw = await create_session(db, user, "web", request.headers.get("user-agent"))
    await db.commit()
    resp = RedirectResponse(f"{settings().web_origin}{next}", 303)
    _set_cookie(resp, raw)
    return resp


@router.post("/handoff")
async def handoff(body: HandoffIn, request: Request, response: Response, db: Db):
    """The desktop app exchanges the one-time deep-link token for a session token."""
    t = await use_token(db, body.token, "handoff")
    if not t:
        raise ApiError(400, "token_expired", "This sign-in link has expired. Try again.")
    user = await db.get(User, t.user_id)
    out = await _start_session(db, request, response, user, "desktop")
    return {**out, "next": t.next}


@router.get("/session-check")
async def session_check(user: OptionalUser):
    return {"signed_in": user is not None}
