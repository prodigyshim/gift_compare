# Temporary diagnostic: can a GitHub runner reach the public API?
import platform
import socket
import time

import requests

lines = [f"platform: {platform.platform()}"]
host = "ilovegohyang.go.kr"
try:
    infos = socket.getaddrinfo(host, 443)
    lines.append("DNS: " + ", ".join(sorted({i[4][0] for i in infos})))
except Exception as exc:
    lines.append(f"DNS FAIL: {type(exc).__name__}: {exc}")

for scheme in ("https", "http"):
    url = f"{scheme}://{host}/api/item/list/list-new"
    t = time.time()
    try:
        r = requests.get(
            url,
            params={"page": 1, "itemsPerPage": 3},
            headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            timeout=15,
        )
        lines.append(f"{scheme}: {r.status_code} {time.time() - t:.1f}s {r.text[:160]}")
    except Exception as exc:
        lines.append(f"{scheme}: FAIL {type(exc).__name__}: {exc} ({time.time() - t:.1f}s)")

name = platform.system().lower()
open(f"diagnostics-{name}.txt", "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("\n".join(lines))
