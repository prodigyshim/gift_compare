# -*- coding: utf-8 -*-
"""고향선물 — 답례품 탐색/비교 로컬 웹앱."""
import gzip
import json
import os
import threading
import webbrowser
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory

import data

ROOT = Path(__file__).resolve().parent
app = Flask(__name__, static_folder=str(ROOT / "static"), static_url_path="/static")

_lock = threading.Lock()
_state = {"payload": None, "raw": b"", "gzip": b"", "refreshing": False}


def _encode(payload):
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return raw, gzip.compress(raw, 6)


def _set_payload(payload):
    raw, gz = _encode(payload)
    with _lock:
        _state["payload"] = payload
        _state["raw"] = raw
        _state["gzip"] = gz


def _load_initial():
    if data.CACHE_PATH.exists():
        payload = json.loads(data.CACHE_PATH.read_text(encoding="utf-8"))
    else:
        payload = data.build()
    _set_payload(payload)


_load_initial()


def _refresh_worker():
    try:
        payload = data.build()
        _set_payload(payload)
    except Exception as exc:  # noqa: BLE001
        print(f"[refresh] 실패: {exc}")
    finally:
        with _lock:
            _state["refreshing"] = False


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/data")
def api_data():
    with _lock:
        raw, gz = _state["raw"], _state["gzip"]
    use_gzip = "gzip" in (request.headers.get("Accept-Encoding") or "")
    resp = Response(gz if use_gzip else raw, mimetype="application/json")
    if use_gzip:
        resp.headers["Content-Encoding"] = "gzip"
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Vary"] = "Accept-Encoding"
    return resp


@app.post("/api/refresh")
def api_refresh():
    with _lock:
        if _state["refreshing"]:
            return jsonify({"status": "refreshing"}), 409
        _state["refreshing"] = True
    threading.Thread(target=_refresh_worker, daemon=True).start()
    return jsonify({"status": "started"}), 202


@app.get("/api/status")
def api_status():
    with _lock:
        payload = _state["payload"]
        refreshing = _state["refreshing"]
    return jsonify({
        "generatedAt": payload.get("generatedAt"),
        "refreshing": refreshing,
        "counts": payload.get("counts"),
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8765"))
    url = f"http://127.0.0.1:{port}"
    print("=" * 60)
    print(f"  고향선물  →  {url}")
    print("  종료: Ctrl + C")
    print("=" * 60)
    if os.environ.get("NO_OPEN") != "1":
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True, use_reloader=False)
