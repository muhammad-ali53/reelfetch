"""auth.py - accounts, sessions, e-mail OTP verification and Google sign-in.

Standard library only (hashlib, hmac, smtplib, urllib): no extra auth packages.

Mount it from main.py:
    import auth, database
    database.init_db()                                   # at startup
    app.include_router(auth.router)
    app.add_exception_handler(auth.AuthError, auth.auth_error_handler)

Environment variables
    SECRET_KEY            signs cookies and OTP hashes (set a long random value in production)
    GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET     enables "Continue with Google"
    SMTP_HOST / SMTP_PORT / SMTP_USER / SMTP_PASS (+ optional SMTP_FROM)   OTP e-mails
    SITE_URL              public origin, used for the Google redirect URI
    FREE_DAILY_LIMIT      media jobs per day for free accounts (default 5)
    ADMIN_EMAIL           optional: receives "Pro request" notifications

Granting Pro (no payment gateway yet):  python auth.py grant-pro user@example.com
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import smtplib
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from email.message import EmailMessage
from typing import Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel

import database as db

log = logging.getLogger("alitools.auth")

# --------------------------------------------------------------------------- configuration
_env_secret = os.getenv("SECRET_KEY", "")
if not _env_secret:
    log.warning("SECRET_KEY is not set: using a random key, so everyone is logged out on every restart.")
SECRET = (_env_secret or secrets.token_urlsafe(48)).encode()

SESSION_COOKIE = "alitools_session"
OAUTH_COOKIE = "alitools_oauth"
SESSION_DAYS = 14
OTP_TTL_SECONDS = 600
OTP_MAX_ATTEMPTS = 5
PBKDF2_ITERATIONS = 310_000
FREE_DAILY_LIMIT = int(os.getenv("FREE_DAILY_LIMIT", "5"))

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")
SITE_URL = os.getenv("SITE_URL", "").rstrip("/")

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    """User-facing failure; rendered as {"error": {"code", "message"}} like the media API."""

    def __init__(self, code: str, message: str, status: int = 400):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)


async def auth_error_handler(_: Request, exc: AuthError) -> JSONResponse:
    return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status)


# --------------------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    """pbkdf2_sha256$iterations$salt$hash - the iteration count travels with the hash so it can be raised later."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, iterations, salt_hex, hash_hex = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def _check_password_strength(password: str) -> None:
    if not 8 <= len(password) <= 128:
        raise AuthError("weak_password", "Use a password between 8 and 128 characters.")


# --------------------------------------------------------------------------- signed tokens
def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _sign(text: str) -> str:
    return _b64(hmac.new(SECRET, text.encode(), hashlib.sha256).digest())


def pack_token(payload: dict, ttl: int) -> str:
    """payload -> 'body.signature' with an expiry; tampering or expiry makes unpack_token return None."""
    body = _b64(json.dumps({**payload, "exp": int(time.time()) + ttl}, separators=(",", ":")).encode())
    return f"{body}.{_sign(body)}"


def unpack_token(token: str) -> Optional[dict]:
    try:
        body, signature = token.rsplit(".", 1)
        if not hmac.compare_digest(signature, _sign(body)):
            return None
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        return payload if payload.get("exp", 0) > time.time() else None
    except (ValueError, json.JSONDecodeError):
        return None


# --------------------------------------------------------------------------- sessions
def _is_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def start_session(response, request: Request, user_id: int) -> None:
    """HTTP-only so page scripts (and XSS) can never read it; Lax blocks cross-site POSTs."""
    response.set_cookie(SESSION_COOKIE, pack_token({"uid": user_id}, SESSION_DAYS * 86400),
                        max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
                        secure=_is_https(request), path="/")


def end_session(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")


def current_user(request: Request) -> Optional[dict]:
    """The logged-in, verified user or None. Safe to call on every page render."""
    payload = unpack_token(request.cookies.get(SESSION_COOKIE, ""))
    if not payload:
        return None
    user = db.get_user(int(payload.get("uid", 0)))
    return user if user and user["is_verified"] else None


def require_user(request: Request) -> dict:
    user = current_user(request)
    if not user:
        raise AuthError("auth_required", "Please log in to continue.", 401)
    return user


def public_user(user: Optional[dict]) -> Optional[dict]:
    """The only shape that ever reaches templates or JSON: no hash, no internals."""
    if not user:
        return None
    pro = user["plan"] == "pro"
    return {
        "id": user["id"], "email": user["email"], "full_name": user["full_name"],
        "avatar_url": user["avatar_url"], "plan": user["plan"], "auth_provider": user["auth_provider"],
        "has_password": bool(user["password_hash"]), "pro_requested": bool(user["pro_requested"]),
        "usage": {"used": db.usage_today(user), "limit": None if pro else FREE_DAILY_LIMIT},
    }


# --------------------------------------------------------------------------- brute-force guard
class _Limiter:
    """Sliding-window per-IP limiter for auth endpoints (in-memory, per process)."""

    def __init__(self, limit: int = 10, window: int = 60):
        self.limit, self.window, self.hits = limit, window, defaultdict(deque)

    def __call__(self, request: Request) -> None:
        ip, now = (request.client.host if request.client else "?"), time.time()
        q = self.hits[ip]
        while q and q[0] <= now - self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise AuthError("rate_limited", "Too many attempts. Please wait a minute and try again.", 429)
        q.append(now)


auth_limit = _Limiter()


# --------------------------------------------------------------------------- e-mail + OTP
def _send_mail(to: str, subject: str, body: str) -> None:
    if not SMTP_HOST:
        # Dev fallback so sign-up works before SMTP is configured: read the code in the server log.
        log.warning("[DEV - SMTP not configured] To: %s | %s | %s", to, subject, body.replace("\n", " "))
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = SMTP_FROM, to, subject
    msg.set_content(body)
    try:
        smtp_cls = smtplib.SMTP_SSL if SMTP_PORT == 465 else smtplib.SMTP
        with smtp_cls(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            if SMTP_PORT != 465:
                server.starttls(context=ssl.create_default_context())
            if SMTP_USER:
                server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        log.error("SMTP send failed: %s", exc)
        raise AuthError("email_failed", "We couldn't send the verification e-mail. Please try again shortly.", 502)


def _otp_hash(email: str, code: str) -> str:
    return hmac.new(SECRET, f"{email}:{code}".encode(), hashlib.sha256).hexdigest()


def issue_otp(email: str) -> None:
    """Create a fresh 6-digit code (invalidating older ones), store its hash and e-mail it."""
    code = f"{secrets.randbelow(10 ** 6):06d}"
    db.save_otp(email, _otp_hash(email, code), int(time.time()) + OTP_TTL_SECONDS)
    _send_mail(email, "Your AliTools verification code",
               f"Your AliTools verification code is {code}.\nIt expires in {OTP_TTL_SECONDS // 60} minutes.\n"
               "If you didn't create an account, you can ignore this e-mail.")


def verify_otp(email: str, code: str) -> dict:
    row = db.get_otp(email)
    if not row or row["expires_at"] < time.time():
        raise AuthError("otp_expired", "This code has expired. Request a new one.")
    if row["attempts"] >= OTP_MAX_ATTEMPTS:
        db.delete_otp(email)
        raise AuthError("otp_locked", "Too many wrong codes. Request a new one.", 429)
    if not hmac.compare_digest(row["code_hash"], _otp_hash(email, code.strip())):
        db.bump_otp_attempts(email)
        raise AuthError("otp_invalid", "That code isn't right. Check it and try again.")
    user = db.get_user_by_email(email)
    if not user:
        raise AuthError("otp_expired", "This code has expired. Request a new one.")
    db.delete_otp(email)
    return db.update_user(user["id"], is_verified=1)


# --------------------------------------------------------------------------- register / login
def _clean_email(email: str) -> str:
    email = (email or "").strip().lower()
    if len(email) > 254 or not EMAIL_RE.match(email):
        raise AuthError("invalid_email", "Enter a valid e-mail address.")
    return email


def _clean_name(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").replace("<", "").replace(">", "")).strip()[:80]


def register_user(email: str, password: str, full_name: str, accepted_terms: bool) -> str:
    """Create (or restart) an unverified account and e-mail an OTP. Returns the normalised e-mail."""
    if accepted_terms is not True:  # the modal's "Disagree" button sends false
        raise AuthError("terms_declined",
                        "You need to agree to the Terms of Service and Privacy Policy to create an account.")
    email = _clean_email(email)
    _check_password_strength(password)
    existing = db.get_user_by_email(email)
    if existing and existing["is_verified"]:
        raise AuthError("email_exists", "An account with this e-mail already exists. Try logging in.", 409)
    fields = {"password_hash": hash_password(password), "full_name": _clean_name(full_name)}
    if existing:  # unverified leftovers: let the person start over with a new password
        db.update_user(existing["id"], auth_provider="email", **fields)
    else:
        db.create_user(email, **fields)
    issue_otp(email)
    return email


def login_user(email: str, password: str) -> dict:
    email = _clean_email(email)
    user = db.get_user_by_email(email)
    if user and not user["password_hash"]:
        raise AuthError("use_google", "This account uses Google sign-in. Click Continue with Google.")
    # Same error for "no such user" and "wrong password" so e-mails can't be probed.
    if not user or not verify_password(password, user["password_hash"]):
        raise AuthError("invalid_credentials", "E-mail or password is incorrect.", 401)
    if not user["is_verified"]:
        issue_otp(email)
        raise AuthError("not_verified", "Please verify your e-mail. We've sent you a new code.", 403)
    return user


# --------------------------------------------------------------------------- Google OAuth
def google_enabled() -> bool:
    return bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)


def _redirect_uri(request: Request) -> str:
    return f"{SITE_URL}/auth/google/callback" if SITE_URL else str(request.url_for("google_callback"))


def _http_json(url: str, *, data: Optional[dict] = None, token: str = "") -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read().decode())
    except (urllib.error.URLError, ValueError, OSError) as exc:
        log.error("Google request failed: %s", exc)
        raise AuthError("google_failed", "Google sign-in failed. Please try again.", 502)


def google_login_user(profile: dict, terms_ok: bool) -> dict:
    """Find or create the account for a verified Google profile."""
    email = (profile.get("email") or "").strip().lower()
    if not email or not profile.get("email_verified"):
        raise AuthError("google_unverified", "Your Google e-mail address isn't verified.")
    name, picture = _clean_name(profile.get("name", "")), profile.get("picture", "")
    user = db.get_user_by_email(email)
    if user:
        fields: dict = {"is_verified": 1}
        if not user["is_verified"]:
            fields["password_hash"] = ""  # an unverified signup must not keep a password someone else chose
        if not user["avatar_url"] and picture:
            fields["avatar_url"] = picture
        if not user["full_name"] and name:
            fields["full_name"] = name
        return db.update_user(user["id"], **fields)
    if not terms_ok:
        raise AuthError("terms_required", "Please agree to the Terms of Service before signing up.")
    return db.create_user(email, full_name=name, avatar_url=picture, auth_provider="google", is_verified=1)


# --------------------------------------------------------------------------- profile
def update_profile(user: dict, full_name: Optional[str], avatar_url: Optional[str],
                   current_password: Optional[str], new_password: Optional[str]) -> dict:
    fields: dict = {}
    if full_name is not None:
        fields["full_name"] = _clean_name(full_name)
    if avatar_url is not None:
        ok_prefixes = ("https://", "data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")
        if avatar_url and (not avatar_url.startswith(ok_prefixes) or len(avatar_url) > 200_000):
            raise AuthError("invalid_avatar", "Avatar must be an https image link or a small uploaded image.")
        fields["avatar_url"] = avatar_url
    if new_password:
        _check_password_strength(new_password)
        # Google-only accounts have no password yet, so they can set one without a "current" value.
        if user["password_hash"] and not verify_password(current_password or "", user["password_hash"]):
            raise AuthError("invalid_credentials", "Your current password is incorrect.", 401)
        fields["password_hash"] = hash_password(new_password)
    return db.update_user(user["id"], **fields) if fields else user


# --------------------------------------------------------------------------- routes
router = APIRouter(tags=["auth"])


class RegisterBody(BaseModel):
    email: str
    password: str
    full_name: str = ""
    accepted_terms: bool = False


class OtpBody(BaseModel):
    email: str
    code: str


class EmailBody(BaseModel):
    email: str


class LoginBody(BaseModel):
    email: str
    password: str


class ProfileBody(BaseModel):
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    current_password: Optional[str] = None
    new_password: Optional[str] = None


@router.get("/auth/me", summary="Current user and auth options")
def me(request: Request):
    return {"user": public_user(current_user(request)), "google_enabled": google_enabled(),
            "free_limit": FREE_DAILY_LIMIT, "dev_mail": not SMTP_HOST}


@router.post("/auth/register", dependencies=[Depends(auth_limit)])
def register(body: RegisterBody):
    email = register_user(body.email, body.password, body.full_name, body.accepted_terms)
    return {"ok": True, "needs_verification": True, "email": email, "dev_mail": not SMTP_HOST}


@router.post("/auth/resend-otp", dependencies=[Depends(auth_limit)])
def resend_otp(body: EmailBody):
    email = _clean_email(body.email)
    user = db.get_user_by_email(email)
    if user and not user["is_verified"]:  # silent no-op otherwise, so e-mails can't be probed
        issue_otp(email)
    return {"ok": True}


@router.post("/auth/verify-otp", dependencies=[Depends(auth_limit)])
def verify_otp_route(body: OtpBody, request: Request):
    user = verify_otp(_clean_email(body.email), body.code)
    response = JSONResponse({"ok": True, "user": public_user(user)})
    start_session(response, request, user["id"])
    return response


@router.post("/auth/login", dependencies=[Depends(auth_limit)])
def login(body: LoginBody, request: Request):
    user = login_user(body.email, body.password)
    response = JSONResponse({"ok": True, "user": public_user(user)})
    start_session(response, request, user["id"])
    return response


@router.post("/auth/logout")
def logout():
    response = JSONResponse({"ok": True})
    end_session(response)
    return response


@router.get("/auth/google", dependencies=[Depends(auth_limit)])
def google_start(request: Request, terms: str = ""):
    """`terms=1` is sent by the Sign Up tab after the person pressed Agree."""
    if not google_enabled():
        raise AuthError("google_disabled", "Google sign-in isn't configured on this server.", 503)
    state = secrets.token_urlsafe(24)
    params = {"client_id": GOOGLE_CLIENT_ID, "redirect_uri": _redirect_uri(request), "response_type": "code",
              "scope": "openid email profile", "state": state, "prompt": "select_account"}
    response = RedirectResponse(f"{GOOGLE_AUTH_URL}?{urllib.parse.urlencode(params)}")
    # The signed cookie carries the state back so the callback can prove the request started here (CSRF guard).
    response.set_cookie(OAUTH_COOKIE, pack_token({"s": state, "t": terms == "1"}, 600), max_age=600,
                        httponly=True, samesite="lax", secure=_is_https(request), path="/")
    return response


@router.get("/auth/google/callback", name="google_callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    def back(err: str = "") -> RedirectResponse:
        response = RedirectResponse(f"/?auth_error={err}" if err else "/", status_code=303)
        response.delete_cookie(OAUTH_COOKIE, path="/")
        return response

    saved = unpack_token(request.cookies.get(OAUTH_COOKIE, ""))
    if error or not code or not saved or not hmac.compare_digest(saved.get("s", ""), state):
        return back("google_failed")
    try:
        tokens = _http_json(GOOGLE_TOKEN_URL, data={
            "code": code, "client_id": GOOGLE_CLIENT_ID, "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri": _redirect_uri(request), "grant_type": "authorization_code"})
        profile = _http_json(GOOGLE_USERINFO_URL, token=tokens.get("access_token", ""))
        user = google_login_user(profile, bool(saved.get("t")))
    except AuthError as exc:
        return back(exc.code)
    response = back()
    start_session(response, request, user["id"])
    return response


@router.post("/auth/update-profile", dependencies=[Depends(auth_limit)])
def update_profile_route(body: ProfileBody, user: dict = Depends(require_user)):
    updated = update_profile(user, body.full_name, body.avatar_url, body.current_password, body.new_password)
    return {"ok": True, "user": public_user(updated)}


@router.post("/auth/request-pro", dependencies=[Depends(auth_limit)])
def request_pro(user: dict = Depends(require_user)):
    """No payment gateway yet: record the request and notify the admin, who flips the plan to 'pro'."""
    if user["plan"] == "pro":
        return {"ok": True, "message": "You already have Pro access."}
    db.update_user(user["id"], pro_requested=1)
    log.warning("Pro requested by %s (id=%s)", user["email"], user["id"])
    if ADMIN_EMAIL:
        _send_mail(ADMIN_EMAIL, "AliTools Pro request", f"{user['email']} requested Pro access.")
    return {"ok": True, "message": "Request received. We'll contact you at " + user["email"] + "."}


# --------------------------------------------------------------------------- admin CLI
if __name__ == "__main__":
    # python auth.py grant-pro user@example.com   |   python auth.py revoke-pro user@example.com
    if len(sys.argv) != 3 or sys.argv[1] not in ("grant-pro", "revoke-pro"):
        sys.exit("Usage: python auth.py grant-pro|revoke-pro <email>")
    db.init_db()
    target = db.get_user_by_email(sys.argv[2])
    if not target:
        sys.exit(f"No user with e-mail {sys.argv[2]}")
    plan = "pro" if sys.argv[1] == "grant-pro" else "free"
    db.update_user(target["id"], plan=plan, pro_requested=0)
    print(f"{target['email']} is now on the {plan} plan.")
