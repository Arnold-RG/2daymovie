#!/usr/bin/env python3
"""Build data/movies.json, the one data source the site reads (movies only).

    python scripts/build_movies.py --meta DIR [--telenovelas FLAT.jsonl --telenovela-meta DIR]

Inputs
  data/catalog.json   raw discovery output of build_catalog.py (internal, not served); only
                      type == "movies" items are used. Series, kids, cartoons, AI recaps,
                      wildlife and trailers are not movies and are dropped.
  --meta DIR          one yt-dlp metadata JSON per video id (description, tags, upload date,
                      playable_in_embed, oembed status), fetched with
                      `yt-dlp -j --skip-download --extractor-args youtube:player_client=web_embedded`.
  --telenovelas FILE  optional `yt-dlp --flat-playlist --dump-json` list of a telenovela
                      source channel. Full episodes become items with kind == "episode".

Nothing is invented: a genre is only added when the title, the plot text of the description or
the video tags say so (see genres_from_evidence in build_catalog.py); titles with no evidence go
to the catch-all "More Movies". Every video must be public, not live, not age-restricted, and pass
both playable_in_embed and the oEmbed check. Upcoming, premiere and not-yet-released videos are dropped.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_catalog as bc  # noqa: E402

OUT = ROOT / "data" / "movies.json"
CATCH_ALL = "More Movies"

# Not movies: TV episodes, mini-series, forums, vlogs and house tours that the older catalog let in.
NOT_A_MOVIE = {
    "-qavPq1Mry0": "TV drama episode (Love Scenery 06)", "dGg8qYQxiYQ": "TV drama episode (Love Scenery 07)",
    "PpjH95z1Las": "TV drama episode (Love Scenery 08)", "pLP0_uJQkvM": "TV drama episode (Love Scenery 09)",
    "N0NM-UzRxIY": "film-industry forum recording", "rpD1ZyebKg4": "film-industry forum recording",
    "_yLJ79KAq58": "film-industry forum recording",
    "lgnOL2zjACM": "celebrity house-tour vlog", "dFN9DX4ySjE": "family vlog", "eCd6k2nP8es": "festival chat show",
    "LFhGh5IZb14": "TV sitcom episodes (Mr Bean)", "9omW7kXZKAE": "TV sitcom episodes (Mr Bean)",
    "UJ-p5O801oo": "TV sitcom episodes (Mr Bean)",
    "LhHu3ZpvoN8": "TV mini-series, not a film",
    "hePWEhOSy-c": "duplicate upload of Lajja (iENVyn1HLrs)",
    "wJob0Xjvy7g": "TV series episode (La vie)", "m_gF3UEzRbU": "TV series episode (La vie)",
    "X-vn8DyeClw": "TV series episode (La vie)", "Y2Do89PJBYw": "TV series episode (La vie)",
    "o_8OTP-eLWc": "TV series episode (La vie)", "i3p-WOeNons": "TV series episode (La vie)",
    "Mx8w4OUg9vo": "TV series episode (La vie)",
}

ORIGIN = {
    "Nollywood": "Nollywood", "Bollywood": "Indian Cinema", "French": "French",
    "International": "International", "Rwanda / Kinyarwanda": "Rwandan",
    "Asian Cinema": "Asian Cinema", "Family": "International", "Comedy": "International",
}

# Genre rules on top of build_catalog's: only wording that states the genre outright.
EXTRA_TITLE_RULES = [
    ("Comedy", re.compile(r"комеди|\bcomedy\b|usekeje|\bseka\b", re.I)),
    ("Romance", re.compile(r"\brom[- ]?com\b|urukundo|\blove\b", re.I)),
    ("Horror", re.compile(r"\britual", re.I)),
    ("War", re.compile(r"военн", re.I)),
]
EXTRA_TO_REAL = {"War": "Action"}

# Row order and the pick for a title's main genre: specific before generic.
PRIMARY_ORDER = ["Horror", "Sci-Fi", "Musical", "Documentary", "History", "Crime", "Mystery", "Thriller",
                 "Action", "Fantasy", "Adventure", "Comedy", "Romance", "Drama", "Family"]
SITE_GENRES = set(PRIMARY_ORDER)

YEAR_RE = re.compile(r"\b(19[2-9]\d|20[0-3]\d)\b")
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")
BOILERPLATE = re.compile(r"hello fans|thank you|thanks for|must[- ]watch|very educative|blow your mind|best movie you|amazing movie|"
                         r"notification|bell icon|download|like,? share|comment below|new movies? (every|daily|weekly)|"
                         r"explore this exclusive|watch best of|enjoy super hit|movies? collection|full movie playlist|"
                         r"watch (all|more|nollywood|the best)|only on |free african|nigerian movies? on|disponible jusqu|"
                         r"nollywood romance|latest nigerian|nollywood movies|uploaded regularly|don.t miss|also stars", re.I)
UPPER_RUN = re.compile(r"(?:\b[A-Z0-9'’&.,-]{2,}\b\s+){4,}")
BAD_DESC = re.compile(r"subscribe|abonne|follow us|whatsapp|telegram|instagram|facebook|tiktok|@\w|©|copyright|"
                      r"business enquir|contact us|booking|watch more|click here|#\w", re.I)


def load_denylist() -> list[str]:
    names: list[str] = ["Novelas Avenue"]
    for p in (Path("/workspace/shared/2daymovie-channels.json"), ROOT / "scripts" / "channels.json"):
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            data = data if isinstance(data, list) else data.get("channels", [])
            for ch in data:
                n = (ch.get("name") or "").strip()
                if len(n) >= 6:
                    names.append(n)
                    names.append(n.split(" — ")[0].strip())
    return [n for n in set(names) if len(n) >= 6]


def clean_description(text: str, denylist: list[str], limit: int = 320) -> str:
    text = bc.plot_text(text or "")
    text = EMOJI_RE.sub("", text)
    m = re.search(r"synopsis\s*:?", text, re.I)
    if m:
        text = text[m.end():]
    text = re.split(r"\b(?:starring|cast|directed by|director|produced by|written by|stars)\s*[:\-–]|►|\bTITLE\s*;", text, maxsplit=1, flags=re.I)[0]
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text)]
    kept: list[str] = []
    for p in paras:
        if not p or BAD_DESC.search(p) or BOILERPLATE.search(p) or p.isupper() or UPPER_RUN.search(p) or any(n.lower() in p.lower() for n in denylist):
            continue
        kept.append(p)
    out = " ".join(kept).strip()
    out = re.sub(r"\s*(All|Full) (episodes|series)[^.!?]*\b(here|playlist)\b:?\s*$", "", out, flags=re.I).strip()
    if len(out) < 40:
        return ""
    if len(out) > limit:
        cut = out[:limit]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        out = cut[: end + 1] if end > limit * 0.5 else cut.rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return out


# Title wording that marks the video itself as not yet released (not plot text, not channel CTAs).
UNRELEASED_TITLE = re.compile(
    r"\b(coming soon|coming-soon|not yet released|releasing soon|scheduled premiere)\b|"
    r"\bupcoming\s+(movie|film|premiere|release)\b|"
    r"(?:^|\||[-–—])\s*premiere(?:\s|$)",
    re.I,
)
UNRELEASED_STATUS = {"is_upcoming", "is_premiere"}


def unreleased_reason(title: str, m: dict | None) -> str | None:
    """Return a reason if this video is upcoming / scheduled / not yet released."""
    ls = (m or {}).get("live_status")
    if ls in UNRELEASED_STATUS:
        return f"live_status {ls}"
    u = (m or {}).get("upload_date") or ""
    today = date.today().strftime("%Y%m%d")
    if re.fullmatch(r"\d{8}", u) and u > today:
        return f"future upload date {u}"
    if UNRELEASED_TITLE.search(title or ""):
        return "title marks it as upcoming or a premiere"
    years = [int(y) for y in re.findall(r"\b(20\d{2})\b", title or "")]
    if any(y > date.today().year for y in years):
        return "future release year in title"
    return None


def meta_ok(m: dict | None) -> bool:
    return bool(m) and bool(m.get("title")) and m.get("oembed") == 200 and (m.get("age_limit") or 0) == 0 \
        and m.get("availability") in ("public", "unlisted", None) and m.get("live_status") in ("not_live", "was_live", None) \
        and m.get("playable_in_embed") is not False


def read_meta(d: Path | None, vid: str) -> dict | None:
    if not d:
        return None
    f = d / f"{vid}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else None


def added(m: dict | None) -> str:
    u = (m or {}).get("upload_date") or ""
    return f"{u[:4]}-{u[4:6]}-{u[6:8]}" if re.fullmatch(r"\d{8}", u) else ""


def tag_genres(title: str, m: dict | None, base: list[str]) -> list[str]:
    found: list[str] = []
    for g in base:
        if g in SITE_GENRES and g not in found:
            found.append(g)
    ev = bc.genres_from_evidence(title, (m or {}).get("description") or "", (m or {}).get("tags") or [],
                                 (m or {}).get("categories") or [])
    for g in ev:
        if g in SITE_GENRES and g not in found:
            found.append(g)
    if not found:
        for g, pat in EXTRA_TITLE_RULES:
            g = EXTRA_TO_REAL.get(g, g)
            if pat.search(title) and g in SITE_GENRES and g not in found:
                found.append(g)
    return found


def primary(genres: list[str]) -> str:
    for g in PRIMARY_ORDER:
        if g in genres:
            return g
    return CATCH_ALL


def thumb(vid: str) -> str:
    return f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"


def build_movies(meta_dir: Path | None, denylist: list[str]):
    cat = json.loads((ROOT / "data" / "catalog.json").read_text(encoding="utf-8"))["items"]
    items, dropped = [], []
    for it in cat:
        if it["type"] != "movies":
            continue
        vid = it["id"]
        if vid in NOT_A_MOVIE:
            dropped.append((vid, it["title"], NOT_A_MOVIE[vid]))
            continue
        m = read_meta(meta_dir, vid)
        if meta_dir and not meta_ok(m):
            dropped.append((vid, it["title"], "not embeddable / unavailable at build time"))
            continue
        title = it["title"]
        why = unreleased_reason(title, m)
        if why:
            dropped.append((vid, title, why))
            continue
        genres = tag_genres(title, m, it["genres"][1:])
        yr = YEAR_RE.search(title)
        item = {
            "id": vid, "title": title, "genre": primary(genres), "genres": genres or [CATCH_ALL],
            "origin": ORIGIN[it["genres"][0]], "duration": it["duration"],
            "year": int(yr.group(1)) if yr else None,
            "added": added(m),
            "description": clean_description((m or {}).get("description", ""), denylist),
            "thumbnail": thumb(vid),
        }
        items.append(item)
    return items, dropped


# ---------- telenovelas (full episodes from a source channel) ----------
EP_SPLIT = re.compile(
    r"[\s\-–—:|]*(?:\b(?:Season|Saison)\s*\d+\s*[-–—]\s*)?\b(?:Episodes?|Épisodes?|Ep\.?|EP)\s*\.?\s*(\d{1,3})\b", re.I)
SHOWS = [  # (canonical show name, pattern on the cleaned title): title language variants of the same show
    ("The Wild", re.compile(r"^The Wild\b", re.I)),
    ("Wild Flower", re.compile(r"^(Wild ?flower|Fleur Sauvage)\b", re.I)),
    ("In the Name of Love", re.compile(r"^(In the Name of Love|Au nom de l.amour)\b", re.I)),
    ("Luna the Heiress", re.compile(r"^(Luna the Heiress|Luna l.h[ée]riti[èe]re)\b", re.I)),
    ("The Mechanics of Love", re.compile(r"^(The Mechanics of Love|La m[ée]canique de l.amour)\b", re.I)),
    ("Barbarita: The Colors of Love", re.compile(r"^Barbarita\b", re.I)),
    ("The Law of Revenge", re.compile(r"^(The Law of (Revenge|Vengeance)|La loi de la vengeance)\b", re.I)),
    ("Marimar", re.compile(r"^Marimar\b", re.I)),
    ("Lucky Break", re.compile(r"^Lucky Break\b", re.I)),
    ("Saved by Love", re.compile(r"^(Saved by Love|Sauv[ée]e par l.amour)\b", re.I)),
]
SKIP_TITLE = re.compile(r"\b(trailer|promo|BA\b|teaser|mynina)|^BA |\d+s$|mediahub", re.I)


def french_title(t: str) -> bool:
    return bool(re.search(r"fran[cç]ais|french|version fran|\bVF\b|[ée]pisode|saison|complet|au nom de|couleurs|"
                          r"fleur sauvage|m[ée]canique|loi de la vengeance|sauv[ée]e|un ticket|luna l.h", t, re.I))


def build_telenovelas(flat: Path, meta_dir: Path | None, denylist: list[str]):
    rows = [json.loads(l) for l in flat.read_text(encoding="utf-8").splitlines() if l.strip()]
    items, shows, dropped = [], {}, []
    for r in rows:
        vid, raw, dur = r["id"], r["title"], int(r.get("duration") or 0)
        title = re.sub(r"\s+", " ", EMOJI_RE.sub(" ", raw)).strip()
        if SKIP_TITLE.search(title):
            dropped.append((vid, raw, "trailer / promo clip")); continue
        m = read_meta(meta_dir, vid)
        if meta_dir and not meta_ok(m):
            dropped.append((vid, raw, "not embeddable / unavailable at build time")); continue
        why = unreleased_reason(title, m)
        if why:
            dropped.append((vid, raw, why)); continue
        em = EP_SPLIT.search(title)
        head = title[: em.start()].strip(" -–—:|") if em else title
        show = next((name for name, pat in SHOWS if pat.search(head)), None)
        if show is None and re.match(r"WINDECK", head, re.I):
            show = "Windeck"
        if dur < 1200 and not show:
            dropped.append((vid, raw, "short clip")); continue
        if show is None:
            dropped.append((vid, raw, "not matched to a show")); continue
        if dur < 600:
            dropped.append((vid, raw, "short clip")); continue
        ep = int(em.group(1)) if em else None
        low = title.lower()
        lang = "English" if re.search(r"in english|\bfull in english", low) else ("French" if french_title(title) else None)
        desc = clean_description((m or {}).get("description", ""), denylist, limit=420)
        item = {"id": vid, "title": title, "kind": "episode", "show": show, "episode": ep,
                "genre": "Telenovela", "genres": ["Telenovela"], "origin": "Telenovela",
                "duration": dur, "year": None, "added": added(m), "description": "", "thumbnail": thumb(vid)}
        if lang:
            item["language"] = lang
        items.append(item)
        if desc and (show not in shows or len(desc) > len(shows[show])):
            shows[show] = desc
    items.sort(key=lambda x: (x["show"], x["episode"] if x["episode"] is not None else 10**6, x.get("language") or "", x["id"]))
    return items, shows, dropped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", type=Path)
    ap.add_argument("--telenovelas", type=Path)
    ap.add_argument("--telenovela-meta", type=Path)
    ap.add_argument("--report", type=Path, help="write a JSON report of dropped / catch-all items")
    args = ap.parse_args()
    deny = load_denylist()
    movies, dropped = build_movies(args.meta, deny)
    shows: dict = {}
    nov_items: list = []
    nov_dropped: list = []
    if args.telenovelas:
        nov_items, shows, nov_dropped = build_telenovelas(args.telenovelas, args.telenovela_meta, deny)
    items = sorted(movies, key=lambda x: (x["genre"], x["title"].casefold(), x["id"])) + nov_items
    ids = [i["id"] for i in items]
    assert len(ids) == len(set(ids)), "duplicate ids"
    doc = {"generated": datetime.now().astimezone().isoformat(timespec="seconds"), "items": items}
    if shows:
        doc["shows"] = {k: shows[k] for k in sorted(shows)}
    OUT.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    c = Counter(i["genre"] for i in movies)
    print(json.dumps({"movies": len(movies), "episodes": len(nov_items), "dropped": len(dropped), "episodes_skipped": len(nov_dropped),
                      "primary": dict(c.most_common())}, ensure_ascii=False))
    if args.report:
        unreleased = [x for x in dropped + nov_dropped if "upcoming" in x[2] or "premiere" in x[2] or x[2].startswith("live_status") or x[2].startswith("future ")]
        args.report.write_text(json.dumps({"dropped_movies": dropped, "skipped_episodes": nov_dropped,
                                           "unreleased": unreleased,
                                           "catch_all": [(i["id"], i["title"]) for i in movies if i["genre"] == CATCH_ALL]},
                                          ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
