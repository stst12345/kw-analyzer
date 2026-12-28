#!/usr/bin/env python3
"""📚 황금키워드 날짜별 모음(/golden/) — 실제 Chromium UI 종단 테스트.

실행:
    LD_LIBRARY_PATH=/workspace/.libs/usr/lib/x86_64-linux-gnu python3 tests/test_golden_ui.py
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

GDIR = ROOT / "data" / "golden"
GINDEX = json.loads((GDIR / "index.json").read_text(encoding="utf-8"))
LATEST = GINDEX["latest"]
D27 = json.loads((GDIR / f"{LATEST}.json").read_text(encoding="utf-8"))
D26 = json.loads((GDIR / "2026-12-26.json").read_text(encoding="utf-8"))
D25 = json.loads((GDIR / "2026-12-25.json").read_text(encoding="utf-8"))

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
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="kw-golden-ui-"))
    db = tmp / "ui.db"
    srv = create_server(port=0, db_path=db, fresh=True, now_ms=NOW, naver=FakeNaverClient())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ══════════════════════ A. 데스크톱 1440 ══════════════════════
            print("== A. 데스크톱 1440 /golden/ ==")
            ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="ko-KR")
            ctx.route("**/*", block_ads)
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            page.goto(base + "/golden/", wait_until="domcontentloaded")
            check_true("data-ready", wait_until(page, "document.documentElement.getAttribute('data-ready') === '1'"))
            check("타이틀", page.title(), "황금키워드 날짜별 모음 — 매일 100개 수집 키워드 | kw.1yeol.com")
            check("h1", page.inner_text("h1"), "황금키워드 날짜별 모음")
            check("날짜 옵션 10개", page.locator("#date-select option").count(), 10)
            check("기본 날짜 최신", page.input_value("#date-select"), LATEST)
            check("기본 행 100개", page.locator("#golden-body tr").count(), 100)
            check("카테고리 칩 6개", page.locator("#category-chips .filter-chip").count(), 6)
            check("전체 칩 활성", page.get_attribute("#category-chips .filter-chip[data-cat='all']", "aria-pressed"), "true")
            check("상태 문구", page.inner_text("#golden-status"), "전체 100개 중 100개 표시")
            check_true("목록 제목", f"{LATEST} 황금키워드 100개" in page.inner_text("#list-title"), page.inner_text("#list-title"))
            check("생활/금융 칩 개수", page.inner_text("#category-chips .filter-chip[data-cat='life'] .chip-count"), str(D27["categories"]["life"]))

            # 광고 3슬롯
            slots_dom = page.evaluate(
                "() => Array.from(document.querySelectorAll('ins.adsbygoogle[data-ad-slot]')).map(i => ({slot: i.dataset.adSlot, layout: i.dataset.adLayout || null, format: i.dataset.adFormat || null, wrap: i.closest('.ad-wrap') ? i.closest('.ad-wrap').className : null}))"
            )
            check("광고 ins 3개", len(slots_dom), 3)
            check("광고 슬롯 순서", [s["slot"] for s in slots_dom], [SLOTS["top"], SLOTS["mid"], SLOTS["bottom"]])
            check("상단 auto", (slots_dom[0]["format"], slots_dom[0]["wrap"]), ("auto", "ad-wrap"))
            check("중간 in-article fluid", (slots_dom[1]["layout"], slots_dom[1]["format"], slots_dom[1]["wrap"]), ("in-article", "fluid", "ad-wrap ad-wrap-mid"))
            check("하단 autorelaxed", (slots_dom[2]["format"], slots_dom[2]["wrap"]), ("autorelaxed", "ad-wrap ad-wrap-bottom"))
            check("adsbygoogle 로더 1회", page.locator("script[src*='adsbygoogle.js']").count(), 1)
            check("push 큐 3개", page.evaluate("() => (window.adsbygoogle || []).length"), 3)
            check("광고 라벨 3개", page.locator(".ad-label").count(), 3)

            # 카테고리 필터
            page.click("#category-chips .filter-chip[data-cat='life']")
            check("생활/금융 필터 행", page.locator("#golden-body tr").count(), D27["categories"]["life"])
            check_true("생활/금융 상태 문구", f"생활/금융 {D27['categories']['life']}개" in page.inner_text("#golden-status"), page.inner_text("#golden-status"))
            check("생활/금융 칩 활성", page.get_attribute("#category-chips .filter-chip[data-cat='life']", "aria-pressed"), "true")
            page.click("#category-chips .filter-chip[data-cat='golden']")
            check("황금키워드 필터 행", page.locator("#golden-body tr").count(), D27["categories"]["golden"])
            check_true("필터 행 데이터 cat", page.evaluate("() => Array.from(document.querySelectorAll('#golden-body tr')).every(t => t.dataset.cat === 'golden')"))
            page.click("#category-chips .filter-chip[data-cat='all']")
            check("전체 필터 복귀", page.locator("#golden-body tr").count(), 100)

            # 실시간 검색
            q = "연말정산"
            expected_q = [it for it in D27["items"] if q.lower() in it["keyword"].lower()]
            page.fill("#golden-search", q)
            check_true("검색 결과 반영", wait_until(page, f"document.querySelectorAll('#golden-body tr').length === {len(expected_q)}"), str(len(expected_q)))
            check_true("검색 상태 문구", f"‘{q}’ 검색 결과 {len(expected_q)}개" in page.inner_text("#golden-status"), page.inner_text("#golden-status"))
            page.fill("#golden-search", "존재하지않는키워드xyz")
            check_true("검색 0건 빈 안내", wait_until(page, "!document.getElementById('golden-empty').hidden && document.querySelectorAll('#golden-body tr').length === 0"))
            page.fill("#golden-search", "")
            check_true("검색 지우면 복귀", wait_until(page, "document.querySelectorAll('#golden-body tr').length === 100"))

            # 날짜 전환
            page.select_option("#date-select", "2026-12-26")
            check_true("날짜 전환 12-26", wait_until(page, "document.getElementById('list-title').textContent.includes('2026-12-26') && document.querySelectorAll('#golden-body tr').length === 100"))
            check("12-26 생활/금융 칩 개수", page.inner_text("#category-chips .filter-chip[data-cat='life'] .chip-count"), str(D26["categories"]["life"]))
            check("12-26 첫 행 키워드", page.inner_text("#golden-body tr >> nth=0 >> .gk-keyword"), D26["items"][0]["keyword"])
            check_true("날짜 요약 갱신", "2026-12-26 · 100개" in page.inner_text("#date-summary"), page.inner_text("#date-summary"))
            check_true("URL date 반영", "date=2026-12-26" in page.url, page.url)

            # 복사 버튼
            page.evaluate("() => { window.__copied = null; Object.defineProperty(navigator, 'clipboard', {value: {writeText: (t) => { window.__copied = t; return Promise.resolve(); }}, configurable: true}); }")
            page.click("#golden-body tr >> nth=0 >> .mini-copy")
            check_true("복사 버튼 피드백", wait_until(page, "document.querySelector('#golden-body tr .mini-copy').textContent === '복사됨'"))
            check("복사된 키워드", page.evaluate("() => window.__copied"), D26["items"][0]["keyword"])

            # 분석 원클릭 → 판독기 자동 실행
            href = page.get_attribute("#golden-body tr >> nth=0 >> .mini-analyze", "href")
            want_kw = D26["items"][0]["keyword"]
            check("분석 링크 href", href, "/?q=" + urllib.parse.quote(want_kw, safe=""))
            page.click("#golden-body tr >> nth=0 >> .mini-analyze")
            check_true("판독기 이동·자동 실행", wait_until(page, "document.getElementById('result') && !document.getElementById('result').hidden && document.getElementById('result-keyword').textContent === %s" % json.dumps(want_kw), 15))
            check("판독기 입력값", page.input_value("#kw-input"), want_kw)
            check_true("판독기 URL q", "?q=" in page.url and "/golden" not in page.url, page.url)
            check("데스크톱 pageerror 0", errs, [])

            # 골든 페이지 다시 열어 스크린샷 + 가로 넘침
            page.goto(base + "/golden/", wait_until="domcontentloaded")
            check_true("재진입 data-ready", wait_until(page, "document.documentElement.getAttribute('data-ready') === '1'"))
            check("데스크톱 가로 넘침 0", overflow_x(page), 0)
            page.screenshot(path=str(SHOTS / "ui-07-golden-desktop.png"), full_page=False)
            ctx.close()

            # ══════════════════════ B. 모바일 390×844 + 딥링크 ══════════════════════
            print("== B. 모바일 390×844 /golden/?date=2026-12-25&cat=shop ==")
            ctx_m = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="ko-KR", device_scale_factor=2)
            ctx_m.route("**/*", block_ads)
            pm = ctx_m.new_page()
            errs_m = []
            pm.on("pageerror", lambda e: errs_m.append(str(e)))
            pm.goto(base + "/golden/?date=2026-12-25&cat=shop", wait_until="domcontentloaded")
            check_true("모바일 data-ready", wait_until(pm, "document.documentElement.getAttribute('data-ready') === '1'"))
            check("딥링크 날짜", pm.input_value("#date-select"), "2026-12-25")
            check("딥링크 카테고리 행", pm.locator("#golden-body tr").count(), D25["categories"]["shop"])
            check("딥링크 칩 활성", pm.get_attribute("#category-chips .filter-chip[data-cat='shop']", "aria-pressed"), "true")
            check("모바일 가로 넘침 0(상단)", overflow_x(pm), 0)
            check_true("모바일 목록 가로 넘침 없음", pm.evaluate("() => { const t = document.querySelector('#golden-list .table-scroll'); return t && t.scrollWidth <= t.clientWidth + 1; }"))
            check_true("모바일 행에 분석·복사 버튼 보임", pm.evaluate("() => { const tr = document.querySelector('#golden-body tr'); const a = tr.querySelector('.mini-analyze').getBoundingClientRect(); const b = tr.querySelector('.mini-copy').getBoundingClientRect(); return a.width > 0 && b.width > 0 && b.right <= window.innerWidth; }"))
            pm.evaluate("() => document.getElementById('golden-list').scrollIntoView()")
            check("모바일 가로 넘침 0(목록)", overflow_x(pm), 0)
            pm.evaluate("() => window.scrollTo(0, 0)")
            pm.screenshot(path=str(SHOTS / "ui-08-golden-mobile.png"), full_page=False)
            check("모바일 pageerror 0", errs_m, [])
            ctx_m.close()

            # ══════════════════════ C. 홈 네비 → /golden/ 이동 ══════════════════════
            print("== C. 홈 네비게이션 ==")
            ctx_h = browser.new_context(viewport={"width": 1440, "height": 900}, locale="ko-KR")
            ctx_h.route("**/*", block_ads)
            ph = ctx_h.new_page()
            errs_h = []
            ph.on("pageerror", lambda e: errs_h.append(str(e)))
            ph.goto(base + "/", wait_until="domcontentloaded")
            ph.wait_for_selector("#kw-input")
            check("홈 네비 황금키워드 링크", ph.locator(".site-nav a[href='/golden/']").count(), 1)
            check("홈 안내 카드 링크", ph.locator(".golden-promo-card a[href='/golden/']").count(), 1)
            ph.click(".site-nav a[href='/golden/']")
            check_true("네비 클릭 → /golden/", wait_until(ph, "document.documentElement.getAttribute('data-ready') === '1' && location.pathname === '/golden/'"))
            check("네비 이동 후 h1", ph.inner_text("h1"), "황금키워드 날짜별 모음")
            check("홈 네비 pageerror 0", errs_h, [])
            ctx_h.close()

            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()

    print(f"\n== test_golden_ui: {passes} PASS, {len(fails)} FAIL ==")
    if fails:
        print("FAILED:", fails)
        sys.exit(1)


if __name__ == "__main__":
    main()
