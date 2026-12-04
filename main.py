"""ReelFetch - FastAPI application.

Routes
  GET  /                      web UI
  POST /api/fetch-info        metadata for the preview card
  POST /api/download-media    start an MP4 / MP3 job           -> 202 + job_id
  POST /api/enhance-video     start a 2K/4K enhance job        -> 202 + job_id
  GET  /api/jobs/{id}         poll progress
  GET  /api/file/{id}         stream the finished file, then delete it

Heavy work runs in a small thread pool; files live in a temp dir and are
removed right after they're streamed (a janitor sweeps anything abandoned).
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
import uuid
from fastapi.responses import HTMLResponse
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, model_validator
from starlette.background import BackgroundTask

from utils import downloader, enhancer
from utils.downloader import MediaError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("reelfetch")

BASE_DIR = Path(__file__).resolve().parent
SITE_URL = os.getenv("SITE_URL", "https://your-domain.com").rstrip("/")
WORK_ROOT = Path(tempfile.gettempdir()) / "reelfetch"
MAX_ENHANCE_SECONDS = 60
JOB_TTL = 600            # seconds before an unclaimed job is swept
MAX_ACTIVE_JOBS = int(os.getenv("MAX_ACTIVE_JOBS", "8"))

HTTP_STATUS = {
    "invalid_url": 422, "unsupported": 422, "private": 403, "age_restricted": 403,
    "bot_check": 403, "geo_blocked": 451, "unavailable": 404, "timeout": 504,
    "too_long": 413, "too_long_enhance": 413, "upstream_limited": 503,
    "enhance_failed": 500, "busy": 503,
}

FAQS = [
    ("Is ReelFetch free to use?",
     "Yes. Paste a link, pick a format and download. There is no sign-up and no watermark added by us."),
    ("Which platforms can I download from?",
     "YouTube, TikTok, Instagram (Reels and videos), Facebook and X (Twitter). Public videos only."),
    ("Can I download TikTok videos without a watermark?",
     "Yes. ReelFetch asks TikTok for the clean version of the video whenever it is available."),
    ("How do I convert a video link to MP3?",
     "Paste the link, choose MP3, pick 128 kbps or 320 kbps and press Convert. The audio is extracted on our server with FFmpeg."),
    ("What does AI Enhance & Sharpen (2K/4K) do?",
     "It upscales the video with a Lanczos filter, applies a light sharpening pass and re-encodes at a higher bitrate. It works on clips under 60 seconds and does not add detail that was never in the original."),
    ("Why can't I download a private or age-restricted video?",
     "Those videos require a signed-in account, which ReelFetch never uses. Make the video public or try another link."),
    ("Do you keep my files?",
     "No. Processed files are deleted from our server as soon as your download finishes, and unclaimed files are removed within minutes."),
]

# --------------------------------------------------------------------------- jobs
jobs: dict[str, dict] = {}
jobs_lock = threading.Lock()
pool = ThreadPoolExecutor(max_workers=int(os.getenv("MAX_WORKERS", "2")))


def _update(job_id: str, **fields) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
        if job is None:
            return
        # progress only moves forward (yt-dlp restarts at 0% for the audio stream)
        if "progress" in fields:
            fields["progress"] = max(job["progress"], fields["progress"])
        job.update(fields)


def _drop_job(job_id: str) -> None:
    with jobs_lock:
        jobs.pop(job_id, None)
    shutil.rmtree(WORK_ROOT / job_id, ignore_errors=True)


def _safe_name(title: str, suffix: str, ext: str) -> str:
    cleaned = re.sub(r"[^\w\s\-().\[\]]", "", title, flags=re.UNICODE).strip()[:80] or "reelfetch"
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
            result.path.unlink(missing_ok=True)  # free disk as soon as the source isn't needed
        _update(job_id, status="done", stage="ready", progress=100, file=str(path),
                filename=_safe_name(result.title, suffix, result.ext))
    except MediaError as exc:
        _update(job_id, status="error", code=exc.code, message=exc.message)
        shutil.rmtree(workdir, ignore_errors=True)
    except Exception:  # noqa: BLE001 - last-resort guard so the job never hangs
        log.exception("Job %s crashed", job_id)
        _update(job_id, status="error", code="unknown", message=downloader.MESSAGES["unknown"])
        shutil.rmtree(workdir, ignore_errors=True)


def _start_job(url: str, fmt: str, quality: str, enhance_to: str | None = None) -> dict:
    url, _ = downloader.validate_url(url)
    with jobs_lock:
        active = sum(1 for j in jobs.values() if j["status"] == "running")
        if active >= MAX_ACTIVE_JOBS:
            raise MediaError("busy")
        job_id = uuid.uuid4().hex
        jobs[job_id] = {"status": "running", "stage": "queued", "progress": 0, "created": time.time()}
    pool.submit(_run_job, job_id, url, fmt, quality, enhance_to)
    return {"job_id": job_id, "status_url": f"/api/jobs/{job_id}", "file_url": f"/api/file/{job_id}"}


def _janitor() -> None:
    while True:
        time.sleep(60)
        cutoff = time.time() - JOB_TTL
        with jobs_lock:
            stale = [jid for jid, j in jobs.items() if j["created"] < cutoff and j["status"] != "running"]
        for jid in stale:
            _drop_job(jid)
        # directories left behind by a crash or restart
        for d in WORK_ROOT.glob("*"):
            if d.is_dir() and d.stat().st_mtime < cutoff and d.name not in jobs:
                shutil.rmtree(d, ignore_errors=True)


@asynccontextmanager
async def lifespan(_: FastAPI):
    shutil.rmtree(WORK_ROOT, ignore_errors=True)
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=_janitor, daemon=True).start()
    yield


# --------------------------------------------------------------------------- rate limiting
class RateLimiter:
    """Tiny in-memory sliding window per client IP. Swap for Redis if you scale out."""

    def __init__(self, limit: int, window: int = 60):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def __call__(self, request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        now = time.time()
        with self.lock:
            q = self.hits[ip]
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry = max(1, int(self.window - (now - q[0])))
                raise HTTPException(
                    429, {"code": "rate_limited", "message": f"Too many requests. Try again in {retry}s."},
                    headers={"Retry-After": str(retry)},
                )
            q.append(now)


light_limit = RateLimiter(int(os.getenv("RATE_LIMIT_INFO", "20")))
heavy_limit = RateLimiter(int(os.getenv("RATE_LIMIT_JOBS", "6")))

# --------------------------------------------------------------------------- app
app = FastAPI(
    title="ReelFetch API",
    description="Fetch metadata, download MP4/MP3 and enhance short videos from YouTube, TikTok, "
                "Instagram, Facebook and X. Errors always look like "
                '`{"error": {"code": "...", "message": "..."}}`.',
    version="1.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def _error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


@app.exception_handler(MediaError)
async def media_error_handler(_: Request, exc: MediaError):
    return _error(HTTP_STATUS.get(exc.code, 502), exc.code, exc.message)


@app.exception_handler(HTTPException)
async def http_error_handler(_: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "http_error", "message": str(exc.detail)}
    return _error(exc.status_code, detail["code"], detail["message"], getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    msg = str(first.get("msg", "Invalid request")).removeprefix("Value error, ")
    return _error(422, "invalid_input", msg)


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
    quality: Literal["1080", "720", "480"] = "1080"  # source quality fed into the enhancer


# --------------------------------------------------------------------------- API

@app.get("/api/tiktok-relay", include_in_schema=False)
def tiktok_relay(url: str):
    """Lightweight JSON relay for TikTok metadata when browser-side CORS/ISP blocks occur."""
    import urllib.request, urllib.parse, json
    clean = (url or "").strip()
    api_endpoints = [
        f"https://tikwm.com{urllib.parse.quote(clean)}&hd=1",
        f"https://tikwm.com{urllib.parse.quote(clean)}&hd=1",
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
        "Accept": "application/json",
    }
    for ep in api_endpoints:
        try:
            req = urllib.request.Request(ep, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read().decode("utf-8"))
                if data.get("code") == 0 and data.get("data"):
                    return data["data"]
        except Exception:
            continue
    raise HTTPException(502, {"code": "unavailable", "message": "Could not fetch this TikTok video."})



@app.post("/api/fetch-info", tags=["api"], summary="Look up video metadata",
          dependencies=[Depends(light_limit)])
def fetch_info(payload: UrlPayload):
    """Returns title, thumbnail, duration, uploader and platform. Nothing is downloaded."""
    return downloader.fetch_info(payload.url)


@app.post("/api/download-media", tags=["api"], status_code=202, summary="Start an MP4 or MP3 job",
          dependencies=[Depends(heavy_limit)])
def download_media(payload: MediaPayload):
    """Queues a download. Poll `status_url`, then GET `file_url` when status is `done`."""
    return _start_job(payload.url, payload.format, payload.quality)


@app.post("/api/enhance-video", tags=["api"], status_code=202, summary="Start a 2K/4K enhance job",
          dependencies=[Depends(heavy_limit)])
def enhance_video(payload: EnhancePayload):
    """Downloads the clip, then upscales and sharpens it. Videos must be under 60 seconds."""
    return _start_job(payload.url, "mp4", payload.quality, payload.target)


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
    # Stream the file, then wipe the job folder the moment the response is finished.
    return FileResponse(job["file"], filename=job["filename"],
                        background=BackgroundTask(_drop_job, job_id))


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True, "ffmpeg": shutil.which("ffmpeg") is not None}


# --------------------------------------------------------------------------- pages
LEGAL = {"privacy": "Privacy Policy", "terms": "Terms of Service", "dmca": "DMCA Disclaimer"}


def _jsonld() -> str:
    """SoftwareApplication + FAQPage structured data, built from the same FAQS shown on the page."""
    graph = {
        "@context": "https://schema.org",
        "@graph": [
            {"@type": "SoftwareApplication", "name": "ReelFetch", "url": f"{SITE_URL}/",
             "applicationCategory": "MultimediaApplication", "operatingSystem": "Any (web browser)",
             "description": "Download videos from YouTube, TikTok, Instagram, Facebook and X, convert to MP3 "
                            "and enhance short clips to 2K/4K.",
             "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}},
            {"@type": "FAQPage", "mainEntity": [
                {"@type": "Question", "name": q,
                 "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in FAQS]},
        ],
    }
    return json.dumps(graph, ensure_ascii=False).replace("</", "<\\/")


@app.get("/", include_in_schema=False)
def home(request: Request):
    return templates.TemplateResponse(request, "index.html",
                                      {"site_url": SITE_URL, "faqs": FAQS, "jsonld": _jsonld()})


def _static_text(name: str, media_type: str) -> Response:
    text = (BASE_DIR / "static" / name).read_text(encoding="utf-8").replace("https://your-domain.com", SITE_URL)
    return Response(text, media_type=media_type)


@app.get("/robots.txt", include_in_schema=False)
def robots():
    return _static_text("robots.txt", "text/plain")


@app.get("/sitemap.xml", include_in_schema=False)
def sitemap(request: Request):
    base = str(request.base_url).rstrip("/").replace("http://", "https://")
    ns = "http://www." + "sitemaps.org" + "/schemas/sitemap/0.9"
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="{ns}">\n'
        f'  <url><loc>{base}/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>\n'
        f'  <url><loc>{base}/terms</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>\n'
        f'  <url><loc>{base}/privacy</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>\n'
        f'  <url><loc>{base}/dmca</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>\n'
        '</urlset>'
    )
    return HTMLResponse(content=xml, media_type="application/xml")





@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return RedirectResponse("/static/icons/favicon.svg", status_code=301)


# Catch-all for the legal pages must stay last so it can't shadow /robots.txt, /sitemap.xml, etc.
@app.get("/{page}", include_in_schema=False)
def legal(request: Request, page: str):
    if page not in LEGAL:
        raise HTTPException(404, {"code": "not_found", "message": "Page not found."})
    return templates.TemplateResponse(request, "legal.html", {
        "site_url": SITE_URL, "page": page, "title": LEGAL[page], "updated": date.today().strftime("%B %d, %Y")})
