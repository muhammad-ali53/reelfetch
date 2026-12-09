"""patch_downloader.py - upgrades your existing utils/downloader.py for AliTools.

Run from the repository root:
    python patch_downloader.py                      # patches utils/downloader.py
    python patch_downloader.py path/to/downloader.py

It changes only what AliTools needs and leaves every engine untouched
(yt-dlp Android/iOS + cookie retry, YTStream, Social Downloader, direct_url):
  1. adds Pinterest (pinterest.com, pin.it) to PLATFORMS
  2. lets the Social Downloader fallback and short-URL expansion handle Pinterest too
  3. renames the "unsupported" message to AliTools and lists Pinterest
  4. returns public `tags` from fetch_info (used by the Video Tag Extractor tool)

Safe to re-run: it reports "already patched" instead of editing twice, and it
saves a backup next to the file as downloader.py.bak before writing.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

# (old text, new text, how many times old text must appear)
EDITS = [
    ('    "x": ("x.com", "twitter.com"),\n}',
     '    "x": ("x.com", "twitter.com"),\n    "pinterest": ("pinterest.com", "pin.it"),\n}', 1),
    ("This site isn't supported. ReelFetch works with YouTube, TikTok, Instagram, Facebook and X.",
     "This site isn't supported. AliTools works with YouTube, TikTok, Instagram, Facebook, X and Pinterest.", 1),
    ('if platform in ("tiktok", "instagram", "facebook", "x"):',
     'if platform in ("tiktok", "instagram", "facebook", "x", "pinterest"):', 2),
    ('                "uploader": info.get("uploader") or info.get("channel"),\n',
     '                "uploader": info.get("uploader") or info.get("channel"),\n'
     '                "tags": list(info.get("tags") or [])[:40],\n', 1),
]


def main() -> None:
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "utils/downloader.py")
    if not path.is_file():
        sys.exit(f"File not found: {path}")
    source = path.read_text(encoding="utf-8")
    if '"pinterest": ("pinterest.com", "pin.it")' in source:
        sys.exit("Already patched - nothing to do.")

    for old, new, expected in EDITS:
        found = source.count(old)
        if found != expected:
            sys.exit(f"Aborted, nothing written: expected {expected} match(es) but found {found} for:\n{old!r}\n"
                     "Your file differs from the version this patch was written for.")
        source = source.replace(old, new)

    shutil.copyfile(path, path.with_suffix(path.suffix + ".bak"))
    path.write_text(source, encoding="utf-8")
    print(f"Patched {path} ({len(EDITS)} edits). Backup: {path}.bak")


if __name__ == "__main__":
    main()
