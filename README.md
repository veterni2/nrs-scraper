# nrs-scraper

Convert a `.har` capture of a slide-based presentation into a PowerPoint deck.

Works on any site that serves a deck as a sequence of images — NetRoadshow,
Deal Roadshow / Finsight, and others — by working out which images in the
capture are slides rather than by matching a hard-coded URL pattern.

## Workflow

1. Open the presentation in Chrome.
2. Open DevTools (F12) → **Network** tab, tick **Preserve log**, start recording.
   Leave the filter set to **All** — see [no slides at all](#when-the-har-has-no-slides-at-all).
3. Load the deck and click through the slides.
4. Right-click in the Network panel → **Export HAR** →
   **Save all as HAR (with sensitive data)**.
   Do *not* pick the sanitized option — see [Which export option](#which-export-option).
5. Drag the `.har` onto `har_to_pptx.py`, or run
   `python har_to_pptx.py "path/to/file.har"`.

Output lands next to the HAR:

- `<name>_slides/` — numbered images (`slide_01.jpg`, `slide_02.jpg`, …)
- `<name>_slides/slide_urls.txt` — every slide URL in deck order, flagged `ok` or `MISSING`
- `<name>.pptx` — one slide per image, centred and scaled to fit

## Install

```
pip install python-pptx Pillow
```

Everything else is standard library.

## How it finds the slides

The tool never assumes a URL shape. It:

1. **Collects every raster image** in the capture — by MIME type, by file
   extension, or by sniffing magic bytes when the exporter mislabels the
   response. Bodies are read whether the exporter base64'd them, said so or
   not, or stored them as a raw latin-1 string. SVGs are skipped; they are
   interface chrome on every deck site.

2. **Groups them into families** by normalising the URL: UUIDs and hashes
   collapse to `{id}`, numbers to `{n}`, and image extensions are merged so a
   deck that mixes JPEG and PNG stays together. Query *parameter names* are
   part of the key, which keeps `?thumb=true` separate from the full-size
   request.

3. **Picks the family that looks like a deck** — the most members, biggest
   median size, no `thumb`/`icon`/`logo`/`avatar`/`sprite` in the URL. Families
   of similar length are the same deck at different resolutions, so the larger
   bytes win. That is what keeps thumbnails and UI icons out.

4. **Prunes leftover thumbnails** inside the chosen family, for sites that put
   the render width in the path (`/img/200/x.jpg` next to `/img/1920/x.jpg`).
   Anything far below the family's median byte size or pixel area goes.

5. **Reads the deck manifest.** Presentation players fetch a JSON list of every
   slide before drawing the first one. The tool finds the response that
   mentions the slide URLs, reads the running order from it, and uses that
   instead of click order — so clicking around, or skipping back, no longer
   scrambles the deck. It also picks up slides that were never viewed.

6. **Re-downloads anything missing** (see below).

Run with `--report` to see what it found without writing anything:

```
$ python har_to_pptx.py deck.har --report
  Found a deck manifest listing 53 slides; using it for the running order.
  Identified 53 slides (0 with image data in the HAR).

  Image groups found in this capture:
  ->   53 x   262,410 B median  example.com/proxy/api/files/{id}/{id}/slideshow/{id}.*?t
        6 x     1,240 B median  example.com/static/{id}-icon.*?  [thumbnail/icon shaped]
```

## When the HAR has no slides at all

The most common capture mistake is leaving a **filter on in the Network panel**.
Chrome exports only what the panel is currently showing, and presentation players
request their slides with JavaScript — so Chrome files them under **Fetch/XHR**,
not **Img**. Filtering to "Img" therefore hides every slide, and the exported HAR
comes back holding little more than a couple of interface icons.

Set the filter to **All** before exporting.

If the capture still has its cookies, the deck can be rebuilt anyway: the tool
asks the site itself for the slide list, then downloads it. This is the one part
that has to know about specific sites, so it lives in a small adapter registry
(`SITE_ADAPTERS`) — currently Deal Roadshow / Finsight, which is looked up from
the `/e/<entryCode>` page URL in the capture. Everything else in the tool is
site-agnostic. Adding a site means adding one function.

```
$ python har_to_pptx.py QTS.har
  Asking dealroadshow.finsight.com for the slide list of 'QTS2026ODYSSEY'...
  'QTS Project Odyssey' has 39 slides.
  39 slide(s) have no data in the HAR; trying to download them...
  Recovered 39 slide(s) by re-downloading.
```

`--no-fetch` disables this along with every other network call.

## When the HAR has no image data

A capture can list all the slide requests and still contain none of the
pictures. Players that load slides with `fetch()` consume the response body
before DevTools can save a copy, so the bytes never reach the `.har` — the
entries are there, with the right URLs and transfer sizes, but empty.

When that happens the tool re-downloads the slides using the request headers
and cookies from the capture. Because it read the manifest first, it can fetch
the whole deck, including slides that were never clicked.

If the capture has no cookies either, nothing can be downloaded. Supply one
from a live browser session instead — this is much quicker than re-capturing,
since the manifest already lists every slide:

```
python har_to_pptx.py deck.har --cookie "sid=...; csrf=..."
python har_to_pptx.py deck.har --cookie @cookie.txt
```

Copy the value from DevTools → Network → any slide image request →
Request Headers → `cookie:`.

### Which export option

Recent Chrome versions offer two HAR exports:

| Option | Cookies kept | Usable here |
| --- | --- | --- |
| Save all as HAR (sanitized) | no | only if the image bytes happen to be in the file |
| Save all as HAR (with sensitive data) | yes | yes — slides can always be re-downloaded |

A sanitized HAR strips `Cookie`, `Set-Cookie`, and `Authorization`. On a site
that authenticates slide requests, that removes the last way to recover the
images. Exported HARs contain your session cookies, so treat them like a
password.

## Options

```
har                   path to the .har file (omit for a file picker)
-o, --out PATH        output .pptx path
--cookie VALUE        Cookie header for re-downloading, or @file
--min-bytes N         smallest image treated as a slide (default 20000)
--include REGEX       only consider image URLs matching this
--exclude REGEX       ignore image URLs matching this
--all                 keep every image above the size floor, no family selection
--no-fetch            never touch the network
--report              analyse only; write nothing
```

If the automatic choice is wrong, `--report` shows the groups it considered and
`--include` / `--exclude` override the pick.

## Tests

```
python -m unittest discover -s tests
```

The suite builds synthetic captures in both site shapes (NetRoadshow-style
thumbnail preloads, Deal Roadshow-style `fetch()` with a JSON manifest) and
runs the re-download path against a local server. To also test against a real
capture:

```
NRS_TEST_HAR=/path/to/deck.har NRS_TEST_SLIDES=53 python -m unittest discover -s tests
```

## Roadmap

A Playwright-based version that logs in and grabs slides directly — no DevTools,
no HAR, no cookie copying.
