import http.client
import json
import threading
import unittest
from unittest import mock
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer

from urllib.parse import urlencode

from stuck_candidates.web.server import MAX_UPLOAD_BYTES, safe_filename, start_server
from tests.helpers import FIXTURES, SAMPLE


class WebServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = start_server(port=0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        conn.request(method, path, body=body, headers=headers or {})
        res = conn.getresponse()
        data = res.read()
        conn.close()
        return res.status, res.getheader("Content-Type"), data

    def test_is_threaded_and_local_only(self):
        self.assertIsInstance(self.server, ThreadingHTTPServer)
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_page_and_assets(self):
        for path, kind in [("/", "text/html"), ("/app.js", "text/javascript"), ("/app.css", "text/css")]:
            status, ctype, body = self.request("GET", path)
            self.assertEqual(status, 200, path)
            self.assertTrue(ctype.startswith(kind))
        self.assertIn(b"Load sample.csv", self.request("GET", "/")[2])
        self.assertEqual(self.request("GET", "/../rules.toml")[0], 404)

    def test_sample_endpoint_returns_the_sample(self):
        status, _, body = self.request("GET", "/api/sample")
        self.assertEqual((status, body), (200, SAMPLE.read_bytes()))

    def test_report_round_trip(self):
        status, _, body = self.request("POST", "/api/report?as_of=2026-12-01&name=sample.csv", SAMPLE.read_bytes())
        self.assertEqual(status, 200)
        r = json.loads(body)
        self.assertEqual(r["total_stuck"], 23)
        self.assertEqual(r["suggested_as_of"], "2026-12-01")
        self.assertEqual(r["file_name"], "sample.csv")
        self.assertEqual([m["manager"] for m in r["managers"]],
                         ["Dana Wu", "Mike Torres", "Unassigned (Needs Office Manager Review)"])
        self.assertIn("row 25: Offer Sent", r["managers"][1]["text"])

    def test_default_as_of_is_today_with_stale_hint(self):
        r = json.loads(self.request("POST", "/api/report", SAMPLE.read_bytes())[2])
        self.assertIn("set the as-of date to 2026-12-01", r["stale_hint"])

    def test_upload_limit(self):
        # Only the header claims 26 MB; the server must refuse without waiting for the body.
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest("POST", "/api/report")
        conn.putheader("Content-Length", str(MAX_UPLOAD_BYTES + 1024 * 1024))
        conn.endheaders()
        res = conn.getresponse()
        self.assertEqual(res.status, 413)
        self.assertIn("the limit is 25 MB", json.loads(res.read())["error"])
        conn.close()

    def test_limit_boundary(self):
        # Shrink the limit so the boundary can be tested with the real sample file.
        data = SAMPLE.read_bytes()
        with mock.patch("stuck_candidates.web.server.MAX_UPLOAD_BYTES", len(data)):
            self.assertEqual(self.request("POST", "/api/report?as_of=2026-12-01", data)[0], 200)
            self.assertEqual(self.request("POST", "/api/report?as_of=2026-12-01", data + b"\n")[0], 413)

    def test_bad_inputs_give_plain_messages(self):
        status, _, body = self.request("POST", "/api/report", (FIXTURES / "missing_column.csv").read_bytes())
        self.assertEqual(status, 422)
        self.assertIn("Hiring Manager", json.loads(body)["error"])
        status, _, body = self.request("POST", "/api/report?as_of=12/01/2026", SAMPLE.read_bytes())
        self.assertEqual(status, 400)
        status, _, body = self.request("POST", "/api/report?as_of=2026-12-01", b"")
        self.assertEqual((status, json.loads(body)["managers"]), (200, []))

    def test_download_sends_a_named_html_file(self):
        r = json.loads(self.request("POST", "/api/report?as_of=2026-12-01", SAMPLE.read_bytes())[2])
        dana = r["managers"][0]
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", "/api/download",
                     body=urlencode({"filename": "stuck-candidates-dana-wu-2026-12-01.html", "html": dana["html"]}),
                     headers={"Content-Type": "application/x-www-form-urlencoded"})
        res = conn.getresponse()
        body = res.read().decode("utf-8")
        conn.close()
        self.assertEqual(res.status, 200)
        self.assertEqual(res.getheader("Content-Disposition"),
                         'attachment; filename="stuck-candidates-dana-wu-2026-12-01.html"')
        self.assertTrue(res.getheader("Content-Type").startswith("text/html"))
        self.assertEqual(body, dana["html"])            # byte-for-byte the rendered email

    def test_download_filenames_are_always_safe_html(self):
        cases = {
            "stuck-candidates-dana-wu-2026-12-01.html": "stuck-candidates-dana-wu-2026-12-01.html",
            "report": "report.html",
            "../../etc/passwd": "etc-passwd.html",
            'a"b\r\nX-Evil: 1.htm': "a-b-X-Evil-1.html",
            "": "stuck-candidates.html",
            "José Peña.HTML": "Jos-Pe-a.html",
        }
        for given, expected in cases.items():
            with self.subTest(given):
                self.assertEqual(safe_filename(given), expected)

    def test_page_has_print_and_download_buttons(self):
        page = self.request("GET", "/")[2]
        for needle in (b"Download HTML", b"Print / Save PDF", b'name="download-frame"'):
            self.assertIn(needle, page)

    def test_rejects_other_host_names(self):
        status, _, _ = self.request("GET", "/", headers={"Host": "evil.example.com"})
        self.assertEqual(status, 403)

    def test_parallel_requests(self):
        data = SAMPLE.read_bytes()
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: self.request("POST", "/api/report?as_of=2026-12-01", data)[0], range(16)))
        self.assertEqual(results, [200] * 16)


if __name__ == "__main__":
    unittest.main()
