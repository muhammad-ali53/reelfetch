"""yt-dlp wrapper: URL validation, metadata lookup and media download.

Everything here is synchronous; the API layer runs it in worker threads.
Failures are normalised into MediaError so the HTTP layer and the frontend
assistant can react to a stable error `code` instead of parsing yt-dlp text.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

log = logging.getLogger("reelfetch.downloader")

MAX_DURATION_SECONDS = int(os.getenv("MAX_DURATION_SECONDS", "1800"))
COOKIES_FILE = os.getenv("COOKIES_FILE", "")

# platform -> domains (subdomains such as vm.tiktok.com or m.facebook.com match too)
PLATFORMS = {
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
    "x": ("x.com", "twitter.com"),
}

MESSAGES = {
    "invalid_url": "That doesn't look like a valid link. Paste the full URL starting with https://",
    "unsupported": "This site isn't supported. ReelFetch works with YouTube, TikTok, Instagram, Facebook and X.",
    "private": "This video is private or needs a login, so it can't be downloaded.",
    "age_restricted": "This video is age-restricted and can't be fetched without a signed-in account.",
    "bot_check": "The platform asked our server to prove it's not a bot. Try again later or use another link.",
    "geo_blocked": "This video isn't available in the region our server runs in.",
    "unavailable": "The video was removed, deleted, or the link is wrong.",
    "timeout": "The platform took too long to respond. Please try again in a moment.",
    "upstream_limited": "The platform is rate-limiting our server right now. Try again in a few minutes.",
    "too_long": f"This video is longer than the {MAX_DURATION_SECONDS // 60}-minute limit.",
    "too_long_enhance": "AI Enhance only works on videos shorter than 60 seconds.",
    "enhance_failed": "The enhancement step failed. Try the 2K option or download without enhancing.",
    "busy": "The server is busy with other downloads. Please retry in a minute.",
    "unknown": "Something went wrong while processing this link.",
}

# Order matters: the first group with a matching phrase wins.
_ERROR_PATTERNS = [
    ("age_restricted", ("confirm your age", "age-restricted", "age restricted", "inappropriate for some users")),
    ("bot_check", ("not a bot", "captcha")),
    ("private", ("private video", "is private", "login required", "log in", "logged-in", "sign in",
                 "requires authentication", "cookies")),
    ("geo_blocked", ("not available in your country", "geo-restricted", "geo restricted")),
    ("unsupported", ("unsupported url", "no suitable extractor")),
    ("unavailable", ("unavailable", "removed", "deleted", "does not exist", "404", "not found")),
    ("upstream_limited", ("429", "too many requests")),
    ("timeout", ("timed out", "timeout", "connection reset")),
]


class MediaError(Exception):
    """A user-facing failure with a stable machine-readable code."""

    def __init__(self, code: str, message: Optional[str] = None):
        self.code = code
        self.message = message or MESSAGES.get(code, MESSAGES["unknown"])
        super().__init__(self.message)


@dataclass
class DownloadResult:
    path: Path
    title: str
    ext: str


def detect_platform(url: str) -> Optional[str]:
    host = (urlparse(url).hostname or "").lower()
    for name, domains in PLATFORMS.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return name
    return None


def validate_url(url: str) -> tuple[str, str]:
    """Return (clean_url, platform) or raise MediaError. Doubles as an SSRF guard:
    only whitelisted social domains ever reach yt-dlp."""
    url = (url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise MediaError("invalid_url")
    platform = detect_platform(url)
    if not platform:
        raise MediaError("unsupported")
    return url, platform


def classify(exc: Exception) -> MediaError:
    text = str(exc).lower()
    for code, needles in _ERROR_PATTERNS:
        if any(n in text for n in needles):
            return MediaError(code)
    log.warning("Unclassified yt-dlp error: %s", exc)
    return MediaError("unknown")


import shutil


def _base_opts(url: str = "") -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "playlist_items": "1",
        "socket_timeout": 20,
        "retries": 3,
        "http_headers": {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        },
    }
    if "youtube.com" in url or "youtu.be" in url:
        secret_cookie = Path("/etc/secrets/cookies.txt")
        tmp_cookie = Path("/tmp/cookies.txt")
        if secret_cookie.is_file():
            import shutil
            shutil.copyfile(secret_cookie, tmp_cookie)
            opts["cookiefile"] = str(tmp_cookie)
    return opts







def _first_entry(info: dict) -> Optional[dict]:
    """Instagram carousels and some X posts come back as playlists; use the first video."""
    if info.get("_type") == "playlist":
        entries = [e for e in (info.get("entries") or []) if e]
        return entries[0] if entries else None
    return info


def _extract(ydl: yt_dlp.YoutubeDL, url: str) -> dict:
    try:
        info = ydl.extract_info(url, download=False)
    except (DownloadError, ExtractorError) as exc:
        raise classify(exc) from exc
    except (TimeoutError, OSError) as exc:
        raise MediaError("timeout") from exc
    info = _first_entry(info) if info else None
    if not info:
        raise MediaError("unavailable")
    return info


def fetch_info(url: str) -> dict:
    """Lightweight metadata lookup for the preview card (nothing is downloaded)."""
    clean, platform = validate_url(url)
    with yt_dlp.YoutubeDL(_base_opts()) as ydl:
        info = _extract(ydl, clean)
    return {
        "title": info.get("title") or "Untitled video",
        "thumbnail": info.get("thumbnail"),
        "duration": info.get("duration"),
        "uploader": info.get("uploader") or info.get("channel"),
        "platform": platform,
        "url": clean,
    }


def _video_format(quality: str, platform: str) -> str:
    h = int(quality)
    if platform == "tiktok":
        # TikTok lists a "download" format that carries the watermark; skip it.
        nw = "[format_id!=download]"
        return f"bv*[height<=?{h}]{nw}+ba/b[height<=?{h}]{nw}/b{nw}/b"
    # Prefer H.264 + AAC so the MP4 plays everywhere, then relax step by step.
    return (f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/"
            f"b[height<={h}]/b")


def download(
    url: str,
    *,
    fmt: str,
    quality: str,
    workdir: Path,
    on_progress: Callable[[str, float], None],
    max_seconds: Optional[int] = None,
) -> DownloadResult:
    """Download `url` into `workdir` as MP4 (quality = max height) or MP3 (quality = kbps)."""
    clean, platform = validate_url(url)
    workdir.mkdir(parents=True, exist_ok=True)

    def hook(d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                on_progress("downloading", d.get("downloaded_bytes", 0) / total * 100)
        elif d.get("status") == "finished":
            on_progress("processing", 100)

    opts = _base_opts()
    opts.update(outtmpl=str(workdir / "%(id)s.%(ext)s"), progress_hooks=[hook])
    if fmt == "mp3":
        opts.update(
            format="bestaudio/best",
            postprocessors=[{"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                             "preferredquality": quality}],
        )
    else:
        opts.update(format=_video_format(quality, platform), merge_output_format="mp4")

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = _extract(ydl, clean)
            duration = info.get("duration")
            if duration and duration > MAX_DURATION_SECONDS:
                raise MediaError("too_long")
            if max_seconds and duration and duration > max_seconds:
                raise MediaError("too_long_enhance")
            ydl.process_ie_result(info, download=True)
    except MediaError:
        raise
    except (DownloadError, ExtractorError) as exc:
        raise classify(exc) from exc
    except (TimeoutError, OSError) as exc:
        raise MediaError("timeout") from exc

    wanted = ".mp3" if fmt == "mp3" else ".mp4"
    files = [p for p in workdir.iterdir() if p.suffix == wanted]
    if not files:  # e.g. a single-stream webm that never needed merging
        files = [p for p in workdir.iterdir() if p.suffix not in {".part", ".ytdl", ".json"}]
    if not files:
        raise MediaError("unknown", "The download finished but no file was produced.")
    best = max(files, key=lambda p: p.stat().st_mtime)
    return DownloadResult(path=best, title=info.get("title") or best.stem, ext=best.suffix.lstrip("."))
