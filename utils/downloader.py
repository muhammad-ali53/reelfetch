"""Self-healing multi-engine downloader for YouTube, TikTok, Instagram, Facebook & X."""
from __future__ import annotations

import json
import logging
import os
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

log = logging.getLogger("reelfetch.downloader")

MAX_DURATION_SECONDS = int(os.getenv("MAX_DURATION_SECONDS", "1800"))
COOKIES_FILE = os.getenv("COOKIES_FILE", "/etc/secrets/cookies.txt")
COBALT_API_URL = os.getenv("COBALT_API_URL", "https://cobalt.tools")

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

_ERROR_PATTERNS = [
    ("age_restricted", ("confirm your age", "age-restricted", "age restricted", "inappropriate for some users")),
    ("bot_check", ("not a bot", "captcha", "ip address is blocked")),
    ("private", ("private video", "is private", "login required", "log in", "logged-in", "sign in",
                 "requires authentication", "cookies")),
    ("geo_blocked", ("not available in your country", "geo-restricted", "geo restricted")),
    ("unsupported", ("unsupported url", "no suitable extractor")),
    ("unavailable", ("unavailable", "removed", "deleted", "does not exist", "404", "not found")),
    ("upstream_limited", ("429", "too many requests")),
    ("timeout", ("timed out", "timeout", "connection reset")),
]

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class MediaError(Exception):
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


def _base_opts(platform: str = "", use_cookies: bool = True) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "playlist_items": "1",
        "socket_timeout": 20,
        "retries": 3,
        "http_headers": {
            "User-Agent": BROWSER_UA,
            "Accept-Language": "en-US,en;q=0.9",
        },
    }
    if platform == "youtube":
        opts["extractor_args"] = {
            "youtube": {
                "player_client": ["android", "ios", "web"],
            }
        }
        if use_cookies:
            cookie_src = Path(COOKIES_FILE) if COOKIES_FILE else Path("/etc/secrets/cookies.txt")
            if not cookie_src.is_file():
                cookie_src = Path("/etc/secrets/cookies.txt")
            if cookie_src.is_file():
                tmp_cookie = Path("/tmp/cookies.txt")
                try:
                    shutil.copyfile(cookie_src, tmp_cookie)
                    opts["cookiefile"] = str(tmp_cookie)
                except OSError:
                    opts["cookiefile"] = str(cookie_src)
    return opts

def _cobalt_fallback(url: str, fmt: str = "mp4", quality: str = "720") -> Optional[str]:
    """Universal open-API fallback when cloud IP is blocked."""
    payload = json.dumps({
        "url": url,
        "videoQuality": quality,
        "downloadMode": "audio" if fmt == "mp3" else "auto",
        "audioFormat": "mp3",
    }).encode("utf-8")
    req = urllib.request.Request(
        COBALT_API_URL,
        data=payload,
        headers={
            "User-Agent": BROWSER_UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if data.get("status") in ("tunnel", "redirect", "stream") and data.get("url"):
            return data["url"]
    except Exception as exc:
        log.warning("Cobalt fallback failed: %s", exc)
    return None


def _download_file(direct_url: str, dest: Path) -> None:
    req = urllib.request.Request(direct_url, headers={"User-Agent": BROWSER_UA})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as fh:
        shutil.copyfileobj(resp, fh)


def _first_entry(info: dict) -> Optional[dict]:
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
    clean, platform = validate_url(url)
    for use_cookies in (True, False):
        try:
            with yt_dlp.YoutubeDL(_base_opts(platform, use_cookies=use_cookies)) as ydl:
                info = _extract(ydl, clean)
            return {
                "title": info.get("title") or "Untitled video",
                "thumbnail": info.get("thumbnail"),
                "duration": info.get("duration"),
                "uploader": info.get("uploader") or info.get("channel"),
                "platform": platform,
                "url": clean,
            }
        except MediaError:
            if platform != "youtube" or not use_cookies:
                break
    if _cobalt_fallback(clean):
        return {
            "title": f"{platform.capitalize()} Video",
            "thumbnail": None,
            "duration": 0,
            "uploader": platform.capitalize(),
            "platform": platform,
            "url": clean,
        }
    raise MediaError("bot_check")


def _video_format(quality: str, platform: str) -> str:
    h = int(quality)
    if platform == "tiktok":
        nw = "[format_id!=download]"
        return f"bv*[height<=?{h}]{nw}+ba/b[height<=?{h}]{nw}/b{nw}/b"
    return (
        f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/"
        f"b[height<={h}]/b"
    )


def download(
    url: str,
    *,
    fmt: str,
    quality: str,
    workdir: Path,
    on_progress: Callable[[str, float], None],
    max_seconds: Optional[int] = None,
) -> DownloadResult:
    clean, platform = validate_url(url)
    workdir.mkdir(parents=True, exist_ok=True)

    def hook(d: dict) -> None:
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                on_progress("downloading", d.get("downloaded_bytes", 0) / total * 100)
        elif d.get("status") == "finished":
            on_progress("processing", 100)

    for use_cookies in (True, False):
        opts = _base_opts(platform, use_cookies=use_cookies)
        opts.update(outtmpl=str(workdir / "%(id)s.%(ext)s"), progress_hooks=[hook])
        if fmt == "mp3":
            opts.update(
                format="bestaudio/best",
                postprocessors=[{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": quality,
                }],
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

            wanted = ".mp3" if fmt == "mp3" else ".mp4"
            files = [p for p in workdir.iterdir() if p.suffix == wanted]
            if not files:
                files = [p for p in workdir.iterdir() if p.suffix not in {".part", ".ytdl", ".json"}]
            if files:
                best = max(files, key=lambda p: p.stat().st_mtime)
                return DownloadResult(path=best, title=info.get("title") or best.stem, ext=best.suffix.lstrip("."))
        except MediaError as exc:
            if exc.code in ("too_long", "too_long_enhance", "private", "age_restricted"):
                raise
            if platform != "youtube" or not use_cookies:
                break
        except Exception:
            if platform != "youtube" or not use_cookies:
                break

    direct_url = _cobalt_fallback(clean, fmt=fmt, quality=quality)
    if direct_url:
        ext = "mp3" if fmt == "mp3" else "mp4"
        dest = workdir / f"reelfetch_{platform}.{ext}"
        on_progress("downloading", 50)
        _download_file(direct_url, dest)
        on_progress("processing", 100)
        return DownloadResult(path=dest, title=f"reelfetch_{platform}", ext=ext)

    raise MediaError("bot_check")
