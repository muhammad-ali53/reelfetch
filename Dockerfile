# AliTools - works on Hugging Face Spaces (Docker SDK, port 7860) and Render.com
FROM python:3.11-slim

# OMP_NUM_THREADS keeps onnxruntime/BLAS from starting a thread per CPU core (smaller memory footprint on small
# instances); AI_MAX_CONCURRENCY=1 means one cut-out at a time (see utils/image_ai.py).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=7860 \
    OMP_NUM_THREADS=2 \
    AI_MAX_CONCURRENCY=1 \
    U2NET_HOME=/home/appuser/.u2net

# FFmpeg does all the merging, MP3 conversion and enhancement
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Spaces runs containers as UID 1000; use a non-root user everywhere
RUN useradd -m -u 1000 appuser
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=appuser:appuser . .
USER appuser

# Download ONLY the ultra-light u2netp cut-out model (4.7 MB) now, as appuser, so it is baked into the image:
# no download on the first request and no larger model that could exhaust a 512 MB instance.
RUN python -c "from rembg import new_session; new_session('u2netp')"

EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\",\"7860\")}/healthz')" || exit 1

# Render injects $PORT; Spaces uses the default 7860
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-7860} --proxy-headers --forwarded-allow-ips='*'"]
