# -*- coding: utf-8 -*-
"""Rule-based event benefit classifier.

No LLM is used. Free-form event text is turned into:

    certainty: confirmed / first_come / raffle / unknown
    risks:     raffle / first_come
    benefits:  [{type, title, method, condition}]
    summary:   one-line card summary
    delivery:  how the benefit arrives (문자, 택배, 모바일 쿠폰 ...)
    needsReview: true when the text cannot be classified safely

Manual corrections live in event_tags.json and always win over rules.
The override is tied to a body hash, so edited event text is re-classified.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import html
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data.json"
OVERRIDE_PATH = ROOT / "event_tags.json"

ZERO_WIDTH = re.compile(r"[\u200b\ufeff\u2060\u00ad]")
BULLET = re.compile(r"[•●○▶▷✅✔️☑️▪▫■□◆◇★☆※]")
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u2B00-\u2BFF]")

RAFFLE_RE = re.compile(
    r"추첨|무작위|제비뽑기|랜덤\s*(?:추첨|선정|발송)|"
    r"당첨\s*(?:확률|인원|기회)|경품\s*추첨"
)
FIRST_RE = re.compile(
    r"선착\s*순|예산\s*소진|물량\s*소진|재고\s*소진|수량\s*소진|"
    r"조기\s*마감|소진\s*시|마감\s*시|한정\s*\d|"
    r"\d[\d,]*\s*(?:명|분|개|세트)\s*한정"
)
CONFIRMED_RE = re.compile(
    r"전원|모두|모든|전체|all\b|자동\s*지급|별도\s*신청\s*없이", re.I
)

AMOUNT = r"\d[\d,.]*\s*(?:만\s*)?(?:원|P|p|포인트|원권|만원권)"
BRAND = (
    r"네이버\s*페이|네이버페이|배달의\s*민족|배민|투썸플레이스|투썸|"
    r"스타벅스|올리브영|카카오\s*페이|카카오페이|이마트|신세계|"
    r"CU|GS25|베이커리|화순팜|구미팜|울진사랑카드|안동사랑상품권|"
    r"사랑상품권|지역화폐|모바일\s*쿠폰|모바일\s*상품권|모바일\s*금액권|"
    r"상품권|금액권|쿠폰|포인트|마일리지|캐시백|이용권|기프티콘|교환권|"
    r"숙박권|입장권|티켓|구글\s*플레이"
)
PRODUCT = (
    r"한우|한돈|삼겹살|목살|앞다리살|양지|불고기|등심|쌀|사과|딸기|"
    r"대게|과메기|특산품|김치|과일|수산물|농산물|떡갈비|참기름|유과|"
    r"곶감|홍삼|꿀|커피|빵|케이크|선물세트|세트|치킨|피자|갈비|"
    r"오징어|멸치|김|미역|전복|굴|딸기잼|표고버섯|곱창김|바다세트|"
    r"한돈세트|양념육|사골곰탕|닭갈비|감자빵|설향딸기|한우세트|"
    r"농수축산물|축산물|한과|떡|잡곡|누룩|막걸리|와인|소곡주|유니폼|"
    r"마스크|텀블러|머그컵|달력|키링|인형|답례품|체험권|체험형|체험"
)
QUANTITY = (
    r"\d[\d,.]*\s*(?:kg|g|팩|개|박스|봉|병|ml|L|미|캔|세트|인분|장|매|마리|포|정)"
)

BENEFIT_HINT = re.compile(
    r"증정|지급|제공|드립|쿠폰|상품권|금액권|포인트|마일리지|캐시백|"
    r"이용권|기프티콘|티켓|상품|경품|선물|증량|추가|1\+1|할인|적립|배송|발송|"
    r"교환권|네이버\s*페이|카카오\s*페이|페이"
)
BASE_RE = re.compile(
    r"세액\s*공제|기본\s*혜택|기부금(?:액)?의\s*\d+\s*%|"
    r"3\s*만\s*원\s*상당의?\s*답례품|답례품\s*3\s*만"
)
NOISE_LABEL_RE = re.compile(
    r"^(?:문의|연락처|전화|홈페이지|참여\s*방법|기부\s*방법|유의\s*사항|"
    r"안내\s*사항|기간|일정|발표|당첨자\s*발표|지급\s*일|지급\s*일정|"
    r"결과\s*발표|당첨\s*발표)\s*[:：]"
)
NOISE_RE = re.compile(
    r"쿠폰은|문자로|문자\s*발송|등록\s*기한|재발송|폐기|스팸|유효기간|"
    r"주소|연락처|개인정보|배송이\s*지연|당첨자.*(?:안내|발표|통보)|"
    r"확인\s*부탁|주의|유의|어렵|불가|제외|지연|문의|참여\s*방법|"
    r"기부\s*방법|신청\s*방법|바로가기|클릭|링크"
)
GIVEAWAY_RE = re.compile(
    rf"(?:{PRODUCT})[^.\n]{{0,20}}(?:{QUANTITY})|"
    rf"(?:{QUANTITY})[^.\n]{{0,20}}(?:{PRODUCT})"
)
GIVEAWAY_SKIP_RE = re.compile(r"용량|중량|규격|원산지|보관|유통기한|구성|성분|영양")
NARRATIVE_RE = re.compile(
    r"습니다|합니다|됩니다|주세요|바랍니다|부탁|안내|확인|경우|제외|"
    r"어렵|지연|폐기|재발송|유의|문의|방법|드립니다|드려요"
)
URL_RE = re.compile(r"https?://|www\.")
DATE_ONLY_RE = re.compile(
    r"^(?:20\d{2}\s*[년.\-/]?\s*)?\d{1,2}\s*[월.\-/]\s*\d{1,2}\s*일?"
    r"(?:\s*[\(（]?[월화수목금토일][\)）]?)?"
    r"(?:\s*[~\-–—]\s*(?:20\d{2}\s*[년.\-/]?\s*)?\d{1,2}\s*[월.\-/]\s*\d{1,2}\s*일?)?"
    r"(?:\s*\d{1,2}[:시]\s*\d{0,2}\s*분?)?$"
)
LABEL_START_RE = re.compile(
    r"^(?:이벤트\s*\d+|혜택\s*\d*|경품|참여\s*혜택|추가\s*혜택|내용|"
    r"상품|선물|당첨\s*혜택|당첨\s*경품|이벤트\s*상품|이벤트\s*혜택)\s*[:：\-|]?\s*"
)
BAD_TITLE_RE = re.compile(
    r"^(?:은|는|이|가|을|를|의|에|명|분|개|000)\b|"
    r"불가|환불|개인정보|제\s*3\s*자|이상\s*기부|1\s*인\s*1\s*회|"
    r"지급\s*일|지급\s*:|당첨자\s*(?:안내|발표|통보)|"
    r"기준으로|집계|^내역$|"
    r"^0+\s*(?:명|분|개)|"
    r"^\d[\d,.]*\s*(?:만\s*)?(?:원|P|p|포인트)?\s*이상$|"
    r"^\d[\d,.]*\s*(?:만\s*)?(?:원|P|p|포인트)?$|"
    r"^\W*20\d{2}\s*년"
)

CONDITION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\d[\d,]*\s*만\s*원\s*이상"), "{n}만원 이상"),
    (re.compile(r"답례품\s*(?:신청|주문)\s*(?:완료)?"), "답례품 신청"),
    (re.compile(r"(?:SMS|문자)\s*수신\s*동의", re.I), "문자 수신 동의"),
    (re.compile(r"주민등록"), "타지역 주민"),
    (re.compile(r"1\s*인\s*1\s*회"), "1인 1회"),
    (re.compile(r"특정\s*사업"), "특정사업 기부"),
    (re.compile(r"(?:신한|농협)\s*카드|카드\s*결제"), "카드 결제"),
]

DELIVERY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"카카오톡|알림톡"), "카카오톡"),
    (re.compile(r"문자|SMS|LMS", re.I), "문자"),
    (re.compile(r"택배|배송|합배송|자택"), "택배"),
    (re.compile(r"모바일\s*(?:쿠폰|상품권|금액권)|쿠폰\s*번호"), "모바일 쿠폰"),
    (re.compile(r"지역화폐|사랑상품권|이용권|마일리지"), "지역화폐/이용권"),
    (re.compile(r"자동\s*지급|별도\s*신청\s*없이"), "자동 지급"),
    (re.compile(r"현장|방문\s*수령"), "현장 수령"),
]

METHOD_LABEL = {"confirmed": "전원", "first_come": "선착순", "raffle": "추첨"}

# Ordered from most specific to least specific. The first useful match wins.
CORE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(
        rf"(?:{BRAND})(?:\s*(?:포인트|쿠폰|상품권|금액권|마일리지|이용권|"
        rf"기프티콘|숙박권|입장권|티켓))?\s*[\(\[]?\s*(?:{AMOUNT})"
    ),
    re.compile(
        rf"(?:{AMOUNT})\s*(?:상당)?\s*(?:의)?\s*"
        rf"(?:[^,.;:()\[\]]{{0,12}}\s*)?"
        rf"(?:쿠폰|상품권|금액권|포인트|마일리지|캐시백|이용권|기프티콘|"
        rf"티켓|상품|경품|선물|답례품|특산품|농·?수·?축산물|"
        rf"추가\s*증정|증정|할인)"
    ),
    re.compile(
        rf"(?:{BRAND})(?:\s*[^,.;:()\[\]]{{0,16}})?\s*"
        rf"(?:쿠폰|상품권|금액권|포인트|마일리지|이용권|기프티콘|숙박권|입장권|티켓)"
    ),
    re.compile(
        rf"(?:쿠폰|상품권|금액권|포인트|마일리지|이용권|기프티콘|티켓)"
        rf"\s*[\(\[]?\s*(?:{AMOUNT})"
    ),
    re.compile(
        rf"(?:[가-힣A-Za-z0-9]+\s*){{0,2}}(?:{PRODUCT})"
        rf"(?:\s*[^,.;:()\[\]]{{0,10}})?\s*(?:{QUANTITY})"
    ),
    re.compile(
        rf"(?:[가-힣A-Za-z0-9]+\s*){{0,2}}(?:{PRODUCT})"
        rf"(?:\s*[^,.;:()\[\]]{{0,12}})?\s*(?:{AMOUNT})"
    ),
    re.compile(
        rf"(?:[가-힣A-Za-z0-9]+\s*){{0,2}}(?:{PRODUCT})"
        rf"(?:\s*[^,.;:()\[\]]{{0,12}})?\s*(?:1\s*\+\s*1|2\s*\+\s*1)"
    ),
    re.compile(
        rf"(?:[가-힣A-Za-z0-9]+\s*){{0,2}}(?:{PRODUCT})"
        rf"\s*(?:증정|지급|증량|추가\s*증정)"
    ),
    re.compile(rf"(?:티켓|입장권|이용권|숙박권)\s*(?:{QUANTITY})"),
    re.compile(
        r"(?:[가-힣0-9]+[·,]\s*){2,}[가-힣0-9]+\s*중\s*(?:1|한)\s*(?:종|개|가지)"
    ),
    re.compile(rf"(?:{AMOUNT})\s*(?:상당)?"),
    re.compile(r"추가\s*증정|증량|1\+1"),
]


def body_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


def normalize(text: str) -> str:
    text = html.unescape(text or "")
    text = ZERO_WIDTH.sub("", text)
    text = text.replace("\xa0", " ").replace("\r", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def split_clauses(text: str) -> list[str]:
    text = normalize(text)
    text = BULLET.sub("\n", text)
    text = re.sub(r"([①②③④⑤⑥⑦⑧⑨⑩])", r"\n\1", text)
    text = re.sub(r"\s*[|｜]\s*", "\n", text)
    text = re.sub(r"\s*[→⇒]\s*", "\n", text)
    # Keep 1+1 / 2+1 intact, but use "+" as a separator elsewhere.
    text = re.sub(r"(\d)\s*\+\s*(\d)", r"\1PLUS\2", text)
    text = re.sub(r"\s*\+\s*", "\n", text)
    text = text.replace("PLUS", "+")

    out: list[str] = []
    for line in text.split("\n"):
        line = line.strip(" \t-–—")
        if not line:
            continue
        parts = re.split(r"(?<=[.!?。])\s+(?=[가-힣A-Za-z0-9\[\(])", line)
        for part in parts:
            part = part.strip(" \t-–—")
            if len(part) >= 2:
                out.append(part)
    return out


def detect_methods(text: str) -> set[str]:
    methods: set[str] = set()
    if RAFFLE_RE.search(text):
        methods.add("raffle")
    if FIRST_RE.search(text):
        methods.add("first_come")
    if CONFIRMED_RE.search(text):
        methods.add("confirmed")
    return methods


def is_base_only(clause: str) -> bool:
    if not BASE_RE.search(clause):
        return False
    event_specific = re.search(
        r"네이버|배민|배달의민족|쿠폰|상품권|포인트|마일리지|캐시백|"
        r"1\+1|증량|추가\s*증정|이용권|기프티콘|티켓|경품|선물",
        clause,
    )
    return not event_specific


def is_noise(clause: str) -> bool:
    if URL_RE.search(clause):
        return True
    if NOISE_LABEL_RE.search(clause):
        return True
    stripped = re.sub(r"^[\[\<\(（][^\]\>\)）]*[\]\>\)）]\s*", "", clause).strip()
    if DATE_ONLY_RE.match(stripped):
        return True
    if re.search(r"(?:20\d{2}\s*년)?\s*\d{1,2}\s*월\s*\d{1,2}\s*일", stripped) and not (
        BENEFIT_HINT.search(stripped)
    ):
        return True
    if NOISE_RE.search(clause) and not re.search(
        r"네이버|배민|쿠폰|상품권|포인트|마일리지|캐시백", clause
    ):
        return True
    if re.match(r"^[<\"“「『]", clause) and len(clause) > 18:
        return True
    if re.match(r"^[※*★]", clause) and not re.search(
        rf"(?:{AMOUNT})|(?:{BRAND})", clause
    ):
        return True
    return False


def is_giveaway_clause(clause: str) -> bool:
    """'백미 4kg', '벌꿀 500g'처럼 수량이 붙은 증정품도 혜택으로 본다."""
    if len(clause) > 70 or GIVEAWAY_SKIP_RE.search(clause):
        return False
    return bool(GIVEAWAY_RE.search(clause))


def expand_span(text: str, start: int, end: int) -> str:
    while start > 0 and text[start - 1] not in " \t\n,.;:()[]{}<>/|":
        start -= 1
    while end < len(text) and text[end] not in " \t\n,.;:()[]{}<>/|":
        end += 1
    return text[start:end]


def clean_core(title: str) -> str:
    text = normalize(title)
    text = EMOJI.sub(" ", text)
    text = text.strip(" \t-–—•●○▶▷✅✔️☑️▪▫■□◆◇★☆※")
    text = LABEL_START_RE.sub("", text)
    text = re.sub(r"^[<\"“「『【]+|[>\"”」』】]+$", "", text)
    text = re.sub(r"^(?:은|는|이|가|을|를|의|에)\s+", "", text)
    text = re.sub(
        r"^.*?(?:기간\s*중|기부자에게|참여자에게|대상자에게|선택\s*시|"
        r"기부\s*시|신청\s*시|주문\s*시|완료\s*시)\s*",
        "",
        text,
    )
    text = re.sub(
        r"[\[\(][^\]\)]*(?:선착|추첨|당첨|한정|기부자|신청|주문|SMS|문자)"
        r"[^\]\)]*[\]\)]",
        " ",
        text,
    )
    text = re.sub(r"(?:무작위\s*)?추첨\s*(?:으로|을|하여)?", " ", text)
    text = re.sub(r"선착\s*순", " ", text)
    text = re.sub(r"(?:기부자|참여자|대상자)\s*전원", " ", text)
    text = re.sub(r"전원|모두|모든|전체", " ", text)
    text = re.sub(r"자동\s*(?:지급|참여|응모)", " ", text)
    text = re.sub(r"무려|총|약\s*", " ", text)
    text = re.sub(r"\s*(?:에게|께)\s*", " ", text)
    for _ in range(3):
        text = re.sub(
            r"\s*(?:증정|지급|제공|드립니다|드려요|발송|추가\s*증정|증량|"
            r"할인|캐시백|적립|완료|합니다|됩니다|해드립니다|드림)\s*[!~.]*$",
            "",
            text,
        )
        text = re.sub(r"\s*(?:을|를|가|은|는|으로|로)\s*$", "", text)
    text = re.sub(r"\s*(?:와|과|및|와\s*함께|과\s*함께)\s*$", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ,.;:·-–—|/()[]{} ")
    if len(text) > 48:
        text = text[:46].rstrip() + "…"
    return text


def extract_core_title(clause: str) -> str:
    probe = re.sub(r"[()\[\]]", " ", clause)
    best = ""
    best_score = -1
    for pattern in CORE_PATTERNS:
        for match in pattern.finditer(probe):
            span = expand_span(probe, match.start(), match.end())
            title = clean_core(span)
            if not title or len(title) < 2:
                continue
            if BAD_TITLE_RE.search(title):
                continue
            score = title_score(title)
            if score > best_score:
                best = title
                best_score = score
    if best:
        return best

    # Fallback: a labelled line with no parseable phrase, e.g. "혜택: 3만원 상당 농수축산물".
    if LABEL_START_RE.match(clause) or re.match(r"^(?:혜택|경품|내용)\s*[:：]", clause):
        title = clean_core(clause)
        if title and not NARRATIVE_RE.search(title) and not BAD_TITLE_RE.search(title):
            return title
    return ""


def title_score(title: str) -> int:
    score = 0
    has_amount = bool(re.search(AMOUNT, title))
    has_brand = bool(re.search(BRAND, title))
    if has_amount:
        score += 6
    if has_brand:
        score += 4
    if has_amount and has_brand:
        score += 4
    if re.search(PRODUCT, title):
        score += 3
    if re.search(QUANTITY, title):
        score += 2
    if re.search(r"쿠폰|상품권|포인트|마일리지|이용권|기프티콘|티켓", title):
        score += 3
    if len(title) > 34:
        score -= 2
    if re.fullmatch(
        r"(?:추가\s*증정|증량|답례품|경품|선물|혜택|1\+1|추가\s*혜택)", title
    ):
        score -= 6
    return score


def extract_conditions(text: str) -> list[str]:
    found: list[str] = []
    for pattern, label in CONDITION_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        raw = match.group(0)
        if "{n}" in label:
            num = re.search(r"(\d[\d,]*)", raw)
            value = label.format(n=num.group(1) if num else "")
        else:
            value = label
        value = re.sub(r"\s+", " ", value).strip()
        if value and value not in found:
            found.append(value)
    return found[:4]


def extract_delivery(text: str) -> str:
    found: list[str] = []
    for pattern, label in DELIVERY_PATTERNS:
        if pattern.search(text) and label not in found:
            found.append(label)
    if "문자" in found and "카카오톡" in found:
        found = [x for x in found if x not in ("문자", "카카오톡")] + ["문자/카카오톡"]
    return " · ".join(found[:3])


def nearest_methods(clauses: list[str], index: int) -> set[str]:
    for distance in range(1, 4):
        found: set[str] = set()
        for j in (index - distance, index + distance):
            if 0 <= j < len(clauses):
                found |= detect_methods(clauses[j])
        if found:
            return found
    return set()


def classify_event(
    event: dict[str, Any], override: dict[str, Any] | None = None
) -> dict[str, Any]:
    body = event.get("body") or ""
    digest = body_hash(body)

    if override:
        override_hash = override.get("bodyHash")
        if not override_hash or override_hash == digest:
            return {
                "certainty": override.get("certainty", "unknown"),
                "risks": override.get("risks", []),
                "benefits": override.get("benefits", []),
                "summary": override.get("summary", ""),
                "delivery": override.get("delivery", ""),
                "needsReview": bool(override.get("needsReview", False)),
                "reviewed": True,
            }

    clauses = split_clauses(body)
    event_methods = detect_methods(body)
    global_conditions = extract_conditions(body)
    delivery = extract_delivery(body)

    benefits: list[dict[str, Any]] = []
    seen: dict[str, dict[str, Any]] = {}

    for i, clause in enumerate(clauses):
        if is_noise(clause) or is_base_only(clause):
            continue
        if not BENEFIT_HINT.search(clause) and not is_giveaway_clause(clause):
            continue

        title = extract_core_title(clause)
        if not title:
            continue

        methods = detect_methods(clause)
        if not methods:
            methods = nearest_methods(clauses, i)
        if not methods:
            if event_methods == {"confirmed"} or not (
                event_methods & {"raffle", "first_come"}
            ):
                methods = {"confirmed"}
            elif len(event_methods) == 1:
                methods = set(event_methods)
            else:
                methods = set(event_methods) & {"first_come", "raffle"}

        conditions = extract_conditions(clause) or global_conditions
        condition = " · ".join(conditions)

        for method in methods:
            if method not in METHOD_LABEL:
                continue
            key = re.sub(r"[^가-힣0-9]", "", title)
            key = re.sub(r"만원권", "만원", key)
            if not key:
                continue
            if key in seen:
                existing = seen[key]
                if method not in existing["_methods"]:
                    existing["_methods"].add(method)
                continue
            benefit = {
                "type": method,
                "title": title,
                "method": METHOD_LABEL[method],
                "condition": condition,
                "_methods": {method},
                "_score": title_score(title),
            }
            seen[key] = benefit
            benefits.append(benefit)

    # If the body had no usable benefit, try the event title.
    if not benefits:
        title_text = extract_core_title(event.get("name") or "")
        if title_text:
            methods = detect_methods(event.get("name") or "") or {"unknown"}
            for method in methods:
                benefit = {
                    "type": method if method in METHOD_LABEL else "unknown",
                    "title": title_text,
                    "method": METHOD_LABEL.get(method, "확인 필요"),
                    "condition": " · ".join(global_conditions),
                    "_methods": {method},
                    "_score": title_score(title_text),
                }
                benefits.append(benefit)

    # Merge duplicate titles that came from different methods.
    merged: dict[str, dict[str, Any]] = {}
    for benefit in benefits:
        key = re.sub(r"[^가-힣0-9]", "", benefit["title"]).replace("만원권", "만원")
        if not key:
            continue
        if key not in merged:
            merged[key] = benefit
            continue
        target = merged[key]
        target["_methods"] |= benefit["_methods"]
        if benefit["_score"] > target["_score"]:
            target["_score"] = benefit["_score"]
        if benefit["condition"] and benefit["condition"] not in target["condition"]:
            target["condition"] = " · ".join(
                filter(None, [target["condition"], benefit["condition"]])
            )

    benefits = list(merged.values())
    for benefit in benefits:
        methods = benefit.pop("_methods", {benefit["type"]})
        benefit.pop("_score", None)
        ordered = [m for m in ("confirmed", "first_come", "raffle") if m in methods]
        benefit["methods"] = ordered
        if ordered:
            benefit["type"] = ordered[0]
            benefit["method"] = " + ".join(METHOD_LABEL[m] for m in ordered)
        else:
            benefit["type"] = "unknown"
            benefit["method"] = "확인 필요"

    if not benefits:
        return {
            "certainty": "unknown",
            "risks": [],
            "benefits": [],
            "summary": "이벤트 혜택 확인 필요",
            "delivery": delivery,
            "needsReview": True,
            "reviewed": False,
        }

    types = {b["type"] for b in benefits}
    types |= {m for b in benefits for m in b.get("methods", [])}
    if "confirmed" in types:
        certainty = "confirmed"
    elif "first_come" in types:
        certainty = "first_come"
    elif "raffle" in types:
        certainty = "raffle"
    else:
        certainty = "unknown"

    risks = sorted(types & {"first_come", "raffle"})

    order = {"confirmed": 0, "first_come": 1, "raffle": 2, "unknown": 3}
    benefits.sort(
        key=lambda b: (
            order.get(b["type"], 9),
            -title_score(b["title"]),
            len(b["title"]),
        )
    )

    summary_titles: list[str] = []
    summary_keys: set[str] = set()
    for benefit in benefits:
        title = benefit["title"]
        key = re.sub(r"[^가-힣0-9]", "", title).replace("만원권", "만원")
        if key in summary_keys:
            continue
        summary_keys.add(key)
        summary_titles.append(title)
        if len(summary_titles) == 2:
            break

    return {
        "certainty": certainty,
        "risks": risks,
        "benefits": benefits[:5],
        "summary": " · ".join(summary_titles),
        "delivery": delivery,
        "needsReview": certainty == "unknown",
        "reviewed": False,
    }


def load_overrides(path: Path = OVERRIDE_PATH) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def enrich_events(
    events: list[dict[str, Any]], overrides: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    overrides = overrides if overrides is not None else load_overrides()
    for event in events:
        tags = classify_event(event, overrides.get(str(event.get("id"))))
        event.update(tags)
    return events


def apply_to_data() -> None:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    events = enrich_events(data.get("events", []))
    counts = {
        key: sum(1 for e in events if e["certainty"] == key)
        for key in ("confirmed", "first_come", "raffle", "unknown")
    }
    data["counts"]["eventsConfirmed"] = counts["confirmed"]
    data["counts"]["eventsFirstCome"] = counts["first_come"]
    data["counts"]["eventsRaffle"] = counts["raffle"]
    data["counts"]["eventsUnknown"] = counts["unknown"]
    tmp = DATA_PATH.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    tmp.replace(DATA_PATH)
    gz_path = DATA_PATH.with_name(DATA_PATH.name + ".gz")
    gz_path.write_bytes(gzip.compress(DATA_PATH.read_bytes(), 9, mtime=0))
    print("events", len(events), counts)


def report(path: Path) -> None:
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    events = enrich_events(data.get("events", []))
    lines: list[str] = []
    for event in events:
        lines.append(
            f"[{event['id']}] {event['certainty']} "
            f"risks={','.join(event['risks']) or '-'} "
            f"review={event['needsReview']} | {event['region']} | {event['name']}\n"
            f"  summary: {event['summary']}\n"
            f"  delivery: {event['delivery'] or '-'}\n"
            + "\n".join(
                f"  - {b['type']}: {b['title']} ({b['method']}) "
                f"cond=[{b['condition']}]"
                for b in event["benefits"]
            )
            + f"\n  body: {event['body'][:500].replace(chr(10), ' ')}"
        )
    path.write_text("\n\n".join(lines), encoding="utf-8")
    counts = {
        key: sum(1 for e in events if e["certainty"] == key)
        for key in ("confirmed", "first_come", "raffle", "unknown")
    }
    print("events", len(events), counts)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="update data.json + gz")
    parser.add_argument("--report", type=Path, help="write a human-readable report")
    args = parser.parse_args()
    if args.apply:
        apply_to_data()
    if args.report:
        report(args.report)


if __name__ == "__main__":
    main()
