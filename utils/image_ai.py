"""utils/image_ai.py - server-side portrait tools for the image pages.

  remove_bg_bytes(bytes) -> bytes   transparent PNG cut-out (rembg + the small u2netp model)
  detect_face_box(bytes) -> dict    {found, x, y, w, h} of the main face, normalised to 0..1

Design notes
  * Heavy libraries (rembg, OpenCV, numpy, Pillow) are imported lazily inside the functions. The rest of the
    site still boots where they are missing (local development) and start-up stays fast. A missing library
    surfaces as ImageAIError("ai_unavailable"), and the front end falls back to its in-browser tools.
  * The neural net only sees a downscaled copy (INFER_SIDE). Its mask is then scaled back up and applied to the
    full-resolution photo, so the cut-out keeps its sharpness while inference stays fast and light on memory.
  * At most AI_MAX_CONCURRENCY cut-outs run at once (default 1); extra requests wait up to AI_QUEUE_WAIT seconds.
    On a 512 MB instance that is what keeps one busy moment from exhausting memory.

Environment: REMBG_MODEL (default u2netp), AI_MAX_CONCURRENCY, AI_QUEUE_WAIT, AI_PRELOAD (see main.py).
"""
from __future__ import annotations

import io
import logging
import os
import threading
from contextlib import contextmanager

log = logging.getLogger("alitools.image_ai")

MODEL_NAME = os.getenv("REMBG_MODEL", "u2netp")   # 4.7 MB; "u2net_human_seg" is more accurate but ~170 MB
MAX_PIXELS = 40_000_000     # refuse bigger images before decoding them (decompression-bomb guard)
INFER_SIDE = 1024           # long edge the network works on
OUTPUT_SIDE = 3000          # long edge of the returned cut-out, at most
FACE_SIDE = 800             # long edge used for face detection
QUEUE_WAIT = float(os.getenv("AI_QUEUE_WAIT", "25"))

_slots = threading.BoundedSemaphore(max(1, int(os.getenv("AI_MAX_CONCURRENCY", "1"))))
_session = None
_session_lock = threading.Lock()
_cascade = None
_cascade_lock = threading.Lock()
_detect_lock = threading.Lock()   # one CascadeClassifier instance is shared, so detections take turns


class ImageAIError(Exception):
    """A failure with a stable code and an HTTP status; main.py turns it into the usual JSON error."""

    def __init__(self, code: str, message: str, status: int = 400):
        self.code, self.message, self.status = code, message, status
        super().__init__(message)


# --------------------------------------------------------------------------- helpers
def _open_image(data: bytes):
    """Decode upload bytes into an upright RGB Pillow image, with size checks done before decoding."""
    if not data:
        raise ImageAIError("invalid_image", "No image was received.", 422)
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise ImageAIError("ai_unavailable", "Image processing isn't installed on this server.", 503) from exc
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_PIXELS:   # size is known from the header, nothing is decoded yet
            raise ImageAIError("image_too_large", "That image has too many pixels. Please use a smaller photo.", 413)
        img = ImageOps.exif_transpose(img)        # same orientation a browser shows, so coordinates line up
        return img.convert("RGB")
    except ImageAIError:
        raise
    except Exception as exc:  # noqa: BLE001 - any decoder failure means "not a usable image"
        raise ImageAIError("invalid_image", "That file could not be read as an image.", 422) from exc


def _fit(img, side: int):
    """Copy of `img` whose long edge is at most `side` pixels."""
    from PIL import Image
    if max(img.size) <= side:
        return img.copy()
    scale = side / max(img.size)
    return img.resize((max(1, round(img.width * scale)), max(1, round(img.height * scale))), Image.LANCZOS)


@contextmanager
def _inference_slot():
    if not _slots.acquire(timeout=QUEUE_WAIT):
        raise ImageAIError("ai_busy", "The cut-out service is busy. Please try again in a few seconds.", 503)
    try:
        yield
    finally:
        _slots.release()


def get_session():
    """The shared rembg session, created once. Needs the model file the Dockerfile downloads at build time."""
    global _session
    if _session is None:
        with _session_lock:
            if _session is None:
                try:
                    from rembg import new_session
                except ImportError as exc:
                    raise ImageAIError("ai_unavailable", "Background removal isn't installed on this server.", 503) from exc
                try:
                    _session = new_session(MODEL_NAME, providers=["CPUExecutionProvider"])
                except Exception as exc:  # noqa: BLE001
                    log.exception("Could not load the %s model", MODEL_NAME)
                    raise ImageAIError("ai_unavailable", "The background-removal model could not be loaded.", 503) from exc
    return _session


def _get_cascade():
    """OpenCV's bundled frontal-face Haar cascade. Wheels of OpenCV 4.x ship the XML; 5.x wheels do not."""
    global _cascade
    if _cascade is None:
        with _cascade_lock:
            if _cascade is None:
                try:
                    import cv2
                except ImportError as exc:
                    raise ImageAIError("ai_unavailable", "Face detection isn't installed on this server.", 503) from exc
                name = "haarcascade_frontalface_default.xml"
                dirs = [getattr(getattr(cv2, "data", None), "haarcascades", ""), os.path.join(os.path.dirname(cv2.__file__), "data")]
                path = next((os.path.join(d, name) for d in dirs if d and os.path.isfile(os.path.join(d, name))), None)
                cascade = cv2.CascadeClassifier(path) if path else None
                if cascade is None or cascade.empty():
                    log.error("Haar cascade %s not found (OpenCV %s). Use opencv-python-headless<5.", name, cv2.__version__)
                    raise ImageAIError("ai_unavailable", "Face detection data is missing on this server.", 503)
                _cascade = cascade
    return _cascade


# --------------------------------------------------------------------------- public API
def remove_bg_bytes(image_bytes: bytes) -> bytes:
    """Return a transparent PNG with the subject cut out. Never touches the RGB pixels, only the alpha mask."""
    from PIL import Image, ImageFilter
    img = _fit(_open_image(image_bytes), OUTPUT_SIDE)
    small = _fit(img, INFER_SIDE)
    with _inference_slot():
        session = get_session()
        from rembg import remove
        cut = remove(small, session=session)            # RGBA from the neural network
    mask = cut.getchannel("A")
    # Clean the mask: drop faint haze in the background and make the subject's interior fully solid, so faces and
    # clothes are never left see-through; then a very light blur keeps the edge smooth instead of jagged.
    mask = mask.point(lambda a: 0 if a < 12 else (255 if a > 243 else a)).filter(ImageFilter.GaussianBlur(0.8))
    if mask.size != img.size:
        mask = mask.resize(img.size, Image.LANCZOS)
    out = img.convert("RGBA")
    out.putalpha(mask)
    buf = io.BytesIO()
    out.save(buf, format="PNG", compress_level=3)
    return buf.getvalue()


def detect_face_box(image_bytes: bytes) -> dict:
    """Largest frontal face as fractions of the image: {found, x, y, w, h}. found=False when none is seen."""
    img = _open_image(image_bytes)
    small = _fit(img, FACE_SIDE)
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise ImageAIError("ai_unavailable", "Face detection isn't installed on this server.", 503) from exc
    gray = cv2.equalizeHist(cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2GRAY))
    height, width = gray.shape
    min_side = max(24, int(min(height, width) * 0.08))
    cascade = _get_cascade()
    with _detect_lock:
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_side, min_side))
        if len(faces) == 0:  # second, more forgiving pass for slightly tilted or shadowed faces
            faces = cascade.detectMultiScale(gray, scaleFactor=1.05, minNeighbors=3, minSize=(min_side, min_side))
    if len(faces) == 0:
        return {"found": False, "x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
    x, y, w, h = max(faces, key=lambda f: int(f[2]) * int(f[3]))   # the main subject is the biggest face
    return {"found": True, "x": round(float(x) / width, 4), "y": round(float(y) / height, 4),
            "w": round(float(w) / width, 4), "h": round(float(h) / height, 4)}


def warmup() -> None:
    """Load the model and the cascade ahead of the first request (main.py calls this when AI_PRELOAD=1)."""
    for loader in (get_session, _get_cascade):
        try:
            loader()
        except ImageAIError as exc:
            log.warning("AI warm-up skipped: %s", exc.message)
