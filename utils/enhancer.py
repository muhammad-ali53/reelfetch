"""FFmpeg helpers for the 2K / 4K "Enhance & Sharpen" mode.

This is classic signal processing, not machine learning: Lanczos upscale,
a gentle unsharp mask, and a high-bitrate H.264 encode. It's capped to short
clips by the API layer so free-tier servers don't run out of RAM.
"""
from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path
from typing import Callable, Optional

from utils.downloader import MediaError

# short_side is the target for the *shorter* edge, so vertical Reels and
# landscape clips both land on a sensible 1440p / 2160p resolution.
PRESETS = {
    "2k": {"short_side": 1440, "bitrate": 12},   # Mbit/s
    "4k": {"short_side": 2160, "bitrate": 35},
}


def probe(path: Path) -> dict:
    """Return width, height and duration (seconds) via ffprobe."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=30,
    )
    if out.returncode != 0:
        raise MediaError("enhance_failed")
    data = json.loads(out.stdout or "{}")
    stream = (data.get("streams") or [{}])[0]
    return {
        "width": int(stream.get("width") or 0),
        "height": int(stream.get("height") or 0),
        "duration": float((data.get("format") or {}).get("duration") or 0),
    }


def enhance_video(
    src: Path,
    dst: Path,
    target: str = "2k",
    on_progress: Optional[Callable[[float], None]] = None,
    timeout: int = 420,
) -> Path:
    """Upscale + sharpen `src` into `dst`. `on_progress` receives 0.0-1.0."""
    preset = PRESETS[target]
    meta = probe(src)
    short, side = min(meta["width"], meta["height"]), preset["short_side"]

    filters = []
    if short and short < side:  # never downscale a source that's already big enough
        filters.append(
            f"scale=w='if(gt(iw,ih),-2,{side})':h='if(gt(iw,ih),{side},-2)':flags=lanczos"
        )
    filters.append("unsharp=5:5:0.9:5:5:0.4")  # luma + a touch of chroma sharpening

    rate = f"{preset['bitrate']}M"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src), "-vf", ",".join(filters),
        "-c:v", "libx264", "-preset", "veryfast", "-threads", "2",
        "-b:v", rate, "-maxrate", rate, "-bufsize", f"{preset['bitrate'] * 2}M",
        "-x264-params", "rc-lookahead=10", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        "-progress", "pipe:1", "-nostats", str(dst),
    ]

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    timed_out = threading.Event()

    def _kill() -> None:
        timed_out.set()
        proc.kill()

    watchdog = threading.Timer(timeout, _kill)
    watchdog.start()
    try:
        for line in proc.stdout:  # type: ignore[union-attr]
            if on_progress and meta["duration"] and line.startswith("out_time_ms="):
                try:
                    done = int(line.split("=")[1]) / 1_000_000
                    on_progress(min(done / meta["duration"], 1.0))
                except ValueError:
                    pass
        proc.wait()
    finally:
        watchdog.cancel()

    if timed_out.is_set():
        raise MediaError("timeout", "Enhancement took too long and was stopped. Try 2K instead.")
    if proc.returncode != 0 or not dst.exists():
        raise MediaError("enhance_failed")
    return dst
