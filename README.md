# 고향선물 — 고향사랑e음 답례품 탐색·비교

고향사랑e음(ilovegohyang.go.kr)의 답례품 **14,000여 개**와 **진행중 이벤트 128개**를
포인트·지역·이벤트로 걸러서, 최대 4개까지 나란히 비교하는 웹앱입니다.
이벤트 원문은 **LLM 없이 규칙 기반으로 분류**해, 상품마다 받을 수 있는 혜택과
받는 방법(확정·선착순·추첨)을 함께 보여줍니다.

**바로 열기 → [prodigyshim.github.io/gift_compare](https://prodigyshim.github.io/gift_compare/)**

[![Deploy to GitHub Pages](https://github.com/prodigyshim/gift_compare/actions/workflows/pages.yml/badge.svg)](https://github.com/prodigyshim/gift_compare/actions/workflows/pages.yml)

![데스크톱 화면](docs/screenshot.jpg)

<p align="center">
  <img src="docs/mobile.jpg" width="300" alt="모바일 화면">
</p>

## 기능

- **검색** — 상품명·지역명으로 즉시 검색 (`/` 키로 검색창 포커스). 이벤트 혜택 내용(예: `신한카드`)은 상품명으로 등록된 경우에만 매칭
- **포인트 필터** — 1만 / 2만 / 3만 / 5만 프리셋 + 직접 입력 (기본 3만P 이하)
- **지역 필터** — 시·도별로 묶인 243개 지역
- **진행중 이벤트** — 전체 / 진행중 / 없음. 카드 배지를 누르면 혜택 본문 확인
- **혜택 기준** — 전체 / 추첨 제외 / 확정만. 확정·선착순·추첨·확인 필요를 배지로 구분
- **혜택 요약** — 카드마다 "무엇을, 어떻게 받는지" 한 줄 요약 + 이벤트 모달에 방식·지급·조건 표시
- **상세 이동** — 카드를 누르면 상품 상세페이지, 카드·이벤트 모달·비교의 "이벤트 상세" 링크로 이벤트 상세페이지 이동
- **정렬** — 추천(이벤트 우선·포인트 높은순), 포인트 낮은순/높은순, 상품명순, 지역순
- **비교** — 최대 4개 선택 → 하단 독에서 비교. 모바일은 카드형, 데스크톱은 표형(제품별 혜택 블록 통합)
- **CSV 저장** — 현재 필터 결과 전체를 엑셀에서 열 수 있는 UTF-8 CSV로 저장 (혜택 확정도·요약·지급방식 포함)
- **모바일 대응** — 반응형 레이아웃, 홈 화면에 추가(PWA), 안전 영역 대응
- **다크/라이트 테마** — 상단에서 전환 가능 (기본 라이트, 선택한 설정은 저장)

## 실행 (로컬)

```bash
git clone https://github.com/prodigyshim/gift_compare.git
cd gift_compare
python serve.py
```

Windows에서는 `start.bat`을 더블클릭하면 됩니다.
→ http://127.0.0.1:8765

`data.json`이 포함되어 있어 별도 설치 없이 바로 실행됩니다.
`file://`로 `index.html`을 직접 열면 데이터를 읽지 못하므로 위 서버를 사용하세요.

## 데이터 갱신

- 사이트의 `data.json`은 **매일 05:00(KST)** GitHub Actions가 자동으로 갱신을 시도합니다.
  브라우저는 용량을 줄이기 위해 미리 압축한 `data.json.gz`를 먼저 읽고, 지원하지 않으면 `data.json`으로 대체합니다.
- 현재 고향사랑e음 API는 국내 네트워크에서만 접근이 열려 있어, GitHub Actions 러너(해외 IP)에서는
  접속이 차단됩니다. 워크플로는 접속 가능 여부를 먼저 확인하고, 불가능하면 갱신을 건너뜁니다.
- 접속 가능한 환경(예: 국내 네트워크의 셀프호스팅 러너, 또는 로컬 PC)에서 수집이 동작합니다.
- 직접 갱신하려면 (국내 네트워크에서 실행):

```bash
pip install -r requirements.txt
python data.py
```

- 이벤트 분류만 다시 돌리고 싶으면 (원본 API 재수집 없이):

```bash
python data.py --reclassify
```

- 화면 우측 상단 **새로고침**은 최신 `data.json` 스냅샷을 다시 불러옵니다.

## 혜택 분류 (LLM 미사용)

이벤트 원문은 **규칙 기반 분류기**(`classify.py`)가 처리합니다. 런타임·빌드타임 모두
LLM을 호출하지 않으며, 외부 API도 쓰지 않습니다.

- **확정** — 조건을 채우면 전원 지급 (예: 카드 결제대금 환급, 전원 증정)
- **선착순** — 인원·예산 소진 시 마감
- **추첨** — 당첨이 필요
- **확인 필요** — 본문이 비었거나 근거가 부족해 안전하게 단정할 수 없음

각 이벤트에는 한 줄 혜택 요약(`summary`), 받는 방법(`method`), 지급 방식(`delivery`),
조건(`condition`)이 붙습니다. 세액공제·기본 3만원 답례품 같은 원래 제도는 혜택 판정에서 제외합니다.

분류가 애매한 이벤트는 `event_tags.json`의 수동 보정이 우선합니다. 보정 항목에는
원문 해시(`bodyHash`)가 함께 저장되어, 원문이 바뀌면 보정이 자동으로 무효화되고 규칙이 다시 적용됩니다.

```bash
python make_event_tags.py   # 수동 보정 재생성
python classify.py --report report.txt   # 전체 이벤트 분류 결과 확인
```

## 배포

`main` 브랜치에 push하면 `.github/workflows/pages.yml`이 GitHub Pages로 자동 배포합니다.
최초 1회만 저장소 **Settings → Pages → Source**가 `GitHub Actions`로 설정되어 있어야 하며,
워크플로의 `configure-pages` 단계가 자동으로 활성화를 시도합니다.

## 구성

```
gift_compare/
├─ index.html              # 페이지
├─ styles.css              # 다크 + 라임 테마, 반응형
├─ app.js                  # 검색·필터·렌더링·비교·CSV
├─ data.json               # 상품/이벤트 스냅샷 (공개 데이터)
├─ data.json.gz            # 위 스냅샷의 gzip 압축본 (브라우저 우선 로드)
├─ data.py                 # 원본 API 수집·가공 (+ 분류기 연결)
├─ classify.py             # 규칙 기반 이벤트 혜택 분류기 (LLM 미사용)
├─ event_tags.json         # 수동 보정 (원문 해시로 무효화)
├─ make_event_tags.py      # 수동 보정 생성 스크립트
├─ serve.py                # 로컬 미리보기 서버 (gzip 지원)
├─ manifest.webmanifest    # PWA 매니페스트
├─ icon-192.png / icon-512.png
├─ docs/                   # README용 스크린샷
└─ .github/workflows/
   ├─ pages.yml            # GitHub Pages 배포
   └─ update-data.yml      # 매일 데이터 갱신
```

## 데이터 · 개인정보

- 상품·이벤트는 고향사랑e음의 **공개 조회 API**에서 비로그인 상태로 수집합니다.
- 로그인·쿠키·토큰을 사용하지 않으며, 이용자 개인정보를 저장하지 않습니다.
- 비교 목록은 브라우저 `localStorage`에만 저장되고 서버로 전송되지 않습니다.
- 상품 이미지는 원본 사이트 URL을 불러옵니다.
- 표시 포인트는 답례품 선택 시 차감되는 포인트이며, 재고·가격은 원본 사이트가 우선입니다.

개인 프로젝트이며 고향사랑e음과 공식적인 관계가 없습니다.
원본 사이트의 이용 정책을 확인해 사용하세요.
