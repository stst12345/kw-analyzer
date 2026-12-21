#!/usr/bin/env python3
"""🔍 키워드 황금비율 판독기 — 실제 Chromium UI 종단 테스트 + 대표 스크린샷.

실행:
    LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_ui.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import threading
import time
import urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from local_server import create_server  # noqa: E402
from tests.fake_naver import FakeNaverClient  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

SHOTS = ROOT / "screenshots"
SHOTS.mkdir(exist_ok=True)
DATA = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SLOTS = DATA["adsense"]["slots"]
NOW = 1797834600000  # 2026-12-21 15:30 KST

passes = 0
fails: list[str] = []


def check(name, got, want):
    global passes
    if got == want:
        passes += 1
        print(f"  PASS {name}: {got}")
    else:
        fails.append(name)
        print(f"  FAIL {name}: {got!r} (기대 {want!r})")


def check_true(name, cond, detail=""):
    global passes
    if cond:
        passes += 1
        print(f"  PASS {name}" + (f" — {detail}" if detail else ""))
    else:
        fails.append(name)
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


def wait_until(page, expr, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        try:
            if page.evaluate(expr):
                return True
        except Exception:
            pass
        time.sleep(0.1)
    return False


def overflow_x(page):
    return page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")


def block_ads(route):
    if any(m in route.request.url for m in ("googlesyndication.com", "doubleclick.net", "googleadservices.com", "googletagservices.com")):
        route.abort()
    else:
        route.continue_()


def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="kw-ui-"))
    db = tmp / "ui.db"
    srv = create_server(port=0, db_path=db, fresh=True, now_ms=NOW, naver=FakeNaverClient())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ══════════════════════ A. 데스크톱 1440 ko-KR ══════════════════════
            print("== A. 데스크톱 1440 ko-KR ==")
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR", accept_downloads=True)
            ctx.route("**/*", block_ads)
            page = ctx.new_page()
            errs, apis = [], []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.on("request", lambda r: apis.append((r.method, r.url.split("/api/")[-1])) if "/api/" in r.url else None)

            page.goto(base + "/", wait_until="domcontentloaded")
            page.wait_for_selector("#kw-input")
            check_true("data-ready", wait_until(page, "document.documentElement.getAttribute('data-ready') === '1'"))
            check_true("보드 초기 로드", wait_until(page, "document.querySelector('#board-meta').textContent.includes('기준일')"))

            check("타이틀", page.title(), "키워드 황금비율 판독기 — 월검색량·블로그 문서수·포화도 등급 1초 판독")
            check("h1", page.inner_text("h1"), "키워드 황금비율 판독기")
            check("초기 결과 숨김", page.is_visible("#result"), False)
            check("초기 오류 숨김", page.is_visible("#kw-error"), False)
            check("예시 칩 5개", page.locator(".example-chip").count(), 5)
            check("예시 칩 1번", page.get_attribute(".example-chip >> nth=0", "data-keyword"), "중도상환수수료계산기")
            check("FAQ 6개", page.locator("details.faq-item").count(), 6)
            check("등급표 행 5개", page.locator(".grade-table tbody tr").count(), 5)
            check("등급 미터 세그먼트 5개", page.locator(".meter-seg").count(), 5)

            # 광고 슬롯 DOM
            slots_dom = page.evaluate(
                "() => Array.from(document.querySelectorAll('ins.adsbygoogle[data-ad-slot]')).map(i => ({slot: i.dataset.adSlot, layout: i.dataset.adLayout || null, format: i.dataset.adFormat || null, wrap: i.closest('.ad-wrap') ? i.closest('.ad-wrap').className : null}))"
            )
            check("광고 ins 3개", len(slots_dom), 3)
            check("광고 슬롯 순서", [s["slot"] for s in slots_dom], [SLOTS["top"], SLOTS["mid"], SLOTS["bottom"]])
            check("상단 디스플레이 auto", (slots_dom[0]["format"], slots_dom[0]["wrap"]), ("auto", "ad-wrap"))
            check("중간 인아티클 fluid", (slots_dom[1]["layout"], slots_dom[1]["format"], slots_dom[1]["wrap"]), ("in-article", "fluid", "ad-wrap ad-wrap-mid"))
            check("하단 멀티플렉스 autorelaxed", (slots_dom[2]["format"], slots_dom[2]["wrap"]), ("autorelaxed", "ad-wrap ad-wrap-bottom"))
            check("adsbygoogle 로더 1회", page.locator("script[src*='adsbygoogle.js']").count(), 1)
            check("push 큐 3개", page.evaluate("() => (window.adsbygoogle || []).length"), 3)
            check("광고 라벨 3개", page.locator(".ad-label").count(), 3)

            # 초기 보드 (씨앗)
            check("보드 씨앗 5행", page.locator("#board-niche tr").count(), 5)
            check_true("보드 1위 중도상환수수료계산기", "중도상환수수료계산기" in page.inner_text("#board-niche tr >> nth=0"), page.inner_text("#board-niche tr >> nth=0"))
            check_true("보드 씨앗 배지", page.locator("#board-niche .src-seed").count() == 5)
            check_true("보드 메타 기준일", "기준일 2026-12-21" in page.inner_text("#board-meta") and "추천 씨앗 키워드 5개" in page.inner_text("#board-meta"), page.inner_text("#board-meta"))
            check("인기 표 초기 숨김", page.is_visible("#board-popular-table"), False)
            page.screenshot(path=str(SHOTS / "ui-01-home.png"), full_page=False)

            # 보드 탭 전환
            page.click("#tab-popular")
            check("인기 탭: 인기 표 보임", page.is_visible("#board-popular-table"), True)
            check("인기 탭: 틈새 표 숨김", page.is_visible("#board-niche-table"), False)
            check("인기 탭: 빈 안내", page.is_visible("#board-popular-empty"), True)
            check("인기 탭 aria-selected", page.get_attribute("#tab-popular", "aria-selected"), "true")
            page.click("#tab-niche")
            check("틈새 탭 복귀", (page.is_visible("#board-niche-table"), page.is_visible("#board-popular-table")), (True, False))

            # FAQ 열기
            page.click("details.faq-item >> nth=0 >> summary")
            check("FAQ 첫 항목 열림", page.get_attribute("details.faq-item >> nth=0", "open"), "")

            # ── 검색: 연말정산환급금 ──
            page.fill("#kw-input", "연말정산환급금")
            page.click("#kw-submit")
            check_true("결과 표시", wait_until(page, "!document.getElementById('result').hidden && document.getElementById('result-keyword').textContent === '연말정산환급금'"))
            check("결과 키워드", page.inner_text("#result-keyword"), "연말정산환급금")
            check("등급 pill data-grade", page.get_attribute("#grade-pill", "data-grade"), "D")
            check("등급 글자", page.inner_text("#grade-letter"), "D")
            check("등급 이름", page.inner_text("#grade-label"), "포화")
            check("황금비율 표시", page.inner_text("#ratio-value"), "0.009")
            check("캐시 배지", page.inner_text("#cache-badge"), "방금 조회")
            check_true("등급 설명", "검색량보다 문서가 훨씬 많아요" in page.inner_text("#grade-desc"), page.inner_text("#grade-desc"))
            check("PC 월검색량", page.inner_text("#stat-pc"), "1,040회")
            check("모바일 월검색량", page.inner_text("#stat-mobile"), "2,450회")
            check("합계", page.inner_text("#stat-total"), "3,490회")
            check("블로그 문서수", page.inner_text("#stat-blog"), "389,397건")
            check("검색광고 경쟁", page.inner_text("#stat-comp"), "중간")
            check("월평균 클릭", page.inner_text("#stat-clicks"), "5회")
            check("활성 등급 세그먼트", page.inner_text(".meter-seg.is-active"), "D")
            check_true("마커 위치 설정", page.evaluate("() => document.getElementById('meter-marker').style.left") != "")
            check("연관 키워드 10행", page.locator("#related-body tr").count(), 10)
            check("연관 1위 키워드", page.inner_text("#related-body tr >> nth=0 >> .rel-keyword-btn"), "연말정산환급금계산기")
            check("연관 1위 합계", page.inner_text("#related-body tr >> nth=0 >> td >> nth=4"), "9,000")
            check("연관 10위 키워드", page.inner_text("#related-body tr >> nth=9 >> .rel-keyword-btn"), "관련키워드1")
            check("연관 빈 안내 숨김", page.is_visible("#related-empty"), False)
            check_true("URL ?q= 반영", "?q=" + urllib.parse.quote("연말정산환급금") in page.url, page.url)
            check_true("보드 조회 수 반영", wait_until(page, "document.getElementById('board-meta').textContent.includes('누적 조회 키워드 1개')"), page.inner_text("#board-meta"))
            page.screenshot(path=str(SHOTS / "ui-02-result.png"), full_page=False)

            # 연관 키워드 클릭 → 재판독
            page.click("#related-body tr >> nth=0 >> .rel-keyword-btn")
            check_true("연관 키워드 판독", wait_until(page, "document.getElementById('result-keyword').textContent === '연말정산환급금계산기'"))
            check("연관 판독 등급 B", page.inner_text("#grade-letter"), "B")
            check("연관 판독 비율", page.inner_text("#ratio-value"), "0.045")
            check("연관 판독 입력값", page.input_value("#kw-input"), "연말정산환급금계산기")
            check("연관 판독 등급 이름", page.inner_text("#grade-label"), "경쟁 보통")

            # 예시 칩 클릭 → 중도상환수수료계산기 (S)
            page.click(".example-chip[data-keyword='중도상환수수료계산기']")
            check_true("예시 칩 판독 S", wait_until(page, "document.getElementById('result-keyword').textContent === '중도상환수수료계산기'"))
            check("S 등급", (page.inner_text("#grade-letter"), page.inner_text("#grade-label")), ("S", "초틈새 블루오션"))
            check("S 비율", page.inner_text("#ratio-value"), "0.271")
            check("S 합계", page.inner_text("#stat-total"), "11,340회")
            check("S 문서수", page.inner_text("#stat-blog"), "41,881건")
            check("S 경쟁", page.inner_text("#stat-comp"), "낮음")
            check_true("S 설명", "1/5 이상" in page.inner_text("#grade-desc"), page.inner_text("#grade-desc"))
            check("S 활성 세그먼트", page.inner_text(".meter-seg.is-active"), "S")
            check_true("보드 1위 갱신", wait_until(page, "document.querySelector('#board-niche tr').textContent.includes('중도상환수수료계산기') && document.querySelector('#board-niche .lookups') !== null"), page.inner_text("#board-niche tr >> nth=0"))
            check_true("보드 1위 조회 1회", "1회" in page.inner_text("#board-niche tr >> nth=0"), page.inner_text("#board-niche tr >> nth=0"))
            page.click("#tab-popular")
            check_true("인기 보드에 조회 기록", page.locator("#board-popular tr").count() >= 1 and "중도상환수수료계산기" in page.inner_text("#board-popular"), page.inner_text("#board-popular"))
            check("인기 빈 안내 숨김", page.is_visible("#board-popular-empty"), False)
            page.screenshot(path=str(SHOTS / "ui-03-board.png"), full_page=False)
            page.click("#tab-niche")

            # ── 결과 복사 ──
            page.evaluate("() => { window.__copied = null; Object.defineProperty(navigator, 'clipboard', {value: {writeText: (t) => { window.__copied = t; return Promise.resolve(); }}, configurable: true}); }")
            page.click("#btn-copy")
            check_true("복사 피드백", wait_until(page, "document.getElementById('copy-feedback').textContent === '복사했어요!'"))
            copied = page.evaluate("() => window.__copied || ''")
            check_true("복사 텍스트 헤더", copied.startswith("[키워드 황금비율 판독기] 중도상환수수료계산기"), copied[:60])
            check_true("복사 텍스트 황금비율", "황금비율: 0.271" in copied and "합계 11,340회" in copied and "포화도 등급: S · 초틈새 블루오션".replace("초틈새", "초틈새") in copied)
            check_true("복사 텍스트 연관 키워드", "연관 키워드 TOP 3:" in copied and "1. 중도상환수수료계산" in copied)
            check_true("복사 텍스트 공유 링크", "https://kw.1yeol.com/?q=" in copied)

            # ── CSV 다운로드 ──
            with page.expect_download() as dl_info:
                page.click("#btn-csv")
            download = dl_info.value
            check("CSV 파일명", download.suggested_filename, "kw-중도상환수수료계산기.csv")
            csv_path = pathlib.Path(download.path())
            csv_text = csv_path.read_bytes().decode("utf-8-sig")
            lines = csv_text.split("\r\n")
            check("CSV 첫 줄", lines[0], "키워드,중도상환수수료계산기")
            check_true("CSV 황금비율 행", "황금비율(검색량÷문서수),0.27077" in lines)
            check_true("CSV 등급 행", "포화도 등급,S" in lines)
            check_true("CSV 연관 헤더", "순위,연관 키워드,PC 월검색량,모바일 월검색량,합계" in lines)
            check_true("CSV 연관 1위", "1,중도상환수수료계산,300,500,800" in lines)

            # ── 오류 응답(429) 배너 ──
            def rate_limited(route):
                route.fulfill(status=429, content_type="application/json; charset=utf-8",
                              body=json.dumps({"ok": False, "error": "rate_limited",
                                               "message": "짧은 시간에 너무 많이 조회했어요. 1분 뒤에 다시 시도해 주세요."}))
            page.route("**/api/analyze*", rate_limited)
            page.fill("#kw-input", "뽀모도로")
            page.click("#kw-submit")
            check_true("오류 배너 표시", wait_until(page, "!document.getElementById('kw-error').hidden"))
            check_true("오류 배너 문구", "1분 뒤에 다시 시도" in page.inner_text("#kw-error"), page.inner_text("#kw-error"))
            check("오류 시 이전 결과 유지", page.inner_text("#result-keyword"), "중도상환수수료계산기")
            check("오류 후 버튼 복구", page.inner_text("#kw-submit"), "황금비율 판독")
            page.unroute("**/api/analyze*", rate_limited)
            page.click("#kw-submit")
            check_true("재시도 성공", wait_until(page, "document.getElementById('result-keyword').textContent === '뽀모도로' && document.getElementById('kw-error').hidden"))
            check("뽀모도로 비율", page.inner_text("#ratio-value"), "0.073")
            check("뽀모도로 등급", page.inner_text("#grade-letter"), "A")

            # ── 공백 포함 키워드 ──
            page.fill("#kw-input", "세종 커튼")
            page.click("#kw-submit")
            check_true("공백 키워드 판독", wait_until(page, "document.getElementById('result-keyword').textContent === '세종 커튼'"))
            check("공백 키워드 합계", page.inner_text("#stat-total"), "950회")
            check("공백 키워드 문서수", page.inner_text("#stat-blog"), "129,738건")
            check("공백 키워드 비율", page.inner_text("#ratio-value"), "0.0073")
            check("공백 키워드 등급", page.inner_text("#grade-letter"), "D")

            # ── 데이터 없는 키워드 ──
            page.fill("#kw-input", "데이터없음")
            page.click("#kw-submit")
            check_true("데이터없음 판독", wait_until(page, "document.getElementById('result-keyword').textContent === '데이터없음'"))
            check("데이터없음 합계 0회", page.inner_text("#stat-total"), "0회")
            check("데이터없음 경쟁 —", page.inner_text("#stat-comp"), "—")
            check("데이터없음 연관 빈 안내", page.is_visible("#related-empty"), True)
            check("데이터없음 연관 0행", page.locator("#related-body tr").count(), 0)

            # ── 직접 URL ?q= 로 열기 ──
            page.goto(base + "/?q=" + urllib.parse.quote("청약가점계산기"), wait_until="domcontentloaded")
            check_true("?q= 자동 판독", wait_until(page, "!document.getElementById('result').hidden && document.getElementById('result-keyword').textContent === '청약가점계산기'"))
            check("?q= 등급", page.inner_text("#grade-letter"), "B")
            check("?q= 비율", page.inner_text("#ratio-value"), "0.040")
            check("?q= 입력값 채움", page.input_value("#kw-input"), "청약가점계산기")
            check_true("?q= 캐시 배지(이미 조회 없음)", page.inner_text("#cache-badge") in ("방금 조회", "7일 캐시"), page.inner_text("#cache-badge"))
            check_true("?q= 보드 로드", wait_until(page, "document.querySelector('#board-meta').textContent.includes('기준일')"))

            check("데스크톱 가로 넘침 0", overflow_x(page), 0)
            check("데스크톱 pageerror 0", errs, [])
            check_true("API 호출 기록 있음", any(a[1].startswith("analyze?keyword=") for a in apis), str(len(apis)))
            ctx.close()

            # ══════════════════════ B. 모바일 390×844 ══════════════════════
            print("== B. 모바일 390×844 ==")
            ctx_m = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ko-KR", device_scale_factor=2)
            ctx_m.route("**/*", block_ads)
            pm = ctx_m.new_page()
            errs_m = []
            pm.on("pageerror", lambda e: errs_m.append(str(e)))
            pm.goto(base + "/?q=" + urllib.parse.quote("중도상환수수료계산기"), wait_until="domcontentloaded")
            check_true("모바일 결과 표시", wait_until(pm, "!document.getElementById('result').hidden && document.getElementById('result-keyword').textContent === '중도상환수수료계산기'"))
            check("모바일 가로 넘침 0(상단)", overflow_x(pm), 0)
            check("모바일 등급 S", pm.inner_text("#grade-letter"), "S")
            check("모바일 비율", pm.inner_text("#ratio-value"), "0.271")
            check_true("모바일 연관 표 스크롤 컨테이너", pm.evaluate("() => { const t = document.querySelector('.related .table-scroll'); return t && t.scrollWidth >= t.clientWidth; }"))
            pm.evaluate("() => document.getElementById('board').scrollIntoView()")
            check("모바일 가로 넘침 0(보드)", overflow_x(pm), 0)
            pm.tap("#tab-popular")
            check("모바일 인기 탭 전환", pm.is_visible("#board-popular-table"), True)
            pm.tap("#tab-niche")
            check("모바일 틈새 탭 복귀", pm.is_visible("#board-niche-table"), True)
            pm.evaluate("() => window.scrollTo(0, 0)")
            pm.screenshot(path=str(SHOTS / "ui-04-mobile-top.png"), full_page=False)
            pm.evaluate("() => document.getElementById('result').scrollIntoView()")
            pm.screenshot(path=str(SHOTS / "ui-05-mobile-result.png"), full_page=False)
            check("모바일 pageerror 0", errs_m, [])
            ctx_m.close()

            # ══════════════════════ C. 개인정보·404 ══════════════════════
            print("== C. 개인정보·404 ==")
            ctx_p = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
            ctx_p.route("**/*", block_ads)
            pp = ctx_p.new_page()
            errs_p = []
            pp.on("pageerror", lambda e: errs_p.append(str(e)))
            pp.goto(base + "/privacy", wait_until="domcontentloaded")
            check("privacy h1", pp.inner_text("h1"), "개인정보처리방침")
            check_true("privacy 핵심 문구", all(k in pp.inner_text("main") for k in ("IP 해시", "7일", "AdSense", "네이버")))
            check("privacy 홈 링크", pp.locator("a[href='/']").count() >= 1, True)
            check("privacy 가로 넘침 0", overflow_x(pp), 0)
            pp.screenshot(path=str(SHOTS / "ui-06-privacy.png"), full_page=False)

            resp = pp.goto(base + "/does-not-exist", wait_until="domcontentloaded")
            check("404 상태", resp.status, 404)
            check("404 h1", pp.inner_text("h1"), "404")
            check("개인정보/404 pageerror 0", errs_p, [])
            ctx_p.close()

            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()

    print(f"\n== test_ui: {passes} PASS, {len(fails)} FAIL ==")
    if fails:
        print("FAILED:", fails)
        sys.exit(1)


if __name__ == "__main__":
    main()
