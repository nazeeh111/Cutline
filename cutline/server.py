"""Local-only studio. Never expose arbitrary source paths or FFmpeg options."""

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit

from .render import render


def byte_range(value, size):
    if not value:
        return 0, size
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
    if not m:
        raise ValueError("Unsupported byte range")
    left, right = m.groups()
    a = int(left) if left else max(0, size - int(right))
    b = min(size, int(right) + 1) if left and right else size
    if a >= b:
        raise ValueError("Unsatisfiable range")
    return a, b


def request(project, path, body=None):
    if body is None and path == "/api/project":
        return project.load()
    if body is not None:
        if path == "/api/render":
            dest = project.root / (project.path.stem + "-export.mp4")
            render(project.load(), project.root, dest)
            return {"file": dest.name}
        if path in ("/api/preview", "/api/apply") and body.get("op") in (
            "trim",
            "remove",
            "lock",
            "unlock",
            "grade",
            "correct",
            "undo",
        ):
            if type(body.get("revision")) is not int:
                raise ValueError("Missing revision")
            return project.edit(body, path == "/api/apply")
    raise ValueError("Unsupported request")


class Handler(BaseHTTPRequestHandler):
    def headers_for(self, status, mime, length):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'",
        )

    def send(self, data, mime="application/json", status=200):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        self.headers_for(status, mime, len(data))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def serve(self):
        host = f"127.0.0.1:{self.server.server_port}"
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin", "http://" + host) != "http://" + host
        ):
            return self.send({"error": "Use the local studio URL"}, status=403)
        path = urlsplit(self.path).path
        post = self.command == "POST"
        static = {
            "/": ("index.html", "text/html; charset=utf-8"),
            "/style.css": ("style.css", "text/css"),
            "/app.js": ("app.js", "text/javascript"),
        }
        if path in static and not post:
            name, mime = static[path]
            return self.send(
                (Path(__file__).parent / "static" / name).read_bytes(), mime
            )
        project = self.server.project
        if path == "/preview.mp4" and not post:
            with self.server.lock:
                movie = project.proxy()
            size = movie.stat().st_size
            try:
                a, b = byte_range(self.headers.get("Range"), size)
            except ValueError:
                self.headers_for(416, "video/mp4", 0)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
            partial = bool(self.headers.get("Range"))
            self.headers_for(206 if partial else 200, "video/mp4", b - a)
            self.send_header("Accept-Ranges", "bytes")
            if partial:
                self.send_header("Content-Range", f"bytes {a}-{b - 1}/{size}")
            self.end_headers()
            if self.command != "HEAD":
                with movie.open("rb") as f:
                    f.seek(a)
                    while f.tell() < b:
                        chunk = f.read(min(b - f.tell(), 262144))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            return
        if not path.startswith("/api/"):
            return self.send({"error": "Not found"}, status=404)
        body = None
        if post:
            n = int(self.headers.get("Content-Length", 0))
            if (
                not 0 < n <= 65536
                or self.headers.get_content_type() != "application/json"
            ):
                raise ValueError("Expected a small JSON object")
            body = json.loads(self.rfile.read(n))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object")
        with self.server.lock:
            data = request(project, path, body)
        self.send(data)

    def do_GET(self):
        try:
            self.serve()
        except (ConnectionResetError, BrokenPipeError):
            pass
        except (OSError, KeyError, ValueError, TypeError) as exc:
            self.send({"error": str(exc)}, status=400)

    do_POST = do_HEAD = do_GET


def serve(project, port):
    project.load()
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as http:
        http.project = project
        http.lock = RLock()
        print(f"Cutline   http://127.0.0.1:{http.server_port}/", flush=True)
        http.serve_forever()
