# ReelFetch

All-in-one social video downloader, link-to-MP3 converter and 2K/4K clip enhancer.
FastAPI + yt-dlp + FFmpeg backend, Tailwind front end, no database.

## Features
- YouTube, TikTok (watermark-free when offered), Instagram, Facebook and X links
- MP4 at 1080p / 720p / 480p, or MP3 at 128 / 320 kbps
- Optional Enhance & Sharpen to 2K or 4K (Lanczos scale + unsharp + higher bitrate), limited to clips under 60 s
- Temp files are deleted right after they're streamed; a janitor sweeps abandoned jobs
- Dark/light mode, preview card, live progress, support assistant, SEO + FAQ schema, ad slots, legal pages

## Project layout
```
main.py               FastAPI app, job queue, rate limiting, pages
utils/downloader.py   yt-dlp logic, URL validation, error classification
utils/enhancer.py     FFmpeg upscale/sharpen
templates/            index.html, legal.html (privacy / terms / DMCA)
static/               css, js, icons, robots.txt, sitemap.xml
```

## Run locally
Requires Python 3.11+ and FFmpeg (`ffmpeg -version` should work).
```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
SITE_URL=http://localhost:8000 uvicorn main:app --reload
```
Open http://localhost:8000. Interactive API docs live at `/docs`.

## Docker
```bash
docker build -t reelfetch .
docker run -p 7860:7860 -e SITE_URL=http://localhost:7860 reelfetch
```

## Deploy
**Hugging Face Spaces** – create a Space with the *Docker* SDK, upload these files, and put this at the top of the Space's README:
```
---
title: ReelFetch
sdk: docker
app_port: 7860
---
```
**Render.com** – New → Web Service → connect the repo → Runtime: Docker. Render sets `$PORT` automatically. Add `SITE_URL` in Environment.

After deploying, set `SITE_URL` to your real domain (it fills canonical URLs, JSON-LD, `robots.txt` and `sitemap.xml`), then submit `/sitemap.xml` in Google Search Console.

## Configuration (environment variables)
| Variable | Default | Purpose |
|---|---|---|
| `SITE_URL` | `https://your-domain.com` | Canonical URL, sitemap, schema |
| `MAX_WORKERS` | `2` | Parallel download/enhance jobs |
| `MAX_ACTIVE_JOBS` | `8` | Running jobs before the API answers 503 |
| `MAX_DURATION_SECONDS` | `1800` | Longest video accepted |
| `RATE_LIMIT_INFO` / `RATE_LIMIT_JOBS` | `20` / `6` | Requests per minute per IP |
| `COOKIES_FILE` | – | Optional Netscape cookies file for yt-dlp |

## API
Errors always look like `{"error": {"code": "private", "message": "..."}}`.
```bash
curl -X POST localhost:8000/api/fetch-info -H 'Content-Type: application/json' \
     -d '{"url":"https://www.tiktok.com/@user/video/123"}'

curl -X POST localhost:8000/api/download-media -H 'Content-Type: application/json' \
     -d '{"url":"https://youtu.be/ID","format":"mp3","quality":"320"}'   # -> 202 {job_id, status_url, file_url}

curl localhost:8000/api/jobs/<job_id>          # {status, stage, progress}
curl -OJ localhost:8000/api/file/<job_id>      # file is deleted after this finishes

curl -X POST localhost:8000/api/enhance-video -H 'Content-Type: application/json' \
     -d '{"url":"https://www.instagram.com/reel/ID/","target":"2k"}'
```

## Ads
Paste your Adsterra or Monetag snippet inside the four `.ad-slot` divs in `templates/index.html` (header-banner, below-input-native, sidebar, footer). Check your ad network's policies before enabling.

## Things to know before going live
- **Datacenter IPs get blocked.** YouTube and Instagram often challenge cloud servers. Supplying `COOKIES_FILE` from a throwaway account helps, and so does keeping yt-dlp updated (rebuild regularly).
- **Memory.** 4K encoding can exceed 512 MB RAM; on small free tiers, remove the 4K option from `index.html` and `EnhancePayload`.
- **Rate limiter is in-memory** and per process. Use Redis if you run several instances.
- **Tailwind via CDN** keeps setup simple. For best Core Web Vitals, compile Tailwind and serve a static CSS file.
- **Open Graph image:** add a 1200×630 `static/icons/og-image.png` for rich link previews.
- **Replace** `your-domain.com` contact addresses on the legal pages, and get proper legal review. Downloading copyrighted content may be illegal where you live or host; the operator is responsible for compliance and for responding to DMCA notices.
