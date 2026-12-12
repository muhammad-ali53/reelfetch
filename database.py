"""database.py - persistence for users, daily usage counters and pending OTP codes.

Backend choice (decided once in `init_db()`):
  * DATABASE_URL set + psycopg2 installed + server reachable -> PostgreSQL
    (Render, Supabase and Neon all work; `postgres://` URLs are normalised).
  * anything else -> local SQLite file (`alitools.db`), so the app never fails to
    boot just because a database isn't configured yet.

All SQL is written once with `?` placeholders; `_run()` converts them to `%s` for
PostgreSQL. Booleans are stored as 0/1 and timestamps as epoch seconds so both
engines behave identically.
"""
from __future__ import annotations

import logging
import os
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator, Optional

try:  # optional: only needed when DATABASE_URL points at PostgreSQL
    import psycopg2
    import psycopg2.extras
except ImportError:  # pragma: no cover - depends on the environment
    psycopg2 = None

log = logging.getLogger("alitools.db")

# --------------------------------------------------------------------------- configuration
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if DATABASE_URL.startswith("postgres://"):  # Heroku/Render style -> what psycopg2 expects
    DATABASE_URL = "postgresql://" + DATABASE_URL[len("postgres://"):]
# The temp dir (/tmp on Linux) is always writable, so Render/Docker never hits a read-only error.
# It is wiped on redeploy: set DATABASE_URL (Neon/Supabase) for data that must survive.
SQLITE_PATH = os.getenv("SQLITE_PATH", os.path.join(tempfile.gettempdir(), "alitools.db"))

USE_PG = False  # set by init_db() after a successful connection test

# Columns callers may change through update_user(); anything else is rejected so a
# bug (or a crafted request) can never write to e.g. `id`.
USER_FIELDS = {"email", "password_hash", "full_name", "avatar_url", "auth_provider",
               "is_verified", "plan", "daily_uses", "last_reset", "pro_requested"}


# --------------------------------------------------------------------------- connection helpers
@contextmanager
def _connect() -> Iterator[Any]:
    """One short-lived connection per operation: simple, and safe across worker threads."""
    if USE_PG:
        conn = psycopg2.connect(DATABASE_URL, connect_timeout=10)
    else:
        conn = sqlite3.connect(SQLITE_PATH, timeout=15)
        conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _run(sql: str, params: tuple = (), *, one: bool = False, many: bool = False) -> Any:
    """Execute `sql`; return one dict (one=True), a list of dicts (many=True) or None."""
    if USE_PG:
        sql = sql.replace("?", "%s")
    with _connect() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) if USE_PG else conn.cursor()
        cur.execute(sql, params)
        if one:
            row = cur.fetchone()
            return dict(row) if row else None
        if many:
            return [dict(r) for r in cur.fetchall()]
        return None


# --------------------------------------------------------------------------- schema
def init_db() -> str:
    """Pick the backend, create tables if missing, and return 'postgresql' or 'sqlite'."""
    global USE_PG
    if DATABASE_URL and psycopg2 is None:
        log.warning("DATABASE_URL is set but psycopg2 is not installed - using SQLite instead.")
    elif DATABASE_URL:
        try:
            USE_PG = True
            _run("SELECT 1")
        except Exception as exc:  # noqa: BLE001 - any connection problem means "fall back"
            log.error("PostgreSQL unreachable (%s) - falling back to SQLite.", exc)
            USE_PG = False

    pk = "SERIAL PRIMARY KEY" if USE_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    _run(f"""CREATE TABLE IF NOT EXISTS users (
        id {pk},
        email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL DEFAULT '',
        full_name TEXT NOT NULL DEFAULT '',
        avatar_url TEXT NOT NULL DEFAULT '',
        auth_provider TEXT NOT NULL DEFAULT 'email',
        is_verified INTEGER NOT NULL DEFAULT 0,
        plan TEXT NOT NULL DEFAULT 'free',
        daily_uses INTEGER NOT NULL DEFAULT 0,
        last_reset TEXT NOT NULL DEFAULT '',
        pro_requested INTEGER NOT NULL DEFAULT 0,
        created_at BIGINT NOT NULL
    )""")
    # One pending code per e-mail; only a hash is stored, never the code itself.
    _run("""CREATE TABLE IF NOT EXISTS otp_codes (
        email TEXT PRIMARY KEY,
        code_hash TEXT NOT NULL,
        expires_at BIGINT NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0
    )""")
    # Reviews/comments shown under every tool page and blog post. page_slug is "tool-slug" or "blog/post-slug".
    _run(f"""CREATE TABLE IF NOT EXISTS comments (
        id {pk},
        page_slug TEXT NOT NULL,
        author_name TEXT NOT NULL,
        rating INTEGER NOT NULL,
        comment_text TEXT NOT NULL,
        created_at BIGINT NOT NULL
    )""")
    _run("CREATE INDEX IF NOT EXISTS idx_comments_page ON comments (page_slug, created_at)")
    backend = "postgresql" if USE_PG else "sqlite"
    log.info("Database ready (%s)", backend)
    return backend


# --------------------------------------------------------------------------- users
def get_user(user_id: int) -> Optional[dict]:
    return _run("SELECT * FROM users WHERE id = ?", (user_id,), one=True)


def get_user_by_email(email: str) -> Optional[dict]:
    return _run("SELECT * FROM users WHERE email = ?", (email.strip().lower(),), one=True)


def create_user(email: str, *, password_hash: str = "", full_name: str = "", avatar_url: str = "",
                auth_provider: str = "email", is_verified: int = 0) -> dict:
    return _run(
        """INSERT INTO users (email, password_hash, full_name, avatar_url, auth_provider, is_verified, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING *""",
        (email.strip().lower(), password_hash, full_name, avatar_url, auth_provider, is_verified, int(time.time())),
        one=True,
    )


def update_user(user_id: int, **fields: Any) -> dict:
    """Update whitelisted columns and return the fresh row."""
    bad = set(fields) - USER_FIELDS
    if bad or not fields:
        raise ValueError(f"Invalid user fields: {sorted(bad) or 'none given'}")
    assignments = ", ".join(f"{name} = ?" for name in fields)
    return _run(f"UPDATE users SET {assignments} WHERE id = ? RETURNING *",
                (*fields.values(), user_id), one=True)


# --------------------------------------------------------------------------- daily usage
def usage_today(user: dict) -> int:
    """Uses counted today (the counter is stale if last_reset isn't today)."""
    return user["daily_uses"] if user["last_reset"] == date.today().isoformat() else 0


def consume_use(user_id: int, free_limit: int) -> Optional[int]:
    """Count one use for today. Returns the new total, or None if a free user is out of uses.

    A single conditional UPDATE does the check and the increment together, so two
    simultaneous requests can't both slip past the limit. Pro users always pass.
    """
    today = date.today().isoformat()
    row = _run(
        """UPDATE users
              SET daily_uses = CASE WHEN last_reset = ? THEN daily_uses + 1 ELSE 1 END,
                  last_reset = ?
            WHERE id = ? AND (plan = 'pro' OR last_reset <> ? OR daily_uses < ?)
        RETURNING daily_uses""",
        (today, today, user_id, today, free_limit), one=True,
    )
    return row["daily_uses"] if row else None


# --------------------------------------------------------------------------- OTP codes
def save_otp(email: str, code_hash: str, expires_at: int) -> None:
    """Replace any earlier code for this e-mail (a resend invalidates the old one)."""
    email = email.strip().lower()
    _run("DELETE FROM otp_codes WHERE email = ?", (email,))
    _run("INSERT INTO otp_codes (email, code_hash, expires_at, attempts) VALUES (?, ?, ?, 0)",
         (email, code_hash, expires_at))


def get_otp(email: str) -> Optional[dict]:
    return _run("SELECT * FROM otp_codes WHERE email = ?", (email.strip().lower(),), one=True)


def bump_otp_attempts(email: str) -> None:
    _run("UPDATE otp_codes SET attempts = attempts + 1 WHERE email = ?", (email.strip().lower(),))


def delete_otp(email: str) -> None:
    _run("DELETE FROM otp_codes WHERE email = ?", (email.strip().lower(),))


# --------------------------------------------------------------------------- comments / reviews
def add_comment(page_slug: str, author_name: str, rating: int, comment_text: str) -> dict:
    return _run(
        """INSERT INTO comments (page_slug, author_name, rating, comment_text, created_at)
           VALUES (?, ?, ?, ?, ?) RETURNING *""",
        (page_slug, author_name, rating, comment_text, int(time.time())), one=True,
    )


def list_comments(page_slug: str, limit: int = 50) -> list[dict]:
    return _run("SELECT * FROM comments WHERE page_slug = ? ORDER BY created_at DESC, id DESC LIMIT ?",
                (page_slug, limit), many=True)


def comment_stats(page_slug: str) -> dict:
    row = _run("SELECT COUNT(*) AS n, AVG(rating) AS avg FROM comments WHERE page_slug = ?", (page_slug,), one=True)
    return {"count": int(row["n"] or 0), "avg": round(float(row["avg"]), 1) if row["avg"] is not None else 0.0}


def list_all_comments(limit: int = 300) -> list[dict]:
    return _run("SELECT * FROM comments ORDER BY created_at DESC, id DESC LIMIT ?", (limit,), many=True)


def delete_comment(comment_id: int) -> bool:
    return _run("DELETE FROM comments WHERE id = ? RETURNING id", (comment_id,), one=True) is not None
