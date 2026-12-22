"""AliTools - FastAPI application (the former ReelFetch backend, grown into a multi-tool site).

Route order matters, so it is fixed on purpose:
  1. /api/*, /auth/*, /healthz          JSON endpoints
  2. /blog, /blog/{slug}, /profile      fixed pages
  3. /robots.txt, /sitemap.xml, /favicon.ico
  4. /{slug}                            LAST: a tool landing page, or privacy/terms/dmca

Template contexts (for templates/*.html):
  index.html      meta, faqs, posts
  tool_page.html  meta, tool, related, faqs, posts
  blog_list.html  meta, posts
  blog_post.html  meta, post, related_posts, related_tools
  profile.html    meta
  legal.html      meta, page, title, updated
Every template also gets: user (public dict or None), ads (empty for Pro users),
categories, site_url, plus the globals from ads_config.template_context().
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.parse
import uuid
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, model_validator
from starlette.background import BackgroundTask

import ads_config
import auth
import blogs_data
import community
import database as db
import tools_catalog
from utils import downloader, enhancer, image_ai
from utils.downloader import MediaError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("alitools")

# --------------------------------------------------------------------------- configuration
BASE_DIR = Path(__file__).resolve().parent
SITE_URL = os.getenv("SITE_URL", "https://alitools.example").rstrip("/")
WORK_ROOT = Path(tempfile.gettempdir()) / "alitools"
MAX_ENHANCE_SECONDS = 60
JOB_TTL = 600  # seconds before an unclaimed finished job is swept
MAX_ACTIVE_JOBS = int(os.getenv("MAX_ACTIVE_JOBS", "8"))
GUEST_DAILY_LIMIT = int(os.getenv("GUEST_DAILY_LIMIT", "2"))  # logged-out visitors, per IP per day
AI_MAX_UPLOAD = int(os.getenv("AI_MAX_UPLOAD_MB", "8")) * 1024 * 1024  # largest image the AI endpoints accept

HTTP_STATUS = {
    "invalid_url": 422, "unsupported": 422, "private": 403, "age_restricted": 403,
    "bot_check": 403, "geo_blocked": 451, "unavailable": 404, "timeout": 504,
    "too_long": 413, "too_long_enhance": 413, "upstream_limited": 503,
    "enhance_failed": 500, "busy": 503, "limit_reached": 429,
}

HOME_FAQS = [
    ("Is AliTools free?", "Yes. Every tool works without paying. Free accounts get a daily number of video downloads; Pro removes the limit and the ads."),
    ("Are my images uploaded to your server?", "No. The image tools, passport photo maker, QR codes and word counter run entirely in your browser."),
    ("Which platforms can I download videos from?", "YouTube, TikTok, Instagram, Facebook, X (Twitter) and Pinterest. Only public videos can be saved."),
    ("Do I need an account?", "Not to try the tools. A free account raises your daily video limit and lets you manage your profile."),
    ("Do you keep my files?", "No. Processed videos are deleted from our server as soon as your download finishes."),
]

# Compact list of tools for the Ctrl+K search box (rendered once as JSON into every page).
TOOLS_INDEX = [{"slug": t["slug"], "name": t["name"], "tagline": t["tagline"], "category": t["category"],
                "platform": t["platform"], "color": t["color"], "badge": t["badge"]} for t in tools_catalog.TOOLS]

# --------------------------------------------------------------------------- jobs (video pipeline, unchanged in behaviour)
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()
pool = ThreadPoolExecutor(max_workers=int(os.getenv("MAX_WORKERS", "2")))


def _update(job_id: str, **fields) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            return
        if "progress" in fields:  # only ever moves forward (yt-dlp restarts at 0% for the audio stream)
            fields["progress"] = max(job["progress"], fields["progress"])
        job.update(fields)


def _drop_job(job_id: str) -> None:
    with jobs_lock:
        jobs.pop(job_id, None)
    shutil.rmtree(WORK_ROOT / job_id, ignore_errors=True)


def _safe_name(title: str, suffix: str, ext: str) -> str:
    cleaned = re.sub(r"[^\w\s\-().\[\]]", "", title, flags=re.UNICODE).strip()[:80] or "alitools"
    return f"{cleaned}{suffix}.{ext}"


def _run_job(job_id: str, url: str, fmt: str, quality: str, enhance_to: str | None) -> None:
    workdir = WORK_ROOT / job_id
    share = 0.6 if enhance_to else 0.9  # how much of the bar the download itself fills
    try:
        result = downloader.download(
            url, fmt=fmt, quality=quality, workdir=workdir,
            max_seconds=MAX_ENHANCE_SECONDS if enhance_to else None,
            on_progress=lambda stage, pct: _update(job_id, stage=stage, progress=int(pct * share)),
        )
        path, suffix = result.path, ""
        if enhance_to:
            _update(job_id, stage="enhancing", progress=60)
            path = enhancer.enhance_video(
                result.path, workdir / f"enhanced_{enhance_to}.mp4", enhance_to,
                on_progress=lambda f: _update(job_id, progress=60 + int(f * 38)),
            )
            suffix, result.ext = f" [{enhance_to.upper()}]", "mp4"
            result.path.unlink(missing_ok=True)
        _update(job_id, status="done", stage="ready", progress=100, file=str(path),
                filename=_safe_name(result.title, suffix, result.ext))
    except MediaError as exc:
        # code "direct_url" is the cloud-IP fallback: `message` carries a direct media URL that
        # app.js opens or fetches in the visitor's browser, so it must pass through untouched.
        _update(job_id, status="error", code=exc.code, message=exc.message)
        shutil.rmtree(workdir, ignore_errors=True)
    except Exception:  # noqa: BLE001 - last-resort guard so a job never hangs
        log.exception("Job %s crashed", job_id)
        _update(job_id, status="error", code="unknown", message=downloader.MESSAGES["unknown"])
        shutil.rmtree(workdir, ignore_errors=True)


# --------------------------------------------------------------------------- usage limits
_guest_uses: dict[tuple[str, str], int] = {}
_guest_lock = threading.Lock()


def _gate_usage(request: Request) -> None:
    """Spend one daily use: Pro unlimited, free accounts FREE_DAILY_LIMIT, guests GUEST_DAILY_LIMIT per IP."""
    user = auth.current_user(request)
    if user:
        if db.consume_use(user["id"], auth.FREE_DAILY_LIMIT) is None:
            raise HTTPException(429, {"code": "limit_reached", "message":
                                      f"You've used all {auth.FREE_DAILY_LIMIT} free downloads for today. Upgrade to Pro for unlimited use."})
        return
    key = (request.client.host if request.client else "?", date.today().isoformat())
    with _guest_lock:
        used = _guest_uses.get(key, 0)
        if used >= GUEST_DAILY_LIMIT:
            raise HTTPException(429, {"code": "limit_reached", "message":
                                      f"Guests get {GUEST_DAILY_LIMIT} free downloads a day. Log in for more, or go Pro for unlimited."})
        _guest_uses[key] = used + 1


def _start_job(request: Request, url: str, fmt: str, quality: str, enhance_to: str | None = None) -> dict:
    url, _ = downloader.validate_url(url)  # bad links never cost a daily use
    with jobs_lock:
        if sum(1 for j in jobs.values() if j["status"] == "running") >= MAX_ACTIVE_JOBS:
            raise MediaError("busy")
    _gate_usage(request)
    with jobs_lock:
        job_id = uuid.uuid4().hex
        jobs[job_id] = {"status": "running", "stage": "queued", "progress": 0, "created": time.time()}
    pool.submit(_run_job, job_id, url, fmt, quality, enhance_to)
    return {"job_id": job_id, "status_url": f"/api/jobs/{job_id}", "file_url": f"/api/file/{job_id}"}


def _janitor() -> None:
    """Every minute: drop stale jobs, orphaned folders and yesterday's guest counters."""
    while True:
        time.sleep(60)
        cutoff = time.time() - JOB_TTL
        with jobs_lock:
            stale = [jid for jid, j in jobs.items() if j["created"] < cutoff and j["status"] != "running"]
        for jid in stale:
            _drop_job(jid)
        for d in WORK_ROOT.glob("*"):
            if d.is_dir() and d.stat().st_mtime < cutoff and d.name not in jobs:
                shutil.rmtree(d, ignore_errors=True)
        today = date.today().isoformat()
        with _guest_lock:
            for key in [k for k in _guest_uses if k[1] != today]:
                del _guest_uses[key]


@asynccontextmanager
async def lifespan(_: FastAPI):
    shutil.rmtree(WORK_ROOT, ignore_errors=True)
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    db.init_db()
    threading.Thread(target=_janitor, daemon=True).start()
    if os.getenv("AI_PRELOAD", "1") == "1":  # load the cut-out model in the background so the first visitor is not the one waiting
        threading.Thread(target=image_ai.warmup, daemon=True).start()
    yield


# --------------------------------------------------------------------------- rate limiting
class RateLimiter:
    """Sliding window per client IP (in-memory; swap for Redis if you scale out)."""

    def __init__(self, limit: int, window: int = 60):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def __call__(self, request: Request) -> None:
        ip, now = (request.client.host if request.client else "unknown"), time.time()
        with self.lock:
            q = self.hits[ip]
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry = max(1, int(self.window - (now - q[0])))
                raise HTTPException(429, {"code": "rate_limited", "message": f"Too many requests. Try again in {retry}s."},
                                    headers={"Retry-After": str(retry)})
            q.append(now)


light_limit = RateLimiter(int(os.getenv("RATE_LIMIT_INFO", "20")))
heavy_limit = RateLimiter(int(os.getenv("RATE_LIMIT_JOBS", "6")))
ai_limit = RateLimiter(int(os.getenv("RATE_LIMIT_AI", "30")))  # background removal + face detection

# --------------------------------------------------------------------------- app + templates
app = FastAPI(
    title="AliTools API",
    description="Video metadata, MP4/MP3 downloads and 2K/4K enhancing. Errors look like "
                '`{"error": {"code": "...", "message": "..."}}`.',
    version="2.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.include_router(auth.router)
app.include_router(community.router)
app.add_exception_handler(auth.AuthError, auth.auth_error_handler)

templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.globals.update(ads_config.template_context())  # one source of truth for brand, ads, community links


def _error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


@app.exception_handler(MediaError)
async def media_error_handler(_: Request, exc: MediaError):
    return _error(HTTP_STATUS.get(exc.code, 502), exc.code, exc.message)


@app.exception_handler(image_ai.ImageAIError)
async def image_ai_error_handler(_: Request, exc: image_ai.ImageAIError):
    return _error(exc.status, exc.code, exc.message)


@app.exception_handler(HTTPException)
async def http_error_handler(_: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "http_error", "message": str(exc.detail)}
    return _error(exc.status_code, detail["code"], detail["message"], getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    return _error(422, "invalid_input", str(first.get("msg", "Invalid request")).removeprefix("Value error, "))


# --------------------------------------------------------------------------- schemas
class UrlPayload(BaseModel):
    url: str = Field(..., min_length=8, max_length=2048, examples=["https://www.youtube.com/watch?v=dQw4w9WgXcQ"])


class MediaPayload(UrlPayload):
    format: Literal["mp4", "mp3"] = "mp4"
    quality: Literal["1080", "720", "480", "128", "320"] = "720"

    @model_validator(mode="after")
    def _quality_matches_format(self):
        allowed = {"mp4": {"1080", "720", "480"}, "mp3": {"128", "320"}}[self.format]
        if self.quality not in allowed:
            raise ValueError(f"quality '{self.quality}' is not valid for {self.format}")
        return self


class EnhancePayload(UrlPayload):
    target: Literal["2k", "4k"] = "2k"
    quality: Literal["1080", "720", "480"] = "1080"


# --------------------------------------------------------------------------- media API
@app.post("/api/fetch-info", tags=["api"], summary="Look up video metadata", dependencies=[Depends(light_limit)])
def fetch_info(payload: UrlPayload):
    """Title, thumbnail, duration, uploader, platform and public tags. Nothing is downloaded."""
    info = downloader.fetch_info(payload.url)
    info.setdefault("tags", [])  # RapidAPI fallbacks don't return tags
    return info


@app.post("/api/download-media", tags=["api"], status_code=202, summary="Start an MP4 or MP3 job",
          dependencies=[Depends(heavy_limit)])
def download_media(payload: MediaPayload, request: Request):
    """Counts one daily use (Pro: unlimited). Poll `status_url`, then GET `file_url` when `done`."""
    return _start_job(request, payload.url, payload.format, payload.quality)


@app.post("/api/enhance-video", tags=["api"], status_code=202, summary="Start a 2K/4K enhance job",
          dependencies=[Depends(heavy_limit)])
def enhance_video(payload: EnhancePayload, request: Request):
    """Clips must be under 60 seconds. Counts one daily use."""
    return _start_job(request, payload.url, "mp4", payload.quality, payload.target)


@app.get("/api/jobs/{job_id}", tags=["api"], summary="Poll a job")
def job_status(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, {"code": "job_not_found", "message": "This job expired or was already downloaded."})
        return {k: job.get(k) for k in ("status", "stage", "progress", "code", "message")}


@app.get("/api/file/{job_id}", tags=["api"], summary="Download the finished file")
def job_file(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404, {"code": "job_not_found", "message": "This file expired or was already downloaded."})
    if job["status"] != "done":
        raise HTTPException(409, {"code": "not_ready", "message": "The file isn't ready yet."})
    return FileResponse(job["file"], filename=job["filename"], background=BackgroundTask(_drop_job, job_id))


# --------------------------------------------------------------------------- image AI API (background removal, face detection)
async def _read_image(request: Request) -> bytes:
    """The image arrives as the raw request body (Content-Type image/*), so no multipart parser is needed.
    The size is checked from the header first and again while streaming, so a liar can't fill memory."""
    if not request.headers.get("content-type", "").lower().startswith("image/"):
        raise image_ai.ImageAIError("invalid_image", "Send the image as the raw request body with an image/* Content-Type.", 415)
    declared = request.headers.get("content-length", "")
    too_big = image_ai.ImageAIError("image_too_large", f"Images up to {AI_MAX_UPLOAD // (1024 * 1024)} MB are accepted.", 413)
    if declared.isdigit() and int(declared) > AI_MAX_UPLOAD:
        raise too_big
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > AI_MAX_UPLOAD:
            raise too_big
        chunks.append(chunk)
    return b"".join(chunks)


@app.post("/api/ai/remove-bg", tags=["ai"], summary="Cut the subject out of a photo",
          dependencies=[Depends(ai_limit)], response_class=Response,
          responses={200: {"content": {"image/png": {}}, "description": "Transparent PNG"}})
async def ai_remove_bg(request: Request):
    """Body: the image file itself. Returns a transparent PNG. Nothing is stored; the bytes live only for this request."""
    data = await _read_image(request)
    png = await run_in_threadpool(image_ai.remove_bg_bytes, data)  # CPU-bound: keep it off the event loop
    return Response(png, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/api/ai/detect-face", tags=["ai"], summary="Find the main face in a photo",
          dependencies=[Depends(ai_limit)])
async def ai_detect_face(request: Request):
    """Body: the image file itself. Returns {found, x, y, w, h}, all as fractions (0..1) of the image size."""
    data = await _read_image(request)
    return await run_in_threadpool(image_ai.detect_face_box, data)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True, "ffmpeg": shutil.which("ffmpeg") is not None}


# --------------------------------------------------------------------------- page helpers
def _jsonld(title: str, description: str, path: str, faqs: list) -> str:
    """SoftwareApplication on every page, plus FAQPage when the page has FAQs."""
    graph = [{"@type": "SoftwareApplication", "name": title, "url": f"{SITE_URL}{path}",
              "applicationCategory": "MultimediaApplication", "operatingSystem": "Any (web browser)",
              "description": description, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
              "author": {"@type": "Person", "name": ads_config.CREATOR_NAME}}]
    if faqs:
        graph.append({"@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]})
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/")


def _tool_favicon(tool: dict) -> str:
    """Browser-tab icon for a tool page: the tool's own logo in white on a rounded square in its brand colour."""
    glyph = tool["svg"].replace("<svg ", '<svg x="14" y="14" width="36" height="36" color="#fff" ', 1)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" '
           f'fill="{tool["color"]}"/>{glyph}</svg>')
    return "data:image/svg+xml," + urllib.parse.quote(svg)


def _meta(title: str, description: str, path: str, faqs: list | None = None, og_type: str = "website",
          favicon: str = "") -> dict:
    return {"title": title, "description": description, "canonical": f"{SITE_URL}{path}", "og_type": og_type,
            "favicon": favicon or "/static/icons/favicon.svg",
            "og_image": f"{SITE_URL}/static/icons/og-image.png", "jsonld": _jsonld(title, description, path, faqs or [])}


def render(request: Request, template: str, status_code: int = 200, **context):
    """Add what every page needs. Pro users get an empty `ads` dict, which switches all ad slots off."""
    user = auth.public_user(auth.current_user(request))
    base = {"site_url": SITE_URL, "user": user, "categories": tools_catalog.tools_by_category(),
            "tools_index": TOOLS_INDEX,
            "ads": {} if user and user["plan"] == "pro" else ads_config.ad_slots(),
            "auth_options": {"google": auth.google_enabled(), "free_limit": auth.FREE_DAILY_LIMIT,
                            "guest_limit": GUEST_DAILY_LIMIT}}
    return templates.TemplateResponse(request, template, {**base, **context}, status_code=status_code)


def _faq_pairs(faqs: list[dict]) -> list[tuple[str, str]]:
    return [(f["q"], f["a"]) for f in faqs]


# --------------------------------------------------------------------------- fixed pages
@app.get("/", include_in_schema=False)
def home(request: Request):
    meta = _meta(f"{ads_config.SITE_NAME} – Free Video Downloader, MP3, Image & Passport Photo Tools",
                 "19 free online tools: download videos from TikTok, YouTube, Instagram, Facebook, X and Pinterest, "
                 "convert to MP3, enhance video and images, make passport photos and more.", "/", HOME_FAQS)
    return render(request, "index.html", meta=meta, faqs=HOME_FAQS, posts=blogs_data.latest_posts(4))


@app.get("/blog", include_in_schema=False)
def blog_list(request: Request):
    meta = _meta(f"Blog – Creator Tips, AI Tools & Video Editing | {ads_config.SITE_NAME}",
                 "Guides on AI tools, video editing workflows, photo studio tips and creator monetization.", "/blog")
    return render(request, "blog_list.html", meta=meta, posts=blogs_data.POSTS)


@app.get("/blog/{post_slug}", include_in_schema=False)
def blog_post(request: Request, post_slug: str):
    post = blogs_data.get_post(post_slug)
    if not post:
        raise HTTPException(404, {"code": "not_found", "message": "Article not found."})
    meta = _meta(f"{post['title']} | {ads_config.SITE_NAME}", post["description"], f"/blog/{post_slug}", og_type="article")
    related_tools = [tools_catalog.TOOLS_BY_SLUG[s] for s in post["related_tools"]]
    return render(request, "blog_post.html", meta=meta, post=post, reviews=community.page_reviews(f"blog/{post_slug}"),
                  related_posts=blogs_data.related_posts(post), related_tools=related_tools)


@app.get("/profile", include_in_schema=False)
def profile(request: Request):
    if not auth.current_user(request):
        return RedirectResponse("/?login=1", status_code=303)  # app.js opens the login modal for ?login=1
    meta = _meta(f"Your profile | {ads_config.SITE_NAME}", "Manage your AliTools account.", "/profile")
    meta["noindex"] = True
    return render(request, "profile.html", meta=meta)


@app.get("/contact", include_in_schema=False)
def contact(request: Request):
    meta = _meta(f"Contact | {ads_config.SITE_NAME}", "Get in touch with the AliTools team.", "/contact")
    return render(request, "contact.html", meta=meta)


@app.get("/admin", include_in_schema=False)
def admin_page(request: Request):
    """Owner-only moderation page (accounts listed in ADMIN_EMAILS)."""
    user = auth.current_user(request)
    if not user:
        return RedirectResponse("/?login=1", status_code=303)
    if not community.is_admin(user):
        raise HTTPException(403, {"code": "forbidden", "message": "Admin access only."})
    meta = _meta(f"Admin | {ads_config.SITE_NAME}", "Moderation.", "/admin")
    meta["noindex"] = True
    return render(request, "admin.html", meta=meta, comments=community.admin_comments())


# --------------------------------------------------------------------------- SEO files
LEGAL = {"privacy": "Privacy Policy", "terms": "Terms of Service", "dmca": "DMCA Disclaimer"}


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap():
    today = date.today().isoformat()
    entries = [("/", "1.0", "weekly"), ("/blog", "0.8", "weekly"), ("/contact", "0.4", "yearly")]
    entries += [(f"/{t['slug']}", "0.9", "monthly") for t in tools_catalog.TOOLS]
    entries += [(f"/blog/{p['slug']}", "0.7", "monthly") for p in blogs_data.POSTS]
    entries += [(f"/{slug}", "0.3", "yearly") for slug in LEGAL]
    rows = "\n".join(f"  <url><loc>{SITE_URL}{path}</loc><lastmod>{today}</lastmod>"
                     f"<changefreq>{freq}</changefreq><priority>{prio}</priority></url>" for path, prio, freq in entries)
    xml = f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{rows}\n</urlset>\n'
    return Response(xml, media_type="application/xml")


@app.get("/robots.txt", include_in_schema=False)
def robots():
    text = (f"User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /auth/\nDisallow: /profile\nDisallow: /admin\n"
            f"Disallow: /docs\nDisallow: /redoc\n\nSitemap: {SITE_URL}/sitemap.xml\n")
    return Response(text, media_type="text/plain")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return RedirectResponse("/static/icons/favicon.svg", status_code=301)


# --------------------------------------------------------------------------- /{slug}: must stay LAST
@app.get("/{slug}", include_in_schema=False)
def tool_or_legal(request: Request, slug: str):
    """Tool landing pages and legal pages share one catch-all so nothing above can be shadowed."""
    tool = tools_catalog.get_tool(slug)
    if tool:
        meta = _meta(tool["title"], tool["description"], f"/{slug}", _faq_pairs(tool["faqs"]), favicon=_tool_favicon(tool))
        return render(request, "tool_page.html", meta=meta, tool=tool, related=tools_catalog.related_tools(tool),
                      faqs=tool["faqs"], posts=blogs_data.latest_posts(3), reviews=community.page_reviews(slug))
    if slug in LEGAL:
        meta = _meta(f"{LEGAL[slug]} | {ads_config.SITE_NAME}", f"{LEGAL[slug]} for {ads_config.SITE_NAME}.", f"/{slug}")
        return render(request, "legal.html", meta=meta, page=slug, title=LEGAL[slug],
                      updated=date.today().strftime("%B %d, %Y"))
    raise HTTPException(404, {"code": "not_found", "message": "Page not found."})
