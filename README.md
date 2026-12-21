# 🔍 kw-analyzer — 키워드 황금비율 판독기 (kw.1yeol.com)

키워드 하나를 입력하면 1초 만에 **PC·모바일 월검색량 · 네이버 블로그 문서수 · 황금비율(검색량÷문서수) · 포화도 등급(S/A/B/C/D) · 연관 키워드 TOP 10**을 판독하는 무료 틈새 키워드 도구.

- 라이브: https://kw.1yeol.com
- 파이프라인: GitHub `stst12345/kw-analyzer` → Cloudflare Pages `kw-analyzer` (Functions + D1 `kw-analyzer-db`) → `kw.1yeol.com` + 애드센스 전용 3슬롯

## 구조

| 경로 | 설명 |
|---|---|
| `data/site_data.json` | 단일 원본(사이트·애드센스 슬롯·한도·등급·FAQ·예시) |
| `tools/build_static.py` | `public/index.html`·`public/data.js` 생성 |
| `tools/make_og.py` | `public/og-image.png`(1200×630) 생성 |
| `public/` | 정적 페이지 (`index.html`, `privacy.html`, `app.js`, `style.css`, `robots.txt`, `sitemap.xml`, `ads.txt`, `404.html`, `_headers`) |
| `functions/api/[[path]].js` | Cloudflare Pages Functions API (`/api/health`, `/api/config`, `/api/analyze`, `/api/trending`) |
| `local_server.py` | 로컬 SQLite(D1 에뮬레이션) 서버 — 같은 API 계약 |
| `schema.sql` | D1 스키마 (`kw_cache`, `kw_lookups`, `rate_events`, `api_usage`) |
| `tests/` | `test_core.py`(215) · `test_functions_js.py`(154) · `test_api.py`(158) · `test_ui.py`(123) |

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

## 로컬 실행·테스트

```bash
cd work/kw-analyzer
python3 tools/build_static.py && python3 tools/make_og.py
python3 local_server.py --port 8793 --fresh      # env에 NAVER_* 키가 있으면 실제 API 호출
python3 tests/test_core.py
python3 tests/test_functions_js.py
python3 tests/test_api.py
LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
```
