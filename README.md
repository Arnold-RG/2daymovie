# 2DayMovie

A movies-only streaming guide: full-length films sorted by genre (comedy, romance, drama, action, thriller,
horror and more) and by country (Nollywood, Indian, French, Asian, Rwandan, international), plus a
Telenovelas section of full episodes. Everything plays through official YouTube embeds; nothing is rehosted.

Features: a clean header with brand, nav and search, genre rows and a sticky genre bar, filters (country, genre, length,
sort), instant search (press `/`), a movie detail view with description and an embedded player, "More like
this", My List, "Continue watching" with resume position (saved only in the browser), share links
(`?v=<id>`), crawlable genre and country landing pages with structured data, keyboard and screen-reader
support, reduced-motion support, and a lightweight, framework-free front end for small phones.

## Layout

| Path | What it is |
| --- | --- |
| `templates/index.html` | App shell (header, genre bar, content view, detail dialog) |
| `static/css/app.css` | Dark cinematic theme, responsive, no inline styles |
| `static/js/app.js` | Data loading, shelves, filters, search, detail dialog, player, My List, Continue watching |
| `data/movies.json` | **The one public data source**: `{ generated, items, shows }`. Each item: `{ id, title, genre, genres[], origin, duration, year, added, description, thumbnail }`; telenovela episodes add `kind: "episode"`, `show`, `episode`, `language` |
| `data/catalog.json` | Raw discovery output of `scripts/build_catalog.py` (internal, never served). Only its `movies` items feed `movies.json` |
| `data/catalog_sources.json` | Internal only: video id to source channel id (never served, never published) |
| `scripts/channels.json` | The source channel list (private, kept out of git) |
| `scripts/build_movies.py` | Builds `data/movies.json` (genre assignment, descriptions, telenovela episodes; upcoming titles are dropped) |
| `scripts/fetch_meta.py` | Fetches the per-video YouTube metadata `build_movies.py` reads |
| `seo.py` | Page titles, descriptions, JSON-LD, sitemap and robots.txt for `/explore/<slug>/` pages |
| `app.py` | Flask: renders the shell, serves `data/movies.json`, `/healthz`, `/readyz`, `/metrics` |

`genre` is a movie's main genre (specific before generic: Horror, Sci-Fi, Musical, Documentary, History,
Crime, Mystery, Thriller, Action, Fantasy, Adventure, Comedy, Romance, Drama, Family); `genres` lists every genre
the title, its description or its tags state, and a movie shows in the row of each of them. A title with no
stated genre goes to the catch-all `More Movies`. Genres are never guessed. Channel names are never shown.

## Run locally

```bash
pip install -r requirements.txt
python app.py            # http://127.0.0.1:8080
pytest -q
```

## Refresh the data (no API key)

```bash
pip install -r scripts/requirements.txt                  # yt-dlp
python scripts/build_catalog.py                          # resolves channels, lists uploads, verifies each video embeds
python scripts/fetch_meta.py --ids ids.txt --out meta/   # description, tags, upload date, embed check per video
python scripts/build_movies.py --meta meta/ [--telenovelas flat.jsonl --telenovela-meta meta/]
python scripts/export_site.py                            # regenerates ./index.html, ./explore/ and docs/
```

Every video must be public, not live, not age-restricted, `playable_in_embed`, and pass YouTube's oEmbed check.
Movies must run 40 minutes or more; series episodes, trailers, shorts, clips, vlogs, music and kids/cartoon/AI
recaps are not part of the catalog.

## Deploys

- Render static site `twodaymovie-site` publishes the repo root from `main` (`index.html` and `explore/` are generated).
- Render web service `twodaymovie` builds the `Dockerfile` from `main` (gunicorn `app:app`).
- GitHub Pages serves `main:/docs`.

## License

The code is released under the [MIT License](LICENSE), Copyright (c) 2026 Arnold Rurangwa.

The license covers this repository's code only. **The videos, thumbnails, titles, descriptions and
artwork shown on the site are not covered by it**: they belong to their owners and are played
through official YouTube embeds under YouTube's Terms of Service. Nothing is rehosted. Third-party
components are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
