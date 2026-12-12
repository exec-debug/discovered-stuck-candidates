"""Local web page: standard library only, listens on this computer only (127.0.0.1)."""
from __future__ import annotations

import json
import re
import sys
import threading
import traceback
import webbrowser
from datetime import date
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from ..config import Config, load_config
from ..ingest import InputError
from ..report import build_report
from ..serialize import report_to_dict

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
STATIC = Path(__file__).with_name("static")
SAMPLE_CSV = Path(__file__).resolve().parents[2] / "data" / "sample.csv"
STATIC_FILES = {"/": ("index.html", "text/html; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                "/app.css": ("app.css", "text/css; charset=utf-8")}
ALLOWED_HOSTS = {"127.0.0.1", "localhost"}


def safe_filename(name: str) -> str:
    """Plain ASCII, no path parts, always ending in .html."""
    stem = re.sub(r"\.html?$", "", name.strip(), flags=re.I)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip(".-")[:120]
    return f"{stem or 'stuck-candidates'}.html"


def make_handler(config: Config):
    class Handler(BaseHTTPRequestHandler):
        server_version = "StuckCandidates/1.0"

        def log_message(self, fmt, *args):          # keep the console readable for the office manager
            pass

        # ---- helpers ------------------------------------------------------------------------
        def _send(self, status: int, body: bytes, content_type: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload: dict):
            self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

        def _error(self, status: int, message: str):
            self._json(status, {"error": message})

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            if host in ALLOWED_HOSTS:
                return True
            self._error(HTTPStatus.FORBIDDEN, "This page only works at http://127.0.0.1.")
            return False

        def _download(self, body: bytes):
            """Echo an already-rendered email back as a file. Content-Disposition sets the file name,
            so Chrome never falls back to a blob UUID (which happened when a blob URL was revoked
            while Chrome's "Ask where to save" dialog was still open)."""
            form = parse_qs(body.decode("utf-8", errors="replace"), max_num_fields=10)
            html = form.get("html", [""])[0]
            if not html:
                return self._error(HTTPStatus.BAD_REQUEST, "Nothing to download.")
            filename = safe_filename(form.get("filename", [""])[0])
            data = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        # ---- routes -------------------------------------------------------------------------
        def do_GET(self):
            if not self._host_ok():
                return
            path = urlparse(self.path).path
            if path in STATIC_FILES:
                name, ctype = STATIC_FILES[path]
                return self._send(HTTPStatus.OK, (STATIC / name).read_bytes(), ctype)
            if path == "/api/sample":
                if not SAMPLE_CSV.is_file():
                    return self._error(HTTPStatus.NOT_FOUND, "data/sample.csv is not in this folder.")
                return self._send(HTTPStatus.OK, SAMPLE_CSV.read_bytes(), "text/csv; charset=utf-8")
            if path == "/api/health":
                return self._json(HTTPStatus.OK, {"ok": True, "max_upload_bytes": MAX_UPLOAD_BYTES})
            self._error(HTTPStatus.NOT_FOUND, "Not found.")

        def do_POST(self):
            if not self._host_ok():
                return
            url = urlparse(self.path)
            if url.path not in ("/api/report", "/api/download"):
                return self._error(HTTPStatus.NOT_FOUND, "Not found.")
            length_header = self.headers.get("Content-Length")
            if length_header is None or not length_header.isdigit():
                return self._error(HTTPStatus.LENGTH_REQUIRED, "Upload size missing; please try again.")
            length = int(length_header)
            if length > MAX_UPLOAD_BYTES:
                self.close_connection = True              # don't read (or wait for) the oversized body
                return self._error(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    f"This file is {length / 1024 / 1024:.1f} MB; the limit is "
                    f"{MAX_UPLOAD_BYTES // 1024 // 1024} MB. A weekly export is normally well under 5 MB, so "
                    "check that this is the right file (or split it and run each part).")
            if url.path == "/api/download":
                return self._download(self.rfile.read(length))
            query = parse_qs(url.query)
            as_of_text = query.get("as_of", [""])[0]
            try:
                as_of = date.fromisoformat(as_of_text) if as_of_text else date.today()
            except ValueError:
                return self._error(HTTPStatus.BAD_REQUEST, f'"{as_of_text}" is not a date like 2026-12-01.')
            name = unquote(query.get("name", [""])[0])[:200]
            data = self.rfile.read(length)
            try:
                report = build_report(data, as_of, config, file_name=name)
                self._json(HTTPStatus.OK, report_to_dict(report))
            except InputError as exc:
                self._error(HTTPStatus.UNPROCESSABLE_ENTITY, str(exc))
            except Exception:                           # a bug: tell the user plainly, log details
                traceback.print_exc()
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR,
                            "Something went wrong building the report. The details are in the window "
                            "where the tool is running; please send them to support.")

    return Handler


def start_server(port: int = 8765, config: Config | None = None, tries: int = 10) -> ThreadingHTTPServer:
    """Bind to 127.0.0.1 on `port`, or the next free port. Port 0 = any free port (tests)."""
    handler = make_handler(config or load_config())
    last_error = None
    for candidate in ([0] if port == 0 else range(port, port + tries)):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", candidate), handler)
            server.daemon_threads = True
            return server
        except OSError as exc:
            last_error = exc
    raise OSError(f"No free port between {port} and {port + tries - 1}: {last_error}")


def serve(port: int = 8765, open_browser: bool = True, config: Config | None = None) -> int:
    server = start_server(port, config)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Stuck Candidates is running at {url}")
    print("Leave this window open while you use the page. Press Ctrl+C to stop.")
    sys.stdout.flush()
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0
