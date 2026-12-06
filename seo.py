"""Page titles, descriptions, structured data, sitemap and robots.txt.

The site is one app shell; each landing page (/explore/<slug>/) is the same shell with its own
title, description and canonical URL, opening on its genre, country or the telenovelas.
Shared by app.py (live) and scripts/export_site.py.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter
from xml.sax.saxutils import escape

# Canonical public site (Render static site serving the repo root).
SITE_URL = os.getenv("SITE_URL", "https://twodaymovie-site.onrender.com/").rstrip("/") + "/"
PAGES_URL = "https://arnold-rg.github.io/2daymovie/"
BRAND = "2DayMovie"
CATCH_ALL = "More Movies"
GENRE_MIN = 6

HOME = {
    "slug": "", "view": "",
    "title": "2DayMovie: Watch Free Full Movies Online, by Genre",
    "description": ("Watch full-length movies free, sorted by genre: comedy, romance, drama, action, thriller and more. "
                    "Nollywood, Indian, French and Asian films, plus telenovelas."),
    "h1": "Free full movies, sorted by genre",
}


def items_of(doc) -> list[dict]:
    return doc if isinstance(doc, list) else doc.get("items", [])


def movies_of(doc) -> list[dict]:
    return [i for i in items_of(doc) if i.get("kind") != "episode"]


def episodes_of(doc) -> list[dict]:
    return [i for i in items_of(doc) if i.get("kind") == "episode"]


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def genre_slug(g: str) -> str:
    return "genre-" + slugify(g)


def origin_slug(o: str) -> str:
    return "origin-" + slugify(o)


def genre_counts(doc) -> Counter:
    c: Counter = Counter()
    for m in movies_of(doc):
        for g in set(m.get("genres") or []):
            c[g] += 1
    return c


def origin_counts(doc) -> Counter:
    return Counter(m["origin"] for m in movies_of(doc) if m.get("origin"))


def genres(doc) -> list[tuple[str, int]]:
    """Genres that get a row and a landing page: biggest first, the catch-all last."""
    c = genre_counts(doc)
    rows = [(g, n) for g, n in c.items() if n >= GENRE_MIN]
    return sorted(rows, key=lambda r: (r[0] == CATCH_ALL, -r[1], r[0]))


def pages(doc) -> list[dict]:
    """Every public page: home, all movies, genres, countries, telenovelas."""
    out = [dict(HOME)]
    total = len(movies_of(doc))
    out.append({
        "slug": "movies", "view": "all", "h1": "All movies",
        "title": f"All Movies: Browse {total} Full-Length Films Free | {BRAND}",
        "description": f"Browse all {total} full-length movies on {BRAND}. Filter by genre, country and length, then watch free through official YouTube embeds.",
    })
    for g, n in genres(doc):
        out.append({
            "slug": genre_slug(g), "view": f"genre/{g}", "h1": f"{g} movies",
            "title": f"Watch {g} Movies Free: {n} Full-Length Films | {BRAND}" if g != CATCH_ALL
            else f"More Full Movies to Watch Free | {BRAND}",
            "description": (f"{n} {g.lower()} movies to watch free on {BRAND}: full-length films from Nigeria, India, France, Asia and beyond, "
                            "played through official YouTube embeds.") if g != CATCH_ALL
            else f"{n} more full-length movies on {BRAND} where no genre is stated. Watch free through official YouTube embeds.",
        })
    for o, n in origin_counts(doc).most_common():
        out.append({
            "slug": origin_slug(o), "view": f"origin/{o}", "h1": f"{o} movies",
            "title": f"Watch {o} Movies Free: {n} Full Films | {BRAND}",
            "description": f"{n} {o} movies to watch free on {BRAND}, sorted by genre. Full-length films played through official YouTube embeds.",
        })
    eps = episodes_of(doc)
    if eps:
        out.append({
            "slug": "telenovelas", "view": "novelas", "h1": "Telenovelas",
            "title": f"Watch Telenovelas Free: {len(eps)} Full Episodes | {BRAND}",
            "description": f"{len(eps)} full telenovela episodes on {BRAND}, in order, from Marimar to Luna the Heiress. Free through official YouTube embeds.",
        })
    return out


def explore_links(doc) -> list[dict]:
    return [{"slug": p["slug"], "label": p["h1"]} for p in pages(doc)[1:]]


def page_path(p: dict) -> str:
    return f"explore/{p['slug']}/" if p["slug"] else ""


def page_items(doc, p: dict, limit: int = 60) -> list[dict]:
    """Titles listed in <noscript> on each page so crawlers and no-JS visitors see real content."""
    view = p.get("view") or ""
    ms = movies_of(doc)
    if view.startswith("genre/"):
        g = view.split("/", 1)[1]
        ms = [m for m in ms if g in m["genres"]]
    elif view.startswith("origin/"):
        o = view.split("/", 1)[1]
        ms = [m for m in ms if m["origin"] == o]
    elif view == "novelas":
        ms = episodes_of(doc)
    elif view == "":
        ids = doc.get("featured", []) if isinstance(doc, dict) else []
        by = {m["id"]: m for m in ms}
        ms = [by[i] for i in ids if i in by] + [m for m in sorted(ms, key=lambda x: x.get("added", ""), reverse=True) if m["id"] not in ids]
    return ms[:limit]


def minutes(sec: int) -> str:
    return f"PT{sec // 3600}H{(sec % 3600) // 60}M" if sec >= 3600 else f"PT{max(1, round(sec / 60))}M"


def structured_data(doc, p: dict, canonical: str, site: str) -> str:
    """JSON-LD: WebSite plus an ItemList of the movies listed on the page (script-safe)."""
    items = page_items(doc, p, 20)
    graph = [{"@type": "WebSite", "@id": site + "#site", "name": BRAND, "url": site, "inLanguage": "en",
              "description": HOME["description"], "creator": {"@type": "Person", "name": "Arnold Rurangwa"},
              "publisher": {"@type": "Organization", "name": "Arnova Group"}},
             {"@type": "CollectionPage" if p["slug"] else "WebPage", "@id": canonical, "url": canonical, "name": p["title"],
              "description": p["description"], "isPartOf": {"@id": site + "#site"}}]
    if items:
        graph.append({"@type": "ItemList", "name": p["h1"], "numberOfItems": len(items), "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "url": f"{site}?v={m['id']}",
             "item": {"@type": "Movie" if m.get("kind") != "episode" else "TVEpisode", "name": m["title"],
                      "image": f"https://i.ytimg.com/vi/{m['id']}/hqdefault.jpg", "duration": minutes(m["duration"]),
                      **({"description": m["description"]} if m.get("description") else {}),
                      **({"genre": [g for g in m["genres"] if g != CATCH_ALL]} if [g for g in m["genres"] if g != CATCH_ALL] else {})}}
            for i, m in enumerate(items)]})
    if p["slug"]:
        graph.append({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": BRAND, "item": site},
            {"@type": "ListItem", "position": 2, "name": p["h1"], "item": canonical}]})
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("</", "<\\/")


def sitemap_xml(doc, site_url: str = SITE_URL) -> str:
    lastmod = str((doc.get("generated") if isinstance(doc, dict) else "") or "")[:10]
    rows = []
    for p in pages(doc):
        loc = escape(site_url + page_path(p))
        lm = f"<lastmod>{lastmod}</lastmod>" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", lastmod) else ""
        prio = "1.0" if not p["slug"] else ("0.6" if p["slug"].startswith(("genre-", "origin-")) else "0.8")
        rows.append(f"  <url><loc>{loc}</loc>{lm}<changefreq>daily</changefreq><priority>{prio}</priority></url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(rows) + "\n</urlset>\n")


AI_AND_SEARCH_BOTS = ["GPTBot", "ClaudeBot", "PerplexityBot", "Google-Extended", "Bingbot", "Googlebot"]
PRIVATE_PATHS = ["/metrics", "/healthz", "/readyz"]


def robots_txt(site_url: str = SITE_URL) -> str:
    rules = "Allow: /\n" + "".join(f"Disallow: {p}\n" for p in PRIVATE_PATHS)
    named = "".join(f"User-agent: {b}\n" for b in AI_AND_SEARCH_BOTS)
    return ("# 2DayMovie: a public catalog of YouTube embeds. Search engines and AI crawlers are welcome.\n"
            "User-agent: *\n" + rules + "\n"
            "# Named explicitly so no crawler-specific default blocks them.\n" + named + rules + "\n"
            f"Sitemap: {site_url}sitemap.xml\n")
