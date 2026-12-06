"""Tests for the rebuilt 2DayMovie site and its data files."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app import app as flask_app

ROOT = Path(__file__).resolve().parent.parent
CATALOG = json.loads((ROOT / "data" / "movies.json").read_text(encoding="utf-8"))["items"]
_CH = ROOT / "scripts" / "channels.json"  # local-only, gitignored
CHANNELS = json.loads(_CH.read_text(encoding="utf-8")) if _CH.exists() else []
YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


@pytest.fixture()
def client():
    flask_app.config.update(TESTING=True)
    return flask_app.test_client()


def test_health_ready_metrics(client, monkeypatch):
    assert client.get("/healthz").get_json() == {"status": "ok"}
    ready = client.get("/readyz").get_json()
    assert ready["status"] == "ready" and ready["movies"] + ready["episodes"] == len(CATALOG)
    monkeypatch.delenv("METRICS_TOKEN", raising=False)
    assert client.get("/metrics").status_code == 404, "metrics are private without a token"
    weak = "s3cret-token"
    monkeypatch.setenv("METRICS_TOKEN", weak)
    assert client.get("/metrics", headers={"Authorization": f"Bearer {weak}"}).status_code == 404, "weak token is refused"
    strong = "a3f1" * 16  # 64 chars, like `openssl rand -hex 32`
    monkeypatch.setenv("METRICS_TOKEN", strong)
    assert client.get("/metrics").status_code == 404
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 404
    ok = client.get("/metrics", headers={"Authorization": f"Bearer {strong}"})
    assert ok.status_code == 200 and b"twodaymovie_http_requests_total" in ok.data


def test_validate_catalog_script_passes():
    import subprocess
    import sys
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_catalog.py")],
                         capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr


def test_render_yaml_static_headers_match_app():
    from app import SECURITY_HEADERS
    text = (ROOT / "render.yaml").read_text(encoding="utf-8")
    assert "runtime: static" in text, "render.yaml should describe the static site headers"
    block = text.split("runtime: static", 1)[1]
    pairs = re.findall(r'- path: /\*\n\s+name: (.+)\n\s+value: "((?:[^"\\]|\\.)*)"', block)
    got = {name.strip(): value.replace('\\"', '"') for name, value in pairs}
    assert got == SECURITY_HEADERS


def test_home_page_has_navigation_search_filters_and_player(client):
    html = client.get("/").get_data(as_text=True)
    for element_id in ("nav", "searchInput", "chips", "view", "detail", "playerFrame",
                       "detailList", "detailShare", "detailRelated", "homeHeading"):
        assert f'id="{element_id}"' in html, element_id
    assert 'href="#/list"' in html and 'href="#/all"' in html
    assert "static/js/app.js" in html and "static/css/app.css" in html
    for gone in ('id="hero"', "heroPlay", "heroDots", "heroPause", "hero.js", "search.js", "mobile.js", "trailers"):
        assert gone not in html, gone


def test_genre_chips_are_server_rendered_links(client):
    html = client.get("/").get_data(as_text=True)
    for g in ("Comedy", "Romance", "Drama", "Action"):
        assert f'>{g}</a>' in html and f"explore/genre-{g.lower()}/" in html


def test_static_assets_and_public_data_served(client):
    for asset in ("js/app.js", "css/app.css"):
        assert client.get(f"/static/{asset}").status_code == 200
    assert client.get("/data/movies.json").status_code == 200
    assert client.get("/data/catalog.json").status_code == 404, "raw discovery output is internal"
    assert client.get("/data/trailers.json").status_code == 404
    assert client.get("/data/catalog_sources.json").status_code == 404


def test_legacy_urls_redirect_home(client):
    for path in ("/library", "/movies", "/watch/123", "/series/watch/9", "/upcoming"):
        resp = client.get(path)
        assert resp.status_code == 301 and resp.headers["Location"].endswith("/")
    assert client.get("/nope-not-here").status_code == 404


def test_no_channel_names_shown_to_users(client):
    public = client.get("/").get_data(as_text=True) + json.dumps(CATALOG, ensure_ascii=False)
    public += (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    labels = {g for v in CATALOG for g in v["genres"]}
    for ch in CHANNELS:
        assert ch["name"].split(" — ")[0] not in labels, f"row named after a channel: {ch['name']}"
    assert "youtube.com/@" not in public and "/channel/UC" not in public


def test_credit_goes_to_the_owner_only(client):
    html = client.get("/").get_data(as_text=True)
    assert "Arnold Rurangwa" in html and "Arnova Group" in html
    blob = html + (ROOT / "static/js/app.js").read_text() + (ROOT / "README.md").read_text() + (ROOT / "LICENSE").read_text()
    for forbidden in ("Jarvis", "Forge", "Sentinel", "ChatGPT", "Cursor", "Co-authored"):
        assert forbidden not in blob, forbidden
