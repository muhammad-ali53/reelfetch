"""community.py - page reviews/comments and the owner-only moderation tools.

Mounted from main.py:  app.include_router(community.router)

Comments appear immediately (no approval queue) and the owner removes spam from /admin.
Spam is kept down by: a hidden honeypot field, a per-IP limit (5 per hour), a link limit,
and plain-text rendering (Jinja escapes everything, so no HTML can be injected).

Admin access: set ADMIN_EMAILS="you@example.com,other@example.com". Those accounts (logged in
normally with Google or e-mail OTP) can open /admin. Nobody else can, and there is no separate password.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

import auth
import blogs_data
import database as db
import tools_catalog

ADMIN_EMAILS = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
router = APIRouter(tags=["community"])
comment_limit = auth._Limiter(limit=5, window=3600)  # same sliding-window limiter the auth routes use


# --------------------------------------------------------------------------- helpers
def valid_slug(slug: str) -> bool:
    """Only real tool pages ('tiktok-video-downloader') and blog posts ('blog/some-post') accept comments."""
    if slug.startswith("blog/"):
        return slug[5:] in blogs_data.POSTS_BY_SLUG
    return slug in tools_catalog.TOOL_SLUGS


def is_admin(user: Optional[dict]) -> bool:
    return bool(user and user["email"].lower() in ADMIN_EMAILS)


def require_admin(request: Request) -> dict:
    user = auth.current_user(request)
    if not is_admin(user):
        raise auth.AuthError("forbidden", "Admin access only.", 403)
    return user


def _public(row: dict) -> dict:
    when = datetime.fromtimestamp(row["created_at"], tz=timezone.utc)
    return {"id": row["id"], "page_slug": row["page_slug"], "author_name": row["author_name"], "rating": row["rating"],
            "comment_text": row["comment_text"], "date": when.strftime("%Y-%m-%d")}


def page_reviews(slug: str) -> dict:
    """What the templates render under a tool page or article."""
    stats = db.comment_stats(slug)
    return {**stats, "comments": [_public(r) for r in db.list_comments(slug)]}


def admin_comments() -> list[dict]:
    return [_public(r) for r in db.list_all_comments()]


# --------------------------------------------------------------------------- API
class CommentBody(BaseModel):
    page_slug: str
    author_name: str = ""
    rating: int
    comment_text: str
    website: str = ""  # honeypot: real visitors never see or fill this field


@router.post("/api/comments", summary="Post a review", dependencies=[Depends(comment_limit)])
def post_comment(body: CommentBody, request: Request):
    if not valid_slug(body.page_slug):
        raise auth.AuthError("invalid_page", "Reviews can't be added to this page.")
    if body.website.strip():  # a bot filled the hidden field: pretend it worked, store nothing
        return {"ok": True, "comment": None}
    user = auth.current_user(request)
    name = auth._clean_name(body.author_name) or (user["full_name"] if user else "")
    text = re.sub(r"\s+", " ", body.comment_text).strip()
    if len(name) < 2:
        raise auth.AuthError("invalid_name", "Please enter your name (2+ characters).")
    if not 1 <= body.rating <= 5:
        raise auth.AuthError("invalid_rating", "Choose a star rating from 1 to 5.")
    if not 10 <= len(text) <= 1000:
        raise auth.AuthError("invalid_comment", "Your comment should be between 10 and 1000 characters.")
    if len(re.findall(r"https?://|www\.", text, flags=re.I)) > 1:
        raise auth.AuthError("too_many_links", "Please include at most one link in a comment.")
    row = db.add_comment(body.page_slug, name[:40], body.rating, text)
    return {"ok": True, "comment": _public(row), **db.comment_stats(body.page_slug)}


@router.get("/api/comments/{page_slug:path}", summary="List reviews for a page")
def get_comments(page_slug: str):
    if not valid_slug(page_slug):
        raise auth.AuthError("invalid_page", "Unknown page.", 404)
    return page_reviews(page_slug)


@router.delete("/api/admin/comments/{comment_id}", summary="Delete a comment (admin)")
def remove_comment(comment_id: int, _: dict = Depends(require_admin)):
    if not db.delete_comment(comment_id):
        raise auth.AuthError("not_found", "That comment no longer exists.", 404)
    return {"ok": True}
