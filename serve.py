# -*- coding: utf-8 -*-
"""로컬 미리보기용 정적 서버.

사용:
    python serve.py

data.json을 그대로 읽어서 http://127.0.0.1:8765 에서 페이지를 엽니다.
GitHub Pages에 올라간 사이트와 동일하게 동작합니다.
"""
import gzip
import os
import threading
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PORT = int(os.environ.get("PORT", "8765"))
COMPRESS = {".html", ".css", ".js", ".json", ".svg", ".webmanifest"}


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".webmanifest": "application/manifest+json",
        ".json": "application/json; charset=utf-8",
        ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self):
        path = self.translate_path(self.path)
        suffix = Path(path).suffix.lower()
        accepts_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "")
        if accepts_gzip and suffix in COMPRESS and Path(path).is_file():
            data = Path(path).read_bytes()
            body = gzip.compress(data, 6)
            self.send_response(200)
            self.send_header("Content-Type", self.extensions_map.get(suffix, "application/octet-stream"))
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            return
        super().do_GET()

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print("=" * 52)
    print(f"  고향선물  →  {url}")
    print("  종료: Ctrl + C")
    print("=" * 52)
    if os.environ.get("NO_OPEN") != "1":
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
