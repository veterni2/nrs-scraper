"""Build synthetic HAR captures that mimic real slide sites."""

import base64
import io
import json

from PIL import Image


def jpeg(width: int, height: int, seed: int) -> bytes:
    im = Image.new("RGB", (width, height), (seed * 37 % 256, seed * 91 % 256, 40))
    for x in range(0, width, max(1, width // 8)):
        for y in range(0, height, max(1, height // 8)):
            im.putpixel((x, y), (255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def png(width: int, height: int, seed: int) -> bytes:
    im = Image.new("RGB", (width, height), (seed * 13 % 256, 20, seed * 57 % 256))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def entry(url, mime, body=None, *, status=200, transfer=None, headers=None, encoding="base64"):
    content = {"mimeType": mime, "size": len(body) if body else 0}
    if body is not None:
        if encoding == "base64":
            content["encoding"] = "base64"
            content["text"] = base64.b64encode(body).decode()
        else:
            content["text"] = body.decode("latin-1")
    return {
        "request": {
            "method": "GET",
            "url": url,
            "headers": [{"name": k, "value": v} for k, v in (headers or {}).items()],
            "cookies": [],
        },
        "response": {
            "status": status,
            "content": content,
            "headers": [{"name": "content-type", "value": mime}],
            "bodySize": len(body) if body else -1,
            "_transferSize": transfer if transfer is not None else (len(body) if body else 0),
        },
    }


def har(entries, pages=None):
    return {"log": {"version": "1.2", "creator": {"name": "test"}, "pages": pages or [], "entries": entries}}


def filtered_capture_har(base_url, entry_code="DECK2026"):
    """
    What Chrome exports when the Network panel is filtered to "Img".

    Slide requests are fetch()es, so they are filtered out; only the handful of
    real <img> resources survive, and the page itself is missing too.
    """
    entries = [
        entry(f"{base_url}/_next/static/media/keyboard-left-icon.svg", "image/svg+xml",
              b'<svg width="9" height="10"/>', encoding="raw",
              headers={"cookie": "ssid=live-session; viewerId=v-1; fingerprint=f-1",
                       "referer": f"{base_url}/e/{entry_code}"}),
        entry(f"{base_url}/_next/static/media/keyboard-right-icon.svg", "image/svg+xml",
              b'<svg width="9" height="10"/>', encoding="raw",
              headers={"cookie": "ssid=live-session; viewerId=v-1; fingerprint=f-1",
                       "referer": f"{base_url}/e/{entry_code}"}),
    ]
    for item in entries:
        item["_resourceType"] = "image"
    pages = [{"id": "page_1", "title": f"{base_url}/e/{entry_code}"}]
    return har(entries, pages=pages)


def netroadshow_har(n_slides=10):
    """NetRoadshow shape: thumbnails preloaded in order, full images on view, plus UI icons."""
    entries = [
        entry("https://example.com/favicon.ico", "image/png", png(32, 32, 1)),
        entry("https://cdn.example.com/assets/logo.png", "image/png", png(240, 60, 2)),
        entry("https://cdn.example.com/assets/play-icon.png", "image/png", png(24, 24, 3)),
    ]
    ids = [f"{i:08x}-1111-2222-3333-444444444444" for i in range(1, n_slides + 1)]
    for i, sid in enumerate(ids):
        entries.append(
            entry(f"https://example.com/slide/{sid}/image/?thumb=true&a=xyz",
                  "image/jpeg", jpeg(320, 180, i))
        )
    for i, sid in enumerate(ids):
        entries.append(
            entry(f"https://example.com/slide/{sid}/image/?a=xyz",
                  "image/jpeg", jpeg(1920, 1080, i))
        )
    return har(entries), ids


def dealroadshow_har(base_url, n_slides=8, with_bodies=False, shuffle_order=None):
    """Deal Roadshow shape: fetch()'d slides whose bodies Chrome drops, plus a JSON manifest."""
    ids = [f"{i:08x}-aaaa-bbbb-cccc-dddddddddddd" for i in range(1, n_slides + 1)]
    root = "/proxy/api/files/deal-0001/pres-0002/slideshow/dealroadshow"
    manifest = {
        "jsonrpc": "2.0",
        "result": {
            "payload": {
                "name": "Test Deck",
                "presentation": {
                    "slideShow": [
                        {"id": sid, "urls": {"jpeg": f"{root}/{sid}.jpeg"}, "name": f"Slide #{i}"}
                        for i, sid in enumerate(ids, start=1)
                    ]
                },
            }
        },
    }
    entries = [
        entry(f"{base_url}/proxy/api/rpc", "application/json",
              json.dumps(manifest).replace("/", "\\/").encode(), encoding="raw"),
        entry(f"{base_url}/_next/static/media/logo.svg", "image/svg+xml", b"<svg/>", encoding="raw"),
        entry(f"{base_url}/_next/static/media/icon-next.svg", "image/svg+xml", b"<svg/>", encoding="raw"),
    ]
    visit = shuffle_order if shuffle_order is not None else list(range(n_slides))
    for i in visit:
        body = jpeg(1920, 1080, i) if with_bodies else None
        entries.append(
            entry(f"{base_url}{root}/{ids[i]}.jpeg?t=1786460674", "image/jpeg", body,
                  transfer=250_000,
                  headers={":authority": "x", "referer": f"{base_url}/e/deal/1",
                           "accept-encoding": "gzip, br"})
        )
    return har(entries), ids, root
