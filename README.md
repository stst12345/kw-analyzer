# 🔍 kw-analyzer — 키워드 황금비율 판독기 (kw.1yeol.com)

키워드 하나를 입력하면 1초 만에 **PC·모바일 월검색량 · 네이버 블로그 문서수 · 황금비율(검색량÷문서수) · 포화도 등급(S/A/B/C/D) · 연관 키워드 TOP 10**을 판독하는 무료 틈새 키워드 도구.

- 라이브: https://kw.1yeol.com
- 파이프라인: GitHub `stst12345/kw-analyzer` → Cloudflare Pages `kw-analyzer` (Functions + D1 `kw-analyzer-db`) → `kw.1yeol.com` + 애드센스 전용 3슬롯

## 구조

| 경로 | 설명 |
|---|---|
| `data/site_data.json` | 단일 원본(사이트·애드센스 슬롯·한도·등급·FAQ·예시) |
| `data/golden/YYYY-MM-DD.json` · `index.json` | 날짜별 황금키워드 원본(구글 독스 「키워드 」 `[YYYY-MM-DD 추가 N개]` 수집분) |
| `tools/sync_golden_from_doc.py` | 구글 독스 txt 내보내기 → `data/golden/*.json` 동기화 |
| `tools/golden_core.py` | 황금키워드 파서 · 카테고리 분류 · JSON 규격 |
| `tools/build_golden.py` | `public/data/golden/*.json` · `public/golden/index.html` · sitemap `/golden/` 생성 |
| `tools/golden.template.html` | `/golden/` 페이지 템플릿(최신 날짜 100개 정적 렌더 + JSON-LD) |
| `tools/build_static.py` | `public/index.html`·`public/data.js` 생성 |
| `tools/make_og.py` | `public/og-image.png`(1200×630) 생성 |
| `public/` | 정적 페이지 (`index.html`, `golden/index.html`+`golden/golden.js`, `privacy.html`, `app.js`, `style.css`, `robots.txt`, `sitemap.xml`, `ads.txt`, `404.html`, `_headers`) |
| `public/data/golden/` | 배포용 황금키워드 JSON (`index.json` + 날짜별 JSON) |
| `functions/api/[[path]].js` | Cloudflare Pages Functions API (`/api/health`, `/api/config`, `/api/analyze`, `/api/trending`) |
| `local_server.py` | 로컬 SQLite(D1 에뮬레이션) 서버 — 같은 API 계약 |
| `schema.sql` | D1 스키마 (`kw_cache`, `kw_lookups`, `rate_events`, `api_usage`) |
| `tests/` | `test_core.py`(242) · `test_functions_js.py`(154) · `test_api.py`(158) · `test_ui.py`(123) · `test_golden_ui.py`(56) |

## 핵심 규칙

- **황금비율** = (PC 월검색량 + 모바일 월검색량) ÷ 네이버 블로그 문서수
- **포화도 등급**: S ≥ 0.20 · A ≥ 0.07 · B ≥ 0.03 · C ≥ 0.01 · D < 0.01 (월검색량 100회 미만은 최대 B)
- `'< 10'` 검색량은 5회로 보수적 추정
- 검색량·연관 키워드: 네이버 검색광고 키워드도구 API (`/keywordstool`, 공백 제거 후 조회)
- 블로그 문서수: 네이버 블로그 검색 오픈API (`total`)
- **7일 D1 캐시** (`kw_cache`) → 반복 조회는 외부 API 호출 0
- **IP 해시당 10분 30회** 속도 제한 (`rate_events`, `'kw-analyzer:' + sha256(ip)[:16]`, 24시간 뒤 정리)
- **일일 외부 API 상한 가드** — `SEARCHAD_DAILY_LIMIT`·`BLOG_DAILY_LIMIT` 기본 800회/일(`api_usage`)

## 비밀 키 (Cloudflare Pages Secrets — 저장소·정적 파일에 없음)

`NAVER_CLIENT_ID`, `NAVER_CLIENT_SECRET`, `NAVER_SEARCH_ACCESS_LICENSE_KEY`, `NAVER_SEARCH_SECRET_KEY`, `NAVER_SEARCH_CUSTOMER_ID`

## 황금키워드 날짜별 모음 (`/golden/`)

- 데이터 원본: 사용자 구글 독스 「키워드 」(`1u5e3R3-n4T3ZBZ6K9XW9kTdSsBpBdu4GWmLLxHsglq4`)의 `[YYYY-MM-DD 추가 N개]` 날짜별 수집 구역.
  검색 키워드·월검색량·블로그 문서수·출처 분류만 옮기고, 문서의 다른 내용은 옮기지 않는다.
- 카테고리(칩): `golden`(황금키워드) · `life`(생활/금융) · `knowledge`(지식/IT) · `issue`(이슈) · `shop`(쇼핑/쿠팡).
  규칙은 `tools/golden_core.py`의 `SOURCE_TO_CATEGORY` · `TOPIC_TO_CATEGORY`.
- JSON: `data/golden/index.json`(날짜 목록·카테고리·총계) + `data/golden/YYYY-MM-DD.json`(100개 항목).
  항목 필드: `rank, keyword, search, docs, ratio, category, source, topic, note`.
- 갱신(매일 22시 수집 후):
  ```bash
  gog --readonly docs export 1u5e3R3-n4T3ZBZ6K9XW9kTdSsBpBdu4GWmLLxHsglq4 --format txt --out tmp/golden-doc.txt
  python3 tools/sync_golden_from_doc.py --doc-file tmp/golden-doc.txt --date 2026-12-28
  python3 tools/build_golden.py   # public/golden/index.html · public/data/golden/* · sitemap lastmod
  git add -A && git commit -m '📚 황금키워드 2026-12-28 추가' && git push
  ```
  `sync_golden_from_doc.py`는 멱등(같은 날짜 덮어쓰기)이고, `build_golden.py`가 `public/`와 `sitemap.xml`을 갱신한다.
- `/golden/`은 최신 날짜 100개를 정적 HTML로 렌더(SEO)하고, `golden/golden.js`가 날짜 전환·카테고리 필터·실시간 검색·복사·`분석` 링크(`/?q=키워드`)를 처리한다.

## 로컬 실행·테스트

```bash
cd work/kw-analyzer
python3 tools/build_static.py && python3 tools/build_golden.py && python3 tools/make_og.py
python3 local_server.py --port 8793 --fresh      # env에 NAVER_* 키가 있으면 실제 API 호출
python3 tests/test_core.py
python3 tests/test_functions_js.py
python3 tests/test_api.py
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_golden_ui.py
```
