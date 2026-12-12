"""tools_catalog.py - every AliTools tool, defined once.

main.py builds routes, the sitemap, the mega menu and the homepage grid from
TOOLS, and the templates read the same dicts for SEO tags and guides. To add a
tool: add an icon (optional), call `_tool(...)` once, add its slug to a
related list. `_validate()` fails at import time if a slug or category is wrong,
so mistakes show up on startup instead of as a 404 in production.

`engine` tells tool_page.html / app.js which widget to mount:
    media        video downloader (calls /api/fetch-info + /api/download-media)
    mp3          link -> MP3 (same API, format forced to mp3)
    enhance      video 2K/4K enhancer (/api/enhance-video)
    tags         video tag extractor (/api/fetch-info returns `tags`)
    passport-photo, bg-remover, image-enhancer, image-compressor, image-converter,
    image-resizer, yt-thumbnail, qr-code, word-counter   -> client_tools.js (browser only)
"""
from __future__ import annotations

# --------------------------------------------------------------------------- categories
VIDEO, AUDIO, IMAGE = "Video Tools", "Audio & AI", "Image & Creator"
CATEGORIES = [
    {"name": VIDEO, "blurb": "Save videos from the biggest social platforms.", "anchor": "video-tools", "featured": "tiktok-video-downloader"},
    {"name": AUDIO, "blurb": "Turn links into MP3 and sharpen short clips.", "anchor": "audio-ai", "featured": "video-enhancer"},
    {"name": IMAGE, "blurb": "Edit images and plan content without uploading anything.", "anchor": "image-creator", "featured": "passport-photo-maker"},
]

# --------------------------------------------------------------------------- inline logos
# 24x24, currentColor, so one brand colour per tool tints the whole icon.
_FILL = '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">{}</svg>'
_LINE = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
         'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{}</svg>')

ICONS = {
    "youtube": _FILL.format('<path d="M21.6 7.2a2.5 2.5 0 0 0-1.8-1.8C18.2 5 12 5 12 5s-6.2 0-7.8.4A2.5 2.5 0 0 0 2.4 7.2C2 8.8 2 12 2 12s0 3.2.4 4.8a2.5 2.5 0 0 0 1.8 1.8C5.8 19 12 19 12 19s6.2 0 7.8-.4a2.5 2.5 0 0 0 1.8-1.8c.4-1.6.4-4.8.4-4.8s0-3.2-.4-4.8zM10 15V9l5.2 3z"/>'),
    "tiktok": _FILL.format('<path d="M16.6 5.8A4.3 4.3 0 0 1 15.5 3h-3.1v12.4a2.6 2.6 0 1 1-2.6-2.6c.3 0 .5 0 .8.1V9.7a5.7 5.7 0 1 0 4.9 5.7V9.2a7.4 7.4 0 0 0 4.3 1.4V7.5a4.3 4.3 0 0 1-3.2-1.7z"/>'),
    "instagram": _LINE.format('<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor"/>'),
    "facebook": _FILL.format('<path d="M13.5 21v-7.5H16l.4-3h-2.9V8.7c0-.9.3-1.4 1.5-1.4h1.5V4.6c-.3 0-1.2-.1-2.2-.1-2.2 0-3.7 1.3-3.7 3.8v2.2H8v3h2.6V21z"/>'),
    "x": _FILL.format('<path d="M18.2 3h3.1l-6.8 7.7L22.5 21h-6.3l-4.9-6.4L5.7 21H2.6l7.3-8.3L2 3h6.4l4.4 5.9zm-1.1 16.2h1.7L7.4 4.7H5.6z"/>'),
    "pinterest": _LINE.format('<circle cx="12" cy="12" r="9"/><path d="M10.5 20.5l1.8-7.4M9 10.2a3.3 3.3 0 1 1 3.9 3.2"/>'),
    "mp3": _LINE.format('<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>'),
    "wave": _LINE.format('<path d="M3 12h2m3-5v10m4-8v6m4-9v12m4-6h2"/>'),
    "camera": _LINE.format('<rect x="3" y="5" width="14" height="14" rx="2"/><path d="M17 10l4-2v8l-4-2"/>'),
    "scissors": _LINE.format('<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M20 4 8.1 15.9M14.5 14.5 20 20M8.1 8.1 12 12"/>'),
    "sparkle": _LINE.format('<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 17v4M17 19h4"/>'),
    "compress": _LINE.format('<path d="M4 14h6v6M20 10h-6V4M14 10l7-7M3 21l7-7"/>'),
    "convert": _LINE.format('<path d="M4 7h13l-3-3M20 17H7l3 3"/>'),
    "resize": _LINE.format('<path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>'),
    "thumb": _LINE.format('<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M10 9.5v5l4.5-2.5z"/>'),
    "qr": _LINE.format('<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><path d="M14 14h3v3M21 14v.01M17 21h4v-4"/>'),
    "tag": _LINE.format('<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.2"/>'),
    "idcard": _LINE.format('<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="11" r="2.5"/><path d="M5.5 17c.6-2 2-3 3.5-3s2.9 1 3.5 3M15 9h3M15 13h3"/>'),
    "words": _LINE.format('<path d="M4 6h16M4 12h16M4 18h10"/>'),
}


# --------------------------------------------------------------------------- shared copy
def _video_steps(platform: str) -> list[str]:
    """Same four steps for every platform downloader; only the name changes."""
    return [
        f"Open {platform}, tap Share on the video and choose Copy link.",
        "Paste the link into the box above and press Get video.",
        "Pick MP4 quality (1080p, 720p or 480p) or switch to MP3 audio.",
        "Press Download. Your file starts as soon as it's ready.",
    ]


def _video_faqs(platform: str, extra: tuple[str, str]) -> list[dict]:
    """Two generic FAQs plus one platform-specific answer passed in as `extra`."""
    return [
        {"q": f"Is this {platform} downloader free?",
         "a": "Yes. There is no sign-up, no software to install and no limit on how many links you can try."},
        {"q": f"Can I download private {platform} videos?",
         "a": "No. Only public videos can be saved, because AliTools never asks for your login. "
              "Make the video public or use another link."},
        {"q": extra[0], "a": extra[1]},
    ]


# One-line descriptions for the mega menu and search results (the SEO descriptions are too long there).
TAGLINES = {
    "tiktok-video-downloader": "Save TikToks in HD without the watermark",
    "youtube-video-downloader": "MP4 up to 1080p, Shorts included",
    "instagram-reels-downloader": "Save Reels and videos in HD",
    "facebook-video-downloader": "Public videos and Reels in HD or SD",
    "twitter-video-downloader": "Videos and GIFs from any X post",
    "pinterest-video-downloader": "Keep Idea Pins and video pins offline",
    "youtube-to-mp3": "Audio from a YouTube link, up to 320 kbps",
    "video-to-mp3": "Extract MP3 from any supported link",
    "video-enhancer": "Upscale and sharpen short clips to 2K/4K",
    "passport-photo-maker": "Print-ready passport photos at home",
    "background-remover": "Transparent PNG cut-outs in your browser",
    "image-enhancer": "2x upscale with adjustable sharpening",
    "image-compressor": "Shrink JPG and WebP with live KB savings",
    "image-converter": "Convert between WebP, PNG and JPG",
    "image-resizer": "Presets for Instagram, YouTube, X and more",
    "youtube-thumbnail-downloader": "Grab MaxRes and HD thumbnails",
    "qr-code-generator": "Custom QR codes, downloaded as PNG",
    "video-tag-extractor": "See the public keywords behind any video",
    "word-counter": "Words, characters, reading time and limits",
}


def _tool(*, slug, name, category, engine, platform, badge, icon, color, title, description,
          intro, steps, faqs, related) -> dict:
    """Build one catalog entry; `icon` is a key of ICONS and becomes the inline `svg`."""
    return {
        "slug": slug, "name": name, "category": category, "engine": engine, "platform": platform,
        "badge": badge, "svg": ICONS[icon], "color": color, "tagline": TAGLINES[slug],
        "title": title, "description": description, "intro": intro,
        "steps": steps, "faqs": faqs, "related": related,
    }


# --------------------------------------------------------------------------- the 18 tools
TOOLS: list[dict] = [
    # ---- Video Tools
    _tool(slug="tiktok-video-downloader", name="TikTok Video Downloader", category=VIDEO, engine="media",
          platform="TikTok", badge="No watermark", icon="tiktok", color="#fe2c55",
          title="TikTok Video Downloader – Save TikToks Without Watermark",
          description="Download TikTok videos without the watermark in HD. Paste a link, pick MP4 or MP3 and save. Free, fast and no sign-up.",
          intro="Save your own TikToks or clips you have permission to reuse. We ask TikTok for the clean version, so the logo and username overlay are gone when TikTok provides one.",
          steps=_video_steps("TikTok"),
          faqs=_video_faqs("TikTok", ("Does it remove the TikTok watermark?",
                                      "Yes, whenever TikTok offers a clean file. If a post only exposes a watermarked version, that is what we can fetch.")),
          related=["video-to-mp3", "video-enhancer", "instagram-reels-downloader"]),

    _tool(slug="youtube-video-downloader", name="YouTube Video Downloader", category=VIDEO, engine="media",
          platform="YouTube", badge="Up to 1080p", icon="youtube", color="#ff0033",
          title="YouTube Video Downloader – Free MP4 in 1080p, 720p, 480p",
          description="Download YouTube videos and Shorts as MP4 in up to 1080p. Paste the link, choose quality and save. Free and no registration.",
          intro="Paste any public YouTube or Shorts link and choose a resolution. Great for backing up your own uploads or saving clips you are allowed to reuse.",
          steps=_video_steps("YouTube"),
          faqs=_video_faqs("YouTube", ("Can I download YouTube Shorts?",
                                       "Yes. Shorts links work exactly like normal video links.")),
          related=["youtube-to-mp3", "youtube-thumbnail-downloader", "video-tag-extractor"]),

    _tool(slug="instagram-reels-downloader", name="Instagram Reels Downloader", category=VIDEO, engine="media",
          platform="Instagram", badge="Reels & videos", icon="instagram", color="#e1306c",
          title="Instagram Reels Downloader – Save Reels and Videos in HD",
          description="Download Instagram Reels and videos in HD. Copy the link, paste it here and save as MP4 or MP3. Free and no login needed.",
          intro="Archive your own Reels or save a clip you have permission to use. Works with public posts, Reels and video posts.",
          steps=_video_steps("Instagram"),
          faqs=_video_faqs("Instagram", ("Why does my Instagram link fail?",
                                         "The account is probably private, or the post was deleted. Open the link in a private browser window; if it asks you to log in, it cannot be downloaded.")),
          related=["video-enhancer", "image-resizer", "tiktok-video-downloader"]),

    _tool(slug="facebook-video-downloader", name="Facebook Video Downloader", category=VIDEO, engine="media",
          platform="Facebook", badge="HD & SD", icon="facebook", color="#1877f2",
          title="Facebook Video Downloader – Save Facebook Videos Free",
          description="Download public Facebook videos and Reels in HD or SD. Paste the link, choose a format and save to your device in seconds.",
          intro="Save public Facebook videos, Watch clips and Reels. Use the Share menu on the video to copy its link.",
          steps=_video_steps("Facebook"),
          faqs=_video_faqs("Facebook", ("Does it work with fb.watch links?",
                                        "Yes. Short fb.watch links and full facebook.com links are both accepted.")),
          related=["video-to-mp3", "video-enhancer", "twitter-video-downloader"]),

    _tool(slug="twitter-video-downloader", name="X (Twitter) Video Downloader", category=VIDEO, engine="media",
          platform="X (Twitter)", badge="Videos & GIFs", icon="x", color="#14171a",
          title="Twitter (X) Video Downloader – Save Videos and GIFs",
          description="Download videos and GIFs from X (Twitter) posts. Paste the post link, pick a quality and save as MP4. Free, fast and simple.",
          intro="Copy the post link from X or Twitter and save the video inside it. Both x.com and twitter.com links work.",
          steps=_video_steps("X"),
          faqs=_video_faqs("X (Twitter)", ("Can I save GIFs from X?",
                                           "X stores GIFs as short MP4 clips, so they download as MP4 files.")),
          related=["facebook-video-downloader", "video-to-mp3", "video-tag-extractor"]),

    _tool(slug="pinterest-video-downloader", name="Pinterest Video Downloader", category=VIDEO, engine="media",
          platform="Pinterest", badge="Idea Pins & videos", icon="pinterest", color="#e60023",
          title="Pinterest Video Downloader – Save Pins and Idea Videos",
          description="Download Pinterest videos and Idea Pins as MP4. Paste the pin link, choose quality and save. Free with no registration.",
          intro="Keep tutorials, recipes and inspiration clips offline. Paste the link of a video pin and we fetch the file.",
          steps=_video_steps("Pinterest"),
          faqs=_video_faqs("Pinterest", ("Does it work with pin.it short links?",
                                         "Yes. Short pin.it links are expanded automatically before downloading.")),
          related=["image-resizer", "image-compressor", "youtube-video-downloader"]),

    # ---- Audio & AI
    _tool(slug="youtube-to-mp3", name="YouTube to MP3 Converter", category=AUDIO, engine="mp3",
          platform="YouTube", badge="320 kbps", icon="mp3", color="#7c5cff",
          title="YouTube to MP3 Converter – 128 & 320 kbps Audio",
          description="Convert YouTube videos to MP3 at 128 or 320 kbps. Paste the link, choose quality and download the audio. Free, fast and no sign-up.",
          intro="Pull the audio from a YouTube link for podcasts, lectures or your own music. Choose 320 kbps for the best sound or 128 kbps for a smaller file.",
          steps=["Copy the YouTube link.", "Paste it above and press Get video.",
                 "Choose 128 kbps or 320 kbps.", "Press Convert to MP3 and save the file."],
          faqs=[{"q": "Which MP3 quality should I pick?",
                 "a": "320 kbps sounds best and suits music. 128 kbps is fine for speech and keeps files small."},
                {"q": "Is converting videos to MP3 legal?",
                 "a": "Only convert audio you own or have permission to use. You are responsible for respecting copyright."}],
          related=["video-to-mp3", "youtube-video-downloader", "video-tag-extractor"]),

    _tool(slug="video-to-mp3", name="Video to MP3 Converter", category=AUDIO, engine="mp3",
          platform="Any supported site", badge="Any link", icon="wave", color="#06b6d4",
          title="Video to MP3 Converter – Extract Audio From Any Link",
          description="Extract MP3 audio from YouTube, TikTok, Instagram, Facebook or X links. Choose 128 or 320 kbps and download in seconds.",
          intro="One converter for all five platforms. Paste a link, and we return just the audio track as an MP3 file.",
          steps=["Copy a video link from any supported platform.", "Paste it above and press Get video.",
                 "Select MP3 quality.", "Press Convert to MP3 and download."],
          faqs=[{"q": "Which sites does the converter support?",
                 "a": "YouTube, TikTok, Instagram, Facebook, X (Twitter) and Pinterest links."},
                {"q": "Can I convert a file from my phone or computer?",
                 "a": "This tool works with links. Local files never leave your device, so they are not uploaded here."}],
          related=["youtube-to-mp3", "tiktok-video-downloader", "video-enhancer"]),

    _tool(slug="video-enhancer", name="AI Video Enhancer (2K/4K)", category=AUDIO, engine="enhance",
          platform="Short clips", badge="2K / 4K", icon="camera", color="#ff4d6d",
          title="Video Enhancer – Sharpen and Upscale Clips to 2K or 4K",
          description="Upscale and sharpen short videos to 2K or 4K. Paste a link to a clip under 60 seconds and get a crisper, higher-bitrate MP4.",
          intro="This enhancer uses a Lanczos upscale, light sharpening and a higher bitrate. It makes short clips look cleaner on big screens, but it cannot invent detail that was never recorded.",
          steps=["Paste the link of a clip under 60 seconds.", "Press Get video and turn on Enhance.",
                 "Choose 2K (faster) or 4K (needs more server memory).", "Press Enhance & download and wait for the progress bar."],
          faqs=[{"q": "Why is there a 60-second limit?",
                 "a": "Enhancing is processor-heavy. The limit keeps the free service stable for everyone."},
                {"q": "Is this real AI upscaling?",
                 "a": "It is classic signal processing (Lanczos scaling plus sharpening), not a neural network. Results are a clear step up for soft clips, not magic."}],
          related=["image-enhancer", "tiktok-video-downloader", "instagram-reels-downloader"]),

    # ---- Image & Creator (all browser-side except the tag extractor)
    _tool(slug="passport-photo-maker", name="Passport Photo Maker", category=IMAGE, engine="passport-photo",
          platform="Browser", badge="Print Ready", icon="idcard", color="#1d70b8",
          title="Passport Size Photo Maker – Free Online, Print Ready Sheets",
          description="Make passport and ID photos online: crop to 35x45 mm or 2x2 inch, change the background and print a 4x6 or A4 sheet. Private, in your browser.",
          intro="Crop your photo to an official size, swap the background for passport blue or white, tune brightness and print a ready-to-cut sheet. Nothing is uploaded; your photo stays on your device. Always check your country's current photo rules before submitting.",
          steps=["Upload a front-facing photo taken in even light.", "Choose a size preset and zoom or drag to centre your face.",
                 "Pick a studio background colour and adjust edge tolerance, brightness and contrast.",
                 "Download a single HD photo, or build a 4x6 inch or A4 print sheet and print it."],
          faqs=[{"q": "Which passport sizes are included?",
                 "a": "35x45 mm (Pakistan, UK, EU), 2x2 inch (USA, India) and 35x35 mm, plus the option to adjust the crop freely."},
                {"q": "Will my photo be accepted?",
                 "a": "Requirements differ by country and change over time. Use a plain, even background, a neutral expression and check the official guidelines before you print."},
                {"q": "Is my photo uploaded anywhere?",
                 "a": "No. Cropping, background changes and the print sheet are all made in your browser."}],
          related=["background-remover", "image-resizer", "image-compressor"]),

    _tool(slug="background-remover", name="Background Remover", category=IMAGE, engine="bg-remover",
          platform="Browser", badge="Private", icon="scissors", color="#10b981",
          title="Free Background Remover – Make Images Transparent PNG",
          description="Remove a solid or simple image background in your browser and download a transparent PNG. Your photo never leaves your device.",
          intro="Works best on photos with a fairly even background, such as product shots and logos. Pick the colour to remove, adjust the tolerance and export a transparent PNG.",
          steps=["Upload an image.", "Click the background colour in the preview (or use the auto-detected corner colour).",
                 "Adjust tolerance and edge softness until the cut-out looks clean.", "Download the transparent PNG."],
          faqs=[{"q": "Is my image uploaded to a server?",
                 "a": "No. Everything runs in your browser with HTML5 Canvas, so the file stays on your device."},
                {"q": "Why isn't the removal perfect on busy backgrounds?",
                 "a": "This tool removes colours, it does not recognise objects. For cluttered scenes, increase tolerance slowly or crop closer first."}],
          related=["passport-photo-maker", "image-enhancer", "image-converter"]),

    _tool(slug="image-enhancer", name="Image Enhancer (2x)", category=IMAGE, engine="image-enhancer",
          platform="Browser", badge="2x upscale", icon="sparkle", color="#f59e0b",
          title="Image Enhancer – 2x Upscale and Sharpen Photos Online",
          description="Upscale photos 2x and sharpen them in your browser. No upload, no sign-up. Download a larger, crisper PNG or JPG.",
          intro="Doubles the pixel size with smooth resampling and adds an adjustable sharpening pass. Ideal for small thumbnails, profile photos and soft screenshots.",
          steps=["Upload a JPG, PNG or WebP image.", "Set the sharpness amount.",
                 "Press Enhance to see the 2x result.", "Download the enhanced image."],
          faqs=[{"q": "Does it add new detail?",
                 "a": "No. It enlarges and sharpens what is already there, which makes edges look cleaner but cannot restore lost detail."},
                {"q": "What is the maximum size?",
                 "a": "Output is capped at 8000 pixels on the long edge so your browser doesn't run out of memory."}],
          related=["video-enhancer", "image-compressor", "background-remover"]),

    _tool(slug="image-compressor", name="Image Compressor", category=IMAGE, engine="image-compressor",
          platform="Browser", badge="Smaller files", icon="compress", color="#3b82f6",
          title="Image Compressor – Reduce Photo Size in KB Online",
          description="Compress JPG, PNG and WebP images with a quality slider and see the before and after size. Runs in your browser, free.",
          intro="Smaller images load faster and fit upload limits. Drag the quality slider and watch the file size change live.",
          steps=["Upload an image.", "Move the quality slider.",
                 "Compare original and compressed size in KB.", "Download the compressed file."],
          faqs=[{"q": "What quality should I choose?",
                 "a": "70-80% usually looks identical to the original while cutting the file size by more than half."},
                {"q": "Does it work with PNG?",
                 "a": "PNG is lossless, so it is converted to WebP or JPG for compression. Pick the output format in the tool."}],
          related=["image-converter", "image-resizer", "image-enhancer"]),

    _tool(slug="image-converter", name="Image Converter", category=IMAGE, engine="image-converter",
          platform="Browser", badge="WebP / PNG / JPG", icon="convert", color="#8b5cf6",
          title="Image Converter – Convert to WebP, PNG or JPG Online",
          description="Convert images between WebP, PNG and JPG instantly in your browser. No upload, no watermark, completely free.",
          intro="Need a WebP for your website, a PNG with transparency or a JPG for an upload form? Pick the format and download.",
          steps=["Upload an image.", "Choose WebP, PNG or JPG.",
                 "Press Convert.", "Download the new file."],
          faqs=[{"q": "Will transparency be kept?",
                 "a": "Yes for PNG and WebP. JPG has no transparency, so transparent areas turn white."},
                {"q": "Can I convert many files at once?",
                 "a": "Convert them one at a time; each runs instantly because nothing is uploaded."}],
          related=["image-compressor", "image-resizer", "background-remover"]),

    _tool(slug="image-resizer", name="Social Media Image Resizer", category=IMAGE, engine="image-resizer",
          platform="Browser", badge="Preset sizes", icon="resize", color="#ec4899",
          title="Social Media Image Resizer – Instagram, YouTube, X Sizes",
          description="Resize images to Instagram, YouTube, Facebook, X and Pinterest sizes or custom dimensions. Free, private, runs in your browser.",
          intro="Pick a preset such as an Instagram square or a YouTube thumbnail, or enter your own width and height. The image is cropped to fill the frame.",
          steps=["Upload an image.", "Choose a preset or type custom dimensions.",
                 "Check the preview crop.", "Download the resized image."],
          faqs=[{"q": "Which presets are included?",
                 "a": "Instagram post, story and portrait, YouTube thumbnail, Facebook cover, X header and Pinterest pin, plus custom sizes."},
                {"q": "Will my image be stretched?",
                 "a": "No. It is scaled to cover the frame and centre-cropped, so proportions stay natural."}],
          related=["passport-photo-maker", "image-compressor", "youtube-thumbnail-downloader"]),

    _tool(slug="youtube-thumbnail-downloader", name="YouTube Thumbnail Downloader", category=IMAGE, engine="yt-thumbnail",
          platform="YouTube", badge="MaxRes & HD", icon="thumb", color="#ef4444",
          title="YouTube Thumbnail Downloader – Save HD & MaxRes Images",
          description="Download any YouTube video thumbnail in MaxRes, HD or standard quality. Paste the link, preview it and save the image.",
          intro="Study what makes thumbnails click or grab your own for a recap. Paste the video link and pick the largest size available.",
          steps=["Copy the YouTube video link.", "Paste it into the box.",
                 "Preview the MaxRes or HD thumbnail.", "Press Save image."],
          faqs=[{"q": "Why is MaxRes sometimes missing?",
                 "a": "Older or low-resolution uploads have no 1280x720 thumbnail. The tool falls back to the next best size."},
                {"q": "Can I reuse someone else's thumbnail?",
                 "a": "Thumbnails belong to their creators. Use them for reference or with permission."}],
          related=["youtube-video-downloader", "video-tag-extractor", "image-resizer"]),

    _tool(slug="qr-code-generator", name="QR Code Generator", category=IMAGE, engine="qr-code",
          platform="Browser", badge="PNG download", icon="qr", color="#0ea5e9",
          title="QR Code Generator – Free QR for Links and Text",
          description="Create a QR code for any link or text and download it as a PNG. Choose size and colours. No sign-up and no expiry.",
          intro="Turn a link, Wi-Fi note or promo text into a scannable code for posters, bios and packaging. QR codes made here never expire.",
          steps=["Type or paste your link or text.", "Choose size and colours.",
                 "Check the live preview.", "Download the PNG."],
          faqs=[{"q": "Do the QR codes expire?",
                 "a": "No. The data is encoded in the image itself, so it works as long as the link inside works."},
                {"q": "How long can the text be?",
                 "a": "Up to about 1,000 characters at the highest capacity. Shorter text gives a simpler code that scans faster."}],
          related=["word-counter", "image-resizer", "image-converter"]),

    _tool(slug="video-tag-extractor", name="Video Tag Extractor", category=IMAGE, engine="tags",
          platform="YouTube & more", badge="SEO tags", icon="tag", color="#14b8a6",
          title="Video Tag Extractor – See YouTube Tags and Keywords",
          description="Extract the public tags and keywords from a video link to research topics and improve your own video SEO. Free and instant.",
          intro="Public tags show which keywords a creator targets. Use them as research for your own titles, descriptions and hashtags.",
          steps=["Paste a video link.", "Press Get video.",
                 "Read or copy the tag list.", "Reuse the relevant keywords in your own metadata."],
          faqs=[{"q": "Why does a video show no tags?",
                 "a": "Many creators don't add tags, and some platforms never expose them. Try a different video."},
                {"q": "Should I copy every tag I see?",
                 "a": "No. Use tags as inspiration and keep only the ones that truly describe your video."}],
          related=["youtube-video-downloader", "youtube-thumbnail-downloader", "word-counter"]),

    _tool(slug="word-counter", name="Word & Character Counter", category=IMAGE, engine="word-counter",
          platform="Browser", badge="Live count", icon="words", color="#64748b",
          title="Word Counter – Count Words, Characters and Reading Time",
          description="Count words, characters, sentences and reading time as you type. Check caption and title limits for social media. Free and private.",
          intro="Stay inside platform limits for captions, titles and bios. Counts update live and nothing is sent anywhere.",
          steps=["Type or paste your text.", "Watch words, characters and sentences update.",
                 "Compare against your platform's limit.", "Copy your final text."],
          faqs=[{"q": "How is reading time calculated?",
                 "a": "We assume about 200 words per minute, a typical silent-reading speed."},
                {"q": "Is my text saved?",
                 "a": "No. It stays in your browser and disappears when you close the tab."}],
          related=["qr-code-generator", "video-tag-extractor", "image-resizer"]),
]

# --------------------------------------------------------------------------- lookups
TOOLS_BY_SLUG = {t["slug"]: t for t in TOOLS}
TOOL_SLUGS = set(TOOLS_BY_SLUG)
CATEGORY_NAMES = {c["name"] for c in CATEGORIES}


def get_tool(slug: str) -> dict | None:
    return TOOLS_BY_SLUG.get(slug)


def tools_by_category() -> list[dict]:
    """[{name, blurb, anchor, tools:[...]}] in menu order; used by the navbar and homepage."""
    return [{**c, "tools": [t for t in TOOLS if t["category"] == c["name"]]} for c in CATEGORIES]


def related_tools(tool: dict) -> list[dict]:
    return [TOOLS_BY_SLUG[s] for s in tool["related"]]


def _validate() -> None:
    """Fail fast on typos so a bad slug never reaches production."""
    if len(TOOLS) != 19 or len(TOOL_SLUGS) != 19:
        raise ValueError(f"Expected 19 unique tools, found {len(TOOLS)}/{len(TOOL_SLUGS)}")
    for c in CATEGORIES:
        if c["featured"] not in TOOL_SLUGS:
            raise ValueError(f"{c['name']}: unknown featured tool {c['featured']!r}")
    for t in TOOLS:
        if t["category"] not in CATEGORY_NAMES:
            raise ValueError(f"{t['slug']}: unknown category {t['category']!r}")
        missing = [s for s in t["related"] if s not in TOOL_SLUGS]
        if missing or t["slug"] in t["related"]:
            raise ValueError(f"{t['slug']}: bad related slugs {missing}")
        if len(t["faqs"]) < 2 or len(t["steps"]) < 3:
            raise ValueError(f"{t['slug']}: needs at least 2 FAQs and 3 steps")


_validate()
