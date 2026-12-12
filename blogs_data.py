"""blogs_data.py - long-form SEO articles for the AliTools blog.

To add an article, append a dict to `_RAW_POSTS`. Write `body` as a list of HTML blocks
(<h2>, <h3>, <p>, <ul>, callouts) and link internally with this shorthand:

    [[tool:video-enhancer|Try this free tool]]               -> /video-enhancer
    [[post:short-form-video-editing-workflow|Read more]]     -> /blog/short-form-video-editing-workflow

Shorthand links become real anchors carrying `data-smartlink` (app.js uses it for the Adsterra
Smartlink cooldown). Callouts use  <aside class='callout'><strong>Pro tip:</strong> ...</aside>.
Use single quotes for HTML attributes inside the Python strings.

Startup checks (so mistakes never reach production): unknown tool/post slugs raise an error,
and every article must be at least MIN_WORDS words long.
"""
from __future__ import annotations

import re

from tools_catalog import TOOL_SLUGS

MIN_WORDS = 800
_LINK = re.compile(r"\[\[(tool|post):([a-z0-9-]+)\|([^\]]+)\]\]")


def _tip(text: str) -> str:
    return f"<aside class='callout'><strong>Pro tip:</strong> {text}</aside>"


_RAW_POSTS: list[dict] = [
    {
        "slug": "passport-photo-at-home-print-sheet",
        "title": "How to Take and Print a Passport Photo at Home (Without Getting It Rejected)",
        "description": "A step-by-step guide to shooting, cropping, cleaning up the background and printing a passport photo sheet at home, plus the mistakes that cause rejections.",
        "category": "Photo Studio",
        "date": "2026-12-10",
        "related_tools": ["passport-photo-maker", "background-remover", "image-compressor"],
        "related_posts": ["best-free-ai-tools-for-content-creators", "creator-monetization-first-1000"],
        "body": [
            "<p>A trip to a photo studio for a passport picture costs time and money, and you often leave with a photo you dislike. The good news is that a decent passport photo is mostly about three things you control at home: light, framing and a plain background. Do those well and a phone, a window and a printer are enough. This guide walks through the whole process, from the first snapshot to a sheet you can cut and submit, and points out the mistakes that cause most rejections.</p>",
            "<h2>Why passport photos get rejected</h2>",
            "<p>Authorities do not reject photos because they are unflattering. They reject them because the picture cannot be used to identify you reliably or because it does not match the technical rules. Those rules differ between countries and change over time, so the first job is always to read the official requirements of the country that issues your document. Everything below is general good practice, not a substitute for those rules.</p>",
            "<h3>The four most common problems</h3>",
            "<ul><li><strong>Uneven light:</strong> shadows across the face, a bright forehead or a shadow behind the head.</li><li><strong>Wrong size or position:</strong> the head too small, cut off at the top, or not centred in the frame.</li><li><strong>Expression and accessories:</strong> a smile, closed eyes, hair across the eyes, or glare on glasses.</li><li><strong>A busy or coloured background:</strong> patterns, other people, visible edges or a background that is not the required colour.</li></ul>",
            _tip("Stand facing a window in daylight, not in direct sun. Soft light from the front fills the face evenly and removes the dark shadow behind your head."),
            "<h2>Step 1: Shoot a clean source photo</h2>",
            "<p>Put the phone at eye level, about an arm and a half away, and use the back camera because it is sharper than the selfie camera. Prop it on a stack of books or a tripod and use the timer, so you can stand straight without leaning toward the screen. Leave plenty of empty space around your head and shoulders. You will crop later, and a tight crop at the shooting stage leaves no room to adjust.</p>",
            "<h3>Lighting</h3>",
            "<p>Face the window and check your face in the preview. If one side is darker, turn slightly toward the light or hang a white sheet on the dark side to bounce light back. Avoid ceiling lights alone, which cast shadows under the eyebrows and nose.</p>",
            "<h3>Background and clothing</h3>",
            "<p>Choose a plain, light wall and stand a little away from it so your shadow does not land on it. Wear clothing that contrasts with the background: a dark top against a white wall is better than white on white. Keep your hair off your face, take glasses off if the rules ask for it, and keep a relaxed, neutral expression with your mouth closed.</p>",
            "<h2>Step 2: Crop to the right size</h2>",
            "<p>Sizes vary by country. A 35 × 45 mm photo is used in the United Kingdom, much of Europe and several other countries, while the United States commonly asks for a 2 × 2 inch square. Some applications use 35 × 35 mm. Upload your picture to the [[tool:passport-photo-maker|passport photo maker]], choose the size preset, and use the zoom and pan sliders (or drag the photo) until your face sits in the centre. The dashed face guide helps you check that the head is neither tiny nor oversized. Rules for head height are strict in many countries, so compare your result with the official diagram.</p>",
            "<h3>Why 300 dpi matters</h3>",
            "<p>Printed photos look sharp at about 300 dots per inch. At that density a 35 × 45 mm photo is roughly 413 × 531 pixels and a 2 × 2 inch photo is 600 × 600 pixels, which is exactly what the tool exports. If your source photo is much smaller than that after cropping, the print will look soft, so shoot at your phone's normal full resolution.</p>",
            "<h2>Step 3: Fix the background, not your face</h2>",
            "<p>Many countries require a plain white, off-white or light grey background, and a few ask for blue. If your wall is not perfect, turn on the background removal option. It finds the colour at the corners of your photo and removes the connected area around your head, then lets you pick a studio colour such as pure white, light grey or passport blue. Two sliders control the result. Edge tolerance decides how different a colour may be and still count as background; edge feather softens the cut so the hair line does not look jagged.</p>",
            "<p>Brightness and contrast can lift a slightly dark photo, but keep adjustments small. Official guidance usually forbids retouching that changes your appearance, so limit editing to the background and basic exposure. The before and after view lets you compare the original with the edited version before you commit.</p>",
            _tip("The cleaner your wall, the cleaner the cut-out. If edges look rough, shoot again against a plain surface instead of pushing the tolerance slider to the maximum. If you need a general cut-out for a product shot or logo, [[tool:background-remover|try this free tool]] and export a transparent PNG."),
            "<h2>Step 4: Build and print the sheet</h2>",
            "<p>Printing one small photo on a full sheet wastes paper. The sheet generator tiles your photo automatically: a 4 × 6 inch sheet holds eight 35 × 45 mm photos, and an A4 sheet holds thirty. Turn on crop marks to get small corner guides outside each photo, or the cutting border option for a thin outline, then press Print or download the sheet as a PNG.</p>",
            "<h3>A printing checklist</h3>",
            "<ul><li>Print at 100% or actual size. Never choose fit to page, which silently resizes the photos.</li><li>Use photo paper of the type your authority accepts; some require a specific finish.</li><li>Choose the highest print quality and let the ink dry before handling.</li><li>Measure one printed photo with a ruler to confirm it is the right size.</li><li>Cut along the crop marks with a ruler and a craft knife or a guillotine for straight edges.</li></ul>",
            "<h2>When you need a file instead of paper</h2>",
            "<p>Many online applications ask you to upload a digital photo with a maximum file size. Download the single photo as a JPG, then shrink it with the [[tool:image-compressor|image compressor]]. Click here to reduce the size in kilobytes while keeping the dimensions unchanged, and stop as soon as you are under the limit. Do not resize the pixel dimensions unless the instructions say so.</p>",
            "<h2>A final check before you submit</h2>",
            "<ul><li>Your face is centred, fully visible and looking straight at the camera.</li><li>The expression is neutral and both eyes are open and clear.</li><li>There are no shadows on the face or behind the head.</li><li>The background is plain and the right colour.</li><li>The size and print scale match the official rules.</li><li>The photo is recent and looks like you today.</li></ul>",
            "<p>If your first attempt is not perfect, retake it. A new photo takes two minutes, while a rejected application can cost weeks. And if you enjoy using small tools like these to save money, [[post:best-free-ai-tools-for-content-creators|read more about free tools that save creators time]].</p>",
        ],
    },
    {
        "slug": "best-free-ai-tools-for-content-creators",
        "title": "Free AI-Assisted Tools for Creators: What Saves Time and What Is Hype",
        "description": "A practical guide to free browser tools for cut-outs, upscaling, compression, resizing and research, with honest notes on what each one can and cannot do.",
        "category": "AI Tools",
        "date": "2026-12-07",
        "related_tools": ["background-remover", "image-enhancer", "video-enhancer"],
        "related_posts": ["short-form-video-editing-workflow", "passport-photo-at-home-print-sheet"],
        "body": [
            "<p>Every week brings a new tool that promises to automate your creative work. Most are repackaged versions of the same few ideas, and many of them hide a subscription behind a free trial. Creators do not need a dozen accounts. They need a small kit of reliable tools that remove repetitive chores: cutting out a subject, rescuing a soft image, shrinking files, resizing for each platform and researching what works. This article walks through that kit, explains how each tool actually works, and is honest about where it fails.</p>",
            "<h2>How to judge any tool in three questions</h2>",
            "<p>Before you adopt a tool, ask three things. First, does it save you real minutes every week, or is it a novelty you will use twice? Second, what happens to your files: are they uploaded to a server or processed on your own device? Third, is the quality claim honest? A tool that says it will invent detail that was never in your photo is selling magic. A tool that says it will sharpen and enlarge what you already have is describing something it can deliver.</p>",
            "<h2>Cut-outs and clean backgrounds</h2>",
            "<p>Removing a background is the most requested editing job in the creator world: product photos, profile pictures, thumbnails and logos all look better on a clean backdrop. A browser-based [[tool:background-remover|background remover]] works by sampling the background colour and removing the connected region around the subject. It is fast and private, and it works very well on photos with an even backdrop. It does not understand objects, so it struggles when the background shares colours with the subject or has gradients and clutter.</p>",
            "<h3>Getting better results</h3>",
            "<ul><li>Photograph the subject in front of a plain wall or sheet.</li><li>Raise tolerance a little at a time and watch the edge, rather than jumping to the maximum.</li><li>Use edge softness to hide a harsh outline, then export as a transparent PNG.</li></ul>",
            _tip("If a cut-out looks rough, the fastest fix is usually a better source photo, not a more complicated tool."),
            "<h2>Rescuing soft or small images</h2>",
            "<p>Old logos, tiny screenshots and low-resolution thumbnails happen to everyone. The [[tool:image-enhancer|2x image enhancer]] enlarges the picture with high-quality resampling and applies an adjustable sharpening pass. The result looks cleaner because edges are crisper, but no tool can recover detail that was never recorded. Treat it as a way to make a decent image hold up on a larger or sharper screen, not as a way to repair a blurry shot.</p>",
            "<p>The same honesty applies to video. Short clips can be upscaled and sharpened to 2K or 4K with a classic scaling filter and a higher bitrate. If you want to see what that looks like on your own footage, [[tool:video-enhancer|try this free tool]] on a clip under a minute. It helps soft footage look tidier on big displays, but a well-lit original will always beat an enhanced bad one.</p>",
            "<h2>Compression and format conversion</h2>",
            "<p>Large images slow down websites, bloat email attachments and trigger upload limits. A compressor lets you trade a little quality for much smaller files and shows the size before and after, so you can stop as soon as the picture still looks good. For web use, modern formats such as WebP are often smaller than JPEG at similar visual quality, so converting is worth a minute. Keep PNG for graphics that need transparency or sharp text, and use JPG for photographs.</p>",
            "<h2>Resizing for every platform</h2>",
            "<p>Each platform crops images differently, and a picture that looks perfect in one place can lose its subject in another. A resizer with presets removes the guesswork. Common targets include 1080 × 1350 pixels for portrait feed posts, 1080 × 1920 pixels for stories and short vertical video covers, and 1280 × 720 pixels for video thumbnails. Fill the frame for a full-bleed look, or fit inside the frame with bars when you cannot afford to lose the edges. Platform guidelines change, so check them from time to time.</p>",
            "<h2>Research instead of guessing</h2>",
            "<p>Good creators study what already works. A video tag extractor shows the public keywords a creator attached to a video, which is useful when you are choosing your own title words and hashtags. A thumbnail downloader lets you study the composition and contrast of high-performing thumbnails in your niche. Use both for inspiration and analysis, never for copying someone else's work, and remember that thumbnails belong to their creators.</p>",
            "<h2>Why privacy matters more than features</h2>",
            "<p>Many free tools upload your images to a server, often with a vague promise about deletion. Tools that run in your browser avoid the problem entirely, because the file never leaves your device. That matters for client work, unreleased products and personal photos. Look for the words processed in your browser, and when in doubt, open your browser's network panel while using the tool and check that your file is not being sent anywhere.</p>",
            _tip("Create one folder per project and keep an untouched original next to each edited version. Tools are only as safe as your habit of keeping the source."),
            "<h2>A fifteen-minute weekly routine</h2>",
            "<ol><li>Batch your images and remove backgrounds where needed.</li><li>Enhance only the images that look soft, and skip the rest.</li><li>Resize each hero image to the presets for the platforms you use.</li><li>Compress everything that will live on a website or in an email.</li><li>Spend five minutes researching tags and thumbnails for next week's topics.</li></ol>",
            "<p>Do this once and you will notice how few of those steps need a paid subscription. If you also publish video, [[post:short-form-video-editing-workflow|read more about a repeatable short-form workflow]], and if you ever need an official photo, our guide to a [[post:passport-photo-at-home-print-sheet|passport photo at home]] shows the same tools at work.</p>",
        ],
    },
    {
        "slug": "short-form-video-editing-workflow",
        "title": "A Repeatable Short-Form Video Workflow: From Raw Clip to Posted in 60 Minutes",
        "description": "Plan, shoot, edit, export and review vertical videos with a simple repeatable process, including audio, quality and covers.",
        "category": "Video Editing",
        "date": "2026-12-03",
        "related_tools": ["video-enhancer", "video-to-mp3", "image-resizer"],
        "related_posts": ["best-free-ai-tools-for-content-creators", "creator-monetization-first-1000"],
        "body": [
            "<p>Fast editors are rarely faster typists or smarter software users. They follow the same order every time, so they never have to decide what to do next. Short-form video rewards that discipline, because the format is unforgiving: viewers decide within a couple of seconds whether to stay, and a messy edit shows. This workflow takes a single idea from plan to published post in about an hour once you have practised it, and it works for Reels, Shorts and TikTok alike.</p>",
            "<h2>Stage 1: Plan for ten minutes</h2>",
            "<p>Start with one idea and one promise. A video that tries to teach three things usually teaches none. Write the promise as a single sentence a viewer could repeat, then write the hook, the first line you will say or show. The hook should create a question the viewer wants answered, or show the result before the process.</p>",
            "<h3>A simple script structure</h3>",
            "<ul><li><strong>Hook (0–3 seconds):</strong> the result, a surprising fact or a direct question.</li><li><strong>Setup (3–10 seconds):</strong> why it matters to the viewer.</li><li><strong>Payoff:</strong> the steps or the story, trimmed to the essentials.</li><li><strong>Close:</strong> one clear next step, such as follow, save or visit a link.</li></ul>",
            _tip("Write your hook before you film anything. If you cannot say it in one breath, the idea is not focused enough yet."),
            "<h2>Stage 2: Capture cleanly for fifteen minutes</h2>",
            "<p>Shoot vertically at 9:16, which is 1080 × 1920 pixels on most phones. Good capture saves more time than any editing trick. Place light in front of you, such as a window, and avoid strong backlight. Audio matters more than viewers admit: a quiet room and a phone held close to your mouth beat an expensive camera in a noisy space. Record each section twice, because the second take is usually shorter and cleaner.</p>",
            "<p>Leave a second of silence before and after every take. It gives you room for transitions and prevents clipped words. Keep the camera steady with a stand or a stack of books, and check focus on your face before you start recording.</p>",
            "<h2>Stage 3: Edit in a fixed order for twenty minutes</h2>",
            "<p>Editing in the same order each time stops you from endlessly polishing the first five seconds. Work through these passes:</p>",
            "<ol><li><strong>Rough cut:</strong> remove false starts, long pauses and anything that does not serve the promise.</li><li><strong>Pace:</strong> tighten every sentence, and cut on the beat of your speech so there is almost no silence.</li><li><strong>Visual variety:</strong> change the framing, add a cut-in or an on-screen detail every few seconds to keep the eye moving.</li><li><strong>Captions:</strong> many people watch with the sound off, so add readable captions and check spelling.</li><li><strong>Music and sound:</strong> keep the voice louder than the music and use only audio you own or are licensed to use.</li></ol>",
            "<h3>Using your own audio again</h3>",
            "<p>If you recorded a tip or a story that would work as a podcast clip, pull the audio from your own video. A [[tool:video-to-mp3|video to MP3 converter]] extracts the sound track at 128 or 320 kbps so you can reuse it in voice notes, audio posts or a longer episode. Only convert media you made or have permission to use.</p>",
            "<h2>Stage 4: Export and check quality for ten minutes</h2>",
            "<p>Export a high-quality master at 1080 × 1920 with a standard H.264 codec, then watch it once on a phone before you post. Look at the first three seconds, the captions near the screen edges, and the loudness of the voice. Platforms compress uploads, so start with the best file you can make and avoid re-exporting an already compressed copy.</p>",
            "<p>If the footage looks soft, for example because it was shot in dim light or cropped in, you can sharpen and upscale a short clip. [[tool:video-enhancer|Try this free tool]] on videos under a minute and compare the result with the original before you decide. It is a filter-based improvement, not magic, so good lighting at capture is still the best investment.</p>",
            "<h2>Stage 5: Cover, caption and publish for five minutes</h2>",
            "<p>A cover frame is your shop window in the profile grid, so choose a frame with a clear face or subject and few words. Use the [[tool:image-resizer|social media image resizer]] to fit a cover image to the right proportions for each platform without stretching it. Write a caption that adds something the video does not say, put the main keyword in the first line, and keep hashtags relevant and few. A word counter helps you stay inside caption limits.</p>",
            "<h2>Stage 6: Review once a week</h2>",
            "<p>Posting without reviewing is guessing. Once a week, compare your last five videos on one or two numbers, such as average watch time or saves, and look for the pattern in the best performer. Was it the topic, the hook, the length or the way you opened? Repeat what worked and drop what did not. Resist changing everything after a single weak post; short-form results are noisy, and trends only appear over a handful of videos.</p>",
            _tip("Keep a running list of ideas in your notes app. When you sit down to plan, you pick from the list instead of staring at a blank page."),
            "<h2>Common mistakes to avoid</h2>",
            "<ul><li>Starting with an introduction, a logo or a greeting instead of the hook.</li><li>Using music or clips you do not have rights to, which risks takedowns.</li><li>Putting captions where the interface covers them.</li><li>Changing style every week, so viewers never learn what to expect from you.</li><li>Editing for hours without a deadline. A time limit forces better decisions.</li></ul>",
            "<p>The workflow above is deliberately plain. Its power comes from repetition: after ten videos you will know exactly how long each stage takes and where you waste time. To build the rest of your toolkit, [[post:best-free-ai-tools-for-content-creators|read more about the free tools that save creators time]], and when your audience starts to grow, [[post:creator-monetization-first-1000|click here to see how to turn attention into income]].</p>",
        ],
    },
    {
        "slug": "creator-monetization-first-1000",
        "title": "Making Your First Money as a Creator: A Practical Roadmap for Small Audiences",
        "description": "How small creators earn their first income through services, products, affiliate links and ads, with realistic steps, disclosure rules and a fast website.",
        "category": "Creator Economy",
        "date": "2026-11-28",
        "related_tools": ["image-compressor", "image-converter", "qr-code-generator"],
        "related_posts": ["short-form-video-editing-workflow", "best-free-ai-tools-for-content-creators"],
        "body": [
            "<p>Many creators believe they must reach a huge audience before they can earn. In practice, a small group of people who trust you is worth more than a large crowd that scrolls past. A few hundred engaged followers can support a service, a small product or a handful of affiliate recommendations. This roadmap explains the main income routes, how to choose between them, and the unglamorous details that make them work: honesty, a fast website and simple tracking. There are no guaranteed numbers here, because results depend on your niche, your offer and how consistently you show up.</p>",
            "<h2>Start with the problem you already solve</h2>",
            "<p>Money follows usefulness. Look at the questions your followers ask in comments and messages, and the topics where people save or share your posts. Those are signals about a problem you can help with. Write down the three problems you answer most often, and ask which of them someone would pay to have solved faster, better or for them.</p>",
            "<h2>Route 1: Sell a service</h2>",
            "<p>Services are the fastest way to earn because you need no product, only skill and time. Editing, design, captions, strategy sessions, audits and coaching all work. Start with one clear package and a fixed price, for example a video edit with two revisions, so buyers know what they get. Show before and after results in your posts, and put one obvious way to contact you in your bio.</p>",
            "<h3>Pricing basics</h3>",
            "<ul><li>Estimate the hours a job takes, then add time for communication and revisions.</li><li>Price for the value to the client, not only your hours.</li><li>Raise your price after you have a few happy clients and can show results.</li></ul>",
            "<h2>Route 2: Sell a small digital product</h2>",
            "<p>Templates, presets, checklists and short guides cost almost nothing to deliver and can be sold many times. Pick a narrow, concrete outcome, such as a caption planner or a set of preset sizes for one platform, rather than a vague mega-course. Create it, test it with a few people and improve it before you promote it widely.</p>",
            "<p>Your product page needs to load quickly, especially for visitors on mobile data. Large images are the usual culprit. Shrink hero images with the [[tool:image-compressor|image compressor]], then convert them to WebP with the [[tool:image-converter|image converter]], which often reduces size further without a visible change. A fast page keeps more visitors long enough to read your offer.</p>",
            _tip("Put a real photo of yourself and one sentence about who the product is for at the top of the page. Specific beats impressive."),
            "<h2>Route 3: Affiliate links, honestly</h2>",
            "<p>Affiliate links pay you a commission when someone buys through your recommendation. They work best when you genuinely use the product and can explain who it suits and who should skip it. Always disclose that a link is an affiliate link, in plain words near the link; disclosure rules exist in many countries and platforms, and honesty protects the trust that is your real asset. Write clear, tight copy and check caption limits with the [[tool:word-counter|word and character counter]] so your disclosure is never cut off.</p>",
            "<h2>Route 4: Sponsorships</h2>",
            "<p>Brands pay for access to an audience that trusts you. Small creators can win sponsorships when their audience is focused: a niche of two thousand cooking students is more valuable to a kitchen brand than twenty thousand random followers. Prepare a one-page summary with who your audience is, what you publish, examples of past work and your rates. Only accept deals that fit your content, and label sponsored posts clearly.</p>",
            "<h2>Route 5: Advertising on your own site</h2>",
            "<p>Display ads pay very little per visitor, so they matter only when you have steady traffic, usually from search. A blog or a tool site can grow that traffic over time, but it takes months of useful, original pages. Do not use ads as your first income plan. Treat them as a long-term layer on top of a site that already serves readers well.</p>",
            "<h2>Bridge online and offline</h2>",
            "<p>If you sell at markets, run workshops or leave flyers in shops, make it effortless to reach you online. A free [[tool:qr-code-generator|QR code generator]] creates a scannable link for posters, business cards and packaging, and the code does not expire as long as the link behind it works. Point each code to a specific page, such as a booking form, so you can see which placements bring people in.</p>",
            "<h2>Build trust before you ask</h2>",
            "<p>Reviews, short case studies and screenshots of real results do more than any slogan. Ask happy customers for a sentence and permission to share it. Answer questions publicly and promptly. Be clear about what you do not offer, because a buyer who understands the limits is less likely to ask for a refund.</p>",
            "<h2>Track three numbers</h2>",
            "<ol><li>How many people see your offer.</li><li>How many click through.</li><li>How many buy or enquire.</li></ol>",
            "<p>These three numbers tell you where the problem is. If many see the offer but few click, improve the pitch. If many click but few buy, improve the page, the price or the trust signals.</p>",
            "<h2>Mistakes that cost creators months</h2>",
            "<ul><li>Buying followers or engagement, which inflates numbers and hurts real conversion.</li><li>Using other people's music, images or footage without rights.</li><li>Launching five offers at once instead of improving one.</li><li>Hiding affiliate relationships.</li><li>Waiting for the perfect product instead of testing a rough version with real customers.</li></ul>",
            "<p>Pick one route, run it for ninety days, and measure honestly. You will learn more from a small real sale than from months of planning. To keep your production time low while you do that, [[post:short-form-video-editing-workflow|read more about a repeatable video workflow]], and explore [[post:best-free-ai-tools-for-content-creators|the free tools that cut your editing chores]].</p>",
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
        bad = [s for s in raw["related_tools"] if s not in TOOL_SLUGS]
        if bad:
            raise ValueError(f"{raw['slug']}: unknown related tools {bad}")
        bad_posts = [s for s in raw["related_posts"] if s not in slugs or s == raw["slug"]]
        if bad_posts:
            raise ValueError(f"{raw['slug']}: bad related posts {bad_posts}")
        blocks = [_expand_links(b, slugs, raw["slug"]) for b in raw["body"]]
        words = sum(len(re.sub(r"<[^>]+>", " ", b).split()) for b in blocks)
        if words < MIN_WORDS:
            raise ValueError(f"{raw['slug']}: only {words} words, the minimum is {MIN_WORDS}")
        posts.append({**{k: v for k, v in raw.items() if k != "body"},
                      "blocks": blocks, "words": words, "read_minutes": max(1, round(words / 200))})
    return sorted(posts, key=lambda p: p["date"], reverse=True)


POSTS: list[dict] = _build()
POSTS_BY_SLUG = {p["slug"]: p for p in POSTS}


def get_post(slug: str) -> dict | None:
    return POSTS_BY_SLUG.get(slug)


def latest_posts(limit: int = 3) -> list[dict]:
    return POSTS[:limit]


def related_posts(post: dict) -> list[dict]:
    return [POSTS_BY_SLUG[s] for s in post["related_posts"]]
