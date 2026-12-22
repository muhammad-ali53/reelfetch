"""utils/image_ai.py - server-side portrait tools for the image pages.

  remove_bg_bytes(bytes) -> bytes   transparent PNG cut-out (u2netp segmentation model)
  detect_face_box(bytes) -> dict    {found, x, y, w, h} of the main face, normalised to 0..1

Why the model is run through onnxruntime directly
  Importing the `rembg` package pulls in scipy, scikit-image, pymatting and numba. On a small shared CPU that import alone
  takes tens of seconds and a lot of memory, which is what made the first cut-out time out. rembg is only needed to
  DOWNLOAD the model (the Dockerfile does that at build time); at run time we load the same u2netp.onnx file ourselves
  and repeat rembg's own pre/post-processing, which is a few lines.

Other design notes
  * Heavy libraries are imported lazily, so the site boots without them. A missing library or model surfaces as
    ImageAIError("ai_unavailable") and the front end shows a clear message instead of a broken result.
  * Faces are protected: when a face is detected, an ellipse over it is forced fully opaque, so a weak mask can
    never punch a hole through the face.
  * At most AI_MAX_CONCURRENCY cut-outs run at once (default 1); extra requests wait up to AI_QUEUE_WAIT seconds.

Environment: REMBG_MODEL (default u2netp), U2NET_HOME (model folder), AI_MAX_CONCURRENCY, AI_QUEUE_WAIT, OMP_NUM_THREADS.
"""
from __future__ import annotations

import io
import logging
import os
import threading
from contextlib import contextmanager

log = logging.getLogger("alitools.image_ai")

MODEL_NAME = os.getenv("REMBG_MODEL", "u2netp")   # 4.7 MB; "u2net_human_seg" is more accurate but ~170 MB
MODEL_INPUT = 320           # the u2net family works on 320 x 320 inputs
MAX_PIXELS = 40_000_000     # refuse bigger images before decoding them (decompression-bomb guard)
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


def _model_file() -> str:
    home = os.getenv("U2NET_HOME") or os.path.join(os.path.expanduser("~"), ".u2net")
    return os.path.join(home, f"{MODEL_NAME}.onnx")


def _download_model() -> None:
    """Only used when the model file is missing at run time (the Dockerfile normally bakes it into the image)."""
    try:
        from rembg import new_session   # downloads the file into U2NET_HOME as a side effect
        new_session(MODEL_NAME)
    except Exception as exc:  # noqa: BLE001
        log.error("Model file %s is missing and could not be downloaded: %s", _model_file(), exc)
        raise ImageAIError("ai_unavailable", "The background-removal model is not installed on this server.", 503) from exc


def get_session():
    """The shared onnxruntime session for the u2netp model, created once."""
    global _session
    if _session is None:
        with _session_lock:
            if _session is None:
                try:
                    import onnxruntime as ort
                except ImportError as exc:
                    raise ImageAIError("ai_unavailable", "Background removal isn't installed on this server.", 503) from exc
                if not os.path.isfile(_model_file()):
                    _download_model()
                try:
                    opts = ort.SessionOptions()
                    opts.intra_op_num_threads = max(1, int(os.getenv("OMP_NUM_THREADS", "2")))
                    opts.inter_op_num_threads = 1
                    _session = ort.InferenceSession(_model_file(), sess_options=opts, providers=["CPUExecutionProvider"])
                except Exception as exc:  # noqa: BLE001
                    log.exception("Could not load %s", _model_file())
                    raise ImageAIError("ai_unavailable", "The background-removal model could not be loaded.", 503) from exc
    return _session


def _predict_mask(session, img):
    """Soft foreground mask ('L', same size as `img`). Same pre/post-processing rembg applies to the u2net models."""
    import numpy as np
    from PIL import Image
    small = img.convert("RGB").resize((MODEL_INPUT, MODEL_INPUT), Image.LANCZOS)
    arr = np.asarray(small, dtype=np.float32)
    arr = arr / max(float(arr.max()), 1e-6)
    arr = (arr - np.array([0.485, 0.456, 0.406], dtype=np.float32)) / np.array([0.229, 0.224, 0.225], dtype=np.float32)
    batch = np.ascontiguousarray(arr.transpose(2, 0, 1)[None], dtype=np.float32)
    pred = session.run(None, {session.get_inputs()[0].name: batch})[0][0, 0]
    lo, hi = float(pred.min()), float(pred.max())
    pred = (pred - lo) / max(hi - lo, 1e-6)
    return Image.fromarray((pred * 255).astype("uint8")).resize(img.size, Image.LANCZOS)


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
def _largest_face(img):
    """Largest frontal face in `img` as fractions (x, y, w, h), or None. Raises ImageAIError if detection is unavailable."""
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise ImageAIError("ai_unavailable", "Face detection isn't installed on this server.", 503) from exc
    small = _fit(img, FACE_SIDE)
    gray = cv2.equalizeHist(cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2GRAY))
    height, width = gray.shape
    min_side = max(24, int(min(height, width) * 0.08))
    cascade = _get_cascade()
    with _detect_lock:
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(min_side, min_side))
        if len(faces) == 0:  # second, more forgiving pass for slightly tilted or shadowed faces
            faces = cascade.detectMultiScale(gray, scaleFactor=1.05, minNeighbors=3, minSize=(min_side, min_side))
    if len(faces) == 0:
        return None
    x, y, w, h = max(faces, key=lambda f: int(f[2]) * int(f[3]))   # the main subject is the biggest face
    return float(x) / width, float(y) / height, float(w) / width, float(h) / height


def _protect_face(img, mask):
    """Force an ellipse over the detected face fully opaque, so a weak mask can never erase part of the face."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    try:
        face = _largest_face(img)
    except ImageAIError:
        return mask                    # no detector available: keep the model's mask as it is
    if not face:
        return mask
    fx, fy, fw, fh = face
    W, H = img.size
    cx, cy, rx, ry = (fx + fw / 2) * W, (fy + fh * 0.52) * H, fw * W * 0.46, fh * H * 0.58
    guard = Image.new("L", img.size, 0)
    ImageDraw.Draw(guard).ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=255)
    guard = guard.filter(ImageFilter.GaussianBlur(max(2.0, fw * W * 0.04)))
    return ImageChops.lighter(mask, guard)


def remove_bg_bytes(image_bytes: bytes) -> bytes:
    """Return a transparent PNG with the subject cut out. Never touches the RGB pixels, only the alpha mask."""
    from PIL import ImageFilter
    img = _fit(_open_image(image_bytes), OUTPUT_SIDE)
    with _inference_slot():
        mask = _predict_mask(get_session(), img)
    mask = _protect_face(img, mask)
    # Clean the mask: drop faint haze in the background and make the subject's interior fully solid, so faces and
    # clothes are never left see-through; then a very light blur keeps the edge smooth instead of jagged.
    mask = mask.point(lambda a: 0 if a < 12 else (255 if a > 243 else a)).filter(ImageFilter.GaussianBlur(0.8))
    out = img.convert("RGBA")
    out.putalpha(mask)
    buf = io.BytesIO()
    out.save(buf, format="PNG", compress_level=1)
    return buf.getvalue()


def detect_face_box(image_bytes: bytes) -> dict:
    """Largest frontal face as fractions of the image: {found, x, y, w, h}. found=False when none is seen."""
    face = _largest_face(_open_image(image_bytes))
    if not face:
        return {"found": False, "x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
    return {"found": True, "x": round(face[0], 4), "y": round(face[1], 4), "w": round(face[2], 4), "h": round(face[3], 4)}


def warmup() -> None:
    """Load the model and the cascade ahead of the first request (main.py does this in the background at start-up)."""
    for loader in (get_session, _get_cascade):
        try:
            loader()
        except ImageAIError as exc:
            log.warning("AI warm-up skipped: %s", exc.message)
