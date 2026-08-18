"""
HAR -> PowerPoint slide extractor.

Works on any slide-based presentation site (NetRoadshow, Deal Roadshow / Finsight,
Intralinks, ...) by finding the family of images in the capture that actually looks
like a deck, rather than by matching a hard-coded URL shape.

Usage:
  - Drag a .har file onto this script in Explorer, or
  - Double-click this script (a file picker will open), or
  - python har_to_pptx.py "path\\to\\file.har"
  - python har_to_pptx.py file.har --report        (analyse only, write nothing)
  - python har_to_pptx.py file.har --cookie "a=1; b=2"
"""

from __future__ import annotations

import argparse
import base64
import binascii
import concurrent.futures
import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from urllib.parse import urlparse, urlunparse

# ---------------------------------------------------------------------------
# Tunables
# ---------------------------------------------------------------------------

DEFAULT_MIN_BYTES = 20_000  # a real slide is much bigger than an icon or a logo
MIN_SLIDES_IN_FAMILY = 2
SMALL_MEMBER_RATIO = 0.15  # drop members < 15% of their family's median size
SMALL_AREA_RATIO = 0.30  # drop members < 30% of their family's median pixel area
CLOSE_COUNT_RATIO = 0.75  # families within 25% of the top count compete on size
FETCH_WORKERS = 6
FETCH_RETRIES = 3
FETCH_TIMEOUT = 30

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".avif"}
PPTX_NATIVE = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif"}

# Anything whose URL says "this is chrome, not content".
DECORATION_RE = re.compile(
    r"thumb|thumbnail|icon|favicon|logo|avatar|sprite|badge|emoji|placeholder"
    r"|spinner|loader|watermark|pixel|beacon|tracking|banner|profile[-_]?pic",
    re.I,
)

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
HEX_RE = re.compile(r"^[0-9a-f]{8,}$", re.I)
DIGITS_RE = re.compile(r"^\d+$")

HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailer", "transfer-encoding", "upgrade", "host", "content-length",
    "accept-encoding",
}


# ---------------------------------------------------------------------------
# Binary sniffing
# ---------------------------------------------------------------------------

def sniff_format(data: bytes) -> str | None:
    """Identify an image by its magic bytes. Returns an extension without the dot."""
    if len(data) < 12:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "gif"
    if data.startswith(b"BM"):
        return "bmp"
    if data.startswith(b"II*\x00") or data.startswith(b"MM\x00*"):
        return "tiff"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and b"avif" in data[8:24]:
        return "avif"
    if data[4:8] == b"ftyp" and b"heic" in data[8:24]:
        return "heic"
    return None


def decode_body(content: dict) -> bytes | None:
    """
    Pull raw bytes out of a HAR response body.

    HAR exporters disagree about binary payloads: Chrome sets encoding="base64",
    some tools base64 the text without saying so, and others store the bytes as a
    latin-1 string. Try each and keep whichever produces a recognisable image.
    """
    text = content.get("text")
    if not text:
        return None
    declared_b64 = content.get("encoding") == "base64"

    candidates: list[bytes] = []
    if declared_b64:
        try:
            candidates.append(base64.b64decode(text))
        except (binascii.Error, ValueError):
            pass
    else:
        try:
            candidates.append(text.encode("latin-1"))
        except UnicodeEncodeError:
            pass
        try:
            candidates.append(base64.b64decode(text, validate=True))
        except (binascii.Error, ValueError):
            pass

    for data in candidates:
        if sniff_format(data):
            return data
    # An exotic format Chrome explicitly base64'd is still worth keeping.
    if declared_b64 and candidates:
        return candidates[0]
    return None


# ---------------------------------------------------------------------------
# HAR records
# ---------------------------------------------------------------------------

@dataclass
class ImageRecord:
    url: str
    host: str
    path: str
    query: str
    index: int
    mime: str
    data: bytes | None
    declared_size: int
    req_headers: list[tuple[str, str]] = field(default_factory=list)
    width: int | None = None
    height: int | None = None
    source: str = "har"
    name: str | None = None

    @property
    def key(self) -> str:
        """Identity of the underlying image, ignoring cache-busting query strings."""
        return f"{self.host}{self.path}"

    @property
    def size(self) -> int:
        return len(self.data) if self.data else self.declared_size

    @property
    def stem(self) -> str:
        return self.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]

    @property
    def ext(self) -> str:
        base = self.path.rsplit("/", 1)[-1]
        return base.rsplit(".", 1)[-1].lower() if "." in base else ""

    @property
    def area(self) -> int | None:
        if self.width and self.height:
            return self.width * self.height
        return None


def load_har(har_path: Path) -> dict:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            with har_path.open("r", encoding=encoding) as f:
                return json.load(f)
        except UnicodeDecodeError:
            continue
        except json.JSONDecodeError as exc:
            raise SystemExit(f"{har_path.name} is not valid JSON ({exc}).")
    raise SystemExit(f"Could not read {har_path.name} as text.")


def header_value(headers: list[dict], name: str) -> str:
    name = name.lower()
    for h in headers:
        if h.get("name", "").lower() == name:
            return h.get("value", "")
    return ""


def collect_images(har: dict) -> list[ImageRecord]:
    """Every response in the capture that is a raster image, in request order."""
    records: list[ImageRecord] = []
    entries = har.get("log", {}).get("entries", [])

    for index, entry in enumerate(entries):
        request = entry.get("request") or {}
        response = entry.get("response") or {}
        url = request.get("url", "")
        if not url:
            continue

        status = response.get("status", 0)
        if status >= 400 or status == 0:
            continue

        content = response.get("content") or {}
        mime = (content.get("mimeType") or "").split(";")[0].strip().lower()
        if not mime:
            mime = (
                header_value(response.get("headers") or [], "content-type")
                .split(";")[0].strip().lower()
            )

        parsed = urlparse(url)
        ext = Path(parsed.path).suffix.lower()
        data = decode_body(content)

        is_image = (
            mime.startswith("image/")
            or ext in IMAGE_EXTS
            or (data is not None and sniff_format(data) is not None)
        )
        if not is_image:
            continue
        # Vector assets are UI chrome on every deck site we have seen.
        if mime == "image/svg+xml" or ext == ".svg":
            continue

        declared = content.get("size") or 0
        if declared <= 0:
            declared = response.get("bodySize") or 0
        if declared <= 0:
            declared = response.get("_transferSize") or 0

        records.append(
            ImageRecord(
                url=url,
                host=parsed.netloc,
                path=parsed.path,
                query=parsed.query,
                index=index,
                mime=mime or "image/unknown",
                data=data,
                declared_size=max(declared, 0),
                req_headers=[
                    (h.get("name", ""), h.get("value", ""))
                    for h in (request.get("headers") or [])
                ],
            )
        )

    return records


def dedupe(records: list[ImageRecord]) -> list[ImageRecord]:
    """One record per image, keeping the largest copy and the earliest position."""
    best: dict[str, ImageRecord] = {}
    for rec in records:
        existing = best.get(rec.key)
        if existing is None:
            best[rec.key] = rec
            continue
        if rec.size > existing.size:
            rec.index = min(rec.index, existing.index)
            best[rec.key] = rec
    return sorted(best.values(), key=lambda r: r.index)


# ---------------------------------------------------------------------------
# Family clustering
# ---------------------------------------------------------------------------

def normalize_segment(segment: str) -> str:
    stem, dot, ext = segment.rpartition(".")
    if not dot:
        stem, ext = segment, ""

    if UUID_RE.match(stem) or HEX_RE.match(stem):
        stem = "{id}"
    elif DIGITS_RE.match(stem):
        stem = "{n}"
    elif any(ch.isdigit() for ch in stem):
        stem = re.sub(r"\d+", "#", stem)

    if ext and f".{ext.lower()}" in IMAGE_EXTS:
        # Merge decks that mix jpeg and png.
        return f"{stem}.*"
    return f"{stem}.{ext}" if ext else stem


def family_key(rec: ImageRecord) -> str:
    segments = [normalize_segment(s) for s in rec.path.split("/") if s]
    param_names = sorted({p.split("=", 1)[0] for p in rec.query.split("&") if p})
    return f"{rec.host}/{'/'.join(segments)}?{','.join(param_names)}"


@dataclass
class Family:
    key: str
    members: list[ImageRecord]

    @property
    def count(self) -> int:
        return len(self.members)

    @property
    def median_size(self) -> float:
        return median([m.size for m in self.members]) if self.members else 0

    @property
    def decorative(self) -> bool:
        return bool(DECORATION_RE.search(self.key))

    @property
    def first_index(self) -> int:
        return min(m.index for m in self.members)


def build_families(records: list[ImageRecord]) -> list[Family]:
    grouped: dict[str, list[ImageRecord]] = {}
    for rec in records:
        grouped.setdefault(family_key(rec), []).append(rec)
    return [Family(key=k, members=v) for k, v in grouped.items()]


def prune_family(family: Family) -> tuple[Family, int]:
    """
    Remove thumbnails that share a URL shape with their full-size originals.

    Sites that put the render width in the path (/slides/200/x.jpg vs
    /slides/1920/x.jpg) land both sizes in one family; size and pixel area
    separate them.
    """
    if family.count < 4:
        return family, 0

    kept = list(family.members)

    size_floor = median([m.size for m in kept]) * SMALL_MEMBER_RATIO
    kept = [m for m in kept if m.size >= size_floor]

    areas = [m.area for m in kept if m.area]
    if len(areas) >= max(3, len(kept) // 2):
        area_floor = median(areas) * SMALL_AREA_RATIO
        kept = [m for m in kept if m.area is None or m.area >= area_floor]

    dropped = family.count - len(kept)
    if not kept:
        return family, 0
    return Family(key=family.key, members=kept), dropped


def choose_family(families: list[Family], min_bytes: int) -> tuple[Family | None, str]:
    """Pick the family that looks like a deck. Returns (family, explanation)."""
    if not families:
        return None, "no raster images in the capture"

    eligible = [f for f in families if f.median_size >= min_bytes]
    note = ""
    if not eligible:
        # Small text-only decks exist; fall back to a relative floor.
        biggest = max(f.median_size for f in families)
        relaxed = max(biggest * 0.5, 1_000)
        eligible = [f for f in families if f.median_size >= relaxed]
        note = f"no images above {min_bytes:,} bytes; fell back to a relative size floor"
    if not eligible:
        return None, "every image in the capture is icon-sized"

    content = [f for f in eligible if not f.decorative]
    if content:
        pool = content
    else:
        pool = eligible
        note = "only thumbnail/icon-shaped URLs were captured"

    pool = [f for f in pool if f.count >= MIN_SLIDES_IN_FAMILY] or pool

    top_count = max(f.count for f in pool)
    # Families of comparable length are the same deck at different resolutions;
    # among those, the biggest bytes win.
    contenders = [f for f in pool if f.count >= top_count * CLOSE_COUNT_RATIO]
    best = max(contenders, key=lambda f: (f.median_size, f.count, -f.first_index))
    return best, note


# ---------------------------------------------------------------------------
# Deck manifest discovery
# ---------------------------------------------------------------------------

def unescape_paths(text: str) -> str:
    """
    Undo the slash escaping JSON and JS bundles apply to URLs.

    A manifest stores "/a/b/c.jpeg" as "\\/a\\/b\\/c.jpeg", so a literal search for
    the request path finds nothing until the escapes are flattened.
    """
    if "\\/" in text:
        text = text.replace("\\/", "/")
    if "\\u002" in text or "\\U002" in text:
        text = re.sub(r"\\[uU]002[fF]", "/", text)
    return text


def iter_text_bodies(har: dict):
    for entry in har.get("log", {}).get("entries", []):
        content = (entry.get("response") or {}).get("content") or {}
        text = content.get("text")
        if not text or content.get("encoding") == "base64":
            continue
        mime = (content.get("mimeType") or "").lower()
        if mime.startswith("image/") or mime.startswith("font/"):
            continue
        yield (entry.get("request") or {}).get("url", ""), unescape_paths(text)


def longest_matching_suffix(path: str, text: str) -> str | None:
    """
    Longest trailing part of `path` that literally occurs in `text`.

    A manifest usually stores slide URLs relative to some API root, so only the
    tail of the request path appears in it. The part that matches tells us how
    much of the real path the manifest omits.
    """
    segments = [s for s in path.split("/") if s]
    for start in range(len(segments)):
        candidate = "/" + "/".join(segments[start:])
        if candidate in text:
            return candidate
    return None


@dataclass
class Manifest:
    url: str
    paths: list[str]  # deck-ordered, in the manifest's own path form
    prefix: str  # what to prepend to reach the real request path
    coverage: int


def find_manifest(har: dict, family: Family) -> Manifest | None:
    """
    Find a response that lists the deck's slides, and read the running order from it.

    Presentation sites hand the player a JSON manifest of every slide before the
    first one is drawn. Using it means the deck order survives the user clicking
    around, and slides that were never viewed still get listed.
    """
    if not family.members:
        return None

    sample = family.members[0]
    observed_exts = {m.ext for m in family.members if m.ext}
    best: Manifest | None = None

    for url, text in iter_text_bodies(har):
        hits = sum(1 for m in family.members if m.stem and m.stem in text)
        if hits < max(2, len(family.members) * 0.5):
            continue
        if best and hits <= best.coverage:
            continue

        suffix = longest_matching_suffix(sample.path, text)
        if not suffix:
            continue
        prefix = sample.path[: len(sample.path) - len(suffix)]
        directory = suffix.rsplit("/", 1)[0]
        if not directory:
            continue

        exts = observed_exts or {"jpg", "jpeg", "png", "webp"}
        pattern = re.compile(
            re.escape(directory) + r"/[A-Za-z0-9._~-]+\.(?:" + "|".join(sorted(exts)) + r")",
            re.I,
        )
        seen: dict[str, None] = {}
        for match in pattern.finditer(text):
            seen.setdefault(match.group(0), None)
        paths = list(seen)
        if len(paths) < hits:
            continue

        # A directory can hold several renditions of the same deck (jpeg and png
        # side by side); keep whichever extension the player actually requested.
        by_ext: dict[str, list[str]] = {}
        for p in paths:
            by_ext.setdefault(p.rsplit(".", 1)[-1].lower(), []).append(p)
        if len(by_ext) > 1:
            captured = {m.ext for m in family.members}
            ranked = sorted(
                by_ext.items(),
                key=lambda kv: (kv[0] in captured, len(kv[1])),
                reverse=True,
            )
            paths = [p for p in paths if p in set(ranked[0][1])]

        best = Manifest(url=url, paths=paths, prefix=prefix, coverage=hits)

    return best


def apply_manifest(
    family: Family, manifest: Manifest, host: str, scheme: str
) -> list[ImageRecord]:
    """Order the captured slides by the manifest, filling gaps with placeholders."""
    captured = {m.path: m for m in family.members}
    template = family.members[0]
    ordered: list[ImageRecord] = []

    for position, rel in enumerate(manifest.paths, start=1):
        path = manifest.prefix + rel
        rec = captured.pop(path, None)
        if rec is None:
            rec = ImageRecord(
                url=urlunparse((scheme, host, path, "", template.query, "")),
                host=host,
                path=path,
                query=template.query,
                index=10_000 + position,
                mime=template.mime,
                data=None,
                declared_size=0,
                req_headers=list(template.req_headers),
                source="manifest",
            )
        rec.name = f"Slide {position}"
        ordered.append(rec)

    # Anything captured but absent from the manifest still belongs in the deck.
    for leftover in sorted(captured.values(), key=lambda r: r.index):
        leftover.name = f"Slide {len(ordered) + 1} (not in manifest)"
        ordered.append(leftover)

    return ordered


# ---------------------------------------------------------------------------
# Re-downloading bodies the HAR did not keep
# ---------------------------------------------------------------------------

def har_cookies(har: dict, host: str) -> str:
    """Rebuild a Cookie header from whatever the capture preserved."""
    jar: dict[str, str] = {}
    for entry in har.get("log", {}).get("entries", []):
        request = entry.get("request") or {}
        if urlparse(request.get("url", "")).netloc != host:
            continue
        raw = header_value(request.get("headers") or [], "cookie")
        for part in raw.split(";"):
            if "=" in part:
                name, _, value = part.strip().partition("=")
                jar[name] = value
        for cookie in request.get("cookies") or []:
            if cookie.get("name"):
                jar[cookie["name"]] = cookie.get("value", "")
    return "; ".join(f"{k}={v}" for k, v in jar.items())


def cookie_jar(cookie: str) -> dict[str, str]:
    jar = {}
    for part in cookie.split(";"):
        if "=" in part:
            name, _, value = part.strip().partition("=")
            jar[name] = value
    return jar


def primary_host(har: dict) -> str:
    """The host the capture was recorded on."""
    for page in har.get("log", {}).get("pages", []):
        host = urlparse(page.get("title", "")).netloc
        if host:
            return host
    counts: dict[str, int] = {}
    for entry in har.get("log", {}).get("entries", []):
        host = urlparse((entry.get("request") or {}).get("url", "")).netloc
        if host:
            counts[host] = counts.get(host, 0) + 1
    return max(counts, key=counts.get) if counts else ""


def any_user_agent(har: dict) -> str:
    for entry in har.get("log", {}).get("entries", []):
        agent = header_value((entry.get("request") or {}).get("headers") or [], "user-agent")
        if agent:
            return agent
    return "Mozilla/5.0"


def page_urls(har: dict):
    """Every URL the capture knows about, including the pages it was recorded on."""
    for page in har.get("log", {}).get("pages", []):
        yield page.get("title", "")
    for entry in har.get("log", {}).get("entries", []):
        request = entry.get("request") or {}
        yield request.get("url", "")
        yield header_value(request.get("headers") or [], "referer")


# ---------------------------------------------------------------------------
# Site adapters
#
# A capture can contain no slide requests at all - filtering the Network panel
# to "Img" does it, because players that fetch() their slides file them under
# Fetch/XHR instead. When the generic path finds nothing, a site adapter can
# still rebuild the deck from the site's own API using the captured cookies.
# ---------------------------------------------------------------------------

DEAL_ROADSHOW_URL_RE = re.compile(r"(https?)://([^/]*finsight\.com)/e/([^/?#]+)", re.I)


def recover_deal_roadshow(har: dict, cookie: str) -> list[ImageRecord] | None:
    """Ask Deal Roadshow for the slide list of the deck this capture was taken on."""
    scheme = host = entry_code = None
    for candidate in page_urls(har):
        match = DEAL_ROADSHOW_URL_RE.match(candidate or "")
        if match:
            scheme, host, entry_code = match.group(1), match.group(2), match.group(3)
            break
    if not host:
        return None

    jar = cookie_jar(cookie)
    if not jar.get("ssid"):
        return None

    agent = any_user_agent(har)
    referer = f"{scheme}://{host}/e/{entry_code}"
    method = "roadshow.get_presentable_by_entry_code"
    body = json.dumps({
        "jsonrpc": "2.0",
        "method": method,
        "params": {
            "headers": {
                "ssid": jar.get("ssid"),
                "viewerId": jar.get("viewerId"),
                "userAgent": agent,
                "fingerprint": jar.get("fingerprint"),
            },
            "payload": {"entryCode": entry_code},
        },
        "id": "00000000-0000-4000-8000-000000000000",
    }).encode()

    request = urllib.request.Request(
        f"{scheme}://{host}/proxy/api/rpc",
        data=body,
        headers={
            "content-type": "application/json",
            "accept": "*/*",
            "accept-encoding": "identity",
            "cookie": cookie,
            "origin": f"{scheme}://{host}",
            "referer": referer,
            "user-agent": agent,
            "x-jsonrpc-method": method,
        },
    )

    print(f"  Asking {host} for the slide list of '{entry_code}'...")
    try:
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as resp:
            payload = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        print(f"  The site refused the request (HTTP {exc.code}).")
        return None
    except Exception as exc:  # noqa: BLE001 - any failure just means no recovery
        print(f"  Could not reach the site: {exc}")
        return None

    if "error" in payload:
        print(f"  The site returned an error: {json.dumps(payload['error'])[:200]}")
        return None

    deck = (payload.get("result") or {}).get("payload") or {}
    slides = ((deck.get("presentation") or {}).get("slideShow")) or []
    if not slides:
        print("  The site did not list any slides for this deck.")
        return None

    name = deck.get("name") or entry_code
    print(f"  '{name}' has {len(slides)} slides.")

    api_root = f"{scheme}://{host}/proxy/api/files"
    records: list[ImageRecord] = []
    for position, slide in enumerate(slides, start=1):
        urls = slide.get("urls") or {}
        rel = urls.get("jpeg") or urls.get("png") or urls.get("webp")
        if not rel:
            continue
        parsed = urlparse(api_root + rel)
        records.append(ImageRecord(
            url=api_root + rel,
            host=parsed.netloc,
            path=parsed.path,
            query="",
            index=position,
            mime="image/jpeg",
            data=None,
            declared_size=0,
            req_headers=[("referer", f"{referer}/1"), ("user-agent", agent)],
            source="site",
            name=f"Slide {position}",
        ))
    return records or None


SITE_ADAPTERS = [("Deal Roadshow", recover_deal_roadshow)]


def recover_from_site(har: dict, cookie: str) -> list[ImageRecord] | None:
    if not cookie:
        return None
    for name, adapter in SITE_ADAPTERS:
        try:
            records = adapter(har, cookie)
        except Exception as exc:  # noqa: BLE001 - an adapter must never be fatal
            print(f"  ({name} recovery failed: {exc})")
            continue
        if records:
            return records
    return None


def build_request(rec: ImageRecord, cookie: str) -> urllib.request.Request:
    headers = {}
    for name, value in rec.req_headers:
        if name.startswith(":") or name.lower() in HOP_BY_HOP:
            continue
        headers[name] = value
    headers.setdefault("accept", "image/avif,image/webp,image/*,*/*;q=0.8")
    headers["accept-encoding"] = "identity"
    if cookie:
        headers["cookie"] = cookie
    return urllib.request.Request(rec.url, headers=headers)


def fetch_one(rec: ImageRecord, cookie: str) -> tuple[ImageRecord, str | None]:
    last_error = "unknown error"
    for attempt in range(FETCH_RETRIES):
        try:
            with urllib.request.urlopen(build_request(rec, cookie), timeout=FETCH_TIMEOUT) as resp:
                body = resp.read()
                encoding = (resp.headers.get("content-encoding") or "").lower()
                if encoding == "gzip":
                    body = gzip.decompress(body)
                elif encoding == "deflate":
                    body = zlib.decompress(body)
            if sniff_format(body):
                rec.data = body
                rec.source = "refetch"
                return rec, None
            last_error = f"server returned {len(body)} bytes that are not an image"
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}"
            if exc.code in (401, 403, 404, 410):
                break  # auth or gone: retrying will not help
        except Exception as exc:  # noqa: BLE001 - report whatever the network did
            last_error = str(exc)
        time.sleep(2**attempt)
    return rec, last_error


def refetch_missing(records: list[ImageRecord], cookie: str) -> tuple[int, dict[str, int]]:
    missing = [r for r in records if r.data is None]
    if not missing:
        return 0, {}

    print(f"  {len(missing)} slide(s) have no data in the HAR; trying to download them...")
    errors: dict[str, int] = {}
    recovered = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=FETCH_WORKERS) as pool:
        for rec, error in pool.map(lambda r: fetch_one(r, cookie), missing):
            if error is None:
                recovered += 1
            else:
                errors[error] = errors.get(error, 0) + 1
    return recovered, errors


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def measure(records: list[ImageRecord]) -> None:
    try:
        from PIL import Image
    except ImportError:
        return
    import io

    for rec in records:
        if rec.data is None or rec.width:
            continue
        try:
            with Image.open(io.BytesIO(rec.data)) as im:
                rec.width, rec.height = im.size
        except Exception:  # noqa: BLE001 - undecodable images are dropped later
            pass


def save_images(records: list[ImageRecord], out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for position, rec in enumerate(records, start=1):
        if rec.data is None:
            continue
        ext = sniff_format(rec.data) or rec.ext or "jpg"
        out_path = out_dir / f"slide_{position:02d}.{ext}"
        out_path.write_bytes(rec.data)
        paths.append(out_path)
    return paths


def write_url_list(records: list[ImageRecord], out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    listing = out_dir / "slide_urls.txt"
    lines = []
    for position, rec in enumerate(records, start=1):
        state = "ok" if rec.data else "MISSING"
        lines.append(f"{position:3d}  {state:8s}  {rec.url}")
    listing.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return listing


def to_pptx_compatible(img_path: Path) -> Path | None:
    if img_path.suffix.lower() in PPTX_NATIVE:
        return img_path
    try:
        from PIL import Image

        png_path = img_path.with_suffix(".png")
        with Image.open(img_path) as im:
            im.convert("RGB").save(png_path, "PNG")
        return png_path
    except Exception as exc:  # noqa: BLE001 - skip formats Pillow cannot read
        print(f"  (could not convert {img_path.name} for PowerPoint: {exc})")
        return None


def build_pptx(image_paths: list[Path], pptx_path: Path) -> None:
    from PIL import Image
    from pptx import Presentation
    from pptx.util import Emu

    converted = [p for p in (to_pptx_compatible(p) for p in image_paths) if p]
    if not converted:
        raise SystemExit("No PowerPoint-compatible images to place.")

    sizes = []
    for path in converted:
        with Image.open(path) as im:
            sizes.append(im.size)

    # Size the deck to the shape most slides share, then letterbox the odd ones.
    deck_aspect = median([h / w for w, h in sizes])
    slide_width = Emu(12192000)
    slide_height = Emu(int(slide_width * deck_aspect))

    prs = Presentation()
    prs.slide_width = slide_width
    prs.slide_height = slide_height
    blank_layout = prs.slide_layouts[6]

    for path, (px_w, px_h) in zip(converted, sizes):
        slide = prs.slides.add_slide(blank_layout)
        scale = min(slide_width / px_w, slide_height / px_h)
        width, height = int(px_w * scale), int(px_h * scale)
        left, top = int((slide_width - width) / 2), int((slide_height - height) / 2)
        slide.shapes.add_picture(str(path), left, top, width=width, height=height)

    prs.save(str(pptx_path))


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def describe_families(families: list[Family], chosen: Family | None) -> None:
    print("\n  Image groups found in this capture:")
    for family in sorted(families, key=lambda f: (-f.count, -f.median_size)):
        marker = "->" if chosen and family.key == chosen.key else "  "
        tag = " [thumbnail/icon shaped]" if family.decorative else ""
        print(
            f"  {marker} {family.count:4d} x {int(family.median_size):>9,} B median"
            f"  {family.key}{tag}"
        )


def explain_empty_capture(har: dict, har_path: Path) -> None:
    """
    Diagnose a capture that holds no slides at all.

    The usual cause is a filter left on in the Network panel: Chrome exports only
    what the filter shows, and presentation players request their slides with
    fetch(), so the "Img" filter hides every one of them.
    """
    entries = har.get("log", {}).get("entries", [])
    kinds = {e.get("_resourceType") for e in entries if e.get("_resourceType")}

    print(f"  The capture holds {len(entries)} request(s)"
          + (f" of type: {', '.join(sorted(kinds))}." if kinds else "."))
    print()
    if not kinds & {"fetch", "xhr"}:
        print("  It contains no Fetch/XHR requests, which is where the slides live.")
        print("  Presentation players load slides with JavaScript, so Chrome files")
        print('  them under "Fetch/XHR" - the "Img" filter hides every one of them.')
        print()
        print("  Chrome exports only what the Network panel is currently showing, so")
        print("  a filter left on is almost always the reason a capture comes back empty.")
    else:
        print("  No group of images in it looks like a deck.")
    print()
    print("  Re-capture with no filter:")
    print("    1. Open the presentation, then DevTools (F12) -> Network.")
    print('    2. Clear the filter box and select "All" - not "Img", not "Fetch/XHR".')
    print('    3. Tick "Preserve log", then reload the page and click through the deck.')
    print("    4. Right-click any request -> Export HAR ->")
    print('       "Save all as HAR (with sensitive data)".')
    print(f"    5. python har_to_pptx.py \"{har_path.name}\"")


def explain_missing_data(
    har: dict, records: list[ImageRecord], listing: Path, har_path: Path, tried_network: bool
) -> None:
    host = records[0].host if records else ""
    sanitized = not har_cookies(har, host)

    print()
    print(f"  Found all {len(records)} slides, but this HAR carries none of their image data.")
    print("  Every slide request was recorded; the response bytes were not kept.")
    print("  Players that load slides with fetch() consume the body before DevTools")
    print("  can save it, so the pictures are never written into the .har.")
    if sanitized:
        print()
        print("  The capture has no cookies either, so re-downloading was not possible:")
        print('  it was exported with Chrome\'s "sanitized" option, which strips them.')
    elif tried_network:
        print()
        print("  Re-downloading was attempted with the cookies in the HAR and refused;")
        print("  the session has most likely expired.")

    print()
    print("  Fastest fix - give it a live session cookie (no re-clicking needed,")
    print(f"  the deck manifest in this HAR already lists all {len(records)} slides):")
    print("    1. Open the presentation again in Chrome so you are logged in.")
    print("    2. DevTools (F12) -> Network -> click any slide image request.")
    print('    3. Under "Request Headers", copy the entire "cookie:" value.')
    print(f'    4. python har_to_pptx.py "{har_path.name}" --cookie "<paste it here>"')
    print()
    print("  Or take a fresh capture that keeps the cookies:")
    print("    1. DevTools (F12) -> Network, tick \"Preserve log\", then load the deck.")
    print("    2. Right-click any request -> Export HAR ->")
    print('       "Save all as HAR (with sensitive data)"  <- not the sanitized option.')
    print("    3. Run this script on the new .har.")
    print()
    print(f"  The {len(records)} slide URLs, in deck order, were written to:\n    {listing}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def pick_har_file() -> Path | None:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        return None

    root = tk.Tk()
    root.withdraw()
    path = filedialog.askopenfilename(
        title="Select a HAR file",
        filetypes=[("HAR files", "*.har"), ("All files", "*.*")],
    )
    root.destroy()
    return Path(path) if path else None


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Turn a HAR capture of a slide deck into a .pptx")
    parser.add_argument("har", nargs="?", help="path to the .har file")
    parser.add_argument("-o", "--out", help="output .pptx path")
    parser.add_argument("--cookie", default="", help='Cookie header to use when re-downloading, or @file')
    parser.add_argument("--min-bytes", type=int, default=DEFAULT_MIN_BYTES,
                        help=f"smallest image treated as a slide (default {DEFAULT_MIN_BYTES})")
    parser.add_argument("--include", help="only consider image URLs matching this regex")
    parser.add_argument("--exclude", help="ignore image URLs matching this regex")
    parser.add_argument("--all", action="store_true",
                        help="keep every image above the size floor instead of one family")
    parser.add_argument("--no-fetch", action="store_true", help="never touch the network")
    parser.add_argument("--report", action="store_true", help="analyse only; write nothing")
    return parser.parse_args(argv)


def resolve_cookie(value: str) -> str:
    if value.startswith("@"):
        return Path(value[1:]).read_text(encoding="utf-8").strip()
    return value.strip()


def extract(har: dict, args: argparse.Namespace) -> tuple[list[ImageRecord], list[Family], Family | None]:
    records = dedupe(collect_images(har))

    if args.include:
        pattern = re.compile(args.include, re.I)
        records = [r for r in records if pattern.search(r.url)]
    if args.exclude:
        pattern = re.compile(args.exclude, re.I)
        records = [r for r in records if not pattern.search(r.url)]

    measure(records)
    families = build_families(records)
    if not families:
        return [], [], None

    if args.all:
        keep = [r for r in records if r.size >= args.min_bytes]
        return keep, families, None

    chosen, note = choose_family(families, args.min_bytes)
    if chosen is None:
        print(f"  ({note})")
        return [], families, None

    chosen, dropped = prune_family(chosen)
    if dropped:
        print(f"  (dropped {dropped} thumbnail-sized image(s) from the slide group)")
    if note:
        print(f"  (note: {note})")

    return list(chosen.members), families, chosen


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    interactive = False

    if args.har:
        har_path = Path(args.har)
    else:
        picked = pick_har_file()
        if not picked:
            print("No file selected.")
            return 1
        har_path = picked
        interactive = True

    def finish(code: int) -> int:
        if interactive:
            input("Press Enter to close...")
        return code

    if not har_path.exists():
        print(f"File not found: {har_path}")
        return finish(1)

    print(f"Reading: {har_path}")
    har = load_har(har_path)

    records, families, chosen = extract(har, args)
    cookie = resolve_cookie(args.cookie) or har_cookies(har, primary_host(har))

    if not records and not args.no_fetch:
        # Nothing deck-shaped was captured; the site itself may still know the deck.
        recovered = recover_from_site(har, cookie)
        if recovered:
            records, chosen = recovered, None

    if not records:
        if families:
            describe_families(families, None)
            print("\nCould not identify a slide group in this HAR.")
        else:
            print("  No slide images were captured in this HAR.")
        print()
        explain_empty_capture(har, har_path)
        if not cookie:
            print()
            print("  If you still have the presentation open, a session cookie lets")
            print("  this script pull the deck straight from the site:")
            print(f'    python har_to_pptx.py "{har_path.name}" --cookie "<paste it here>"')
        return finish(1)

    if chosen is not None:
        manifest = find_manifest(har, chosen)
        if manifest:
            scheme = urlparse(records[0].url).scheme or "https"
            records = apply_manifest(chosen, manifest, records[0].host, scheme)
            print(f"  Found a deck manifest listing {len(manifest.paths)} slides;"
                  " using it for the running order.")

    print(f"  Identified {len(records)} slides"
          f" ({sum(1 for r in records if r.data)} with image data in the HAR).")

    if args.report:
        describe_families(families, chosen)
        return finish(0)

    out_dir = har_path.parent / (har_path.stem + "_slides")

    tried_network = False
    if not args.no_fetch and any(r.data is None for r in records):
        tried_network = True
        cookie = cookie or har_cookies(har, records[0].host)
        recovered, errors = refetch_missing(records, cookie)
        if recovered:
            print(f"  Recovered {recovered} slide(s) by re-downloading.")
        for error, count in errors.items():
            print(f"  {count} download(s) failed: {error}")
        measure(records)

    if not any(r.data for r in records):
        listing = write_url_list(records, out_dir)
        describe_families(families, chosen)
        explain_missing_data(har, records, listing, har_path, tried_network)
        return finish(1)

    missing = [i for i, r in enumerate(records, start=1) if r.data is None]
    if missing:
        preview = ", ".join(str(m) for m in missing[:15])
        more = f" (+{len(missing) - 15} more)" if len(missing) > 15 else ""
        print(f"  Warning: no data for slide(s) {preview}{more}; they are left out.")

    image_paths = save_images(records, out_dir)
    listing = write_url_list(records, out_dir)
    print(f"Saved {len(image_paths)} slide images -> {out_dir}")
    print(f"Slide URL list -> {listing}")

    pptx_path = Path(args.out) if args.out else har_path.with_suffix(".pptx")
    build_pptx(image_paths, pptx_path)
    print(f"Saved PowerPoint: {pptx_path}")

    return finish(0)


if __name__ == "__main__":
    sys.exit(main())
