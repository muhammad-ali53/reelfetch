"""Multi-engine self-healing downloader with RapidAPI for YouTube, TikTok, Instagram, Facebook & X."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse, parse_qs

import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

log = logging.getLogger("reelfetch.downloader")

MAX_DURATION_SECONDS = int(os.getenv("MAX_DURATION_SECONDS", "1800"))
COOKIES_FILE = os.getenv("COOKIES_FILE", "/etc/secrets/cookies.txt")
SOCIAL_RAPIDAPI_HOST = "instagram-downloader-download-instagram-videos-stories1" + ".p.rapidapi.com"
YT_RAPIDAPI_HOST = "ytstream-download-youtube-videos.p.rapidapi.com"

PLATFORMS = {
    "youtube": ("youtube.com", "youtu.be", "youtube-nocookie.com"),
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "facebook": ("facebook.com", "fb.watch", "fb.com"),
    "x": ("x.com", "twitter.com"),
    "pinterest": ("pinterest.com", "pin.it"),
}

MESSAGES = {
    "invalid_url": "That doesn't look like a valid link. Paste the full URL starting with https://",
    "unsupported": "This site isn't supported. AliTools works with YouTube, TikTok, Instagram, Facebook, X and Pinterest.",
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
        opts["extractor_args"] = {"youtube": {"player_client": ["android", "ios", "web"]}}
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

# --------------------------------------------------------------------------- RapidAPI key rotation
def _load_rapidapi_keys() -> list[str]:
    """RAPIDAPI_KEYS="key1,key2,key3" (commas or spaces); falls back to the old single RAPIDAPI_KEY."""
    raw = os.getenv("RAPIDAPI_KEYS", "") or os.getenv("RAPIDAPI_KEY", "")
    return list(dict.fromkeys(k for k in re.split(r"[,\s]+", raw) if k))  # drop blanks and duplicates, keep order


RAPIDAPI_KEYS = _load_rapidapi_keys()
RAPIDAPI_KEY = RAPIDAPI_KEYS[0] if RAPIDAPI_KEYS else ""  # kept so existing `if not RAPIDAPI_KEY` checks still work
KEY_REST_SECONDS = 900  # how long a rejected key sits out before it is tried again
_key_rest_until: dict[str, float] = {}
_key_cursor = 0
_key_lock = threading.Lock()


def _mask(key: str) -> str:
    return "..." + key[-4:]  # never log a whole key


def _keys_in_order() -> list[str]:
    """Round-robin start, resting keys last. If every key is resting they are all tried anyway."""
    global _key_cursor
    with _key_lock:
        if not RAPIDAPI_KEYS:
            return []
        start, _key_cursor = _key_cursor % len(RAPIDAPI_KEYS), _key_cursor + 1
        ordered = RAPIDAPI_KEYS[start:] + RAPIDAPI_KEYS[:start]
        now = time.time()
        ready = [k for k in ordered if _key_rest_until.get(k, 0) <= now]
        return ready + [k for k in ordered if k not in ready]


def _rapidapi_call(endpoint: str, host: str, timeout: int = 25) -> Optional[dict]:
    """GET `endpoint` with the next usable key; move on to the next key when one is rejected."""
    for key in _keys_in_order():
        req = urllib.request.Request(endpoint, headers={
            "User-Agent": BROWSER_UA, "Accept": "application/json",
            "x-rapidapi-host": host, "x-rapidapi-key": key,
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403, 429):
                with _key_lock:
                    _key_rest_until[key] = time.time() + KEY_REST_SECONDS
                log.warning("RapidAPI key %s rejected with HTTP %s on %s; trying the next key", _mask(key), exc.code, host)
                continue
            log.warning("RapidAPI HTTP %s on %s: %s", exc.code, host, exc.read().decode("utf-8", errors="ignore")[:200])
            return None
        except Exception as exc:  # noqa: BLE001 - timeouts etc.: another key will not help
            log.warning("RapidAPI request to %s failed: %s", host, exc)
            return None
    return None


def _extract_yt_id(url: str) -> Optional[str]:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if "youtu.be" in host:
        vid = parsed.path.lstrip("/").split("/")[0]
        return vid if vid else None
    if "/shorts/" in parsed.path:
        parts = parsed.path.split("/shorts/")
        return parts[1].split("/")[0].split("?")[0] if len(parts) > 1 else None
    qs = parse_qs(parsed.query)
    if "v" in qs and qs["v"]:
        return qs["v"][0]
    m = re.search(r"(?:embed|v)/([0-9A-Za-z_-]{11})", parsed.path)
    return m.group(1) if m else None

def _ytstream_lookup(url: str) -> Optional[dict]:
    """Fetch YouTube metadata & direct streams via YTStream RapidAPI."""
    if not RAPIDAPI_KEY:
        return None
    vid_id = _extract_yt_id(url)
    if not vid_id:
        return None
    endpoint = f"https://{YT_RAPIDAPI_HOST}/dl?id={urllib.parse.quote(vid_id)}"
    data = _rapidapi_call(endpoint, YT_RAPIDAPI_HOST)
    if data and data.get("status") == "OK" and (data.get("formats") or data.get("adaptiveFormats")):
        data["_vid_id"] = vid_id
        return data
    return None

def _expand_url(url: str) -> str:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
        with urllib.request.urlopen(req, timeout=12) as resp:
            return resp.geturl() or url
    except Exception:
        return url

def _social_rapidapi_lookup(url: str) -> Optional[dict]:
    """Fetch TikTok, Instagram, Facebook & X streams via Social RapidAPI."""
    if not RAPIDAPI_KEY:
        return None
    full_url = _expand_url(url)
    enc_url = urllib.parse.quote(full_url, safe="")
    endpoint = f"https://{SOCIAL_RAPIDAPI_HOST}/fetch?url={enc_url}"
    data = _rapidapi_call(endpoint, SOCIAL_RAPIDAPI_HOST)
    if data and data.get("ok") and (data.get("download_url") or data.get("items")):
        return data
    return None

def _download_file(direct_url: str, dest: Path) -> None:
    yt_ref = "https://www." + "youtube" + ".com/"
    req = urllib.request.Request(
        direct_url,
        headers={
            "User-Agent": BROWSER_UA,
            "Referer": yt_ref,
            "Origin": "https://www." + "youtube" + ".com",
        },
    )
    with urllib.request.urlopen(req, timeout=90) as resp, open(dest, "wb") as fh:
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
                "tags": list(info.get("tags") or [])[:40],
                "platform": platform,
                "url": clean,
            }
        except MediaError:
            if platform != "youtube" or not use_cookies:
                break

    if platform == "youtube":
        ytdata = _ytstream_lookup(clean)
        if ytdata:
            thumbs = ytdata.get("thumbnail") or []
            thumb_url = thumbs[-1].get("url") if thumbs else None
            return {
                "title": ytdata.get("title") or "YouTube Video",
                "thumbnail": thumb_url,
                "duration": int(ytdata.get("lengthSeconds") or 0),
                "uploader": ytdata.get("channelTitle") or "YouTube",
                "platform": "youtube",
                "url": clean,
            }

    if platform in ("tiktok", "instagram", "facebook", "x", "pinterest"):
        rdata = _social_rapidapi_lookup(clean)
        if rdata:
            return {
                "title": (rdata.get("caption") or f"{platform.capitalize()} Video")[:120],
                "thumbnail": rdata.get("thumbnail_url"),
                "duration": rdata.get("duration") or 0,
                "uploader": rdata.get("author") or platform.capitalize(),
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

    if platform == "youtube":
        ytdata = _ytstream_lookup(clean)
        if ytdata:
            duration = int(ytdata.get("lengthSeconds") or 0)
            if duration > MAX_DURATION_SECONDS:
                raise MediaError("too_long")
            if max_seconds and duration > max_seconds:
                raise MediaError("too_long_enhance")

            vid_id = ytdata["_vid_id"]
            title = (ytdata.get("title") or vid_id)[:80].strip() or vid_id
            formats = ytdata.get("formats") or []
            adaptive = ytdata.get("adaptiveFormats") or []

            if fmt == "mp3":
                audios = [f for f in adaptive if "audio" in (f.get("mimeType") or "") and f.get("url")]
                orig_audios = [
                    f for f in audios
                    if (f.get("audioTrack") or {}).get("audioIsDefault")
                    or "original" in ((f.get("audioTrack") or {}).get("displayName") or "").lower()
                ]
                pick_list = orig_audios or audios
                src = pick_list[-1]["url"] if pick_list else (formats[0]["url"] if formats else None)

                if not src:
                    raise MediaError("unavailable")
                try:
                    raw_file = workdir / f"{vid_id}_raw.media"
                    dest_mp3 = workdir / f"{vid_id}.mp3"
                    on_progress("downloading", 45)
                    _download_file(src, raw_file)
                    on_progress("processing", 85)
                    cmd = ["ffmpeg", "-y", "-i", str(raw_file), "-vn", "-b:a", f"{quality}k", str(dest_mp3)]
                    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return DownloadResult(path=dest_mp3, title=title, ext="mp3")
                except Exception:
                    raise MediaError("direct_url", src)

            mp4s = [f for f in formats if "mp4" in (f.get("mimeType") or "") and f.get("url")]
            chosen = mp4s[-1]["url"] if mp4s else (formats[0]["url"] if formats else None)
            if not chosen:
                raise MediaError("unavailable")
            try:
                dest_mp4 = workdir / f"{vid_id}.mp4"
                on_progress("downloading", 50)
                _download_file(chosen, dest_mp4)
                on_progress("processing", 100)
                return DownloadResult(path=dest_mp4, title=title, ext="mp4")
            except Exception:
                raise MediaError("direct_url", chosen)


    if platform in ("tiktok", "instagram", "facebook", "x", "pinterest"):
        rdata = _social_rapidapi_lookup(clean)
        if rdata:
            duration = rdata.get("duration") or 0
            if duration > MAX_DURATION_SECONDS:
                raise MediaError("too_long")
            if max_seconds and duration > max_seconds:
                raise MediaError("too_long_enhance")

            vid_id = str(rdata.get("id") or f"reelfetch_{platform}")
            title = (rdata.get("caption") or vid_id)[:80].strip() or vid_id
            items = rdata.get("items") or []
            video_url = rdata.get("download_url") or (items[0].get("download_url") if items else None)

            if fmt == "mp3":
                music_url = rdata.get("music_url")
                if music_url:
                    dest_mp3 = workdir / f"{vid_id}.mp3"
                    on_progress("downloading", 50)
                    _download_file(music_url, dest_mp3)
                    on_progress("processing", 100)
                    return DownloadResult(path=dest_mp3, title=title, ext="mp3")
                if not video_url:
                    raise MediaError("unavailable")
                raw_mp4 = workdir / f"{vid_id}_raw.mp4"
                dest_mp3 = workdir / f"{vid_id}.mp3"
                on_progress("downloading", 40)
                _download_file(video_url, raw_mp4)
                on_progress("processing", 85)
                cmd = ["ffmpeg", "-y", "-i", str(raw_mp4), "-vn", "-b:a", f"{quality}k", str(dest_mp3)]
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return DownloadResult(path=dest_mp3, title=title, ext="mp3")

            if not video_url:
                raise MediaError("unavailable")
            dest_mp4 = workdir / f"{vid_id}.mp4"
            on_progress("downloading", 50)
            _download_file(video_url, dest_mp4)
            on_progress("processing", 100)
            return DownloadResult(path=dest_mp4, title=title, ext="mp4")

    raise MediaError("bot_check")
