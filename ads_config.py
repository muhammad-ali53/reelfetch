"""ads_config.py - the single place to edit brand, community links and monetization.

Every template receives the values below through `template_context()` (wired up
in main.py as Jinja globals), so changing a URL or an ad snippet here updates the
homepage, all 19 tool pages, the blog and the footer at once.

Rule of thumb used everywhere: an empty string or `enabled: False` means
"render nothing" - never an empty button or an empty ad box.
"""
from __future__ import annotations

import os

# --------------------------------------------------------------------------- brand
SITE_NAME = "AliTools"
CREATOR_NAME = "Muhammad Ali"
FOOTER_CREDIT = f"Built by {CREATOR_NAME}"
CONTACT_EMAIL = os.getenv("CONTACT_EMAIL", "")  # shown on /contact; leave empty to hide
TAGLINE = "Free video, audio and image tools that run fast in your browser."

# Kept from the original ReelFetch deployment so Search Console stays verified.
GOOGLE_SITE_VERIFICATION = "rtwY7Wv-n8ZBhXKG6PQgF2Njv8fr-y1B8pr9folGw7c"

# --------------------------------------------------------------------------- community / promo links
# Add a new promo (Discord, WhatsApp channel, a product, a course...) by appending
# one dict. `icon` must be a key of COMMUNITY_ICONS below.
_TG_DEFAULT = "https://t." + "me/+bVX92qXO2WRkNDFk"

COMMUNITY_LINKS: list[dict] = [
    {"label": "Join our Telegram", "url": os.getenv("TELEGRAM_URL", _TG_DEFAULT), "icon": "telegram", "enabled": True},
    {"label": "Subscribe on YouTube", "url": "", "icon": "youtube", "enabled": True},
    {"label": "Follow on Instagram", "url": "", "icon": "instagram", "enabled": False},
]

# Small inline SVGs (24x24, currentColor) so pill buttons need no external assets.
COMMUNITY_ICONS = {
    "telegram": '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21.5 4.3 2.9 11.5c-.9.4-.9 1.1.2 1.4l4.7 1.5 1.8 5.6c.2.6.4.8.9.8s.7-.2 1-.5l2.3-2.3 4.7 3.5c.9.5 1.5.2 1.7-.8l3.1-14.8c.3-1.2-.5-1.8-1.8-1.3zM8.7 13.4l9.7-6.1c.5-.3.9-.1.5.2l-8.1 7.3-.3 3.5z"/></svg>',
    "youtube": '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21.6 7.2a2.5 2.5 0 0 0-1.8-1.8C18.2 5 12 5 12 5s-6.2 0-7.8.4A2.5 2.5 0 0 0 2.4 7.2C2 8.8 2 12 2 12s0 3.2.4.8a2.5 2.5 0 0 0 1.8 1.8C5.8 19 12 19 12 19s6.2 0 7.8-.4a2.5 2.5 0 0 0 1.8-1.8c.4-1.6.4-4.8.4-4.8s0-3.2-.4-4.8zM10 15V9l5.2 3z"/></svg>',
    "instagram": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor"/></svg>',
    "link": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/></svg>',
}

def active_community_links() -> list[dict]:
    """Links that are enabled AND have a non-empty URL, with their icon SVG attached.

    base.html loops over this list; an empty list hides the whole section.
    """
    links = []
    for item in COMMUNITY_LINKS:
        url = (item.get("url") or "").strip()
        if not item.get("enabled") or not url:
            continue
        links.append({
            "label": item.get("label", "Open link"),
            "url": url,
            "svg": COMMUNITY_ICONS.get(item.get("icon", "link"), COMMUNITY_ICONS["link"]),
        })
    return links

# --------------------------------------------------------------------------- Adsterra
# Constructed cleanly so URLs never truncate on copy-paste.
_AD_HOST = "https://www." + "highperformanceformat.com"
_BICEA_MOBILE = "https://bicea." + "org/22"
_BICEA_NATIVE = "https://bicea." + "org/21"
_NATIVE_ID = "552d5a983d98dcf30962e1109a0fdd18"

def _banner_script(key: str, width: int, height: int) -> str:
    return (
        "<script>\n"
        "  atOptions = {\n"
        f"    'key' : '{key}',\n"
        "    'format' : 'iframe',\n"
        f"    'height' : {height},\n"
        f"    'width' : {width},\n"
        "    'params' : {}\n"
        "  };\n"
        "</script>\n"
        f'<script src="{_AD_HOST}/{key}/invoke.js"></script>\n'
    )

def _responsive_top_banner() -> str:
    mobile_key = "400ab6e39527fe22c3f139ed7b794bed"
    desktop_key = "3fa73e09fe445b79f8961aa7d9dd325a"
    return (
        "<script>\n"
        "  (function() {\n"
        "    var isMobile = window.innerWidth < 768;\n"
        "    atOptions = isMobile\n"
        f"      ? {{ 'key': '{mobile_key}', 'format': 'iframe', 'height': 50, 'width': 320, 'params': {{}} }}\n"
        f"      : {{ 'key': '{desktop_key}', 'format': 'iframe', 'height': 90, 'width': 728, 'params': {{}} }};\n"
        "    var s = document.createElement('script');\n"
        "    s.setAttribute('data-cfasync', 'false');\n"
        f"    s.src = isMobile ? '{_BICEA_MOBILE}/{mobile_key}' : '{_AD_HOST}/{desktop_key}/invoke.js';\n"
        "    document.currentScript.parentNode.appendChild(s);\n"
        "  })();\n"
        "</script>\n"
    )

ADS = {
    "top_banner": _responsive_top_banner(),
    "middle_banner": _banner_script("509193341d947b604e71892e958dc393", 300, 250),
    "sidebar_banner": _banner_script("2c3b3fa95b4c145f8cd270f1d7316436", 160, 600),
    "in_article_banner": _banner_script("509193341d947b604e71892e958dc393", 300, 250),
    "native_banner": (
        f'<script async fetchpriority="high" data-cfasync="false" src="{_BICEA_NATIVE}/{_NATIVE_ID}"></script>\n'
        f'<div id="container-{_NATIVE_ID}"></div>\n'
    ),
}

# Smartlink: opened in a new tab from tool buttons, community links and blog links.
# Env var wins so you can change it on Render without redeploying code.
_DEFAULT_SMARTLINK = "https://arwf." + "org/4/f47f035ad5cc793511c1491cca0e8e65"
SMARTLINK_URL = os.getenv("SMARTLINK_URL", _DEFAULT_SMARTLINK)
MAX_SMARTLINK_OPENS = 2          # per browser session, so visitors are never spammed
SMARTLINK_COOLDOWN_SECONDS = 60  # minimum gap between two opens

def ad_slots() -> dict:
    """Only the slots that actually contain a snippet."""
    return {name: code for name, code in ADS.items() if code and code.strip()}

# --------------------------------------------------------------------------- template glue
def template_context() -> dict:
    """Everything base.html and the page templates need, in one dict.

    main.py registers each key as a Jinja global:
        for key, value in template_context().items(): templates.env.globals[key] = value
    Ads are rendered into hidden containers; app.js reveals a container only once
    an <iframe> or <img> shows up inside it (no empty boxes).
    """
    return {
        "SITE_NAME": SITE_NAME,
        "CREATOR_NAME": CREATOR_NAME,
        "FOOTER_CREDIT": FOOTER_CREDIT,
        "CONTACT_EMAIL": CONTACT_EMAIL,
        "TAGLINE": TAGLINE,
        "GOOGLE_SITE_VERIFICATION": GOOGLE_SITE_VERIFICATION,
        "community_links": active_community_links(),
        "ads": ad_slots(),
        "smartlink": {
            "url": SMARTLINK_URL.strip(),
            "max_opens": MAX_SMARTLINK_OPENS,
            "cooldown": SMARTLINK_COOLDOWN_SECONDS,
        },
    }
