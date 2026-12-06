"""2DayMovie web app.

templates/index.html is the app shell; static/ holds CSS and JS and data/movies.json
is the one data source (movies only). scripts/export_site.py renders the same page to /index.html (served by
the Render static site) and /docs (GitHub Pages), so all three stay in sync.
Flask adds health, readiness and Prometheus metrics for the Docker service and
redirects every legacy URL from the old site to the new home page.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, send_from_directory
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

import seo

load_dotenv()

ROOT = Path(__file__).resolve().parent
PUBLIC_DATA = {"movies.json"}  # catalog.json (raw discovery output) and catalog_sources.json stay internal

REQUESTS = Counter("twodaymovie_http_requests_total", "Total HTTP requests", ["method", "endpoint", "status"])
LATENCY = Histogram("twodaymovie_http_request_duration_seconds", "HTTP request latency", ["endpoint"])

YT_NOCOOKIE = "https://www.youtube-nocookie.com"
# The IFrame API loader and its widget script come from www.youtube.com; every
# player frame is youtube-nocookie.com and thumbnails come from i.ytimg.com.
CSP_DIRECTIVES = {
    "default-src": "'self'",
    "script-src": "'self' https://www.youtube.com",
    "style-src": "'self'",
    "img-src": "'self' data: https://i.ytimg.com",
    "connect-src": "'self'",
    "frame-src": YT_NOCOOKIE,
    "media-src": "'none'",
    "object-src": "'none'",
    "base-uri": "'self'",
    "form-action": "'self'",
    "frame-ancestors": "'none'",
}
CSP = "; ".join(f"{k} {v}" for k, v in CSP_DIRECTIVES.items())
# <meta> CSP for hosts that cannot send headers (GitHub Pages); frame-ancestors is header-only.
CSP_META = "; ".join(f"{k} {v}" for k, v in CSP_DIRECTIVES.items() if k != "frame-ancestors")
_YT = f'(self "{YT_NOCOOKIE}")'
# /metrics stays disabled unless METRICS_TOKEN is at least this long (e.g. `openssl rand -hex 32`).
METRICS_TOKEN_MIN = 32

SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Permissions-Policy": (
        f"autoplay={_YT}, fullscreen={_YT}, encrypted-media={_YT}, picture-in-picture={_YT}, "
        "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    ),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}

LEGACY_PREFIXES = ("/library", "/movies", "/movie", "/series", "/watch", "/browse", "/genre", "/year",
                   "/search", "/upcoming", "/categories", "/reviews", "/about", "/api/reviews")


def load_catalog() -> dict:
    return json.loads((ROOT / "data" / "movies.json").read_text(encoding="utf-8"))


def _items(doc) -> list:
    return doc if isinstance(doc, list) else doc.get("items", [])


def hero_first(doc: dict | None = None) -> dict:
    """First hero slide, pre-rendered in the HTML so the title paints before any JS runs (LCP)."""
    doc = doc or load_catalog()
    by_id = {m["id"]: m for m in _items(doc)}
    for vid in doc.get("featured", []):
        m = by_id.get(vid)
        if m:
            bits = [m["origin"], m["genre"] if m["genre"] != seo.CATCH_ALL else "", m.get("year") or "", _fmt_duration(m["duration"])]
            return {"id": m["id"], "title": m["title"], "meta": " · ".join(str(b) for b in bits if b),
                    "description": m.get("description", ""), "added": m.get("added", "")}
    return {}


def _fmt_duration(sec: int) -> str:
    h, m = divmod(round(sec / 60), 60)
    return f"{h}h {m:02d}m" if h else f"{max(1, m)} min"


def _og_image(doc: dict | None = None) -> str:
    h = hero_first(doc)
    return f"https://i.ytimg.com/vi/{h['id']}/hqdefault.jpg" if h else ""


def page_context(doc: dict, page: dict, base: str, site: str, csp_meta: str | None = None) -> dict:
    """Everything templates/index.html needs for one page; shared with scripts/export_site.py."""
    canonical = site + seo.page_path(page)
    hero = hero_first(doc)
    return {
        "base": base, "csp_meta": CSP_META if csp_meta is None else csp_meta, "page": page, "canonical": canonical,
        "og_image": _og_image(doc), "hero": hero,
        "genres": [{"name": g, "count": n, "slug": seo.genre_slug(g)} for g, n in seo.genres(doc)],
        "has_novelas": any(p["slug"] == "telenovelas" for p in seo.pages(doc)),
        "titles": seo.page_items(doc, page), "ld": seo.structured_data(doc, page, canonical, site),
        "total": len(seo.movies_of(doc)),
    }


def asset_version() -> str:
    """Short hash of static/ so each build gets new CSS/JS URLs (no stale browser or CDN copies)."""
    h = hashlib.sha256()
    for f in sorted((ROOT / "static").rglob("*")):
        if f.is_file() and f.suffix in {".js", ".css"}:
            h.update(f.relative_to(ROOT).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:10]


def create_app() -> Flask:
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.jinja_env.keep_trailing_newline = True  # rendered/exported pages end with a newline, like the templates
    app.jinja_env.globals["asset_v"] = asset_version()

    @app.before_request
    def _start_timer():
        g.start = time.perf_counter()

    @app.after_request
    def _record(resp):
        endpoint = request.endpoint or "unknown"
        REQUESTS.labels(request.method, endpoint, resp.status_code).inc()
        if hasattr(g, "start"):
            LATENCY.labels(endpoint).observe(time.perf_counter() - g.start)
        for name, value in SECURITY_HEADERS.items():
            resp.headers.setdefault(name, value)
        return resp

    @app.get("/healthz")
    def healthz():
        return jsonify(status="ok")

    @app.get("/readyz")
    def readyz():
        try:
            doc = load_catalog()
            movies, episodes = len(seo.movies_of(doc)), len(seo.episodes_of(doc))
        except (OSError, ValueError, KeyError):
            return jsonify(status="not-ready"), 503
        return jsonify(status="ready", movies=movies, episodes=episodes)

    @app.get("/metrics")
    def metrics():
        # Private: only answers with "Authorization: Bearer <METRICS_TOKEN>".
        # With no token, or a weak one (< METRICS_TOKEN_MIN chars), the endpoint does not exist.
        token = os.getenv("METRICS_TOKEN", "")
        if len(token) < METRICS_TOKEN_MIN:
            token = ""
        sent = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not token or not hmac.compare_digest(sent.encode(), token.encode()):
            abort(404)
        resp = Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    def _page(slug: str, base: str):
        doc = load_catalog()
        found = next((p for p in seo.pages(doc) if p["slug"] == slug), None)
        if found is None:
            abort(404)
        return render_template("index.html", **page_context(doc, found, base, seo.SITE_URL))

    @app.get("/")
    def index():
        return _page("", "")

    @app.get("/explore/")
    def explore_index():
        return redirect("/explore/movies/", code=301)

    @app.get("/explore/<slug>/")
    def explore(slug: str):
        return _page(slug, "../../")

    @app.get("/sitemap.xml")
    def sitemap():
        return Response(seo.sitemap_xml(load_catalog()), mimetype="application/xml")

    @app.get("/data/<name>")
    def data(name: str):
        if name not in PUBLIC_DATA:
            abort(404)
        return send_from_directory(ROOT / "data", name, max_age=300)

    @app.get("/robots.txt")
    def robots():
        return Response(seo.robots_txt(), mimetype="text/plain")

    @app.get("/.well-known/security.txt")
    def security_txt():
        return send_from_directory(ROOT / ".well-known", "security.txt", mimetype="text/plain")


    @app.errorhandler(404)
    def not_found(_err):
        path = request.path.rstrip("/")
        if path.startswith(LEGACY_PREFIXES):
            return redirect("/", code=301)
        return render_template("404.html", base="/"), 404

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8080")), debug=os.getenv("FLASK_DEBUG") == "1")
