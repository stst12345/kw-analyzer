#!/usr/bin/env python3
"""🔍 키워드 황금비율 판독기 — 프론트엔드 코어 JS · 정적 산출물 검사 (Node 없이 QuickJS).

실행: python3 tests/test_functions_js.py
"""
from __future__ import annotations

import json
import pathlib
import re

import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
DATA = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SLOTS = DATA["adsense"]["slots"]

passes = 0
fails: list[str] = []


def check(name, got, want):
    global passes
    if got == want:
        passes += 1
    else:
        fails.append(name)
        print(f"  FAIL {name}: {got!r} (기대 {want!r})")


def check_true(name, cond, detail=""):
    global passes
    if cond:
        passes += 1
    else:
        fails.append(name)
        print(f"  FAIL {name}" + (f" — {detail}" if detail else ""))


def main():
    app_src = (PUBLIC / "app.js").read_text(encoding="utf-8")
    data_src = (PUBLIC / "data.js").read_text(encoding="utf-8")
    index_html = (PUBLIC / "index.html").read_text(encoding="utf-8")
    fn_src = (ROOT / "functions" / "api" / "[[path]].js").read_text(encoding="utf-8")

    ctx = quickjs.Context()
    ctx.eval("var window = globalThis;")
    ctx.eval(data_src)
    ctx.eval(app_src)
    ctx.eval(
        "var KW_FN = (function(){"
        + fn_src.replace("export ", "")
        + "\nreturn {normalizeKeyword,searchadKeyword,parseCount,computeRatio,gradeFor,buildResult,buildRelated,kstDayKey,SEED_KEYWORDS,getLimits};})();"
    )

    def js(expr):
        return json.loads(ctx.eval(f"JSON.stringify({expr})"))

    check("window.KWCore 노출", ctx.eval("typeof window.KWCore"), "object")
    check("KW_CONFIG 로드", js("KW_CONFIG.adsense.slots"), SLOTS)
    check("KW_CONFIG limits", js("KW_CONFIG.limits"), DATA["limits"])
    check("KW_CONFIG grades", js("KW_CONFIG.grades.map(g=>g.id)"), ["S", "A", "B", "C", "D"])
    check("KW_CONFIG examples", js("KW_CONFIG.examples"), DATA["examples"])

    # ── formatNumber ──
    for v, want in [(0, "0"), (999, "999"), (1000, "1,000"), (3490, "3,490"), (1234567, "1,234,567"),
                    (-1234, "-1,234"), (3490.4, "3,490"), (7670, "7,670"), (11340, "11,340")]:
        check(f"formatNumber {v}", js(f"KWCore.formatNumber({v})"), want)
    check("formatNumber NaN", js("KWCore.formatNumber(NaN)"), "0")
    check("formatNumber null", js("KWCore.formatNumber(null)"), "0")

    # ── formatRatio ──
    for v, want in [(0.27077, "0.271"), (0.07851, "0.079"), (0.07268, "0.073"), (0.04044, "0.040"),
                    (0.01466, "0.015"), (0.00896, "0.009"), (0.00078, "0.0008"), (0, "0"),
                    (1.234, "1.23"), (12, "12.00"), (0.2, "0.200"), (0.01, "0.010")]:
        check(f"formatRatio {v}", js(f"KWCore.formatRatio({v})"), want)
    check("formatRatio null", js("KWCore.formatRatio(null)"), "0")

    # ── normalizeKeyword (API JS와 동일) ──
    for c in ["  연말정산  환급금 ", "연말정산,환급금", "연말\x00정산\n환급금\t계산", "   ", "가" * 40, "가" * 41, "", "C++"]:
        check(f"normalizeKeyword {c[:10]!r}", js(f"KWCore.normalizeKeyword({json.dumps(c)})"), js(f"KW_FN.normalizeKeyword({json.dumps(c)})"))
    check("normalizeKeyword 연말정산 환급금", js("KWCore.normalizeKeyword('  연말정산  환급금 ')"), "연말정산 환급금")
    check("normalizeKeyword 41자 거부", js("KWCore.normalizeKeyword('가'.repeat(41))"), "")

    # ── gradeFor (API JS와 동일) ──
    grid = [(0.2, 1000), (0.19999, 1000), (0.07, 1000), (0.06999, 1000), (0.03, 1000), (0.02999, 1000),
            (0.01, 1000), (0.00999, 1000), (0, 1000), (0.2, 99), (0.07, 50), (0.25, 100), (9.99999, 10)]
    for ratio, total in grid:
        check(f"gradeFor({ratio},{total})", js(f"KWCore.gradeFor({ratio},{total})"), js(f"KW_FN.gradeFor({ratio},{total})"))
    check("gradeFor 0.2,1000 = S", js("KWCore.gradeFor(0.2,1000)"), "S")
    check("gradeFor 0.2,99 = B", js("KWCore.gradeFor(0.2,99)"), "B")
    check("gradeInfo S 라벨", js("KWCore.gradeInfo('S').label"), "초틈새 블루오션")
    check_true("gradeInfo A 설명 있음", bool(js("KWCore.gradeInfo('A').desc")))
    check("gradeInfo 미지정 라벨", js("KWCore.gradeInfo('Z').label"), "")

    # ── markerPercent ──
    check("marker 0", js("KWCore.markerPercent(0)"), 0)
    check_true("marker 0.01 ≈ 17", abs(js("KWCore.markerPercent(0.01)") - 17) < 0.01)
    check_true("marker 0.03 ≈ 30.2", abs(js("KWCore.markerPercent(0.03)") - 30.2) < 0.01)
    check_true("marker 0.07 ≈ 47.2", abs(js("KWCore.markerPercent(0.07)") - 47.2) < 0.01)
    check_true("marker 0.20 ≈ 69.8", abs(js("KWCore.markerPercent(0.20)") - 69.8) < 0.01)
    check_true("marker 0.5 = 100", abs(js("KWCore.markerPercent(0.5)") - 100) < 0.01)
    check_true("marker 0.9 상한 100", abs(js("KWCore.markerPercent(0.9)") - 100) < 0.01)
    seq = [js(f"KWCore.markerPercent({r})") for r in (0, 0.005, 0.01, 0.02, 0.03, 0.05, 0.07, 0.12, 0.2, 0.27, 0.5)]
    check_true("marker 단조 증가", all(seq[i] <= seq[i + 1] for i in range(len(seq) - 1)), str(seq))
    check_true("marker 0~100 범위", all(0 <= x <= 100 for x in seq))
    check("marker 음수 0", js("KWCore.markerPercent(-1)"), 0)

    # ── escapeHtml ──
    check("escapeHtml", js("KWCore.escapeHtml('<script>\"a\"&\\'b\\'</script>')"), "&lt;script&gt;&quot;a&quot;&amp;&#39;b&#39;&lt;/script&gt;")
    check("escapeHtml null", js("KWCore.escapeHtml(null)"), "")

    # ── parseQueryKeyword / shareUrl ──
    check("parseQuery 빈 값", js("KWCore.parseQueryKeyword('')"), "")
    check("parseQuery q 한글", js("KWCore.parseQueryKeyword('?q=%EC%97%B0%EB%A7%90%EC%A0%95%EC%82%B0%20%ED%99%98%EA%B8%89%EA%B8%88')"), "연말정산 환급금")
    check("parseQuery keyword", js("KWCore.parseQueryKeyword('?keyword=abc')"), "abc")
    check("parseQuery 다중 파라미터", js("KWCore.parseQueryKeyword('?x=1&q=abc')"), "abc")
    check("parseQuery 빈 q", js("KWCore.parseQueryKeyword('?q=')"), "")
    check("parseQuery 깨진 인코딩", js("KWCore.parseQueryKeyword('?q=%E0%A4%A')"), "")
    check("parseQuery 41자 거부", js("KWCore.parseQueryKeyword('?q=' + 'a'.repeat(41))"), "")
    check("shareUrl", js("KWCore.shareUrl('연말정산 환급금')"), "https://kw.1yeol.com/?q=%EC%97%B0%EB%A7%90%EC%A0%95%EC%82%B0%20%ED%99%98%EA%B8%89%EA%B8%88")
    check("shareUrl 영문", js("KWCore.shareUrl('C++')"), "https://kw.1yeol.com/?q=C%2B%2B")

    # ── csvCell / buildCopyText / buildCsv ──
    check("csvCell 일반", js("KWCore.csvCell('abc')"), "abc")
    check("csvCell 콤마", js("KWCore.csvCell('a,b')"), '"a,b"')
    check("csvCell 따옴표", js("KWCore.csvCell('a\"b')"), '"a""b"')
    check("csvCell 줄바꿈", js("KWCore.csvCell('a\\nb')"), '"a\nb"')
    check("csvCell null", js("KWCore.csvCell(null)"), "")

    kw_hwan = {
        "keyword": "연말정산환급금", "pc": 1040, "mobile": 2450, "total": 3490,
        "blogDocs": 389397, "ratio": 0.00896, "grade": "D", "gradeLabel": "포화",
        "compIdx": "중간", "avgPcClicks": 1.2, "avgMobileClicks": 3.4,
        "matched": True, "fetchedAt": "2026-12-21T06:30:00.000Z",
    }
    related = [
        {"keyword": "연말정산환급금계산기", "pc": 3000, "mobile": 6000, "total": 9000, "compIdx": "높음"},
        {"keyword": "연말정산,환급금조회", "pc": 1500, "mobile": 4000, "total": 5500, "compIdx": "중간"},
    ]
    copy_text = js(f"KWCore.buildCopyText({json.dumps(kw_hwan)}, {json.dumps(related)})")
    check_true("copyText 키워드", copy_text.startswith("[키워드 황금비율 판독기] 연말정산환급금"))
    check_true("copyText 월검색량", "PC 1,040회 / 모바일 2,450회 / 합계 3,490회" in copy_text)
    check_true("copyText 문서수", "블로그 문서수: 389,397건" in copy_text)
    check_true("copyText 황금비율", "황금비율: 0.009 (월검색량 ÷ 블로그 문서수)" in copy_text)
    check_true("copyText 등급", "포화도 등급: D · 포화" in copy_text)
    check_true("copyText 경쟁", "검색광고 경쟁: 중간" in copy_text)
    check_true("copyText 연관2", "2. 연말정산,환급금조회 — 합계 5,500회 (PC 1,500 / 모바일 4,000)" in copy_text)
    check_true("copyText 공유 링크", copy_text.endswith("https://kw.1yeol.com/?q=%EC%97%B0%EB%A7%90%EC%A0%95%EC%82%B0%ED%99%98%EA%B8%89%EA%B8%88"))
    check_true("copyText 연관 없음 처리", "연관 키워드" not in js(f"KWCore.buildCopyText({json.dumps(kw_hwan)}, [])"))

    csv = js(f"KWCore.buildCsv({json.dumps(kw_hwan)}, {json.dumps(related)})")
    lines = csv.split("\r\n")
    check("csv 헤더", lines[0], "키워드,연말정산환급금")
    check("csv PC", lines[1], "PC 월검색량,1040")
    check("csv 합계", lines[3], "월검색량 합계,3490")
    check("csv 문서수", lines[4], "블로그 문서수,389397")
    check("csv 황금비율", lines[5], "황금비율(검색량÷문서수),0.00896")
    check("csv 등급", lines[6], "포화도 등급,D")
    check("csv 등급이름", lines[7], "등급 이름,포화")
    check_true("csv 빈 줄", lines[13] == "")
    check("csv 연관 헤더", lines[14], "순위,연관 키워드,PC 월검색량,모바일 월검색량,합계")
    check("csv 연관 1", lines[15], "1,연말정산환급금계산기,3000,6000,9000")
    check("csv 연관 콤마 인용", lines[16], '2,"연말정산,환급금조회",1500,4000,5500')
    check_true("csv BOM 미포함(UI에서 추가)", not csv.startswith("\ufeff"))

    # ── 정적 HTML: app.js가 쓰는 필수 id 존재 ──
    ids = set(re.findall(r"getElementById\('([^']+)'\)", app_src)) | set(re.findall(r"\$\('([^']+)'\)", app_src))
    for el_id in sorted(ids):
        check_true(f"index.html id #{el_id}", f'id="{el_id}"' in index_html)
    check_true("app.js가 쓰는 필수 id 수", len(ids) >= 25, str(len(ids)))

    # ── 정적 HTML 구조 ──
    check_true("index.html h1", "<h1>키워드 황금비율 판독기</h1>" in index_html)
    check_true("index.html 폼", '<form id="search-form"' in index_html and 'id="kw-input"' in index_html)
    check_true("index.html 예시 칩 5", index_html.count('class="example-chip"') == 5)
    check_true("index.html FAQ details", index_html.count('<details class="faq-item">') == 6)
    check_true("index.html 등급표 S~D", all(f'data-grade="{g}"' in index_html for g in "SABCD"))
    check_true("index.html 광고 슬롯", all(f'data-ad-slot="{s}"' in index_html for s in SLOTS.values()))
    check_true("index.html ad-label", index_html.count('class="ad-label"') == 3)
    check_true("index.html 자동광고 로더 1회", index_html.count("adsbygoogle.js?client=ca-pub-3132562341790872") == 1)
    check_true("index.html push 3회", index_html.count("(adsbygoogle = window.adsbygoogle || []).push({});") == 3)
    check_true("index.html viewport", 'name="viewport" content="width=device-width, initial-scale=1"' in index_html)
    check_true("index.html 푸터 고지", "네이버와 제휴·보증 관계가 없는 독립 도구" in index_html)
    check_true("index.html 개인정보 링크", 'href="/privacy"' in index_html)
    check_true("app.js DOMContentLoaded 진입", "DOMContentLoaded" in app_src and "function init()" in app_src)
    check_true("app.js fetch 경로", "/api/analyze?keyword=" in app_src and "/api/trending" in app_src)
    check_true("app.js 결과 복사 버튼 연결", "btn-copy" in app_src and "btn-csv" in app_src)
    check_true("app.js CSV BOM", "\\uFEFF" in app_src)
    check_true("app.js 광고 코드 없음", "adsbygoogle" not in app_src)
    check_true("app.js 비밀값 없음", all(k not in app_src for k in ("NAVER_", "X-Signature", "cfut_", "X-Naver")))

    print(f"\n== test_functions_js: {passes} PASS, {len(fails)} FAIL ==")
    if fails:
        print("FAILED:", fails)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
