"""Browser checks on the static export (docs/ served under /2daymovie/, like GitHub Pages).

Needs Playwright + Chromium, so it is skipped unless E2E=1 (set CHROMIUM_PATH to use a specific binary):

    E2E=1 pytest -q tests/e2e
"""
from __future__ import annotations

import functools
import http.server
import os
import socketserver
import tempfile
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(os.environ.get("E2E") != "1", reason="set E2E=1 (needs Chromium)")
ANDROID = ("Mozilla/5.0 (Linux; Android 13; Pixel 6a) AppleWebKit/537.36 (KHTML, like Gecko) "
           "Chrome/124.0.0.0 Mobile Safari/537.36")


@pytest.fixture(scope="module")
def site():
    tmp = tempfile.mkdtemp()
    os.symlink(ROOT / "docs", Path(tmp) / "2daymovie")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=tmp))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/2daymovie/"
    srv.shutdown()


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None, args=["--no-sandbox"])
        yield b
        b.close()


def page_for(browser, size, mobile=False):
    ctx = browser.new_context(viewport={"width": size[0], "height": size[1]}, is_mobile=mobile, has_touch=mobile,
                              user_agent=ANDROID if mobile else None)
    page = ctx.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    return page, errors


@pytest.mark.parametrize("size,mobile", [((1366, 768), False), ((390, 844), True)])
def test_home_genres_search_detail_and_continue_watching(site, browser, size, mobile):
    page, errors = page_for(browser, size, mobile)
    page.goto(site, wait_until="networkidle")
    page.wait_for_selector(".shelf .card")
    assert page.evaluate("document.documentElement.scrollWidth - innerWidth") == 0, "no sideways scroll"
    assert page.locator("#hero").count() == 0
    assert page.locator("#chips").count() == 0
    assert page.locator("#navLinks").count() == 0
    assert page.locator("#searchInput").is_visible()
    # Logo and search share one header row, including on a 390px phone.
    brand = page.locator(".brand").bounding_box()
    search = page.locator("#searchForm").bounding_box()
    nav = page.locator("#nav").bounding_box()
    assert brand and search and nav
    assert abs(brand["y"] - search["y"]) < 12
    assert brand["x"] < search["x"]
    assert brand["y"] + brand["height"] <= nav["y"] + nav["height"] + 2
    titles = page.locator(".shelf__title").all_inner_texts()
    assert "Comedy" in titles and "Romance" in titles
    assert page.locator(".section-title", has_text="Telenovelas").count() == 1
    first_shelf = page.locator(".shelf").first.bounding_box()
    assert first_shelf and first_shelf["y"] < 200

    page.locator(".shelf").filter(has=page.locator(".shelf__title", has_text="Comedy")).locator(".shelf__more").click()
    page.wait_for_selector(".page-head__title")
    assert page.locator(".page-head__title").inner_text() == "Comedy"
    assert page.locator(".grid .tile").count() > 10

    page.goto(site + "#/search/love")
    page.reload()
    page.wait_for_selector(".grid .card")
    assert page.locator(".filters__count").inner_text().endswith("results")

    page.goto(site + "#/")
    page.reload()
    page.wait_for_selector(".shelf .card")
    page.locator(".shelf .card").nth(1).click()
    page.wait_for_selector("#detail[open]")
    assert page.locator("#detailTitle").inner_text().strip()
    page.click("#detailPlay2")
    frame = page.locator("#playerFrame iframe")
    frame.wait_for()
    assert "youtube-nocookie.com/embed/" in frame.get_attribute("src")
    assert frame.get_attribute("sandbox") == "allow-scripts allow-same-origin"
    page.keyboard.press("Escape")
    assert page.evaluate("!document.getElementById('detail').open")
    page.reload()
    page.wait_for_selector(".shelf .card")
    assert "Continue watching" in page.locator(".shelf__title").all_inner_texts(), "opened titles are remembered"
    assert not errors, errors


def test_genre_landing_page_opens_on_its_genre(site, browser):
    page, errors = page_for(browser, (1280, 800))
    page.goto(site + "explore/genre-comedy/", wait_until="networkidle")
    page.wait_for_selector(".grid .card")
    assert page.locator(".page-head__title").inner_text() == "Comedy"
    assert page.locator("#hero").count() == 0
    assert not errors, errors
