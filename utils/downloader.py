"""yt-dlp wrapper with TikTok API fallback: URL validation, metadata lookup and media download.

Everything here is synchronous; the API layer runs it in worker threads.
Failures are normalised into MediaError so the HTTP layer and the frontend
assistant can react to a stable error `code` instead of parsing yt-dlp text.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import urllib.parse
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
    """Return (clean_url, platform) or raise MediaError."""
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


def _base_opts(platform: str = "") -> dict:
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


def _expand_short_url(url: str) -> str:
    """Resolve ://tiktok.com / ://tiktok.com short links to the full video URL."""
    if "://tiktok.com" not in url and "://tiktok.com" not in url:
        return url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.geturl() or url
    except Exception:
        return url


def _tikwm_lookup(url: str) -> dict:
    """Multi-API fallback for TikTok (TikWM + LoveTik) when cloud IP is blocked."""
    full_url = _expand_short_url(url)

    try:
        payload = urllib.parse.urlencode({"url": full_url, "hd": "1"}).encode("utf-8")
        req = urllib.request.Request(
            "https://tikwm.com",
            data=payload,
            headers={
                "User-Agent": BROWSER_UA,
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Origin": "https://tikwm.com",
                "Referer": "https://tikwm.com/",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if body.get("code") == 0 and body.get("data"):
            return body["data"]
    except Exception as exc:
        log.warning("TikWM attempt failed: %s", exc)

    try:
        payload = urllib.parse.urlencode({"query": full_url}).encode("utf-8")
        req = urllib.request.Request(
            "https://lovetik.com",
            data=payload,
            headers={
                "User-Agent": BROWSER_UA,
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Origin": "https://lovetik.com",
                "Referer": "https://lovetik.com",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        links = body.get("links") or []
        mp4_url = next((x.get("a") for x in links if "no watermark" in (x.get("t") or "").lower()), None)
        if not mp4_url and links:
            mp4_url = links[0].get("a")
        mp3_url = next((x.get("a") for x in links if "mp3" in (x.get("t") or "").lower()), None)
        if mp4_url:
            return {
                "id": body.get("vid") or "tiktok_video",
                "title": body.get("desc") or "TikTok video",
                "cover": body.get("cover"),
                "duration": 0,
                "author": {"nickname": body.get("author") or "TikTok"},
                "play": mp4_url,
                "hdplay": mp4_url,
                "music": mp3_url,
            }
    except Exception as exc:
        log.warning("LoveTik backup attempt failed: %s", exc)

    raise MediaError("bot_check")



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
    """Lightweight metadata lookup for the preview card (nothing is downloaded)."""
    clean, platform = validate_url(url)
    try:
        with yt_dlp.YoutubeDL(_base_opts(platform)) as ydl:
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
        if platform != "tiktok":
            raise
        data = _tikwm_lookup(clean)
        author = data.get("author") or {}
        return {
            "title": data.get("title") or "TikTok video",
            "thumbnail": data.get("cover") or data.get("origin_cover"),
            "duration": data.get("duration"),
            "uploader": author.get("nickname") or author.get("unique_id"),
            "platform": "tiktok",
            "url": clean,
        }

def _video_format(quality: str, platform: str) -> str:
    h = int(quality)
    if platform == "tiktok":
        nw = "[format_id!=download]"
        return f"bv*[height<=?{h}]{nw}+ba/b[height<=?{h}]{nw}/b{nw}/b"
    return (
        f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/"
        f"b[height<={h}]/b"
    )


def _download_tiktok_fallback(
    url: str,
    *,
    fmt: str,
    quality: str,
    workdir: Path,
    on_progress: Callable[[str, float], None],
    max_seconds: Optional[int] = None,
) -> DownloadResult:
    data = _tikwm_lookup(url)
    duration = data.get("duration")
    if duration and duration > MAX_DURATION_SECONDS:
        raise MediaError("too_long")
    if max_seconds and duration and duration > max_seconds:
        raise MediaError("too_long_enhance")

    vid_id = str(data.get("id") or "tiktok_media")
    title = (data.get("title") or vid_id).strip()
    on_progress("downloading", 35)

    if fmt == "mp3":
        music_url = data.get("music")
        if music_url:
            dest = workdir / f"{vid_id}.mp3"
            _download_file(music_url, dest)
            on_progress("processing", 100)
            return DownloadResult(path=dest, title=title, ext="mp3")

        video_url = data.get("hdplay") or data.get("play")
        if not video_url:
            raise MediaError("unavailable")
        raw_mp4 = workdir / f"{vid_id}_raw.mp4"
        dest_mp3 = workdir / f"{vid_id}.mp3"
        _download_file(video_url, raw_mp4)
        on_progress("processing", 80)
        cmd = ["ffmpeg", "-y", "-i", str(raw_mp4), "-vn", "-b:a", f"{quality}k", str(dest_mp3)]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return DownloadResult(path=dest_mp3, title=title, ext="mp3")

    video_url = data.get("hdplay") or data.get("play")
    if not video_url:
        raise MediaError("unavailable")
    dest_mp4 = workdir / f"{vid_id}.mp4"
    _download_file(video_url, dest_mp4)
    on_progress("processing", 100)
    return DownloadResult(path=dest_mp4, title=title, ext="mp4")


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

    opts = _base_opts(platform)
    opts.update(outtmpl=str(workdir / "%(id)s.%(ext)s"), progress_hooks=[hook])
    if fmt == "mp3":
        opts.update(
            format="bestaudio/best",
            postprocessors=[
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": quality,
                }
            ],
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
    except MediaError as exc:
        if platform == "tiktok" and exc.code in ("bot_check", "unknown", "upstream_limited", "timeout"):
            return _download_tiktok_fallback(
                clean,
                fmt=fmt,
                quality=quality,
                workdir=workdir,
                on_progress=on_progress,
                max_seconds=max_seconds,
            )
        raise
    except (DownloadError, ExtractorError) as exc:
        err = classify(exc)
        if platform == "tiktok" and err.code in ("bot_check", "unknown", "upstream_limited", "timeout"):
            return _download_tiktok_fallback(
                clean,
                fmt=fmt,
                quality=quality,
                workdir=workdir,
                on_progress=on_progress,
                max_seconds=max_seconds,
            )
        raise err from exc
    except (TimeoutError, OSError) as exc:
        raise MediaError("timeout") from exc

    wanted = ".mp3" if fmt == "mp3" else ".mp4"
    files = [p for p in workdir.iterdir() if p.suffix == wanted]
    if not files:
        files = [p for p in workdir.iterdir() if p.suffix not in {".part", ".ytdl", ".json"}]
    if not files:
        raise MediaError("unknown", "The download finished but no file was produced.")
    best = max(files, key=lambda p: p.stat().st_mtime)
    return DownloadResult(path=best, title=info.get("title") or best.stem, ext=best.suffix.lstrip("."))
