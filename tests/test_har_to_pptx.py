"""
Tests for the HAR slide extractor.

Run with:  python -m unittest discover -s tests
"""

import http.server
import io
import json
import os
import socketserver
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures  # noqa: E402
import har_to_pptx as H  # noqa: E402


def run(har_dict, tmp, name="capture", extra_args=()):
    """Write a HAR to disk and run the tool over it, returning (exit code, dir)."""
    har_path = Path(tmp) / f"{name}.har"
    har_path.write_text(json.dumps(har_dict), encoding="utf-8")
    code = H.main([str(har_path), *extra_args])
    return code, har_path


def slides_in(har_path):
    out = har_path.parent / (har_path.stem + "_slides")
    return sorted(p for p in out.glob("slide_*.*") if p.suffix != ".txt")


class TempDirCase(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.addCleanup(self._tmp.cleanup)


class TestSniffing(unittest.TestCase):
    def test_recognises_real_formats(self):
        self.assertEqual(H.sniff_format(fixtures.jpeg(40, 40, 1)), "jpg")
        self.assertEqual(H.sniff_format(fixtures.png(40, 40, 1)), "png")
        self.assertIsNone(H.sniff_format(b"<html><body>nope</body></html>"))
        self.assertIsNone(H.sniff_format(b"short"))

    def test_decodes_base64_bodies(self):
        import base64

        data = fixtures.jpeg(40, 40, 2)
        content = {"encoding": "base64", "text": base64.b64encode(data).decode()}
        self.assertEqual(H.decode_body(content), data)

    def test_decodes_latin1_bodies(self):
        """Some exporters store binary as a raw string with no encoding flag."""
        data = fixtures.png(40, 40, 3)
        content = {"text": data.decode("latin-1")}
        self.assertEqual(H.decode_body(content), data)

    def test_decodes_undeclared_base64(self):
        import base64

        data = fixtures.jpeg(40, 40, 4)
        content = {"text": base64.b64encode(data).decode()}
        self.assertEqual(H.decode_body(content), data)

    def test_empty_body_is_none(self):
        self.assertIsNone(H.decode_body({"text": "", "size": 0}))
        self.assertIsNone(H.decode_body({}))


class TestGrouping(unittest.TestCase):
    def test_ids_and_numbers_are_normalised(self):
        self.assertEqual(H.normalize_segment("a1b2c3d4-1111-2222-3333-444444444444.jpeg"), "{id}.*")
        self.assertEqual(H.normalize_segment("deadbeefcafe1234"), "{id}")
        self.assertEqual(H.normalize_segment("1920"), "{n}")
        self.assertEqual(H.normalize_segment("slide12.png"), "slide#.*")

    def test_jpeg_and_png_share_a_family(self):
        a = H.ImageRecord("https://x/s/aaaaaaaa-1111-2222-3333-444444444444.jpeg",
                          "x", "/s/aaaaaaaa-1111-2222-3333-444444444444.jpeg", "", 0,
                          "image/jpeg", None, 0)
        b = H.ImageRecord("https://x/s/bbbbbbbb-1111-2222-3333-444444444444.png",
                          "x", "/s/bbbbbbbb-1111-2222-3333-444444444444.png", "", 1,
                          "image/png", None, 0)
        self.assertEqual(H.family_key(a), H.family_key(b))

    def test_thumb_query_splits_families(self):
        full = H.ImageRecord("https://x/slide/1/image/?a=1", "x", "/slide/1/image/", "a=1",
                             0, "image/jpeg", None, 0)
        thumb = H.ImageRecord("https://x/slide/1/image/?thumb=true&a=1", "x", "/slide/1/image/",
                              "thumb=true&a=1", 1, "image/jpeg", None, 0)
        self.assertNotEqual(H.family_key(full), H.family_key(thumb))
        self.assertTrue(H.DECORATION_RE.search(H.family_key(thumb)))


class TestNetRoadshowShape(TempDirCase):
    """Thumbnails preloaded in deck order, full images on view, UI icons alongside."""

    def test_picks_full_slides_and_ignores_chrome(self):
        har, ids = fixtures.netroadshow_har(n_slides=10)
        code, har_path = run(har, self.tmp)
        self.assertEqual(code, 0)
        self.assertEqual(len(slides_in(har_path)), 10)

    def test_slides_are_full_size_not_thumbnails(self):
        from PIL import Image

        har, ids = fixtures.netroadshow_har(n_slides=6)
        _, har_path = run(har, self.tmp)
        for path in slides_in(har_path):
            with Image.open(path) as im:
                self.assertEqual(im.size, (1920, 1080))

    def test_order_follows_the_deck(self):
        import hashlib

        har, ids = fixtures.netroadshow_har(n_slides=10)
        _, har_path = run(har, self.tmp)
        got = [hashlib.md5(p.read_bytes()).hexdigest() for p in slides_in(har_path)]
        want = [hashlib.md5(fixtures.jpeg(1920, 1080, i)).hexdigest() for i in range(10)]
        self.assertEqual(got, want)

    def test_pptx_is_written(self):
        from pptx import Presentation

        har, ids = fixtures.netroadshow_har(n_slides=5)
        _, har_path = run(har, self.tmp)
        pptx_path = har_path.with_suffix(".pptx")
        self.assertTrue(pptx_path.exists())
        prs = Presentation(str(pptx_path))
        self.assertEqual(len(prs.slides), 5)
        # 16:9 source images give a 16:9 deck.
        self.assertAlmostEqual(prs.slide_width / prs.slide_height, 16 / 9, places=2)


class TestDealRoadshowShape(TempDirCase):
    """fetch()'d slides plus a JSON manifest; Chrome often drops the image bodies."""

    def test_manifest_sets_order_when_bodies_are_present(self):
        import hashlib

        visit = [5, 0, 3, 1, 7, 2, 6, 4]
        har, ids, root = fixtures.dealroadshow_har(
            "https://drs.test", n_slides=8, with_bodies=True, shuffle_order=visit
        )
        code, har_path = run(har, self.tmp, extra_args=["--no-fetch"])
        self.assertEqual(code, 0)
        got = [hashlib.md5(p.read_bytes()).hexdigest() for p in slides_in(har_path)]
        want = [hashlib.md5(fixtures.jpeg(1920, 1080, i)).hexdigest() for i in range(8)]
        self.assertEqual(got, want, "manifest order should beat click order")
        self.assertNotEqual(got, [want[i] for i in visit])

    def test_svg_chrome_is_ignored(self):
        har, ids, root = fixtures.dealroadshow_har("https://drs.test", n_slides=4, with_bodies=True)
        _, har_path = run(har, self.tmp, extra_args=["--no-fetch"])
        self.assertEqual(len(slides_in(har_path)), 4)

    def test_bodyless_capture_reports_every_slide(self):
        har, ids, root = fixtures.dealroadshow_har("https://drs.test", n_slides=8, with_bodies=False)
        records, families, chosen = H.extract(
            har, H.parse_args(["x.har"])
        )
        self.assertEqual(len(records), 8, "slides must be recognised from headers alone")
        self.assertTrue(all(r.data is None for r in records))

    def test_bodyless_capture_fails_loudly_and_writes_urls(self):
        har, ids, root = fixtures.dealroadshow_har("https://drs.test", n_slides=8, with_bodies=False)
        code, har_path = run(har, self.tmp, extra_args=["--no-fetch"])
        self.assertEqual(code, 1)
        listing = har_path.parent / (har_path.stem + "_slides") / "slide_urls.txt"
        self.assertTrue(listing.exists())
        lines = listing.read_text().strip().splitlines()
        self.assertEqual(len(lines), 8)
        self.assertTrue(all("MISSING" in line for line in lines))
        self.assertFalse(har_path.with_suffix(".pptx").exists())


class TestRefetch(TempDirCase):
    """A capture with no bodies is still recoverable if the session cookie is supplied."""

    COOKIE = "sid=secret123"

    def setUp(self):
        super().setUp()
        self.n = 6
        self.ids = [f"{i:08x}-aaaa-bbbb-cccc-dddddddddddd" for i in range(1, self.n + 1)]
        self.root = "/proxy/api/files/deal-0001/pres-0002/slideshow/dealroadshow"
        bodies = {self.ids[i]: fixtures.jpeg(1600, 900, i) for i in range(self.n)}
        cookie = self.COOKIE
        root = self.root

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                path = self.path.split("?")[0]
                if not path.startswith(root):
                    self.send_error(404)
                    return
                if self.headers.get("cookie") != cookie:
                    self.send_response(403)
                    self.end_headers()
                    return
                stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
                body = bodies.get(stem)
                if not body:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("content-type", "image/jpeg")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        # Keep the loopback server away from any ambient proxy configuration.
        self._old_proxies = {k: os.environ.get(k) for k in ("http_proxy", "HTTP_PROXY")}
        for key in self._old_proxies:
            os.environ.pop(key, None)
        os.environ["no_proxy"] = "127.0.0.1,localhost"

        def restore():
            for key, value in self._old_proxies.items():
                if value is not None:
                    os.environ[key] = value

        self.addCleanup(restore)

    def _har(self, shuffle=None):
        har, ids, root = fixtures.dealroadshow_har(
            self.base, n_slides=self.n, with_bodies=False, shuffle_order=shuffle
        )
        return har

    def test_cookie_recovers_every_slide(self):
        import hashlib

        code, har_path = run(self._har(), self.tmp, extra_args=["--cookie", self.COOKIE])
        self.assertEqual(code, 0)
        got = [hashlib.md5(p.read_bytes()).hexdigest() for p in slides_in(har_path)]
        want = [hashlib.md5(fixtures.jpeg(1600, 900, i)).hexdigest() for i in range(self.n)]
        self.assertEqual(got, want)
        self.assertTrue(har_path.with_suffix(".pptx").exists())

    def test_without_cookie_it_fails_rather_than_writing_junk(self):
        code, har_path = run(self._har(), self.tmp)
        self.assertEqual(code, 1)
        self.assertEqual(slides_in(har_path), [])

    def test_slides_never_clicked_are_still_recovered(self):
        """The manifest lists all slides, so unvisited ones can be downloaded too."""
        har = self._har(shuffle=[0, 1])  # only two slides were ever viewed
        code, har_path = run(har, self.tmp, extra_args=["--cookie", self.COOKIE])
        self.assertEqual(code, 0)
        self.assertEqual(len(slides_in(har_path)), self.n)


class TestMergedThumbnailFamily(TempDirCase):
    """Sites that put the render width in the path put both sizes in one family."""

    def _har(self, thumb_size):
        entries = []
        ids = [f"{i:08x}-1111-2222-3333-444444444444" for i in range(1, 9)]
        for i, sid in enumerate(ids):
            entries.append(fixtures.entry(
                f"https://example.com/img/{thumb_size[0]}/{sid}.jpg", "image/jpeg",
                fixtures.jpeg(*thumb_size, i)))
        for i, sid in enumerate(ids):
            entries.append(fixtures.entry(
                f"https://example.com/img/1920/{sid}.jpg", "image/jpeg",
                fixtures.jpeg(1920, 1080, i)))
        return fixtures.har(entries)

    def test_tiny_thumbnails_are_pruned(self):
        from PIL import Image

        _, har_path = run(self._har((160, 90)), self.tmp)
        paths = slides_in(har_path)
        self.assertEqual(len(paths), 8)
        for path in paths:
            with Image.open(path) as im:
                self.assertEqual(im.size, (1920, 1080))

    def test_midsized_thumbnails_are_pruned_by_pixel_area(self):
        from PIL import Image

        _, har_path = run(self._har((480, 270)), self.tmp)
        paths = slides_in(har_path)
        self.assertEqual(len(paths), 8)
        for path in paths:
            with Image.open(path) as im:
                self.assertEqual(im.size, (1920, 1080))


class TestFilters(TempDirCase):
    def test_exclude_drops_matching_urls(self):
        har, ids = fixtures.netroadshow_har(n_slides=10)
        _, har_path = run(har, self.tmp, extra_args=["--exclude", ids[0]])
        self.assertEqual(len(slides_in(har_path)), 9)

    def test_include_narrows_to_matching_urls(self):
        har, ids = fixtures.netroadshow_har(n_slides=10)
        _, har_path = run(har, self.tmp, extra_args=["--include", "|".join(ids[:4])])
        self.assertEqual(len(slides_in(har_path)), 4)

    def test_all_keeps_every_large_image(self):
        """--all skips family selection but still honours the size floor."""
        har, ids = fixtures.netroadshow_har(n_slides=10)
        _, har_path = run(har, self.tmp, extra_args=["--all", "--min-bytes", "1000"])
        # 10 full slides survive; the icons and logo are far below the floor.
        self.assertEqual(len(slides_in(har_path)), 10)

    def test_partial_capture_keeps_what_it_has(self):
        har, ids, root = fixtures.dealroadshow_har("https://drs.test", n_slides=6, with_bodies=True)
        for entry in har["log"]["entries"]:
            if ids[2] in entry["request"]["url"]:
                entry["response"]["content"] = {"mimeType": "image/jpeg", "size": 0}
                entry["response"]["_transferSize"] = 250_000
        code, har_path = run(har, self.tmp, extra_args=["--no-fetch"])
        self.assertEqual(code, 0)
        self.assertEqual(len(slides_in(har_path)), 5)
        listing = (har_path.parent / (har_path.stem + "_slides") / "slide_urls.txt").read_text()
        self.assertIn("MISSING", listing)
        self.assertEqual(len(listing.strip().splitlines()), 6, "the gap stays visible")

    def test_report_writes_nothing(self):
        har, ids = fixtures.netroadshow_har(n_slides=5)
        code, har_path = run(har, self.tmp, extra_args=["--report"])
        self.assertEqual(code, 0)
        self.assertFalse((har_path.parent / (har_path.stem + "_slides")).exists())
        self.assertFalse(har_path.with_suffix(".pptx").exists())


class TestDegenerateInput(TempDirCase):
    def test_har_with_no_images(self):
        har = fixtures.har([fixtures.entry("https://x/api", "application/json", b"{}", encoding="raw")])
        code, _ = run(har, self.tmp)
        self.assertEqual(code, 1)

    def test_har_with_only_icons(self):
        har = fixtures.har([
            fixtures.entry("https://x/favicon.png", "image/png", fixtures.png(32, 32, 1)),
            fixtures.entry("https://x/logo.png", "image/png", fixtures.png(64, 64, 2)),
        ])
        code, har_path = run(har, self.tmp)
        # Nothing here is deck-shaped; it must not silently produce a 2-slide pptx.
        self.assertEqual(code, 1)
        self.assertFalse(har_path.with_suffix(".pptx").exists())

    def test_failed_requests_are_skipped(self):
        har, ids = fixtures.netroadshow_har(n_slides=4)
        har["log"]["entries"].append(fixtures.entry(
            "https://example.com/slide/ffffffff-1111-2222-3333-444444444444/image/?a=xyz",
            "image/jpeg", None, status=403))
        _, har_path = run(har, self.tmp, extra_args=["--no-fetch"])
        self.assertEqual(len(slides_in(har_path)), 4)


class TestSiteRecovery(TempDirCase):
    """
    A capture filtered to "Img" holds no slides at all — the player fetch()es them,
    so they file under Fetch/XHR. The deck is still recoverable from the site's API
    as long as the capture kept the session cookies.
    """

    ENTRY_CODE = "DECK2026"
    COOKIE = "ssid=live-session; viewerId=v-1; fingerprint=f-1"

    def setUp(self):
        super().setUp()
        self.n = 5
        self.slide_ids = [f"{i:08x}-eeee-ffff-0000-111111111111" for i in range(1, self.n + 1)]
        self.root = "/deal-1/pres-1/slideshow/dealroadshow"
        bodies = {sid: fixtures.jpeg(1600, 900, i) for i, sid in enumerate(self.slide_ids)}
        self.rpc_calls = []
        case = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reject(self):
                self.send_response(403)
                self.end_headers()

            def do_POST(self):
                if self.path != "/proxy/api/rpc":
                    self.send_error(404)
                    return
                if self.headers.get("cookie") != case.COOKIE:
                    self._reject()
                    return
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                case.rpc_calls.append(body)
                if body["params"]["payload"]["entryCode"] != case.ENTRY_CODE:
                    payload = {"jsonrpc": "2.0", "error": {"code": -1, "message": "no such deck"}}
                else:
                    payload = {"jsonrpc": "2.0", "result": {"payload": {
                        "name": "Recovered Deck",
                        "presentation": {"slideShow": [
                            {"id": sid, "urls": {"jpeg": f"{case.root}/{sid}.jpeg"},
                             "name": f"Slide #{i}"}
                            for i, sid in enumerate(case.slide_ids, start=1)
                        ]},
                    }}}
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                path = self.path.split("?")[0]
                if not path.startswith("/proxy/api/files"):
                    self.send_error(404)
                    return
                if self.headers.get("cookie") != case.COOKIE:
                    self._reject()
                    return
                body = bodies.get(path.rsplit("/", 1)[-1].rsplit(".", 1)[0])
                if not body:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("content-type", "image/jpeg")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

        # Point the Deal Roadshow adapter at the local stand-in.
        original = H.DEAL_ROADSHOW_URL_RE
        H.DEAL_ROADSHOW_URL_RE = __import__("re").compile(
            r"(https?)://(127\.0\.0\.1:\d+)/e/([^/?#]+)"
        )
        self.addCleanup(lambda: setattr(H, "DEAL_ROADSHOW_URL_RE", original))

        self._old_proxies = {k: os.environ.get(k) for k in ("http_proxy", "HTTP_PROXY")}
        for key in self._old_proxies:
            os.environ.pop(key, None)
        os.environ["no_proxy"] = "127.0.0.1,localhost"

        def restore():
            for key, value in self._old_proxies.items():
                if value is not None:
                    os.environ[key] = value

        self.addCleanup(restore)

    def test_deck_is_rebuilt_from_the_site(self):
        import hashlib

        har = fixtures.filtered_capture_har(self.base, self.ENTRY_CODE)
        code, har_path = run(har, self.tmp)
        self.assertEqual(code, 0)
        got = [hashlib.md5(p.read_bytes()).hexdigest() for p in slides_in(har_path)]
        want = [hashlib.md5(fixtures.jpeg(1600, 900, i)).hexdigest() for i in range(self.n)]
        self.assertEqual(got, want)
        self.assertTrue(har_path.with_suffix(".pptx").exists())

    def test_entry_code_comes_from_the_captured_page(self):
        har = fixtures.filtered_capture_har(self.base, self.ENTRY_CODE)
        run(har, self.tmp)
        self.assertEqual(len(self.rpc_calls), 1)
        params = self.rpc_calls[0]["params"]
        self.assertEqual(params["payload"]["entryCode"], self.ENTRY_CODE)
        self.assertEqual(params["headers"]["ssid"], "live-session")

    def test_unknown_deck_is_reported_not_crashed(self):
        har = fixtures.filtered_capture_har(self.base, "NOT-A-DECK")
        code, har_path = run(har, self.tmp)
        self.assertEqual(code, 1)
        self.assertEqual(slides_in(har_path), [])

    def test_no_fetch_skips_site_recovery(self):
        har = fixtures.filtered_capture_har(self.base, self.ENTRY_CODE)
        code, _ = run(har, self.tmp, extra_args=["--no-fetch"])
        self.assertEqual(code, 1)
        self.assertEqual(self.rpc_calls, [])

    def test_capture_without_cookies_is_not_recoverable(self):
        har = fixtures.filtered_capture_har(self.base, self.ENTRY_CODE)
        for item in har["log"]["entries"]:
            item["request"]["headers"] = [
                h for h in item["request"]["headers"] if h["name"] != "cookie"
            ]
        code, _ = run(har, self.tmp)
        self.assertEqual(code, 1)
        self.assertEqual(self.rpc_calls, [])


class TestFilteredCaptureDiagnostic(TempDirCase):
    def test_empty_capture_names_the_filter_trap(self):
        import contextlib

        har = fixtures.filtered_capture_har("https://nowhere.invalid", "X")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code, _ = run(har, self.tmp, extra_args=["--no-fetch"])
        output = buffer.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("Fetch/XHR", output)
        self.assertIn("Img", output)

    def test_helpers_read_the_capture(self):
        har = fixtures.filtered_capture_har("https://drs.test", "ABC")
        self.assertEqual(H.primary_host(har), "drs.test")
        self.assertEqual(H.cookie_jar("a=1; b=2")["b"], "2")
        self.assertIn("https://drs.test/e/ABC", list(H.page_urls(har)))


class TestRealCapture(unittest.TestCase):
    """
    Runs against a real Deal Roadshow capture when one is available.

    Set NRS_TEST_HAR to a .har path to enable.
    """

    def setUp(self):
        path = os.environ.get("NRS_TEST_HAR")
        if not path or not Path(path).exists():
            self.skipTest("set NRS_TEST_HAR to a real capture to run this")
        self.har = H.load_har(Path(path))

    def test_finds_the_whole_deck(self):
        records, families, chosen = H.extract(self.har, H.parse_args(["x.har", "--no-fetch"]))
        self.assertTrue(records)
        manifest = H.find_manifest(self.har, chosen)
        self.assertIsNotNone(manifest, "the deck manifest should be discoverable")
        expected = int(os.environ.get("NRS_TEST_SLIDES", len(manifest.paths)))
        self.assertEqual(len(manifest.paths), expected)

    def test_no_icons_leak_into_the_deck(self):
        records, _, _ = H.extract(self.har, H.parse_args(["x.har", "--no-fetch"]))
        for record in records:
            self.assertFalse(H.DECORATION_RE.search(record.path), record.url)


if __name__ == "__main__":
    unittest.main()
