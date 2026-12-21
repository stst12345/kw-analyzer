#!/usr/bin/env python3
"""🔍 키워드 황금비율 판독기 — 로컬 API 서버(SQLite D1 에뮬레이션) 왕복 테스트.

실행: python3 tests/test_api.py
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from local_server import client_key, create_server, kst_day_key, utc_iso  # noqa: E402
from tests.fake_naver import FakeNaverClient  # noqa: E402

DATA = json.loads((ROOT / "data" / "site_data.json").read_text(encoding="utf-8"))
SLOTS = DATA["adsense"]["slots"]
NOW = 1797834600000  # 2026-12-21 15:30 KST
DAY = "2026-12-21"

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


class ServerCtx:
    def __init__(self, db_path, fake=None, now_ms=NOW, limits=None, fail_mode=None, fresh=False):
        self.db_path = pathlib.Path(db_path)
        self.srv = create_server(port=0, db_path=self.db_path, fresh=fresh, now_ms=now_ms,
                                 naver=fake if fake is not None else FakeNaverClient(),
                                 limits=limits, fail_mode=fail_mode)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.srv.shutdown()
        self.srv.server_close()


def http(base, path, method="GET", headers=None, raw=None):
    h = {"User-Agent": "Mozilla/5.0 kw-analyzer-test"}
    if headers:
        h.update(headers)
    data = raw
    req = urllib.request.Request(base + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def jget(base, path, headers=None, method="GET"):
    st, h, body = http(base, path, method=method, headers=headers)
    try:
        return st, json.loads(body.decode("utf-8"))
    except Exception:
        return st, {"_raw": body[:200]}


def q(keyword):
    return "/api/analyze?keyword=" + urllib.parse.quote(keyword)


def db_one(db_path, sql, params=()):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql, params).fetchone()
    finally:
        conn.close()


def db_all(db_path, sql, params=()):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql, params).fetchall()
    finally:
        conn.close()


def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="kw-test-"))

    # ── 1. health / config / method / 입력 검증 ──
    fake = FakeNaverClient()
    with ServerCtx(tmp / "a.db", fake, fresh=True) as s:
        st, data = jget(s.base, "/api/health")
        check("health 200", st, 200)
        check("health 본문", data, {"ok": True, "db": "ok", "runtime": "local-sqlite"})

        st, data = jget(s.base, "/api/config")
        check("config 200", st, 200)
        check("config siteUrl", data["siteUrl"], "https://kw.1yeol.com")
        check("config slots", data["adsense"]["slots"], SLOTS)
        check("config client", data["adsense"]["client"], DATA["adsense"]["client"])
        check("config limits", data["limits"], {"cacheDays": 7, "rateWindowSec": 600, "rateMax": 30,
                                               "searchadDailyLimit": 800, "blogDailyLimit": 800, "maxKeywordLen": 40})
        check_true("config에 비밀값 키 없음", all("NAVER" not in k and "SECRET" not in k for k in json.dumps(data)))

        st, data = jget(s.base, "/api/nope")
        check("미지 API 404", (st, data.get("error")), (404, "not_found"))
        st, data = jget(s.base, "/api/health", method="POST", headers={"Content-Length": "0"})
        check("POST health 405", (st, data.get("error")), (405, "method_not_allowed"))
        st, data = jget(s.base, "/api/analyze", method="POST", headers={"Content-Length": "0"})
        check("POST analyze 405", (st, data.get("error")), (405, "method_not_allowed"))
        st, data = jget(s.base, "/api/trending", method="POST", headers={"Content-Length": "0"})
        check("POST trending 405", (st, data.get("error")), (405, "method_not_allowed"))

        for bad in ["", "   ", "가" * 41, ","]:
            st, data = jget(s.base, q(bad))
            check(f"잘못된 키워드 {bad[:6]!r} 400", (st, data.get("error")), (400, "invalid_keyword"))
        st, data = jget(s.base, "/api/analyze?keyword=%20%20")
        check("잘못된 키워드 공백 인코딩 400", (st, data.get("error")), (400, "invalid_keyword"))
        check_true("잘못된 키워드 요청은 외부 API 미호출", fake.calls == [])
        check_true("400 응답 메시지", "키워드는 1~40자" in jget(s.base, q(""))[1].get("message", ""))

    # ── 2. analyze 기본 + 캐시 ──
    fake = FakeNaverClient()
    db = tmp / "b.db"
    with ServerCtx(db, fake, fresh=True) as s:
        st, data = jget(s.base, q("연말정산환급금"), headers={"CF-Connecting-IP": "1.2.3.4"})
        check("analyze 200", st, 200)
        check("analyze ok", data.get("ok"), True)
        check("analyze cached=false", data.get("cached"), False)
        check("analyze cacheUntil (7일)", data.get("cacheUntil"), utc_iso(NOW + 7 * 24 * 3600 * 1000))
        r = data["result"]
        check("result keyword", r["keyword"], "연말정산환급금")
        check("result pc/mobile/total", (r["pc"], r["mobile"], r["total"]), (1040, 2450, 3490))
        check("result blogDocs", r["blogDocs"], 389397)
        check("result ratio", r["ratio"], 0.00896)
        check("result grade/label", (r["grade"], r["gradeLabel"]), ("D", "포화"))
        check("result compIdx", r["compIdx"], "중간")
        check("result clicks", (r["avgPcClicks"], r["avgMobileClicks"]), (1.2, 3.4))
        check("result matched", r["matched"], True)
        check("result fetchedAt", r["fetchedAt"], utc_iso(NOW))
        related = data["related"]
        check("related 10개", len(related), 10)
        check("related 1위", related[0]["keyword"], "연말정산환급금계산기")
        check("related 합계 내림차순", [x["total"] for x in related], [9000, 5500, 4100, 3200, 2400, 1900, 1500, 1000, 700, 600])
        check("외부 API 호출 2회", fake.calls, [("keyword_tool", "연말정산환급금"), ("blog_total", "연말정산환급금")])

        row = db_one(db, "SELECT cache_key, keyword, created_at, expires_at FROM kw_cache")
        check("DB 캐시 키", (row[0], row[1]), ("연말정산환급금", "연말정산환급금"))
        check("DB 캐시 TTL 7일", row[3] - row[2], 7 * 24 * 3600 * 1000)
        check("DB api_usage searchad/blog", db_all(db, "SELECT source, calls FROM api_usage ORDER BY source"),
              [("blog", 1), ("searchad", 1)])
        check("DB api_usage day(KST)", db_one(db, "SELECT day FROM api_usage LIMIT 1")[0], DAY)
        lk = db_one(db, "SELECT keyword, lookups, total_volume, ratio, grade FROM kw_lookups")
        check("DB lookup", lk, ("연말정산환급금", 1, 3490, 0.00896, "D"))
        rk = db_one(db, "SELECT client_key FROM rate_events")
        check("DB rate client_key", rk[0], client_key("1.2.3.4"))
        check_true("DB rate IP 원문 없음", "1.2.3.4" not in rk[0])

        # 두 번째 호출 → 캐시 히트, 외부 API 추가 호출 없음
        st, data2 = jget(s.base, q("연말정산환급금"), headers={"CF-Connecting-IP": "1.2.3.4"})
        check("2회차 cached=true", (st, data2.get("cached")), (200, True))
        check("2회차 결과 동일", data2["result"], r)
        check("2회차 related 동일", data2["related"], related)
        check("2회차 외부 API 추가 호출 없음", len(fake.calls), 2)
        check("2회차 lookup 2회", db_one(db, "SELECT lookups FROM kw_lookups WHERE keyword='연말정산환급금'")[0], 2)
        check("2회차 api_usage 그대로", db_all(db, "SELECT source, calls FROM api_usage ORDER BY source"),
              [("blog", 1), ("searchad", 1)])
        check("2회차 rate_events 2건", db_one(db, "SELECT COUNT(*) FROM rate_events")[0], 2)

        # 공백 키워드: 키워드도구는 공백 제거, 블로그는 원문 유지
        fake.calls.clear()
        st, data = jget(s.base, q("세종 커튼"), headers={"CF-Connecting-IP": "1.2.3.4"})
        check("공백 키워드 200", st, 200)
        check("공백 키워드 표시", data["result"]["keyword"], "세종 커튼")
        check("공백 키워드 매칭", data["result"]["matched"], True)
        check("공백 키워드 수치", (data["result"]["pc"], data["result"]["mobile"], data["result"]["total"],
                                  data["result"]["blogDocs"], data["result"]["ratio"], data["result"]["grade"]),
              (170, 780, 950, 129738, 0.00732, "D"))
        check("공백 키워드 API 호출 형식", fake.calls, [("keyword_tool", "세종 커튼"), ("blog_total", "세종 커튼")])

        # 등급 경계·희귀·데이터없음
        cases = [
            ("희귀키워드", 5, 5, 10, 50, 0.2, "B"),
            ("데이터없음", 0, 0, 0, 500, 0.0, "D"),
            ("아이폰배터리교체비용", 1920, 13700, 15620, 198968, 0.07851, "A"),
            ("뽀모도로", 1410, 6220, 7630, 104980, 0.07268, "A"),
            ("청약가점계산기", 340, 920, 1260, 31159, 0.04044, "B"),
            ("롯데리아메뉴추천", 890, 3870, 4760, 324683, 0.01466, "C"),
            ("중도상환수수료계산기", 3670, 7670, 11340, 41881, 0.27077, "S"),
        ]
        for kw, pc, mo, tot, docs, ratio, grade in cases:
            st, data = jget(s.base, q(kw), headers={"CF-Connecting-IP": "1.2.3.4"})
            rr = data["result"]
            check(f"{kw} 등급", (st, rr["pc"], rr["mobile"], rr["total"], rr["blogDocs"], rr["ratio"], rr["grade"]),
                  (200, pc, mo, tot, docs, ratio, grade))
        st, data = jget(s.base, q("데이터없음"), headers={"CF-Connecting-IP": "1.2.3.4"})
        check("데이터없음 matched=false", data["result"]["matched"], False)
        check("데이터없음 related 빈 목록", data["related"], [])

    # ── 3. 업스트림 오류·미설정·서버 오류 ──
    for fail, label in [("keyword_tool", "키워드도구"), ("blog_total", "블로그")]:
        dbx = tmp / f"err-{fail}.db"
        f2 = FakeNaverClient(fail=fail)
        with ServerCtx(dbx, f2, fresh=True) as s:
            st, data = jget(s.base, q("연말정산환급금"), headers={"CF-Connecting-IP": "7.7.7.7"})
            check(f"업스트림 {label} 오류 502", (st, data.get("error")), (502, "upstream_error"))
            check(f"업스트림 {label} 캐시 미저장", db_one(dbx, "SELECT COUNT(*) FROM kw_cache")[0], 0)
            check(f"업스트림 {label} lookup 미저장", db_one(dbx, "SELECT COUNT(*) FROM kw_lookups")[0], 0)
            check(f"업스트림 {label} api_usage 미증가", db_one(dbx, "SELECT COUNT(*) FROM api_usage")[0], 0)

    with ServerCtx(tmp / "notconf.db", FakeNaverClient(configured=False), fresh=True) as s:
        st, data = jget(s.base, q("연말정산환급금"))
        check("미설정 503", (st, data.get("error")), (503, "not_configured"))

    with ServerCtx(tmp / "failmode.db", FakeNaverClient(), fresh=True, fail_mode="analyze") as s:
        st, data = jget(s.base, q("연말정산환급금"))
        check("fail_mode analyze 500", (st, data.get("error")), (500, "server_error"))
        st, data = jget(s.base, "/api/trending")
        check("fail_mode analyze trending 정상", st, 200)
    with ServerCtx(tmp / "failhealth.db", FakeNaverClient(), fresh=True, fail_mode="health") as s:
        st, data = jget(s.base, "/api/health")
        check("fail_mode health db=error", (st, data.get("ok"), data.get("db")), (200, True, "error"))
    with ServerCtx(tmp / "failtrend.db", FakeNaverClient(), fresh=True, fail_mode="trending") as s:
        st, data = jget(s.base, "/api/trending")
        check("fail_mode trending 500", (st, data.get("error")), (500, "server_error"))

    # ── 4. 속도 제한: IP 해시당 10분 30회 ──
    db_rl = tmp / "rl.db"
    f3 = FakeNaverClient()
    with ServerCtx(db_rl, f3, fresh=True, limits={"rate_max": 3}) as s:
        for i in range(3):
            st, data = jget(s.base, q(f"테스트키워드{i+1}"), headers={"CF-Connecting-IP": "5.5.5.5"})
            check(f"rate limit {i+1}/3 허용", st, 200)
        st, data = jget(s.base, q("테스트키워드4"), headers={"CF-Connecting-IP": "5.5.5.5"})
        check("4번째 429", (st, data.get("error")), (429, "rate_limited"))
        check_true("429 retryAfterSec 1~600", 1 <= data.get("retryAfterSec", 0) <= 600, str(data.get("retryAfterSec")))
        check_true("429 메시지", "분 뒤에 다시 시도" in data.get("message", ""))
        check("429 rate_events 3건 유지", db_one(db_rl, "SELECT COUNT(*) FROM rate_events")[0], 3)
        check("429 시 외부 API 미호출", len(f3.calls), 6)
        st, data = jget(s.base, q("테스트키워드4"), headers={"CF-Connecting-IP": "9.9.9.9"})
        check("다른 IP는 허용", st, 200)
        st, data = jget(s.base, q("테스트키워드4"), headers={"X-Forwarded-For": "8.8.8.8, 5.5.5.5"})
        check("XFF 첫 IP 기준 허용", st, 200)
        check("DB rate client_key XFF", sorted(x[0] for x in db_all(db_rl, "SELECT DISTINCT client_key FROM rate_events")),
              sorted([client_key("5.5.5.5"), client_key("9.9.9.9"), client_key("8.8.8.8")]))

    with ServerCtx(db_rl, f3, now_ms=NOW + 601000) as s:
        st, data = jget(s.base, q("테스트키워드4"), headers={"CF-Connecting-IP": "5.5.5.5"})
        check("10분 지나면 다시 허용", st, 200)
    with ServerCtx(db_rl, f3, now_ms=NOW + 25 * 3600 * 1000) as s:
        jget(s.base, q("테스트키워드5"), headers={"CF-Connecting-IP": "5.5.5.5"})
        check("24시간 지난 rate_events 정리", db_one(db_rl, "SELECT COUNT(*) FROM rate_events WHERE created_at < ?",
                                              (NOW + 25 * 3600 * 1000 - 24 * 3600 * 1000,))[0], 0)

    # ── 5. 일일 외부 API 호출 상한 가드 ──
    db_dl = tmp / "daily.db"
    f4 = FakeNaverClient()
    with ServerCtx(db_dl, f4, fresh=True, limits={"searchad_daily_limit": 1}) as s:
        st, data = jget(s.base, q("중도상환수수료계산기"))
        check("일일 상한 1회차 허용", st, 200)
        st, data = jget(s.base, q("뽀모도로"))
        check("일일 상한 초과 503", (st, data.get("error")), (503, "daily_limit"))
        check_true("일일 상한 메시지", "내일 다시 시도" in data.get("message", ""))
        check("일일 상한 시 외부 API 미호출", len(f4.calls), 2)
        st, data = jget(s.base, q("중도상환수수료계산기"))
        check("상한 도달 후에도 캐시 히트는 허용", (st, data.get("cached")), (200, True))

    db_dl2 = tmp / "daily2.db"
    f5 = FakeNaverClient()
    with ServerCtx(db_dl2, f5, fresh=True, limits={"blog_daily_limit": 1}) as s:
        st, _ = jget(s.base, q("중도상환수수료계산기"))
        check("블로그 상한 1회차 허용", st, 200)
        st, data = jget(s.base, q("뽀모도로"))
        check("블로그 상한 초과 503", (st, data.get("error")), (503, "daily_limit"))

    # ── 6. 캐시 만료(7일) 후 재조회 ──
    db_exp = tmp / "exp.db"
    f6 = FakeNaverClient()
    with ServerCtx(db_exp, f6, fresh=True) as s:
        jget(s.base, q("연말정산환급금"))
    check("만료 전 외부 호출 1세트", len(f6.calls), 2)
    with ServerCtx(db_exp, f6, now_ms=NOW + 7 * 24 * 3600 * 1000 + 1) as s:
        st, data = jget(s.base, q("연말정산환급금"))
        check("7일+1ms 뒤 캐시 미스", (st, data.get("cached")), (200, False))
        check("만료 후 재조회 외부 호출", len(f6.calls), 4)
        check("캐시 expires_at 갱신", db_one(db_exp, "SELECT expires_at FROM kw_cache WHERE cache_key='연말정산환급금'")[0],
              NOW + 7 * 24 * 3600 * 1000 + 1 + 7 * 24 * 3600 * 1000)
        check("lookup 누적 2회", db_one(db_exp, "SELECT lookups FROM kw_lookups WHERE keyword='연말정산환급금'")[0], 2)

    # ── 7. trending (오늘의 틈새 키워드 TOP 5 / 인기 조회 TOP 5) ──
    db_tr = tmp / "trend.db"
    f7 = FakeNaverClient()
    with ServerCtx(db_tr, f7, fresh=True) as s:
        st, data = jget(s.base, "/api/trending")
        check("trending 초기 200", st, 200)
        check("trending 초기 day", data["day"], DAY)
        check("trending 초기 keywordCount", data["keywordCount"], 0)
        check("trending 초기 niche=씨앗 5", [(x["keyword"], x["source"], x["lookups"]) for x in data["niche"]],
              [("중도상환수수료계산기", "seed", 0), ("아이폰배터리교체비용", "seed", 0), ("뽀모도로", "seed", 0),
               ("청약가점계산기", "seed", 0), ("롯데리아메뉴추천", "seed", 0)])
        check("trending 초기 popular 빈 목록", data["popular"], [])
        check("trending seed ratio/grade", (data["niche"][0]["ratio"], data["niche"][0]["grade"]), (0.27077, "S"))

        jget(s.base, q("연말정산환급금"))
        jget(s.base, q("연말정산환급금"))
        jget(s.base, q("중도상환수수료계산기"))
        st, data = jget(s.base, "/api/trending")
        check("trending 조회 후 keywordCount", data["keywordCount"], 2)
        check("trending niche 순서", [(x["keyword"], x["source"], x["lookups"]) for x in data["niche"]],
              [("중도상환수수료계산기", "lookup", 1), ("연말정산환급금", "lookup", 2),
               ("아이폰배터리교체비용", "seed", 0), ("뽀모도로", "seed", 0), ("청약가점계산기", "seed", 0)])
        check("trending niche 씨앗 중복 없음", len({x["keyword"] for x in data["niche"]}), 5)
        check("trending popular 조회순", [(x["keyword"], x["lookups"]) for x in data["popular"]],
              [("연말정산환급금", 2), ("중도상환수수료계산기", 1)])
        check("trending popular source", all(x["source"] == "lookup" for x in data["popular"]), True)

    # ── 8. KST 날짜 경계 (api_usage day) ──
    for dbname, ms, want in [("k1.db", 1797865199000, "2026-12-21"), ("k2.db", 1797865200000, "2026-12-22")]:
        with ServerCtx(tmp / dbname, FakeNaverClient(), now_ms=ms, fresh=True) as s:
            jget(s.base, q("연말정산환급금"))
            check(f"KST day {want}", kst_day_key(ms), want)
            check(f"api_usage day {want}", db_one(tmp / dbname, "SELECT day FROM api_usage LIMIT 1")[0], want)
            check(f"trending day {want}", jget(s.base, "/api/trending")[1]["day"], want)

    # ── 9. 동시성 ──
    db_cc = tmp / "conc.db"
    f8 = FakeNaverClient()
    with ServerCtx(db_cc, f8, fresh=True, limits={"rate_max": 100, "searchad_daily_limit": 100, "blog_daily_limit": 100}) as s:
        def call(kw):
            return jget(s.base, q(kw), headers={"CF-Connecting-IP": f"10.0.0.{kw[-1]}"})
        with ThreadPoolExecutor(max_workers=6) as ex:
            res = list(ex.map(call, [f"테스트키워드{i}" for i in range(1, 7)]))
        check("동시 6건 모두 200", [r[0] for r in res], [200] * 6)
        check("동시 6건 lookup 6개", db_one(db_cc, "SELECT COUNT(*) FROM kw_lookups")[0], 6)
        check("동시 6건 api_usage", db_all(db_cc, "SELECT source, calls FROM api_usage ORDER BY source"),
              [("blog", 6), ("searchad", 6)])
        check("동시 6건 cache 6개", db_one(db_cc, "SELECT COUNT(*) FROM kw_cache")[0], 6)
        st, data = jget(s.base, "/api/trending")
        check("동시 6건 trending niche 5 조회 키워드", [x["source"] for x in data["niche"]], ["lookup"] * 5)

    db_cc2 = tmp / "conc2.db"
    f9 = FakeNaverClient()
    with ServerCtx(db_cc2, f9, fresh=True, limits={"rate_max": 100}) as s:
        with ThreadPoolExecutor(max_workers=6) as ex:
            res = list(ex.map(lambda _: jget(s.base, q("연말정산환급금"), headers={"CF-Connecting-IP": "10.1.1.1"}), range(6)))
        check("같은 키워드 동시 6건 모두 200", [r[0] for r in res], [200] * 6)
        check("같은 키워드 동시 6건 lookup 합계 6", db_one(db_cc2, "SELECT lookups FROM kw_lookups WHERE keyword='연말정산환급금'")[0], 6)
        check("같은 키워드 동시 6건 cache 1개", db_one(db_cc2, "SELECT COUNT(*) FROM kw_cache")[0], 1)
        miss_calls = len(f9.calls) // 2
        check("같은 키워드 동시 api_usage == 미스 수", db_one(db_cc2, "SELECT calls FROM api_usage WHERE source='searchad'")[0], miss_calls)
        check_true("같은 키워드 동시 미스 1~6회", 1 <= miss_calls <= 6, str(miss_calls))

    # ── 10. 정적 파일 ──
    with ServerCtx(tmp / "static.db", FakeNaverClient(), fresh=True) as s:
        st, h, body = http(s.base, "/")
        html = body.decode("utf-8")
        check("홈 200", st, 200)
        check_true("홈 Content-Type", "text/html" in h.get("Content-Type", ""))
        check_true("홈 타이틀", "<title>키워드 황금비율 판독기" in html)
        check_true("홈 슬롯 3개", all(f'data-ad-slot="{x}"' in html for x in SLOTS.values()))
        for path, marker in [("/privacy", "개인정보처리방침"), ("/robots.txt", "Sitemap: https://kw.1yeol.com/sitemap.xml"),
                             ("/sitemap.xml", "https://kw.1yeol.com/privacy"), ("/ads.txt", "pub-3132562341790872"),
                             ("/data.js", "KW_CONFIG"), ("/app.js", "KWCore"), ("/style.css", "--primary"),
                             ("/_headers", "/api/*")]:
            st, h, body = http(s.base, path)
            check(f"정적 {path} 200", st, 200)
            check_true(f"정적 {path} 내용", marker in body.decode("utf-8"))
        st, h, body = http(s.base, "/og-image.png")
        check("og-image 200", st, 200)
        check("og-image PNG magic", body[:8], b"\x89PNG\r\n\x1a\n")
        check("og-image 크기 1200x630", (int.from_bytes(body[16:20], "big"), int.from_bytes(body[20:24], "big")), (1200, 630))
        st, h, body = http(s.base, "/nope")
        check("없는 경로 404", st, 404)
        check_true("404 페이지", "404" in body.decode("utf-8"))
        st, h, body = http(s.base, "/api/health")
        check("API Cache-Control no-store", h.get("Cache-Control"), "no-store")
        check("API X-Content-Type-Options", h.get("X-Content-Type-Options"), "nosniff")
        st, h, body = http(s.base, "/api/health", method="HEAD")
        check("HEAD health 200", st, 200)

    # ── 11. 하루 경과 후 api_usage 14일 정리 ──
    db_clean = tmp / "clean.db"
    f10 = FakeNaverClient()
    with ServerCtx(db_clean, f10, fresh=True) as s:
        jget(s.base, q("연말정산환급금"))
    with ServerCtx(db_clean, f10, now_ms=NOW + 15 * 24 * 3600 * 1000) as s:
        jget(s.base, q("중도상환수수료계산기"))
        days = [x[0] for x in db_all(db_clean, "SELECT DISTINCT day FROM api_usage")]
        check("오래된 api_usage(15일 전) 정리", days, [kst_day_key(NOW + 15 * 24 * 3600 * 1000)])

    print(f"\n== test_api: {passes} PASS, {len(fails)} FAIL ==")
    if fails:
        print("FAILED:", fails)
        sys.exit(1)


if __name__ == "__main__":
    main()
