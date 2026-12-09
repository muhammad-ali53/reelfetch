"""blogs_data.py - SEO articles for the AliTools blog.

To add an article, append a dict to `_RAW_POSTS`. Write the body as a list of HTML
blocks (one <h2> or <p> each) and link internally with this shorthand:

    [[tool:video-enhancer|Try this free tool]]     -> /video-enhancer
    [[post:short-form-video-editing-workflow|Read more]] -> /blog/short-form-video-editing-workflow

Shorthand links are expanded into real anchors carrying `data-smartlink`, which
app.js uses for the Adsterra Smartlink (with its cooldown). Unknown slugs raise
an error at startup, so a typo can never ship as a broken link.

Blocks stay separate (instead of one big string) so blog_post.html can drop the
in-article ad between block 2 and 3 without parsing HTML.
"""
from __future__ import annotations

import re

from tools_catalog import TOOL_SLUGS

_LINK = re.compile(r"\[\[(tool|post):([a-z0-9-]+)\|([^\]]+)\]\]")

_RAW_POSTS: list[dict] = [
    {
        "slug": "best-free-ai-tools-for-content-creators",
        "title": "Best Free AI Tools for Content Creators in 2026",
        "description": "A practical shortlist of free AI-assisted tools that save creators hours every week, from clean cut-outs to sharper video.",
        "category": "AI Tools",
        "date": "2026-11-04",
        "related_tools": ["background-remover", "image-enhancer", "video-enhancer"],
        "related_posts": ["short-form-video-editing-workflow", "creator-monetization-first-1000"],
        "body": [
            "<p>Most creators don't need a dozen subscriptions. They need a handful of reliable tools that remove boring work: cutting out backgrounds, sharpening soft footage, and resizing the same asset for five platforms. Here is a simple stack that costs nothing.</p>",
            "<h2>1. Clean cut-outs without Photoshop</h2>",
            "<p>Product shots, profile pictures and thumbnails all look better on a clean background. A browser-based [[tool:background-remover|background remover]] works well when your photo has an even backdrop, and because it runs on your device your files stay private.</p>",
            "<h2>2. Rescue small or soft images</h2>",
            "<p>Old logos and low-resolution screenshots happen to everyone. The [[tool:image-enhancer|2x image enhancer]] enlarges and sharpens them so they hold up on retina screens. It won't invent detail, but it makes edges look intentional instead of blurry.</p>",
            "<h2>3. Make short clips look crisper</h2>",
            "<p>If you publish clips under a minute, [[tool:video-enhancer|try this free video enhancer]] to upscale to 2K and add a light sharpening pass. It is signal processing, not magic, so start with the best source file you have.</p>",
            "<h2>A realistic workflow</h2>",
            "<p>Shoot in good light, edit in your usual app, then run final exports through the tools above only where they help. For the editing side, [[post:short-form-video-editing-workflow|read more about a fast short-form workflow]].</p>",
        ],
    },
    {
        "slug": "short-form-video-editing-workflow",
        "title": "A Fast Short-Form Video Editing Workflow (Reels, Shorts, TikTok)",
        "description": "Plan, edit and export vertical videos in less time. A repeatable workflow with resizing, audio and quality tips.",
        "category": "Video Editing",
        "date": "2026-11-18",
        "related_tools": ["video-enhancer", "video-to-mp3", "image-resizer"],
        "related_posts": ["best-free-ai-tools-for-content-creators", "grow-on-social-media-without-burning-out"],
        "body": [
            "<p>Fast editors aren't faster typists, they follow a fixed order. Decide the hook first, cut everything that doesn't support it, then polish. This workflow keeps a 30-second video to roughly an hour from idea to export.</p>",
            "<h2>Start with the hook</h2>",
            "<p>The first two seconds decide whether anyone stays. Write the opening line before you film, and put the payoff of the video into it. Everything after is proof.</p>",
            "<h2>Keep your sources organised</h2>",
            "<p>Save your own raw clips and exports in one folder per project. If you need the audio from your own video for a podcast or a voice-over, a [[tool:video-to-mp3|video to MP3 converter]] pulls it out in seconds.</p>",
            "<h2>Export once, reuse everywhere</h2>",
            "<p>Export a high-quality master, then adapt it. Cover images need a different crop for each platform, which the [[tool:image-resizer|social media image resizer]] handles with presets. If the master looks soft on large screens, [[tool:video-enhancer|try this free tool]] before posting.</p>",
            "<h2>Review what worked</h2>",
            "<p>After a week, compare retention across your posts and repeat the pattern of the top one. Our guide on sustainable posting, [[post:grow-on-social-media-without-burning-out|click here to read it]], covers how to build that habit.</p>",
        ],
    },
    {
        "slug": "grow-on-social-media-without-burning-out",
        "title": "How to Grow on Social Media Without Burning Out",
        "description": "Consistency beats intensity. A simple weekly system for planning, researching keywords and tracking what works.",
        "category": "Social Media Growth",
        "date": "2026-12-01",
        "related_tools": ["video-tag-extractor", "youtube-thumbnail-downloader", "qr-code-generator"],
        "related_posts": ["short-form-video-editing-workflow", "creator-monetization-first-1000"],
        "body": [
            "<p>Growth rarely comes from a viral miracle. It comes from showing up with useful content for months. The trick is a system light enough that you will actually keep it.</p>",
            "<h2>Batch your week</h2>",
            "<p>Pick one day to plan, one to film and one to edit. Three focused sessions beat seven scattered ones, and they protect your energy for replying to comments, which is where real communities form.</p>",
            "<h2>Research before you publish</h2>",
            "<p>Look at what already performs in your niche. A [[tool:video-tag-extractor|video tag extractor]] shows the public keywords a successful video targets, and the [[tool:youtube-thumbnail-downloader|thumbnail downloader]] lets you study high-performing thumbnails for composition and contrast. Use both for inspiration, not copying.</p>",
            "<h2>Send viewers somewhere useful</h2>",
            "<p>Give offline audiences an easy way to find you. A [[tool:qr-code-generator|free QR code generator]] makes a scannable link for posters, business cards and event tables, and the code never expires.</p>",
            "<h2>Measure one thing</h2>",
            "<p>Track a single metric per platform, such as average watch time or saves. When you're ready to turn attention into income, [[post:creator-monetization-first-1000|read more about monetizing your first 1,000 followers]].</p>",
        ],
    },
    {
        "slug": "creator-monetization-first-1000",
        "title": "Creator Monetization: Your First Income From 1,000 Followers",
        "description": "Realistic ways small creators earn: services, digital products, affiliate links and ads, plus how to keep your site fast.",
        "category": "Creator Economy",
        "date": "2026-12-06",
        "related_tools": ["image-compressor", "image-converter", "word-counter"],
        "related_posts": ["grow-on-social-media-without-burning-out", "best-free-ai-tools-for-content-creators"],
        "body": [
            "<p>You don't need a million followers to earn. A small, trusting audience often converts better than a huge distracted one. Here are four routes that work at 1,000 followers.</p>",
            "<h2>1. Sell a service</h2>",
            "<p>Editing, design, captions and strategy are easy first offers. Show before-and-after results in your posts and make the next step obvious in your bio.</p>",
            "<h2>2. Sell a small digital product</h2>",
            "<p>Presets, templates and short guides cost nothing to deliver. Keep the product page fast: shrink hero images with an [[tool:image-compressor|image compressor]] and convert them to WebP with the [[tool:image-converter|image converter]], so visitors on mobile data don't leave.</p>",
            "<h2>3. Use affiliate links honestly</h2>",
            "<p>Recommend only what you use and say that the link is an affiliate link. Trust is your real asset. Write clear, tight copy, and check caption limits with the [[tool:word-counter|word and character counter]].</p>",
            "<h2>4. Add ads when you have traffic</h2>",
            "<p>Display ads pay little per visitor, so they only matter with steady traffic from search. Publish helpful, original guides, and [[post:best-free-ai-tools-for-content-creators|read more about tools that speed up your production]].</p>",
        ],
    },
    {
        "slug": "passport-photo-at-home-print-sheet",
        "title": "How to Make a Passport Photo at Home and Print a Sheet",
        "description": "Take, crop and print a passport-size photo at home: lighting, backgrounds, sizes and a cheap 4x6 print sheet.",
        "category": "Photo Studio",
        "date": "2026-12-08",
        "related_tools": ["passport-photo-maker", "background-remover", "image-compressor"],
        "related_posts": ["best-free-ai-tools-for-content-creators", "creator-monetization-first-1000"],
        "body": [
            "<p>A passport photo studio visit costs time and money for a picture you need once every few years. With a phone, a window and a browser, you can make a print-ready sheet at home in about ten minutes.</p>",
            "<h2>Take a good source photo</h2>",
            "<p>Stand facing a window so light falls evenly on your face, keep a neutral expression and have someone take the picture at eye level. Avoid shadows, glasses glare and filters; most rejections come from the source photo, not the editing.</p>",
            "<h2>Crop to the right size</h2>",
            "<p>Sizes vary: 35x45 mm is common in the UK, EU and Pakistan, while 2x2 inch is used in the USA and India. The [[tool:passport-photo-maker|passport photo maker]] has presets, so you only zoom and drag until your face is centred.</p>",
            "<h2>Fix the background</h2>",
            "<p>Official photos usually need a plain white or light background. Swap it with the photo maker, or [[tool:background-remover|try this free tool]] first if you want more control over the cut-out edges.</p>",
            "<h2>Print a full sheet</h2>",
            "<p>Instead of paying per photo, generate a 4x6 inch sheet with eight photos or an A4 sheet with thirty, then print it on photo paper and cut along the borders. If you need to upload the single photo online, shrink it with the [[tool:image-compressor|image compressor]] to meet size limits. Check your country's current rules before you submit, and [[post:best-free-ai-tools-for-content-creators|read more about free tools that save time]].</p>",
        ],
    },
]


# --------------------------------------------------------------------------- build
def _expand_links(block: str, post_slugs: set[str], where: str) -> str:
    """Turn [[tool:slug|text]] / [[post:slug|text]] into anchors, validating the slug."""

    def repl(match: re.Match) -> str:
        kind, slug, text = match.groups()
        known = TOOL_SLUGS if kind == "tool" else post_slugs
        if slug not in known:
            raise ValueError(f"{where}: unknown {kind} slug {slug!r}")
        href = f"/{slug}" if kind == "tool" else f"/blog/{slug}"
        return f'<a href="{href}" class="inline-link" data-smartlink="1">{text}</a>'

    return _LINK.sub(repl, block)


def _build() -> list[dict]:
    slugs = {p["slug"] for p in _RAW_POSTS}
    posts = []
    for raw in _RAW_POSTS:
        for key in ("related_tools",):
            bad = [s for s in raw[key] if s not in TOOL_SLUGS]
            if bad:
                raise ValueError(f"{raw['slug']}: unknown related tools {bad}")
        bad_posts = [s for s in raw["related_posts"] if s not in slugs or s == raw["slug"]]
        if bad_posts:
            raise ValueError(f"{raw['slug']}: bad related posts {bad_posts}")
        blocks = [_expand_links(b, slugs, raw["slug"]) for b in raw["body"]]
        words = sum(len(re.sub(r"<[^>]+>", " ", b).split()) for b in blocks)
        posts.append({**{k: v for k, v in raw.items() if k != "body"},
                      "blocks": blocks, "read_minutes": max(1, round(words / 200))})
    return sorted(posts, key=lambda p: p["date"], reverse=True)


POSTS: list[dict] = _build()
POSTS_BY_SLUG = {p["slug"]: p for p in POSTS}


def get_post(slug: str) -> dict | None:
    return POSTS_BY_SLUG.get(slug)


def latest_posts(limit: int = 3) -> list[dict]:
    return POSTS[:limit]


def related_posts(post: dict) -> list[dict]:
    return [POSTS_BY_SLUG[s] for s in post["related_posts"]]
