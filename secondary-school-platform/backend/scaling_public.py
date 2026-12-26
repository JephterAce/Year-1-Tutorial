"""Scaling basics: public SEO topic pages, sitemap/robots, PWA asset routes.

Topic landing pages are rendered server-side from ai_drafted_topics.json
(218 SS1-SS3 topics). They are teasers only -- title, objectives outline and
a call to action -- and are labelled "AI-drafted, unofficial, not
NERDC-authorised" everywhere, pending qualified teacher review. No lesson
content is published here and student registration is untouched.

Canonical/OG/sitemap URLs are built from the request host, so no production
domain is hard-coded; they become correct automatically on the real domain.
"""
import html
import json
import os
import re
from functools import lru_cache
from urllib.parse import quote

LABEL = "AI-drafted, unofficial, not NERDC-authorised"
PLACEHOLDER_REF = "THINKTANK"
_HERE = os.path.dirname(os.path.abspath(__file__))


def slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return slug or "topic"


@lru_cache(maxsize=1)
def load_topics():
    """Return (label, [topic, ...]); each topic has a unique public path."""
    with open(os.path.join(_HERE, "ai_drafted_topics.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    topics, seen = [], set()
    for group in data.get("groups", []):
        for title in group.get("topics", []):
            base = "/topics/{}/{}/{}".format(
                group["class_level"].lower(), group["subject_slug"], slugify(title))
            path, n = base, 2
            while path in seen:  # deterministic de-duplication
                path, n = "{}-{}".format(base, n), n + 1
            seen.add(path)
            topics.append({
                "title": title,
                "subject": group["subject"],
                "subject_slug": group["subject_slug"],
                "class_level": group["class_level"],
                "path": path,
            })
    return data.get("label", LABEL), topics


def find_topic(class_level, subject_slug, slug):
    path = "/topics/{}/{}/{}".format(class_level.lower(), subject_slug, slug)
    for topic in load_topics()[1]:
        if topic["path"] == path:
            return topic
    return None


def _head(title, description, canonical, og_type="website"):
    t, d, c = html.escape(title), html.escape(description), html.escape(canonical)
    origin = re.match(r"https?://[^/]+", canonical)
    og_image = html.escape((origin.group(0) if origin else "") + "/og-image.svg")
    return (
        '<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="theme-color" content="#101b35">'
        f"<title>{t}</title>"
        f'<meta name="description" content="{d}">'
        f'<link rel="canonical" href="{c}">'
        '<meta name="robots" content="index,follow">'
        f'<meta property="og:type" content="{og_type}">'
        '<meta property="og:locale" content="en_NG">'
        f'<meta property="og:site_name" content="Think Tank">'
        f'<meta property="og:title" content="{t}">'
        f'<meta property="og:description" content="{d}">'
        f'<meta property="og:url" content="{c}">'
        f'<meta property="og:image" content="{og_image}">'
        '<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:title" content="{t}">'
        f'<meta name="twitter:description" content="{d}">'
        f'<meta name="twitter:image" content="{og_image}">'
        '<link rel="manifest" href="/manifest.webmanifest">'
        '<link rel="icon" type="image/png" href="/favicon.png">'
        '<link rel="apple-touch-icon" href="/favicon.png">'
        '<link rel="stylesheet" href="/scaling.css">'
        '<script>try{if(localStorage.getItem("tt-data-light")==="1")'
        'document.documentElement.classList.add("data-light")}catch(e){}</script>'
        '<script src="/scaling.js" defer></script>'
    )


_STYLE = (
    "<style>body{margin:0;background:#f6f8fc;color:#172033;"
    "font:16px/1.6 system-ui,sans-serif}.wrap{max-width:820px;margin:auto;padding:28px 18px 90px}"
    ".card{background:#fff;border:1px solid #e7ebf2;border-radius:16px;padding:26px;margin:16px 0}"
    "h1{font-size:30px;line-height:1.2;margin:6px 0}.muted{color:#68758b}"
    ".label{display:inline-block;background:#fff4df;color:#94611a;font-weight:700;font-size:12px;"
    "padding:6px 10px;border-radius:999px}.btn{display:inline-block;border-radius:10px;padding:12px 16px;"
    "background:#101b35;color:#fff;font-weight:700;text-decoration:none;margin:6px 6px 0 0}"
    ".btn.wa{background:#25d366;color:#06351a}.btn.tg{background:#2aabee}.btn.alt{background:#e8edff;color:#172033}"
    "a{color:#4263eb}li{margin:6px 0}</style>"
)


def _share_buttons(canonical, title):
    share = "{}?ref={}".format(canonical, PLACEHOLDER_REF)
    text = quote("{} - learn it step by step on Think Tank: {}".format(title, share))
    tg = "https://t.me/share/url?url={}&text={}".format(
        quote(share, safe=""), quote(title + " - learn it step by step on Think Tank"))
    return (
        '<p><a class="btn wa" data-share-network="whatsapp" target="_blank" rel="noopener" '
        f'href="https://wa.me/?text={text}">Share on WhatsApp</a>'
        '<a class="btn tg" data-share-network="telegram" target="_blank" rel="noopener" '
        f'href="{html.escape(tg)}">Share on Telegram</a></p>'
    )


def render_topic_page(topic, base_url):
    base = base_url.rstrip("/")
    canonical = base + topic["path"]
    title = "{} — {} {} | Think Tank".format(
        topic["title"], topic["class_level"], topic["subject"])
    description = (
        "Free {} {} topic page: {}. Teacher rushed it in class? See the "
        "objectives outline and study teaser on Think Tank, and learn it "
        "step by step on your phone. {}.".format(
            topic["class_level"], topic["subject"], topic["title"], LABEL))
    related = [t for t in load_topics()[1]
               if t["subject_slug"] == topic["subject_slug"]
               and t["class_level"] == topic["class_level"]
               and t["path"] != topic["path"]][:6]
    related_html = "".join(
        '<li><a href="{}">{}</a></li>'.format(t["path"], html.escape(t["title"]))
        for t in related)
    breadcrumb_ld = json.dumps({
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Think Tank", "item": base + "/"},
            {"@type": "ListItem", "position": 2, "name": "Topics", "item": base + "/topics"},
            {"@type": "ListItem", "position": 3,
             "name": "{} {}".format(topic["class_level"], topic["subject"]),
             "item": base + "/topics"},
            {"@type": "ListItem", "position": 4, "name": topic["title"], "item": canonical},
        ],
    })
    json_ld = json.dumps({
        "@context": "https://schema.org", "@type": "LearningResource",
        "name": topic["title"], "url": canonical,
        "educationalLevel": topic["class_level"],
        "about": topic["subject"], "inLanguage": "en",
        "isAccessibleForFree": True,
        "provider": {"@type": "Organization", "name": "Think Tank"},
    })
    objectives = [
        "1. Explain the key ideas in {} in your own words - if you can teach it, you know it.".format(topic["title"]),
        "2. Recognise how {} questions are asked in class tests and WAEC/JAMB-style practice, so you face exam questions with confidence.".format(topic["title"]),
        "3. Work through guided examples, then check yourself with practice questions - step by step, no cramming.",
    ]
    return (
        '<!doctype html><html lang="en"><head>'
        + _head(title, description, canonical, og_type="article") + _STYLE
        + '<script type="application/ld+json">' + json_ld + "</script>"
        + '<script type="application/ld+json">' + breadcrumb_ld + "</script></head><body>"
        + '<main class="wrap">'
        + '<p><a href="/"><img class="tt-logo" src="/assets/think-tank-logo.png" alt="Think Tank" width="480" height="95"></a></p><p class="muted"><a href="/">Think Tank</a> · <a href="/topics">Topics</a> · '
        + "{} {}</p>".format(topic["class_level"], html.escape(topic["subject"]))
        + '<span class="label">' + html.escape(LABEL) + "</span>"
        + "<h1>" + html.escape(topic["title"]) + "</h1>"
        + '<p class="muted">{} {} \u00b7 Free topic page - learn on your phone, even when your data is low</p>'.format(
            topic["class_level"], html.escape(topic["subject"]))
        + '<section class="card"><h2>What you will learn</h2><ul>'
        + "".join("<li>" + html.escape(o) + "</li>" for o in objectives)
        + "</ul><p class=\"muted\">This outline is " + html.escape(LABEL.lower())
        + " and is awaiting qualified teacher review before the full lesson is published.</p></section>"
        + '<section class="card"><h2>Learn it properly on Think Tank</h2>'
        + "<p>Class too fast? Power cut? No problem. On Think Tank you get: "
          "1. Clear audio lessons - Normal \u20a61,000/topic (one voice + Short video) "
          "or Podcast \u20a62,000/topic (two hosts + Short, Medium and Long videos, "
          "notes and transcript), streamed on site. "
          "2. Practice questions and TEST DRILLER exam practice - train under real "
          "timing before WAEC/JAMB day. "
          "3. Study partners, an exam plan and streaks - step by step every day, "
          "instead of cramming the night before. "
          "Track your progress across your subjects, right from your phone.</p>"
        + '<a class="btn" href="/account.html?ref=' + PLACEHOLDER_REF + '">Start learning</a>'
        + '<a class="btn alt" href="/topics">Browse all topics</a>'
        + '<a class="btn alt" href="/schools.html">For teachers and schools</a>'
        + '<p class="muted">Good news — registration is open now for our '
          "pilot of 199 students: browse this free page and the topic list, "
          "register when you are ready, then unlock only the help you choose "
          "and pay securely with Paystack.</p>"
        + _share_buttons(canonical, title)
        + "</section>"
        + ('<section class="card"><h2>More {} {} topics</h2><ul>{}</ul></section>'.format(
            topic["class_level"], html.escape(topic["subject"]), related_html)
           if related_html else "")
        + "</main></body></html>"
    )


def render_topics_index(base_url):
    base = base_url.rstrip("/")
    label, topics = load_topics()
    title = "SS1–SS3 Topics — English, Maths, Biology, Chemistry, Physics | Think Tank"
    description = (
        "Browse {} free topic pages on Think Tank. Rushed topics, cramming "
        "and WAEC/JAMB fear end here - learn step by step on your phone. {}."
        .format(len(topics), LABEL))
    groups = {}
    for topic in topics:
        groups.setdefault((topic["class_level"], topic["subject"]), []).append(topic)
    sections = []
    for (class_level, subject) in sorted(groups):
        items = "".join(
            '<li><a href="{}">{}</a></li>'.format(t["path"], html.escape(t["title"]))
            for t in groups[(class_level, subject)])
        sections.append(
            '<section class="card"><h2>{} {}</h2><ul>{}</ul></section>'.format(
                class_level, html.escape(subject), items))
    return (
        '<!doctype html><html lang="en"><head>'
        + _head(title, description, base + "/topics") + _STYLE + "</head><body>"
        + '<main class="wrap"><p class="muted"><a href="/">Think Tank</a> · Topics</p>'
        + '<span class="label">' + html.escape(label) + "</span>"
        + "<h1>Topics, explained step by step</h1>"
        + '<p class="muted">{} free topic pages. Pick the topic '
          "that is worrying you and start there. Outlines are {} and awaiting "
          "qualified teacher review.</p>".format(len(topics), html.escape(label.lower()))
        + '<section class="card"><h2>Start free, then choose your level</h2>'
          "<p>Honest talk: browse these free pages first, check yourself with "
          "the free module after-tests, then unlock one topic when it makes "
          "sense - Normal audio \u20a61,000 per topic or Podcast audio "
          "\u20a62,000 per topic. Add All-Access \u20a64,000 per week, "
          "Fun Zone \u20a62,000 per service per week, or TEST DRILLER "
          "\u20a65,000 per week per exam only when you need them. "
          "Registration is open for the 199-student pilot, so register now "
          "and pay securely with Paystack for the help you choose.</p>"
          '<p><a class="btn" href="/modules.html">All topics by class</a>'
          '<a class="btn alt" href="/schools.html">For teachers and schools</a></p></section>'
        + "".join(sections)
        + _share_buttons(base + "/topics", title)
        + "</main></body></html>"
    )


def render_sitemap(base_url):
    base = base_url.rstrip("/")
    core = [("/", "1.0", "daily"), ("/topics", "0.9", "daily"),
            ("/modules.html", "0.9", "daily"),
            ("/schools.html", "0.8", "weekly"),
            ("/test-centre.html", "0.8", "weekly"),
            ("/fun.html", "0.8", "weekly")]
    urls = "".join(
        "<url><loc>{}</loc><changefreq>{}</changefreq>"
        "<priority>{}</priority></url>".format(
            html.escape(base + path), freq, priority)
        for path, priority, freq in core)
    urls += "".join(
        "<url><loc>{}</loc><changefreq>weekly</changefreq>"
        "<priority>0.6</priority></url>".format(html.escape(base + t["path"]))
        for t in load_topics()[1])
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + urls + "</urlset>")


def render_robots(base_url):
    base = base_url.rstrip("/")
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /api/\n"
        "Disallow: /account\n"
        "Disallow: /guardian\n"
        "Disallow: /assessment\n"
        "Disallow: /lesson\n"
        "Disallow: /account.html\n"
        "Disallow: /guardian.html\n"
        "Disallow: /assessment.html\n"
        "Disallow: /lesson.html\n"
        "Disallow: /search.html\n"
        "Disallow: /offline.html\n"
        "\nSitemap: {}/sitemap.xml\n".format(base)
    )


def register_scaling_routes(app, frontend_dir):
    """Attach PWA/SEO routes to the Flask app. Called once from app.py."""
    from flask import Response, abort, request, send_from_directory

    def base():
        return request.host_url.rstrip("/")

    @app.get("/manifest.webmanifest")
    def pwa_manifest():
        return send_from_directory(
            frontend_dir, "manifest.webmanifest",
            mimetype="application/manifest+json")

    @app.get("/sw.js")
    def service_worker():
        response = send_from_directory(
            frontend_dir, "sw.js", mimetype="application/javascript")
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/offline.html")
    def offline_page():
        return send_from_directory(frontend_dir, "offline.html")

    @app.get("/scaling.js")
    def scaling_js():
        return send_from_directory(
            frontend_dir, "scaling.js", mimetype="application/javascript")

    @app.get("/scaling.css")
    def scaling_css():
        return send_from_directory(
            frontend_dir, "scaling.css", mimetype="text/css")

    @app.get("/icons/<filename>")
    def pwa_icon(filename):
        # Text-only snapshot: the single original SVG replaces the former
        # icon-192/512/maskable PNGs (sizes="any" in the manifest).
        if filename != "icon.svg":
            abort(404)
        return send_from_directory(os.path.join(frontend_dir, "icons"),
                                   filename, mimetype="image/svg+xml")

    @app.get("/og-image.svg")
    def og_image():
        return send_from_directory(frontend_dir, "og-image.svg",
                                   mimetype="image/svg+xml")

    @app.get("/robots.txt")
    def robots_txt():
        return Response(render_robots(base()), mimetype="text/plain")

    @app.get("/sitemap.xml")
    def sitemap_xml():
        return Response(render_sitemap(base()), mimetype="application/xml")

    @app.get("/schools")
    @app.get("/schools.html")
    def schools_page():
        return send_from_directory(frontend_dir, "schools.html")

    @app.get("/topics")
    def topics_index():
        return Response(render_topics_index(base()), mimetype="text/html")

    @app.get("/topics/<class_level>/<subject_slug>/<slug>")
    def topic_page(class_level, subject_slug, slug):
        topic = find_topic(class_level, subject_slug, slug)
        if topic is None:
            abort(404)
        return Response(render_topic_page(topic, base()), mimetype="text/html")
