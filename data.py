# -*- coding: utf-8 -*-
"""고향사랑e음 답례품 + 진행중 이벤트 데이터 수집/캐시."""
import gzip
import json
import re
import html
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor

import requests

import classify

BASE = "https://ilovegohyang.go.kr"
ROOT = Path(__file__).resolve().parent
CACHE_PATH = ROOT / "data.json"
KST = timezone(timedelta(hours=9))

_session = requests.Session()
_session.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
    "Accept": "application/json",
})


def _get(path, params=None, timeout=60, retries=3):
    last = None
    for _ in range(retries):
        try:
            r = _session.get(BASE + path, params=params, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.8)
    raise last


def clean_body(raw):
    if not raw:
        return ""
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h[1-6]>|</div>|</tr>|</table>", "\n", raw)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def _date(v):
    if v and len(v) == 8 and v.isdigit():
        return f"{v[:4]}-{v[4:6]}-{v[6:]}"
    return v or ""


def _img(v):
    if not v:
        return ""
    return BASE + v if v.startswith("/") else v


def _fetch_items(page_size=1000, workers=6):
    """답례품 전체를 작은 페이지로 나눠 받아온다.

    한 번에 2만 건을 요청하면 러너·회선에 따라 120초 타임아웃을 넘길 수 있어
    페이지 단위로 병렬 수집한다.
    """
    first = _get("/api/item/list/list-new", {"page": 1, "itemsPerPage": page_size}, timeout=60)
    pages = int(first.get("totalPages") or 1)
    items = list(first.get("content") or [])
    print(f"      답례품 {first.get('totalElements') or len(items)}건 / {pages}페이지")

    if pages > 1:
        def fetch_page(page):
            return _get(
                "/api/item/list/list-new",
                {"page": page, "itemsPerPage": page_size},
                timeout=60,
            ).get("content") or []

        with ThreadPoolExecutor(max_workers=workers) as pool:
            for chunk in pool.map(fetch_page, range(2, pages + 1)):
                items.extend(chunk)
    return items


def build():
    print("[1/3] 답례품 목록 수집...")
    raw_items = _fetch_items()

    print("[2/3] 진행중 이벤트 수집...")
    raw_events = _get("/api/event",
                      {"page": 1, "itemsPerPage": 2000, "ingCond": "Y", "sort": "ASC"},
                      timeout=120)["content"]

    regions = {}
    for x in raw_items:
        regions.setdefault(str(x.get("locgovCode") or ""), (x.get("locgovNm") or "").strip())

    print(f"      지역 {len(regions)}곳의 이벤트 연결 확인...")
    def fetch_region(code):
        try:
            j = _get("/api/event",
                     {"page": 1, "itemsPerPage": 100, "ingCond": "Y", "locgovCode": code},
                     timeout=40)
            return code, [e.get("featuredId") for e in (j.get("content") or [])], True
        except Exception as exc:  # noqa: BLE001
            print(f"      ! {code} 조회 실패: {exc}")
            return code, [], False

    event_region = {}
    failed = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for code, ids, ok in pool.map(fetch_region, list(regions.keys())):
            if not ok:
                failed.append(code)
            for eid in ids:
                event_region.setdefault(eid, code)
    if failed:
        print(f"      ! 지역 {len(failed)}/{len(regions)}곳 이벤트 연결 실패")
        if len(failed) > max(10, len(regions) * 0.1):
            raise RuntimeError(f"지역 이벤트 연결 실패가 너무 많습니다: {len(failed)}/{len(regions)}")

    events = []
    for e in raw_events:
        eid = e.get("featuredId")
        code = event_region.get(eid)
        events.append({
            "id": eid,
            "name": (e.get("featuredName") or "").strip(),
            "host": (e.get("featuredHost") or "").strip(),
            "start": _date(e.get("startDate")),
            "end": _date(e.get("endDate")),
            "state": str(e.get("prodState") or ""),
            "body": clean_body(e.get("featuredContent")),
            "regionCode": code,
            "region": regions.get(code, ""),
        })
    events.sort(key=lambda x: (x["start"], x["id"]), reverse=True)

    # Rule-based benefit extraction (no LLM). Manual fixes live in event_tags.json.
    classify.enrich_events(events)
    cert_counts = {
        key: sum(1 for e in events if e.get("certainty") == key)
        for key in ("confirmed", "first_come", "raffle", "unknown")
    }

    items = []
    seen = set()
    for x in raw_items:
        iid = x.get("itemId")
        if iid in seen:
            continue
        seen.add(iid)
        code = str(x.get("locgovCode") or "")
        name = (x.get("itemName") or "").strip()
        price = x.get("presentPrice") or x.get("salePrice") or 0
        items.append({
            "id": iid,
            "code": x.get("itemUserCode") or "",
            "name": name,
            "region": (x.get("locgovNm") or "").strip(),
            "regionCode": code,
            "price": int(price),
            "img": _img(x.get("itemImage")),
            "honey": "꿀" in name,
        })

    payload = {
        "generatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "source": "고향사랑e음 (ilovegohyang.go.kr)",
        "counts": {
            "items": len(items),
            "events": len(events),
            "regions": len(regions),
            "itemsUnder30k": sum(1 for i in items if i["price"] <= 30000),
            "eventsConfirmed": cert_counts["confirmed"],
            "eventsFirstCome": cert_counts["first_come"],
            "eventsRaffle": cert_counts["raffle"],
            "eventsUnknown": cert_counts["unknown"],
        },
        "regions": [{"code": c, "name": n} for c, n in sorted(regions.items(), key=lambda kv: kv[1])],
        "events": events,
        "items": items,
    }

    tmp = CACHE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(CACHE_PATH)

    # GitHub Pages는 JSON을 gzip으로 내려주지 않으므로 미리 압축해 둔다.
    raw = CACHE_PATH.read_bytes()
    gz_path = CACHE_PATH.with_name(CACHE_PATH.name + ".gz")
    gz_tmp = gz_path.with_name(gz_path.name + ".tmp")
    gz_tmp.write_bytes(gzip.compress(raw, 9, mtime=0))
    gz_tmp.replace(gz_path)

    print(f"[3/3] 저장 완료: {CACHE_PATH} "
          f"({CACHE_PATH.stat().st_size/1024/1024:.2f}MB → gzip {gz_path.stat().st_size/1024:.0f}KB, "
          f"상품 {len(items)} / 이벤트 {len(events)})")
    return payload


if __name__ == "__main__":
    import sys

    if "--reclassify" in sys.argv:
        # Re-run the event classifier on the cached data.json without refetching.
        classify.apply_to_data()
    else:
        build()
