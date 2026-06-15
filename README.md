# nrs-scraper

Convert a NetRoadshow `.har` capture into a PowerPoint deck of slide images.

## Workflow

1. Open the roadshow in Chrome.
2. Open DevTools → Network tab → start recording.
3. Click through every slide in order (let each one load before clicking next).
4. Right-click in the Network panel → **Save all as HAR with content** → save the `.har` file.
5. Drag the `.har` onto `har_to_pptx.py`, or run `python har_to_pptx.py "path/to/file.har"`.

Output lands next to the HAR:
- `<name>_slides/` — numbered PNGs (`slide_01.png`, `slide_02.png`, …)
- `<name>.pptx` — full-bleed deck, one slide per image, in presentation order

## Install

```
pip install python-pptx Pillow
```

`json`, `base64`, `re`, `pathlib`, `tkinter` are standard library.

## How it works

NetRoadshow serves each slide twice: a thumbnail (`/slide/<id>/image/?thumb=true&a=...`)
in a carousel preload, and a full-size version (`/slide/<id>/image/?a=...`) when the
slide is viewed. The script:

1. Walks the HAR's `log.entries`.
2. Establishes slide order from the first time each slide UUID appears — the
   thumbnail preload, which fires in true presentation order.
3. For each UUID, saves the **largest** non-thumbnail image bytes as the slide image.
4. Builds a `.pptx` sized to the first image's aspect ratio, each slide full-bleed.

## Roadmap

A Playwright-based version that logs in and grabs slides directly — no DevTools, no HAR.
