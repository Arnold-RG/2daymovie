"""data/movies.json is the one data source: movies only, real fields, every genre row has enough titles."""
from __future__ import annotations

import json
import re
from collections import Counter

from tests.helpers import ROOT, YT_ID

DOC = json.loads((ROOT / "data" / "movies.json").read_text(encoding="utf-8"))
ITEMS = DOC["items"]
MOVIES = [i for i in ITEMS if i.get("kind") != "episode"]
EPISODES = [i for i in ITEMS if i.get("kind") == "episode"]
KEYS = {"id", "title", "genre", "genres", "origin", "duration", "year", "added", "description", "thumbnail"}
EPISODE_KEYS = KEYS | {"kind", "show", "episode", "language"}


def test_top_level_shape():
    assert set(DOC) <= {"generated", "items", "shows"}
    assert "featured" not in DOC
    assert re.match(r"\d{4}-\d{2}-\d{2}T", DOC["generated"])
    assert ITEMS


def test_ids_unique_and_valid_youtube_ids():
    ids = [i["id"] for i in ITEMS]
    assert len(ids) == len(set(ids))
    assert all(YT_ID.match(i) for i in ids)


def test_movie_fields():
    for m in MOVIES:
        assert set(m) == KEYS, m["id"]
        assert isinstance(m["title"], str) and m["title"].strip()
        assert isinstance(m["genres"], list) and m["genres"] and all(isinstance(g, str) for g in m["genres"])
        assert m["genre"] in m["genres"] or m["genre"] == "More Movies"
        assert m["duration"] >= 40 * 60, "a movie runs at least 40 minutes"
        assert m["thumbnail"] == f"https://i.ytimg.com/vi/{m['id']}/hqdefault.jpg"
        assert m["year"] is None or 1920 <= m["year"] <= 2030
        assert m["added"] == "" or re.fullmatch(r"\d{4}-\d{2}-\d{2}", m["added"])
        assert len(m["description"]) <= 330
        assert not re.search(r"https?://|@\w|#\w", m["description"]), "descriptions carry no links, handles or hashtags"


def test_episode_fields():
    for e in EPISODES:
        assert set(e) - EPISODE_KEYS == set() and set(e) >= KEYS - {"language"}, e["id"]
        assert e["genres"] == ["Telenovela"] and e["show"] in DOC["shows"]
        assert e["duration"] >= 10 * 60


def test_no_non_movie_types_remain():
    assert not any(i.get("type") in {"series", "kids", "cartoons", "ai", "wildlife"} for i in ITEMS)
    assert not any(re.search(r"\b(trailer|teaser|shorts?|official music video|lyrics?)\b", i["title"], re.I) for i in ITEMS)


def test_genre_rows_are_populated():
    c = Counter(g for m in MOVIES for g in m["genres"])
    big = [g for g, n in c.items() if n >= 6 and g != "More Movies"]
    assert {"Comedy", "Romance", "Drama", "Action", "Thriller"} <= set(big), big
    assert Counter(m["genre"] for m in MOVIES)["More Movies"] < 0.25 * len(MOVIES), "catch-all stays small"


def test_no_unreleased_or_upcoming_titles():
    """Every catalogue item is already released and playable: no premieres, coming-soon or future dates."""
    from datetime import date
    today = date.today()
    title_pat = re.compile(
        r"\b(coming soon|coming-soon|not yet released|releasing soon|scheduled premiere)\b|"
        r"\bupcoming\s+(movie|film|premiere|release)\b",
        re.I,
    )
    for i in ITEMS:
        assert not title_pat.search(i["title"]), i["title"]
        if i.get("added"):
            assert i["added"] <= today.isoformat(), (i["id"], i["added"])
        years = [int(y) for y in re.findall(r"\b(20\d{2})\b", i["title"])]
        assert all(y <= today.year for y in years), i["title"]
        assert i["duration"] > 0
