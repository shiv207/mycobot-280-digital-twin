"""Read-only local web server for the digital twin."""

import json
from io import BytesIO
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import urlsplit

from .score import ORBIT


STUDIO = Path(__file__).resolve().parent / "studio"
STATIC = {
    "/": "index.html",
    "/index.html": "index.html",
    "/app.js": "app.js",
    "/arm.js": "arm.js",
    "/styles.css": "styles.css",
    "/cad-poster.webp": "cad-poster.webp",
    "/models/mycobot-280-jn.glb": "models/mycobot-280-jn.glb",
    "/vendor/gltf-loader.min.js": "vendor/gltf-loader.min.js",
    "/vendor/geologica.woff2": "vendor/geologica.woff2",
    "/vendor/three.module.min.js": "vendor/three.module.min.js",
    "/vendor/three.core.min.js": "vendor/three.core.min.js",
}


class StudioServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True

    def __init__(self, port, telemetry=None):
        self.telemetry = telemetry
        self.score = json.dumps(ORBIT.as_dict()).encode()
        super().__init__(("127.0.0.1", port), StudioHandler)

    @property
    def url(self):
        return "http://127.0.0.1:{}/".format(self.server_port)


class StudioHandler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".glb": "model/gltf-binary"}

    def send_head(self):
        path = urlsplit(self.path).path
        if path == "/api/score":
            return self.json_response(self.server.score)
        if path == "/api/state":
            data = self.server.telemetry() if self.server.telemetry else {"mode": "simulation"}
            return self.json_response(json.dumps(data).encode())
        if path not in STATIC:
            self.send_error(404, "Not found")
            return None
        return super().send_head()

    def translate_path(self, path):
        return str(STUDIO / STATIC[urlsplit(path).path])

    def json_response(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        return BytesIO(data)

    def log_message(self, format, *args):
        pass
