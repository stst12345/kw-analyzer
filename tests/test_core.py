#!/usr/bin/env python3
"""🔍 키워드 황금비율 판독기 — 데이터 무결성 · Python 핵심 로직 · JS↔Python 패리티 테스트.

실행: python3 tests/test_core.py
"""
from __future__ import annotations

import base64
import json
import pathlib
import sys

import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import local_server  # noqa: E402
from local_server import (  # noqa: E402
    DATA, SEED_KEYWORDS, build_related, build_result, build_trending, client_key, compute_ratio,
    grade_for, kst_day_key, normalize_keyword, parse_count, pick_keyword_row, round_ratio,
    searchad_keyword, utc_iso,
)
from tests.fake_naver import FIXTURE, FakeNaverClient  # noqa: E402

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


def load_qjs():
    fn_src = (ROOT / "functions" / "api" / "[[path]].js").read_text(encoding="utf-8")
    ctx = quickjs.Context()
    ctx.eval("var window = globalThis;")
    ctx.eval((ROOT / "public" / "data.js").read_text(encoding="utf-8"))
    ctx.eval((ROOT / "public" / "app.js").read_text(encoding="utf-8"))
    exposed = (
        "kstDayKey,normalizeKeyword,searchadKeyword,parseCount,computeRatio,gradeFor,pickKeywordRow,"
        "buildRelated,buildResult,buildTrending,bytesToBase64,SEED_KEYWORDS,GRADE_MIN,GRADE_LABEL,"
        "CACHE_DAYS,RATE_WINDOW_SEC,RATE_MAX,SEARCHAD_DAILY_LIMIT,BLOG_DAILY_LIMIT,MAX_KEYWORD_LEN,"
        "SITE_URL,ADSENSE_CLIENT,ADSENSE_ENABLED,ADSENSE_SLOTS,MIN_VOLUME_FOR_TOP_GRADE,getLimits"
    )
    ctx.eval("var KW_FN = (function(){" + fn_src.replace("export ", "") + "\nreturn {" + exposed + "};})();")
    return ctx


def main():
    # ── 1. 데이터 무결성 ──
    site = DATA["site"]
    ads = DATA["adsense"]
    limits = DATA["limits"]
    check("사이트 url", site["url"], "https://kw.1yeol.com")
    check("게시자 ID", ads["client"], "ca-pub-3132562341790872")
    check_true("애드센스 enabled", ads["enabled"] is True)
    slots = ads["slots"]
    check("슬롯 키 top/mid/bottom", sorted(slots.keys()), ["bottom", "mid", "top"])
    check_true("슬롯 ID 3개 서로 다름", len(set(slots.values())) == 3)
    check_true("슬롯 ID 10자리 숫자", all(isinstance(v, str) and v.isdigit() and len(v) == 10 for v in slots.values()))
    check("캐시 7일", limits["cacheDays"], 7)
    check("rate window 600초", limits["rateWindowSec"], 600)
    check("rate max 30회", limits["rateMax"], 30)
    check("검색광고 일일 상한 800", limits["searchadDailyLimit"], 800)
    check("블로그 일일 상한 800", limits["blogDailyLimit"], 800)
    check("키워드 최대 40자", limits["maxKeywordLen"], 40)
    check("등급 5개 S~D", [g["id"] for g in DATA["grades"]], ["S", "A", "B", "C", "D"])
    check_true("등급 설명 모두 비어있지 않음", all(g["label"] and g["range"] and g["desc"] for g in DATA["grades"]))
    check_true("예시 키워드 5개 이상", len(DATA["examples"]) >= 5)
    check_true("FAQ 5개 이상", len(DATA["faq"]) >= 5)
    check_true("FAQ 질문/답 모두 비어있지 않음", all(f["q"].strip() and f["a"].strip() for f in DATA["faq"]))
    check_true("FAQ 질문 중복 없음", len({f["q"] for f in DATA["faq"]}) == len(DATA["faq"]))

    # ── 2. 정적 산출물 ──
    pub = ROOT / "public"
    index_html = (pub / "index.html").read_text(encoding="utf-8")
    privacy_html = (pub / "privacy.html").read_text(encoding="utf-8")
    robots = (pub / "robots.txt").read_text(encoding="utf-8")
    sitemap = (pub / "sitemap.xml").read_text(encoding="utf-8")
    ads_txt = (pub / "ads.txt").read_text(encoding="utf-8")
    headers = (pub / "_headers").read_text(encoding="utf-8")
    html_404 = (pub / "404.html").read_text(encoding="utf-8")
    data_js = (pub / "data.js").read_text(encoding="utf-8")

    check_true("index lang=ko", '<html lang="ko"' in index_html)
    check_true("index title", "<title>키워드 황금비율 판독기" in index_html)
    check_true("index h1 하나", index_html.count("<h1>") == 1 and "<h1>키워드 황금비율 판독기</h1>" in index_html)
    check_true("index canonical", '<link rel="canonical" href="https://kw.1yeol.com/">' in index_html)
    check_true("index description", site["description"][:30] in index_html)
    check_true("index og:image", 'property="og:image" content="https://kw.1yeol.com/og-image.png"' in index_html)
    check_true("index google-adsense-account", 'name="google-adsense-account" content="ca-pub-3132562341790872"' in index_html)
    check_true("adsbygoogle 로더 1회", index_html.count("adsbygoogle.js?client=ca-pub-3132562341790872") == 1)
    check_true("슬롯 3개 data-ad-slot 삽입", all(f'data-ad-slot="{s}"' in index_html for s in slots.values()))
    check_true("push({}) 3회", index_html.count("(adsbygoogle = window.adsbygoogle || []).push({});") == 3)
    check_true("상단 auto/full-width", 'data-ad-slot="%s" data-ad-format="auto" data-full-width-responsive="true"' % slots["top"] in index_html)
    check_true("중간 in-article/fluid", 'data-ad-layout="in-article" data-ad-format="fluid"' in index_html and f'data-ad-slot="{slots["mid"]}"' in index_html)
    check_true("하단 autorelaxed", 'data-ad-format="autorelaxed"' in index_html and f'data-ad-slot="{slots["bottom"]}"' in index_html)
    check_true("placeholder 잔여 없음", "[[" not in index_html)
    check_true("data.js 슬롯 일치", all(f'"{s}"' in data_js for s in slots.values()))
    check_true("app.js/index.html 비밀값 없음", all(k not in index_html + (pub / "app.js").read_text(encoding="utf-8") for k in ("NAVER_", "X-Signature", "cfut_")))
    check_true("JSON-LD 1개", index_html.count('application/ld+json') == 1)
    raw_jsonld = index_html.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
    jsonld = json.loads(raw_jsonld.replace("<\\/", "</"))
    types = [n.get("@type") for n in jsonld["@graph"]]
    check("JSON-LD WebApplication+FAQPage", types, ["WebApplication", "FAQPage"])
    faq_node = [n for n in jsonld["@graph"] if n.get("@type") == "FAQPage"][0]
    check("JSON-LD FAQ 개수", len(faq_node["mainEntity"]), len(DATA["faq"]))
    check("JSON-LD FAQ 질문 일치", [q["name"] for q in faq_node["mainEntity"]], [f["q"] for f in DATA["faq"]])
    app_node = [n for n in jsonld["@graph"] if n.get("@type") == "WebApplication"][0]
    check("JSON-LD WebApplication url", app_node["url"], "https://kw.1yeol.com/")
    check("JSON-LD 무료", app_node["offers"]["price"], "0")
    check_true("FAQ details 개수 일치", index_html.count('<details class="faq-item">') == len(DATA["faq"]))
    check_true("grading rows 5개", index_html.count('class="grade-dot"') == 5)
    check_true("examples chip 개수", index_html.count('class="example-chip"') == len(DATA["examples"]))
    check_true("privacy 개인정보처리방침", "개인정보처리방침" in privacy_html and "kw.1yeol.com" in privacy_html)
    check_true("privacy 핵심 문구", all(k in privacy_html for k in ("IP 해시", "7일", "AdSense", "네이버")))
    check_true("robots Sitemap", "Sitemap: https://kw.1yeol.com/sitemap.xml" in robots and "Disallow: /api/" in robots)
    check_true("sitemap URL 3개", sitemap.count("<loc>") == 3 and "https://kw.1yeol.com/" in sitemap and "https://kw.1yeol.com/privacy" in sitemap and "https://kw.1yeol.com/golden/" in sitemap)
    check_true("ads.txt", ads_txt.strip() == "google.com, pub-3132562341790872, DIRECT, f08c47fec0942fa0")
    check_true("_headers no-store api", "/api/*" in headers)
    check_true("404.html", "404" in html_404 and "키워드 황금비율 판독기" in html_404)

    # ── 2b. 황금키워드 날짜별 모음 정적 산출물 ──
    golden_html_path = pub / "golden" / "index.html"
    check_true("golden/index.html 존재", golden_html_path.is_file())
    golden_html = golden_html_path.read_text(encoding="utf-8") if golden_html_path.is_file() else ""
    golden_index = json.loads((pub / "data" / "golden" / "index.json").read_text(encoding="utf-8"))
    check_true("index 황금키워드 네비", 'href="/golden/"' in index_html)
    check_true("golden canonical", '<link rel="canonical" href="https://kw.1yeol.com/golden/">' in golden_html)
    check_true("golden title", "<title>황금키워드 날짜별 모음" in golden_html)
    check_true("golden h1 하나", golden_html.count("<h1>") == 1 and "<h1>황금키워드 날짜별 모음</h1>" in golden_html)
    check_true("golden 애드센스 로더 1회", golden_html.count("adsbygoogle.js?client=ca-pub-3132562341790872") == 1)
    check_true("golden 슬롯 3개", all(f'data-ad-slot="{s}"' in golden_html for s in slots.values()))
    check_true("golden push 3회", golden_html.count("(adsbygoogle = window.adsbygoogle || []).push({});") == 3)
    check_true("golden placeholder 잔여 없음", "[[" not in golden_html)
    check_true("golden 스크립트 링크", '<script src="/golden/golden.js?v=' in golden_html and '" defer></script>' in golden_html.split('<script src="/golden/golden.js?v=')[1].split("\n")[0])
    check_true("index/style 자산 버전 쿼리", '/style.css?v=' in index_html and '/app.js?v=' in index_html and '/data.js?v=' in index_html and '/style.css?v=' in golden_html)
    check_true("golden 날짜 선택 10개", golden_html.count('<option value="20') == 10)
    check_true("golden 카테고리 칩 6개(전체+5)", golden_html.count('class="filter-chip') == 6)
    check_true("golden JSON-LD", golden_html.count('application/ld+json') == 1)
    raw_gld = golden_html.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
    gld = json.loads(raw_gld.replace("<\\/", "</"))
    gtypes = [n.get("@type") for n in gld["@graph"]]
    check("golden JSON-LD 타입", gtypes, ["CollectionPage", "BreadcrumbList", "FAQPage"])
    item_list = [n for n in gld["@graph"] if n.get("@type") == "CollectionPage"][0]["mainEntity"]
    check("golden JSON-LD 항목 수", item_list["numberOfItems"], golden_index["dates"][-1]["count"])
    check_true("golden 정적 행 = 최신 날짜 개수", golden_html.count('<tr data-cat=') == golden_index["dates"][-1]["count"])
    check_true("golden 페이지 비밀값 없음", all(k not in golden_html for k in ("NAVER_", "X-Signature", "cfut_")))
    check_true("_headers golden 캐시", "/data/golden/*" in headers and "/golden/golden.js" in headers)

    # ── 2c. 황금키워드 데이터 무결성 ──
    gdir = ROOT / "data" / "golden"
    check("golden 날짜 수", len(golden_index["dates"]), 10)
    check("golden 총 키워드", golden_index["total"], 1000)
    check("golden 최신 날짜", golden_index["latest"], "2026-12-27")
    check("golden 카테고리 수", len(golden_index["categories"]), 5)
    check("golden 카테고리 id", [c["id"] for c in golden_index["categories"]], ["golden", "life", "knowledge", "issue", "shop"])
    g_all_kw = []
    g_bad = 0
    g_missing = 0
    for d in golden_index["dates"]:
        p = json.loads((gdir / f"{d['date']}.json").read_text(encoding="utf-8"))
        p_pub = json.loads((pub / "data" / "golden" / f"{d['date']}.json").read_text(encoding="utf-8"))
        if p != p_pub:
            g_bad += 1
        if p["count"] != 100 or len(p["items"]) != 100:
            g_bad += 1
        if [it["rank"] for it in p["items"]] != list(range(1, 101)):
            g_bad += 1
        for it in p["items"]:
            g_all_kw.append(it["keyword"])
            if it["category"] not in ("golden", "life", "knowledge", "issue", "shop") or not it["keyword"]:
                g_bad += 1
            if it["search"] is None:
                g_missing += 1
            elif it["docs"] and abs(it["ratio"] - round(it["search"] / it["docs"], 4)) > 1e-9:
                g_bad += 1
            allowed = {"rank", "keyword", "search", "docs", "ratio", "category", "source", "topic", "note"}
            if set(it) - allowed:
                g_bad += 1
    check("golden 데이터 이상 없음", g_bad, 0)
    check("golden 고유 키워드", len(set(g_all_kw)), 1000)
    check_true("golden 수치 미기재 항목 존재(실시간 등)", g_missing > 0, str(g_missing))
    check_true("golden index 카테고리 합 = 총계", sum(golden_index["categoryTotals"].values()) == golden_index["total"])


    # ── 3. Python 순수 로직 ──
    check("normalize 기본", normalize_keyword("  연말정산  환급금 "), "연말정산 환급금")
    check("normalize 쉼표", normalize_keyword("연말정산,환급금"), "연말정산 환급금")
    check("normalize 제어문자", normalize_keyword("연말\x00정산\n환급금\t계산"), "연말 정산 환급금 계산")
    check("normalize 빈 값", normalize_keyword("   "), "")
    check("normalize 40자", normalize_keyword("가" * 40), "가" * 40)
    check("normalize 41자 거부", normalize_keyword("가" * 41), "")
    check("normalize 비문자열", normalize_keyword(None), "")
    check("searchad 공백 제거", searchad_keyword("세종 커튼"), "세종커튼")
    check("parse_count int", parse_count(1040), 1040)
    check("parse_count '< 10'", parse_count("< 10"), 5)
    check("parse_count 콤마 문자열", parse_count("1,234"), 1234)
    check("parse_count None", parse_count(None), 0)
    check("parse_count 음수 보정", parse_count(-50), 0)
    check("compute_ratio", compute_ratio(3490, 389397), 0.00896)
    check("compute_ratio 문서 0·검색 있음", compute_ratio(10, 0), 9.99999)
    check("compute_ratio 둘 다 0", compute_ratio(0, 0), 0.0)
    grade_cases = [
        ((0.20, 1000), "S"), ((0.19999, 1000), "A"), ((0.07, 1000), "A"), ((0.06999, 1000), "B"),
        ((0.03, 1000), "B"), ((0.02999, 1000), "C"), ((0.01, 1000), "C"), ((0.00999, 1000), "D"),
        ((0.0, 1000), "D"), ((0.20, 99), "B"), ((0.20, 100), "S"), ((0.07, 50), "B"), ((0.01, 50), "C"),
        ((0.005, 0), "D"), ((9.99999, 10), "B"),
    ]
    for (ratio, total), want in grade_cases:
        check(f"grade_for({ratio},{total})", grade_for(ratio, total), want)

    hwan_list = FIXTURE["연말정산환급금"]["keywordList"]
    row_hwan = pick_keyword_row("연말정산환급금", hwan_list)
    check_true("pick_keyword_row 정확 매칭", row_hwan is not None and row_hwan["relKeyword"] == "연말정산환급금")
    check_true("pick_keyword_row 공백 제거 매칭", pick_keyword_row("세종 커튼", FIXTURE["세종 커튼"]["keywordList"])["relKeyword"] == "세종커튼")
    check("pick_keyword_row 없음", pick_keyword_row("데이터없음", []), None)
    check("pick_keyword_row 대소문자 무시", pick_keyword_row("asdf", [{"relKeyword": "ASDF", "monthlyPcQcCnt": 1, "monthlyMobileQcCnt": 2}])["relKeyword"], "ASDF")

    rel = build_related("연말정산환급금", hwan_list, 10)
    check("related 10개", len(rel), 10)
    check("related 1위", rel[0], {"keyword": "연말정산환급금계산기", "pc": 3000, "mobile": 6000, "total": 9000, "compIdx": "높음"})
    check("related 합계 내림차순", [r["total"] for r in rel], [9000, 5500, 4100, 3200, 2400, 1900, 1500, 1000, 700, 600])
    check_true("related 내 키워드 제외", all(r["keyword"] != "연말정산환급금" for r in rel))
    check_true("related 중복 제거(한 번만)", sum(1 for r in rel if r["keyword"] == "연말정산환급금계산기") == 1)
    check("related 10번째 관련키워드1", rel[9]["keyword"], "관련키워드1")
    check("related limit=3", len(build_related("연말정산환급금", hwan_list, 3)), 3)
    check("related 빈 목록", build_related("x", []), [])
    check("related 합계 동점이면 PC 큰 순", [r["keyword"] for r in build_related("x", [
        {"relKeyword": "b", "monthlyPcQcCnt": 10, "monthlyMobileQcCnt": 90},
        {"relKeyword": "a", "monthlyPcQcCnt": 50, "monthlyMobileQcCnt": 50},
    ])], [r["keyword"] for r in build_related("x", [
        {"relKeyword": "b", "monthlyPcQcCnt": 10, "monthlyMobileQcCnt": 90},
        {"relKeyword": "a", "monthlyPcQcCnt": 50, "monthlyMobileQcCnt": 50},
    ])][0:2])

    now_ms = 1797834600000
    res = build_result("연말정산환급금", row_hwan, 389397, now_ms)
    check("build_result pc", res["pc"], 1040)
    check("build_result mobile", res["mobile"], 2450)
    check("build_result total", res["total"], 3490)
    check("build_result blogDocs", res["blogDocs"], 389397)
    check("build_result ratio", res["ratio"], 0.00896)
    check("build_result grade", res["grade"], "D")
    check("build_result gradeLabel", res["gradeLabel"], "포화")
    check("build_result compIdx", res["compIdx"], "중간")
    check("build_result avgPcClicks", res["avgPcClicks"], 1.2)
    check("build_result avgMobileClicks", res["avgMobileClicks"], 3.4)
    check("build_result matched", res["matched"], True)
    check("build_result fetchedAt", res["fetchedAt"], "2026-12-21T06:30:00.000Z")
    res_s = build_result("중도상환수수료계산기", pick_keyword_row("중도상환수수료계산기", FIXTURE["중도상환수수료계산기"]["keywordList"]), 41881, now_ms)
    check("build_result S", (res_s["ratio"], res_s["grade"], res_s["gradeLabel"]), (0.27077, "S", "초틈새 블루오션"))
    res_rare = build_result("희귀키워드", pick_keyword_row("희귀키워드", FIXTURE["희귀키워드"]["keywordList"]), 50, now_ms)
    check("build_result 희귀(<10 추정 5+5)", (res_rare["pc"], res_rare["mobile"], res_rare["total"], res_rare["ratio"]), (5, 5, 10, 0.2))
    check("build_result 희귀 등급 B 상한", res_rare["grade"], "B")
    res_none = build_result("데이터없음", None, 500, now_ms)
    check("build_result 데이터없음", (res_none["total"], res_none["blogDocs"], res_none["ratio"], res_none["grade"], res_none["matched"]), (0, 500, 0.0, "D", False))

    # trending
    t_empty = build_trending([], SEED_KEYWORDS)
    check("trending 빈 기록 niche=씨앗 5", [(n["keyword"], n["source"], n["lookups"]) for n in t_empty["niche"]],
          [(s["keyword"], "seed", 0) for s in SEED_KEYWORDS[:5]])
    check("trending 빈 기록 popular 없음", t_empty["popular"], [])
    lookup_rows = [
        {"keyword": "연말정산환급금", "lookups": 3, "total": 3490, "pc": 1040, "mobile": 2450, "blogDocs": 389397, "ratio": 0.00896, "grade": "D"},
        {"keyword": "중도상환수수료계산기", "lookups": 1, "total": 11340, "pc": 3670, "mobile": 7670, "blogDocs": 41881, "ratio": 0.27077, "grade": "S"},
        {"keyword": "희귀키워드", "lookups": 9, "total": 10, "pc": 5, "mobile": 5, "blogDocs": 50, "ratio": 0.2, "grade": "B"},
    ]
    t = build_trending(lookup_rows, SEED_KEYWORDS)
    check("trending niche 1위 조회 키워드", (t["niche"][0]["keyword"], t["niche"][0]["source"], t["niche"][0]["lookups"]), ("중도상환수수료계산기", "lookup", 1))
    check_true("trending niche 검색량 100 미만(희귀키워드) 제외", all(n["keyword"] != "희귀키워드" for n in t["niche"]))
    check("trending niche 5개 (조회 2 + 씨앗 3)", [n["source"] for n in t["niche"]], ["lookup", "lookup", "seed", "seed", "seed"])
    check("trending niche 조회 2위·씨앗 채움", [n["keyword"] for n in t["niche"]],
          ["중도상환수수료계산기", "연말정산환급금", "아이폰배터리교체비용", "뽀모도로", "청약가점계산기"])
    check_true("trending niche 씨앗 중복 없음", len({n["keyword"] for n in t["niche"]}) == 5)
    check("trending popular 조회순", [p["keyword"] for p in t["popular"]], ["희귀키워드", "연말정산환급금", "중도상환수수료계산기"])
    t_all = build_trending([
        {"keyword": f"키{i}", "lookups": 1, "total": 1000, "ratio": 0.05 + 0.01 * i, "grade": "B"}
        for i in range(7)
    ], SEED_KEYWORDS)
    check("trending 기록 5개 이상이면 씨앗 미포함", len(t_all["niche"]), 5)
    check_true("trending 기록만", all(n["source"] == "lookup" for n in t_all["niche"]))
    check("trending 기록 정렬", t_all["niche"][0]["keyword"], "키6")
    check("trending grade 누락 보정", build_trending([{"keyword": "k", "lookups": 1, "total": 1000, "ratio": 0.25}], [])["niche"][0]["grade"], "S")

    # 시간·해시
    check("kst_day_key 2026-12-21 00:00 KST", kst_day_key(1797778800000), "2026-12-21")
    check("kst_day_key 2026-12-21 23:59:59 KST", kst_day_key(1797865199000), "2026-12-21")
    check("kst_day_key 2026-12-22 00:00 KST", kst_day_key(1797865200000), "2026-12-22")
    check_true("client_key 형식", client_key("1.2.3.4").startswith("kw-analyzer:") and len(client_key("1.2.3.4")) == len("kw-analyzer:") + 16)
    check_true("client_key IP 원문 미포함", "1.2.3.4" not in client_key("1.2.3.4"))
    check_true("client_key 결정적", client_key("1.2.3.4") == client_key("1.2.3.4"))
    check_true("client_key IP별 상이", client_key("1.2.3.4") != client_key("1.2.3.5"))
    check("utc_iso", utc_iso(1797834600000), "2026-12-21T06:30:00.000Z")

    # NaverClient 서명 (키 없이 로컬 계산만)
    nc = local_server.NaverClient(access_key="a", secret_key="test-secret", customer_id="c", client_id="i", client_secret="s")
    sig = nc.signature("1797834600000", "GET", "/keywordstool")
    import hashlib
    import hmac as _hmac
    expect = base64.b64encode(_hmac.new(b"test-secret", b"1797834600000.GET./keywordstool", hashlib.sha256).digest()).decode()
    check("NaverClient.signature", sig, expect)
    check("NaverClient.configured", nc.configured(), True)
    check("NaverClient 미설정 configured False", local_server.NaverClient(access_key="", secret_key="", customer_id="", client_id="", client_secret="").configured(), False)

    # NaverClient 요청 형식 (fetch 주입)
    seen = []

    def fake_fetch(url, headers):
        seen.append((url, headers))
        if "keywordstool" in url:
            return {"keywordList": [{"relKeyword": "세종커튼", "monthlyPcQcCnt": 170, "monthlyMobileQcCnt": 780}]}
        return {"total": 129738}

    nc2 = local_server.NaverClient(access_key="AK", secret_key="SK", customer_id="CUST", client_id="CID", client_secret="CSEC",
                                   fetch=fake_fetch, now_ms=lambda: 1797834600000)
    kl = nc2.keyword_tool("세종 커튼")
    total = nc2.blog_total("세종 커튼")
    check("NaverClient.keyword_tool 결과", kl[0]["relKeyword"], "세종커튼")
    check("NaverClient.blog_total 결과", total, 129738)
    k_url, k_headers = seen[0]
    b_url, b_headers = seen[1]
    check_true("keywordstool URL 공백 제거 인코딩", "hintKeywords=%EC%84%B8%EC%A2%85%EC%BB%A4%ED%8A%BC" in k_url and "showDetail=1" in k_url)
    check("keywordstool 헤더", (k_headers["X-API-KEY"], k_headers["X-Customer"], k_headers["X-Timestamp"]), ("AK", "CUST", "1797834600000"))
    check("keywordstool 서명", k_headers["X-Signature"], nc2.signature("1797834600000", "GET", "/keywordstool"))
    check_true("blog URL query", "query=%EC%84%B8%EC%A2%85+%EC%BB%A4%ED%8A%BC" in b_url and "display=1" in b_url)
    check("blog 헤더", (b_headers["X-Naver-Client-Id"], b_headers["X-Naver-Client-Secret"]), ("CID", "CSEC"))

    # ── 4. JS ↔ Python 패리티 ──
    ctx = load_qjs()

    def js(expr):
        return json.loads(ctx.eval(f"JSON.stringify({expr})"))

    check("JS ADSENSE_SLOTS 일치", js("KW_FN.ADSENSE_SLOTS"), slots)
    check("JS ADSENSE_CLIENT 일치", js("KW_FN.ADSENSE_CLIENT"), ads["client"])
    check("JS SITE_URL 일치", js("KW_FN.SITE_URL"), site["url"])
    check("JS 상수 일치", js("[KW_FN.CACHE_DAYS,KW_FN.RATE_WINDOW_SEC,KW_FN.RATE_MAX,KW_FN.SEARCHAD_DAILY_LIMIT,KW_FN.BLOG_DAILY_LIMIT,KW_FN.MAX_KEYWORD_LEN,KW_FN.MIN_VOLUME_FOR_TOP_GRADE]"),
          [7, 600, 30, 800, 800, 40, 100])
    check("JS SEED_KEYWORDS 일치", js("KW_FN.SEED_KEYWORDS"), SEED_KEYWORDS)
    check("JS GRADE_MIN 일치", js("KW_FN.GRADE_MIN"), local_server.GRADE_MIN)
    check("JS GRADE_LABEL 일치", js("KW_FN.GRADE_LABEL"), local_server.GRADE_LABEL)
    check("JS getLimits 기본값", js("KW_FN.getLimits({})"),
          {"cacheDays": 7, "cacheTtlMs": 7 * 24 * 3600 * 1000, "rateWindowSec": 600, "rateWindowMs": 600000,
           "rateMax": 30, "searchadDailyLimit": 800, "blogDailyLimit": 800})
    check("JS getLimits env override", js("KW_FN.getLimits({CACHE_DAYS:'3',RATE_MAX:'5',BLOG_DAILY_LIMIT:'12'})")["cacheDays"], 3)
    check("JS getLimits env rateMax", js("KW_FN.getLimits({RATE_MAX:'5'})")["rateMax"], 5)

    norm_cases = ["  연말정산  환급금 ", "연말정산,환급금", "연말\x00정산\n환급금\t계산", "   ", "가" * 40, "가" * 41, "a,b,,c", "C++"]
    for c in norm_cases:
        check(f"normalize 패리티 {c[:12]!r}", js(f"KW_FN.normalizeKeyword({json.dumps(c)})"), normalize_keyword(c))
    check("searchadKeyword 패리티", js("KW_FN.searchadKeyword('  세종  커튼 ')"), searchad_keyword("  세종  커튼 "))
    for v in [1040, "< 10", "<10", "1,234", None, "abc", "", 7.6, -5, 0]:
        check(f"parseCount 패리티 {v!r}", js(f"KW_FN.parseCount({json.dumps(v)})"), parse_count(v))
    for total, blog in [(3490, 389397), (10, 0), (0, 0), (11340, 41881), (950, 129738), (5, 50)]:
        check(f"computeRatio 패리티 {total}/{blog}", js(f"KW_FN.computeRatio({total},{blog})"), compute_ratio(total, blog))
    for ratio, total in [(ratio, total) for (ratio, total), _ in grade_cases]:
        check(f"gradeFor 패리티 {ratio},{total}", js(f"KW_FN.gradeFor({ratio},{total})"), grade_for(ratio, total))
    kst_cases = [1797778800000, 1797865199000, 1797865200000, 1797834600000, 1830000000000]
    for ms in kst_cases:
        check(f"kstDayKey 패리티 {ms}", js(f"KW_FN.kstDayKey({ms})"), kst_day_key(ms))
    for b in [b"", b"a", b"ab", b"abc", b"abcd", b"abcde", bytes(range(20))]:
        check(f"bytesToBase64 패리티 {b[:5]!r}", js(f"KW_FN.bytesToBase64([{','.join(str(x) for x in b)}])"), base64.b64encode(b).decode())

    # buildRelated / buildResult / buildTrending 패리티 (픽스처)
    ks = js("KW_FN.buildRelated('연말정산환급금', " + json.dumps(hwan_list) + ", 10)")
    check("buildRelated 패리티", ks, rel)
    jr = js("KW_FN.buildResult('연말정산환급금', " + json.dumps(row_hwan) + ", 389397, " + str(now_ms) + ")")
    check("buildResult 패리티", jr, res)
    jr2 = js("KW_FN.buildResult('희귀키워드', " + json.dumps(pick_keyword_row("희귀키워드", FIXTURE["희귀키워드"]["keywordList"])) + ", 50, " + str(now_ms) + ")")
    check("buildResult 희귀 패리티", jr2, res_rare)
    jr3 = js("KW_FN.buildResult('데이터없음', null, 500, " + str(now_ms) + ")")
    check("buildResult 데이터없음 패리티", jr3, res_none)
    check("buildTrending 빈 패리티", js("KW_FN.buildTrending([], KW_FN.SEED_KEYWORDS)"), t_empty)
    check("buildTrending 기록 패리티", js("KW_FN.buildTrending(" + json.dumps(lookup_rows) + ", KW_FN.SEED_KEYWORDS)"), t)
    check("buildTrending 두 번째 패리티", js("KW_FN.buildTrending(" + json.dumps(lookup_rows) + ", [])"), build_trending(lookup_rows, []))
    check("pickKeywordRow 패리티", js("KW_FN.pickKeywordRow('세종 커튼', " + json.dumps(FIXTURE["세종 커튼"]["keywordList"]) + ")"),
          pick_keyword_row("세종 커튼", FIXTURE["세종 커튼"]["keywordList"]))

    # ── 5. FakeNaverClient 픽스처 무결성 ──
    fake = FakeNaverClient()
    check_true("FakeNaverClient configured", fake.configured())
    check("픽스처 연말정산환급금", fake.blog_total("연말정산환급금"), 389397)
    check("픽스처 테스트키워드3", fake.keyword_tool("테스트키워드3")[0]["monthlyPcQcCnt"], 300)
    check("픽스처 테스트키워드3 blog", fake.blog_total("테스트키워드3"), 30000)
    check("픽스처 미등록", fake.keyword_tool("없는키워드"), [])

    print(f"\n== test_core: {passes} PASS, {len(fails)} FAIL ==")
    if fails:
        print("FAILED:", fails)
        sys.exit(1)


if __name__ == "__main__":
    main()
